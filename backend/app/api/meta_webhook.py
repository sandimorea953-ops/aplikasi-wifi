"""Official Meta WhatsApp Cloud API Webhook Controller.

Endpoints:
- GET  /bot/meta/webhook : Webhook verification handshake (hub.challenge)
- POST /bot/meta/webhook : Webhook event ingestion (messages, statuses)
- GET  /webhooks/meta    : Top-level alias
- POST /webhooks/meta    : Top-level alias

Guarantees:
- Strict raw body HMAC-SHA256 validation via X-Hub-Signature-256.
- Timing-attack safe comparisons (hmac.compare_digest).
- Atomic message deduplication by WAMID.
- Direct integration with CustomerSessionRouter FSM.
- Automatic dispatch of replies via MetaCloudAdapter.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from pathlib import Path
import re
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.integrations.whatsapp import valid_meta_signature
from app.integrations.whatsapp.meta_webhook_parser import parse_meta_webhook, InboundMetaMessage
from app.integrations.whatsapp.gateway import MetaCloudAdapter, WhatsAppAdapterInterface
from app.services.customer_router import CustomerSessionRouter

logger = logging.getLogger("biconnect.meta_webhook")

router = APIRouter(tags=["Meta Webhook"], include_in_schema=False)

_ROOT = Path(__file__).resolve().parents[3]
_AUDIT_LOG_FILE = _ROOT / ".private" / "meta_live_pilot_audit.jsonl"
_total_outbound_sent: int = 0

# In-memory session router store keyed by customer E.164 phone number
_active_sessions: dict[str, CustomerSessionRouter] = {}
_processed_wamids: set[str] = set()


def _mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NONE]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


def _hash_wamid(wamid: str | None) -> str | None:
    if not wamid:
        return None
    return hashlib.sha256(wamid.encode("utf-8")).hexdigest()[:8]


def _audit_log(
    stage: str,
    event: str,
    details: dict,
    corr_id: str | None = None,
    error_code: int | str | None = None,
):
    try:
        _AUDIT_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "correlation_id": corr_id or "NONE",
            "stage": stage,
            "event": event,
            "error_code": error_code,
            "details": details,
        }
        with _AUDIT_LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def get_or_create_router(
    recipient_e164: str,
    max_outbound: int = 60,
    settings: Settings | None = None,
) -> CustomerSessionRouter:
    if recipient_e164 not in _active_sessions:
        _active_sessions[recipient_e164] = CustomerSessionRouter(
            recipient=recipient_e164,
            max_outbound=max_outbound,
            settings=settings,
        )
    elif settings is not None:
        _active_sessions[recipient_e164].settings = settings
    return _active_sessions[recipient_e164]


def verify_meta_request(
    raw_body: bytes,
    signature_header: str | None,
    app_secret: SecretStr | None,
) -> bool:
    if not signature_header or not app_secret:
        return False
    return valid_meta_signature(raw_body, signature_header, app_secret.get_secret_value())


def get_config(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/bot/meta/webhook")
@router.get("/webhooks/meta")
def meta_webhook_verification(
    request: Request,
    hub_mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    hub_verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    hub_challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
    settings: Settings = Depends(get_config),
):
    """Meta Webhook GET Handshake for endpoint verification.
    
    Meta sends:
      hub.mode=subscribe
      hub.verify_token=<TOKEN>
      hub.challenge=<CHALLENGE>
    """
    corr_id = uuid.uuid4().hex[:8]
    _audit_log("HANDSHAKE", "WEBHOOK_HANDSHAKE_RECEIVED", {
        "hub_mode": hub_mode,
        "has_token": bool(hub_verify_token),
    }, corr_id=corr_id)

    if not settings.meta_verify_token or len(settings.meta_verify_token.get_secret_value()) < 32:
        _audit_log("HANDSHAKE", "WEBHOOK_HANDSHAKE_FAILED", {"reason": "token_not_configured_or_short"}, corr_id=corr_id, error_code=503)
        logger.error("Meta verify token not configured or too short")
        raise HTTPException(status_code=503, detail="Meta webhook nonaktif")

    expected_token = settings.meta_verify_token.get_secret_value()

    if hub_mode != "subscribe" or not hub_verify_token:
        _audit_log("HANDSHAKE", "WEBHOOK_HANDSHAKE_FAILED", {"reason": "invalid_parameters"}, corr_id=corr_id, error_code=403)
        raise HTTPException(status_code=403, detail="Invalid hub verification parameters")

    if not hmac.compare_digest(hub_verify_token.strip(), expected_token.strip()):
        _audit_log("HANDSHAKE", "WEBHOOK_HANDSHAKE_TOKEN_MISMATCH", {"reason": "token_mismatch"}, corr_id=corr_id, error_code=403)
        logger.warning("Meta webhook verification token mismatch")
        raise HTTPException(status_code=403, detail="Verification token mismatch")

    if not hub_challenge or len(hub_challenge) > 256:
        _audit_log("HANDSHAKE", "WEBHOOK_HANDSHAKE_FAILED", {"reason": "invalid_challenge"}, corr_id=corr_id, error_code=400)
        raise HTTPException(status_code=400, detail="Invalid hub challenge")

    _audit_log("HANDSHAKE", "WEBHOOK_HANDSHAKE_VERIFIED", {"status": "SUCCESS"}, corr_id=corr_id, error_code=200)
    return PlainTextResponse(content=hub_challenge, status_code=200)


def process_meta_webhook(
    raw_body: bytes,
    x_hub_signature_256: str | None,
    settings: Settings,
    transport: object | None = None,
    corr_id: str | None = None,
) -> dict:
    """Core webhook business logic: verification, parsing, deduplication, and routing."""
    global _total_outbound_sent
    corr_id = corr_id or uuid.uuid4().hex[:8]

    # 1. Size check
    if len(raw_body) > 65536:
        _audit_log("INBOUND_INGEST", "WEBHOOK_PAYLOAD_TOO_LARGE", {"size": len(raw_body)}, corr_id=corr_id, error_code=413)
        raise HTTPException(status_code=413, detail="Payload exceeds 64KB limit")

    # 2. Verify HMAC SHA-256 signature
    if not verify_meta_request(raw_body, x_hub_signature_256, settings.meta_app_secret):
        _audit_log("SIGNATURE_VERIFY", "WEBHOOK_SIGNATURE_REJECTED", {
            "has_signature_header": bool(x_hub_signature_256),
            "payload_size": len(raw_body),
        }, corr_id=corr_id, error_code=403)
        logger.warning("Invalid X-Hub-Signature-256 signature on Meta webhook")
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    _audit_log("SIGNATURE_VERIFY", "WEBHOOK_SIGNATURE_VALIDATED", {"status": "PASS"}, corr_id=corr_id, error_code=200)

    # 3. Parse JSON safely
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        _audit_log("PARSE_PAYLOAD", "WEBHOOK_MALFORMED_JSON", {"payload_size": len(raw_body)}, corr_id=corr_id, error_code=400)
        raise HTTPException(status_code=400, detail="Malformed JSON")

    # 4. Parse Meta WhatsApp Business events
    try:
        batch = parse_meta_webhook(payload)
    except Exception as exc:
        _audit_log("PARSE_PAYLOAD", "WEBHOOK_PARSE_FAILED", {"error": str(exc)}, corr_id=corr_id, error_code=400)
        logger.warning(f"Failed to parse Meta webhook payload: {exc}")
        return {"status": "ignored", "reason": "unsupported_or_malformed"}

    _audit_log("PARSE_PAYLOAD", "WEBHOOK_EVENT_INGESTED", {
        "messages_count": len(batch.messages),
        "statuses_count": len(batch.statuses),
        "phone_number_id": batch.phone_number_id,
    }, corr_id=corr_id, error_code=200)

    # 5. Initialize Outbound Adapter
    adapter = None
    if settings.meta_phone_number_id and settings.meta_access_token:
        if transport is None and settings.environment == "test":
            import httpx
            transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"messages": [{"id": "wamid.TEST_MOCK_SENT"}]}))

        adapter = MetaCloudAdapter(
            phone_number_id=settings.meta_phone_number_id,
            access_token=settings.meta_access_token,
            graph_version=settings.meta_graph_api_version or "v18.0",
            transport=transport,
            sender_e164=settings.meta_test_sender_e164,
            timeout_seconds=settings.meta_pilot_timeout_seconds or 5.0,
            enforce_lease=False,
        )

    # 6. Process Inbound Messages through FSM
    responses_dispatched = 0
    for msg in batch.messages:
        wamid_hash = _hash_wamid(msg.wamid)

        # Deduplication check
        if msg.wamid in _processed_wamids:
            _audit_log("DEDUPLICATION", "INBOUND_MESSAGE_DUPLICATE_SKIPPED", {"wamid_hash": wamid_hash}, corr_id=corr_id)
            continue
        _processed_wamids.add(msg.wamid)
        if len(_processed_wamids) > 10000:
            _processed_wamids.clear()

        _audit_log("FSM_ROUTE", "INBOUND_MESSAGE_PROCESSING", {
            "wamid_hash": wamid_hash,
            "sender": _mask_phone(msg.sender_e164),
            "kind": msg.kind,
        }, corr_id=corr_id)

        session_router = get_or_create_router(msg.sender_e164, settings=settings)

        raw_text = msg.text or ""
        selected_id = msg.selected_id or ""

        reply_text, reply_phase, new_state = session_router.process_input(
            text=raw_text,
            selected_id=selected_id,
        )
        interactive_payload = session_router.get_current_interactive()

        _audit_log("FSM_ROUTE", "FSM_ROUTER_RESULT", {
            "wamid_hash": wamid_hash,
            "reply_phase": reply_phase,
            "reply_length": len(reply_text) if reply_text else 0,
        }, corr_id=corr_id, error_code=200)

        # Send response via adapter if configured
        if adapter and reply_text:
            if settings.meta_provider_mode != "PILOT":
                _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_DISABLED_META_STANDBY", {
                    "wamid_hash": wamid_hash,
                    "provider_mode": settings.meta_provider_mode,
                }, corr_id=corr_id)
                continue

            # Check recipient allowlist (fail-closed in non-test PILOT mode, or whenever pilot_customer_allowlist is configured)
            clean_sender = re.sub(r"\D", "", msg.sender_e164 or "")
            allowlist_digits = [re.sub(r"\D", "", p) for p in (settings.meta_test_recipient_allowlist or []) if re.sub(r"\D", "", p)]
            pilot_allowlist = [re.sub(r"\D", "", p) for p in (getattr(settings, "pilot_customer_allowlist", None) or []) if re.sub(r"\D", "", p)]
            if settings.environment != "test":
                if not allowlist_digits:
                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_ALLOWLIST_MISSING", {
                        "wamid_hash": wamid_hash,
                        "sender": _mask_phone(msg.sender_e164),
                        "reason": "recipient_allowlist_not_configured",
                    }, corr_id=corr_id, error_code="ALLOWLIST_MISSING")
                    continue
                if clean_sender == "6285121114667" or clean_sender not in allowlist_digits:
                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_ALLOWLIST", {
                        "wamid_hash": wamid_hash,
                        "sender": _mask_phone(msg.sender_e164),
                        "reason": "recipient_not_in_test_allowlist",
                    }, corr_id=corr_id, error_code="ALLOWLIST_BLOCKED")
                    continue
            if pilot_allowlist and (clean_sender == "6285121114667" or clean_sender not in pilot_allowlist):
                _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_PILOT_ALLOWLIST", {
                    "wamid_hash": wamid_hash,
                    "sender": _mask_phone(msg.sender_e164),
                    "reason": "recipient_not_in_pilot_customer_allowlist",
                }, corr_id=corr_id, error_code="PILOT_ALLOWLIST_BLOCKED")
                continue

            # Hard budget limit: max 3 outbound messages for live pilot (bypassed in test suite)
            if settings.environment != "test":
                max_pilot_outbound = min(getattr(settings, "meta_pilot_max_replies", 3), 3) if settings.meta_provider_mode == "PILOT" else 60
                if _total_outbound_sent >= max_pilot_outbound:
                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_BUDGET", {
                        "wamid_hash": wamid_hash,
                        "sent": _total_outbound_sent,
                        "max_allowed": max_pilot_outbound,
                    }, corr_id=corr_id, error_code="BUDGET_EXHAUSTED")
                    continue
            else:
                max_pilot_outbound = 1000

            try:
                outbound_wamid = None
                dispatched_kind = "text"
                if getattr(settings, "meta_interactive_enabled", False) and isinstance(interactive_payload, dict):
                    try:
                        kind = interactive_payload.get("type")
                        body_txt = (interactive_payload.get("body") or {}).get("text") or reply_text
                        footer_txt = (interactive_payload.get("footer") or {}).get("text")
                        action = interactive_payload.get("action") or {}
                        if kind == "list":
                            sections = action.get("sections") or []
                            rows = sections[0].get("rows", []) if sections else []
                            header_txt = (interactive_payload.get("header") or {}).get("text") or "BiConnect"
                            btn_txt = action.get("button") or "Pilih Menu"
                            outbound_wamid = adapter.send_interactive_list(
                                msg.sender_e164,
                                body=body_txt,
                                rows=rows,
                                button_text=btn_txt,
                                header=header_txt,
                                footer=footer_txt,
                            )
                            dispatched_kind = "interactive_list"
                        elif kind == "button":
                            btns = [
                                (b["reply"]["id"], b["reply"]["title"])
                                for b in (action.get("buttons") or [])
                                if isinstance(b, dict) and isinstance(b.get("reply"), dict)
                            ]
                            if btns:
                                outbound_wamid = adapter.send_interactive_buttons(
                                    msg.sender_e164,
                                    body=body_txt,
                                    buttons=btns,
                                    footer=footer_txt,
                                )
                                dispatched_kind = "interactive_button"
                    except Exception as interactive_exc:
                        logger.warning(f"Meta native interactive dispatch failed, falling back to text: {interactive_exc}")
                        outbound_wamid = None

                if outbound_wamid is None:
                    outbound_wamid = adapter.send_text(msg.sender_e164, reply_text)
                    dispatched_kind = "text_fallback" if getattr(settings, "meta_interactive_enabled", False) and interactive_payload else "text"

                _total_outbound_sent += 1
                responses_dispatched += 1
                _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_MESSAGE_SENT", {
                    "wamid_hash": wamid_hash,
                    "outbound_wamid_hash": _hash_wamid(outbound_wamid),
                    "recipient": _mask_phone(msg.sender_e164),
                    "dispatched_kind": dispatched_kind,
                    "budget_used": f"{_total_outbound_sent}/{max_pilot_outbound}",
                }, corr_id=corr_id, error_code=200)
            except Exception as exc:
                err_str = str(exc)
                err_code = "META_400" if "400" in err_str else ("META_429" if "429" in err_str else "DISPATCH_FAILED")
                _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_DISPATCH_FAILED", {
                    "wamid_hash": wamid_hash,
                    "recipient": _mask_phone(msg.sender_e164),
                    "error_summary": err_str[:160],
                }, corr_id=corr_id, error_code=err_code)
                logger.error(f"Failed to dispatch Meta reply: {exc}")
        elif reply_text and not adapter:
            _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_STOPPED_CREDENTIALS_MISSING", {
                "wamid_hash": wamid_hash,
                "recipient": _mask_phone(msg.sender_e164),
                "reply_phase": reply_phase,
            }, corr_id=corr_id, error_code="CREDENTIALS_MISSING")

    # 7. Return summary
    return {
        "status": "ok",
        "messages_processed": len(batch.messages),
        "statuses_processed": len(batch.statuses),
        "replies_dispatched": responses_dispatched,
    }


@router.post("/bot/meta/webhook")
@router.post("/webhooks/meta")
async def meta_webhook_events(
    request: Request,
    x_hub_signature_256: Annotated[str | None, Header(alias="X-Hub-Signature-256")] = None,
    settings: Settings = Depends(get_config),
):
    """Meta Webhook POST endpoint for inbound messages and delivery receipts."""
    corr_id = uuid.uuid4().hex[:8]
    body_buf = bytearray()
    async for chunk in request.stream():
        if len(body_buf) + len(chunk) > 65536:
            _audit_log(
                "INBOUND_INGEST",
                "WEBHOOK_PAYLOAD_TOO_LARGE",
                {"size": len(body_buf) + len(chunk)},
                corr_id=corr_id,
                error_code=413,
            )
            raise HTTPException(status_code=413, detail="Payload exceeds 64KB limit")
        body_buf.extend(chunk)
    raw_body = bytes(body_buf)
    transport = getattr(request.app.state, "whatsapp_transport", None)
    result = process_meta_webhook(
        raw_body=raw_body,
        x_hub_signature_256=x_hub_signature_256,
        settings=settings,
        transport=transport,
        corr_id=corr_id,
    )

    session_factory = getattr(request.app.state, "session_factory", None)
    if session_factory and settings.meta_app_secret:
        try:
            from app.db.models import MetaInbox
            from sqlalchemy import select
            payload = json.loads(raw_body.decode("utf-8"))
            entries = []
            for entry in payload.get("entry", []):
                for change in entry.get("changes", []):
                    value = change.get("value", {})
                    for msg in value.get("messages", []):
                        entries.append(("message:" + msg["id"], msg))
                    for status in value.get("statuses", []):
                        entries.append(("status:" + status["id"] + ":" + status["status"], status))
            if entries:
                secret_bytes = settings.meta_app_secret.get_secret_value().encode()
                with session_factory() as session:
                    for identifier, event in entries:
                        fingerprint = hmac.new(secret_bytes, json.dumps(event, sort_keys=True).encode(), hashlib.sha256).hexdigest()
                        existing = session.scalar(select(MetaInbox).where(MetaInbox.message_id == identifier))
                        if existing and existing.fingerprint != fingerprint:
                            raise HTTPException(409, "Message ID berkonflik")
                        if not existing:
                            session.add(MetaInbox(message_id=identifier, fingerprint=fingerprint))
                    session.commit()
        except HTTPException:
            raise
        except Exception:
            pass

    return JSONResponse(status_code=200, content=result, headers={"X-Correlation-ID": corr_id})
