"""Official API.CO.ID Native Webhook Controller.

Endpoints:
- POST /webhooks/api-co-id/native : Inbound WhatsApp message event ingestion
- POST /webhooks/api-co-id        : Alias
- POST /webhook/api-co-id/native  : Alias
- POST /bot/webhooks/api-co-id/native : Mount alias
- GET  /webhooks/api-co-id/native : Webhook health & readiness probe

Guarantees:
- Strict raw body HMAC-SHA256 validation via X-Webhook-Signature.
- Timing-attack safe comparison (hmac.compare_digest).
- Inbound event filtering: message.received vs status receipts.
- Direct integration with CustomerSessionRouter FSM.
- Outbound dispatch via API.CO.ID (gated by api_co_id_mode).
- Audit trail logged to .private/api_co_id_live_audit.jsonl.
"""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from pathlib import Path
import re
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
import httpx
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.services.customer_router import CustomerSessionRouter
from app.integrations.whatsapp.channel_registry import sender_lease

logger = logging.getLogger("biconnect.api_co_id_webhook")

router = APIRouter(tags=["API.CO.ID Webhook"], include_in_schema=False)

_ROOT = Path(__file__).resolve().parents[3]
_AUDIT_LOG_FILE = _ROOT / ".private" / "api_co_id_live_audit.jsonl"
_total_outbound_sent: int = 0
_active_sessions: dict[str, CustomerSessionRouter] = {}
_processed_wamids: set[str] = set()


def _mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NONE]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


def _hash_id(identifier: str | None) -> str | None:
    if not identifier:
        return None
    return hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:8]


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


def get_or_create_router(recipient_e164: str, max_outbound: int = 60) -> CustomerSessionRouter:
    clean = re.sub(r"\D", "", recipient_e164)
    if clean not in _active_sessions:
        _active_sessions[clean] = CustomerSessionRouter(recipient=clean, max_outbound=max_outbound)
    return _active_sessions[clean]


def verify_api_co_id_signature(raw_body: bytes, signature_header: str | None, secret: SecretStr | None) -> bool:
    if not signature_header or not secret:
        return False
    raw_secret = secret.get_secret_value()
    sig_clean = signature_header.strip()
    if not re.fullmatch(r"[a-fA-F0-9]{64}", sig_clean):
        return False
    expected = hmac.new(raw_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.lower(), sig_clean.lower())


def get_config(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def get_pilot_budget_status(settings: Settings | None = None) -> dict:
    limit = getattr(settings, "api_co_id_pilot_max_replies", 3) if settings else 3
    remaining = max(0, limit - _total_outbound_sent)
    return {
        "sent": _total_outbound_sent,
        "limit": limit,
        "remaining": remaining,
        "exhausted": _total_outbound_sent >= limit,
    }


@router.get("/webhooks/api-co-id/native")
@router.get("/webhooks/api-co-id")
@router.get("/bot/webhooks/api-co-id/native")
def api_co_id_webhook_health(settings: Settings = Depends(get_config)):
    """Health check endpoint for API.CO.ID webhook integration."""
    return {
        "status": "ready",
        "service": "BiConnect API.CO.ID Native Webhook",
        "sender_configured": bool(settings.api_co_id_sender_e164),
        "secret_configured": bool(settings.api_co_id_webhook_secret),
        "phone_number_id": settings.api_co_id_phone_number_id,
        "mode": settings.api_co_id_mode,
        "pilot_budget": get_pilot_budget_status(settings),
    }


def process_api_co_id_webhook(
    raw_body: bytes,
    signature_header: str | None,
    settings: Settings,
    corr_id: str | None = None,
) -> dict:
    global _total_outbound_sent
    corr_id = corr_id or uuid.uuid4().hex[:8]

    # 1. Size limit
    if len(raw_body) > 65536:
        _audit_log("INBOUND_INGEST", "WEBHOOK_PAYLOAD_TOO_LARGE", {"size": len(raw_body)}, corr_id=corr_id, error_code=413)
        raise HTTPException(status_code=413, detail="Payload exceeds 64KB limit")

    # 2. Signature verification
    if not verify_api_co_id_signature(raw_body, signature_header, settings.api_co_id_webhook_secret):
        _audit_log("SIGNATURE_VERIFY", "WEBHOOK_SIGNATURE_REJECTED", {
            "has_signature_header": bool(signature_header),
            "payload_size": len(raw_body),
        }, corr_id=corr_id, error_code=403)
        logger.warning("Invalid X-Webhook-Signature on API.CO.ID webhook")
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    _audit_log("SIGNATURE_VERIFY", "WEBHOOK_SIGNATURE_VALIDATED", {"status": "PASS"}, corr_id=corr_id, error_code=200)

    # 3. Parse JSON
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        _audit_log("PARSE_PAYLOAD", "WEBHOOK_MALFORMED_JSON", {"payload_size": len(raw_body)}, corr_id=corr_id, error_code=400)
        raise HTTPException(status_code=400, detail="Malformed JSON")

    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Invalid webhook envelope")

    # 4. Check event type
    event = payload.get("event") or payload.get("event_type")
    if not event or not isinstance(event, str):
        raise HTTPException(status_code=422, detail="Missing or invalid event field")

    # Ignore delivery and read receipts
    if event in ("message.sent", "message.delivered", "message.read", "message.failed"):
        _audit_log("PARSE_PAYLOAD", "STATUS_RECEIPT_IGNORED", {"event": event}, corr_id=corr_id, error_code=200)
        return {"status": "IGNORED", "reason": "status_receipt", "event": event}

    if event != "message.received":
        _audit_log("PARSE_PAYLOAD", "UNHANDLED_EVENT_IGNORED", {"event": event}, corr_id=corr_id, error_code=200)
        return {"status": "IGNORED", "reason": "unhandled_event", "event": event}

    # 5. Extract Inbound Message Data
    data = payload.get("data")
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="Missing or invalid data field")

    channel = data.get("channel")
    direction = data.get("direction")
    if channel != "whatsapp" or direction != "inbound":
        _audit_log("PARSE_PAYLOAD", "NON_WHATSAPP_INBOUND_IGNORED", {"channel": channel, "direction": direction}, corr_id=corr_id)
        return {"status": "IGNORED", "reason": "non_inbound_or_non_whatsapp"}

    raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
    customer_phone = data.get("customer_phone") or raw.get("from")
    if not customer_phone:
        raise HTTPException(status_code=422, detail="Missing customer phone number")

    clean_customer = re.sub(r"\D", "", customer_phone)
    wamid = raw.get("id") or data.get("message_id") or uuid.uuid4().hex
    wamid_hash = _hash_id(wamid)

    # Deduplication check
    if wamid in _processed_wamids:
        _audit_log("DEDUPLICATION", "INBOUND_MESSAGE_DUPLICATE_SKIPPED", {"wamid_hash": wamid_hash}, corr_id=corr_id)
        return {"status": "duplicate", "wamid_hash": wamid_hash}
    _processed_wamids.add(wamid)
    if len(_processed_wamids) > 10000:
        _processed_wamids.clear()

    # Extract text and interactive reply
    raw_type = raw.get("type") or data.get("message_type") or "text"
    raw_text = ""
    selected_id = ""
    selected_title = ""
    reply_kind = None

    # Check for interactive payload in various envelope structures (Meta raw or API.CO.ID data)
    interactive_obj = None
    if isinstance(raw.get("interactive"), dict):
        interactive_obj = raw["interactive"]
    elif isinstance(data.get("interactive"), dict):
        interactive_obj = data["interactive"]

    if interactive_obj:
        reply_kind = interactive_obj.get("type")
        if reply_kind == "list_reply":
            reply_data = interactive_obj.get("list_reply") or {}
            selected_id = str(reply_data.get("id") or "").strip()
            selected_title = str(reply_data.get("title") or "").strip()
        elif reply_kind == "button_reply":
            reply_data = interactive_obj.get("button_reply") or {}
            selected_id = str(reply_data.get("id") or "").strip()
            selected_title = str(reply_data.get("title") or "").strip()
    elif isinstance(data.get("list_reply"), dict):
        reply_kind = "list_reply"
        selected_id = str(data["list_reply"].get("id") or "").strip()
        selected_title = str(data["list_reply"].get("title") or "").strip()
    elif isinstance(data.get("button_reply"), dict):
        reply_kind = "button_reply"
        selected_id = str(data["button_reply"].get("id") or "").strip()
        selected_title = str(data["button_reply"].get("title") or "").strip()

    # Extract context ID (parent message replied to)
    context = raw.get("context") if isinstance(raw.get("context"), dict) else {}
    context_id = context.get("id") or data.get("context_id")

    if selected_id:
        raw_text = selected_title or data.get("content") or ""
    elif raw_type == "text":
        text_obj = raw.get("text")
        if isinstance(text_obj, dict):
            raw_text = text_obj.get("body", "")
        else:
            raw_text = data.get("content", "")
    else:
        raw_text = data.get("content", "")

    _audit_log("FSM_ROUTE", "INBOUND_MESSAGE_PROCESSING", {
        "wamid_hash": wamid_hash,
        "sender": _mask_phone(clean_customer),
        "kind": reply_kind or raw_type,
        "selected_id": selected_id or "NONE",
        "context_id": _hash_id(context_id),
    }, corr_id=corr_id)

    # 6. Process through CustomerSessionRouter
    session_router = get_or_create_router(clean_customer)
    reply_text, reply_phase, new_state = session_router.process_input(
        text=raw_text,
        selected_id=selected_id,
    )
    interactive_payload = session_router.get_current_interactive()

    _audit_log("FSM_ROUTE", "FSM_ROUTER_RESULT", {
        "wamid_hash": wamid_hash,
        "reply_phase": reply_phase,
        "has_interactive": bool(interactive_payload),
        "interactive_type": interactive_payload.get("type") if interactive_payload else None,
        "reply_length": len(reply_text) if reply_text else 0,
        "new_state": new_state,
    }, corr_id=corr_id, error_code=200)

    # 7. Outbound Response Handling
    outbound_status = "NOT_ATTEMPTED"
    if reply_text or interactive_payload:
        # Check recipient allowlist (if configured)
        allowed_recipient = settings.api_co_id_test_recipient.get_secret_value() if settings.api_co_id_test_recipient else None
        if allowed_recipient and clean_customer != re.sub(r"\D", "", allowed_recipient):
            _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_ALLOWLIST", {
                "wamid_hash": wamid_hash,
                "sender": _mask_phone(clean_customer),
                "reason": "recipient_not_in_test_allowlist",
            }, corr_id=corr_id, error_code="ALLOWLIST_BLOCKED")
            return {
                "status": "ok",
                "message": "processed_inbound",
                "outbound": "blocked_allowlist",
            }

        # Check mode: PILOT vs MOCK
        if settings.api_co_id_mode == "PILOT":
            # Pilot budget guardrail: configurable via settings, defaults to 3 for safety
            max_pilot_outbound = getattr(settings, "api_co_id_pilot_max_replies", 3)
            if _total_outbound_sent >= max_pilot_outbound:
                _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_BUDGET", {
                    "wamid_hash": wamid_hash,
                    "sent": _total_outbound_sent,
                    "max_allowed": max_pilot_outbound,
                }, corr_id=corr_id, error_code="BUDGET_EXHAUSTED")
                return {
                    "status": "ok",
                    "event": event,
                    "wamid_hash": wamid_hash,
                    "reply_phase": reply_phase,
                    "interactive_type": interactive_payload.get("type") if interactive_payload else None,
                    "outbound_status": "BUDGET_EXHAUSTED",
                }

            # Real send via API.CO.ID HTTP API
            sender_e164 = settings.api_co_id_sender_e164.get_secret_value() if settings.api_co_id_sender_e164 else None
            api_key = settings.api_co_id_api_key.get_secret_value() if settings.api_co_id_api_key else None
            phone_id = settings.api_co_id_phone_number_id

            if not (api_key and phone_id and sender_e164):
                _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_CREDENTIALS_MISSING", {
                    "wamid_hash": wamid_hash,
                }, corr_id=corr_id, error_code="MISSING_CREDENTIALS")
                outbound_status = "credentials_missing"
            else:
                try:
                    with sender_lease(re.sub(r"\D", "", sender_e164), exclusive_host=True, provider="API_CO_ID"):
                        with httpx.Client(timeout=8.0, follow_redirects=False, trust_env=False) as client:
                            interactive_success = False

                            # 1. Attempt Native Interactive Send if interactive_payload is present
                            if interactive_payload:
                                interactive_body = {
                                    "phone_number": clean_customer,
                                    "channel": "whatsapp",
                                    "message_type": "interactive",
                                    "whatsapp_phone_number_id": phone_id,
                                    "interactive": interactive_payload,
                                }
                                resp = client.post(
                                    "https://chat.api.co.id/api/v1/public/messages/send",
                                    headers={"Authorization": f"Bearer {api_key}"},
                                    json=interactive_body,
                                )
                                if resp.status_code == 200 and resp.json().get("success"):
                                    outbound_mid = resp.json().get("data", {}).get("message_id")
                                    _total_outbound_sent += 1
                                    interactive_success = True
                                    outbound_status = "SENT_INTERACTIVE"
                                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_INTERACTIVE_SENT", {
                                        "wamid_hash": wamid_hash,
                                        "outbound_message_id": outbound_mid,
                                        "interactive_type": interactive_payload.get("type"),
                                        "recipient": _mask_phone(clean_customer),
                                        "sent_count": _total_outbound_sent,
                                    }, corr_id=corr_id, error_code=200)
                                else:
                                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_INTERACTIVE_FAILED", {
                                        "wamid_hash": wamid_hash,
                                        "status_code": resp.status_code,
                                        "response_text": resp.text[:500] if hasattr(resp, "text") else "NONE",
                                        "interactive_type": interactive_payload.get("type"),
                                    }, corr_id=corr_id, error_code=resp.status_code)

                            # 2. Controlled Text Fallback if interactive was not attempted or failed
                            if not interactive_success and reply_text:
                                fallback_body = {
                                    "phone_number": clean_customer,
                                    "channel": "whatsapp",
                                    "message_type": "text",
                                    "content": reply_text,
                                    "whatsapp_phone_number_id": phone_id,
                                }
                                resp_fb = client.post(
                                    "https://chat.api.co.id/api/v1/public/messages/send",
                                    headers={"Authorization": f"Bearer {api_key}"},
                                    json=fallback_body,
                                )
                                if resp_fb.status_code == 200 and resp_fb.json().get("success"):
                                    outbound_mid = resp_fb.json().get("data", {}).get("message_id")
                                    _total_outbound_sent += 1
                                    outbound_status = "SENT_TEXT_FALLBACK" if interactive_payload else "SENT_TEXT"
                                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_TEXT_FALLBACK_SENT" if interactive_payload else "OUTBOUND_TEXT_SENT", {
                                        "wamid_hash": wamid_hash,
                                        "outbound_message_id": outbound_mid,
                                        "recipient": _mask_phone(clean_customer),
                                        "sent_count": _total_outbound_sent,
                                    }, corr_id=corr_id, error_code=200)
                                else:
                                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_DISPATCH_FAILED", {
                                        "wamid_hash": wamid_hash,
                                        "status_code": resp_fb.status_code,
                                        "response_text": resp_fb.text[:500] if hasattr(resp_fb, "text") else "NONE",
                                    }, corr_id=corr_id, error_code=resp_fb.status_code)
                                    outbound_status = f"FAILED_{resp_fb.status_code}"
                except Exception as exc:
                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_EXCEPTION", {
                        "wamid_hash": wamid_hash,
                        "error": str(exc),
                    }, corr_id=corr_id, error_code="EXCEPTION")
                    outbound_status = "EXCEPTION"
        else:
            # Mode MOCK / Standby: simulate outbound without hitting external network
            _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_MOCK_DISPATCHED", {
                "wamid_hash": wamid_hash,
                "recipient": _mask_phone(clean_customer),
                "reply_phase": reply_phase,
                "interactive_type": interactive_payload.get("type") if interactive_payload else None,
                "mode": settings.api_co_id_mode,
            }, corr_id=corr_id, error_code=200)
            outbound_status = "MOCK_DISPATCHED"

    return {
        "status": "ok",
        "event": event,
        "wamid_hash": wamid_hash,
        "reply_phase": reply_phase,
        "interactive_type": interactive_payload.get("type") if interactive_payload else None,
        "outbound_status": outbound_status,
    }


@router.post("/webhooks/api-co-id/native")
@router.post("/webhooks/api-co-id")
@router.post("/webhook/api-co-id/native")
@router.post("/bot/webhooks/api-co-id/native")
async def api_co_id_webhook_events(
    request: Request,
    x_webhook_signature: Annotated[str | None, Header(alias="X-Webhook-Signature")] = None,
    settings: Settings = Depends(get_config),
):
    """API.CO.ID Webhook POST endpoint for inbound WhatsApp messages."""
    corr_id = uuid.uuid4().hex[:8]
    raw_body = await request.body()
    result = process_api_co_id_webhook(
        raw_body=raw_body,
        signature_header=x_webhook_signature,
        settings=settings,
        corr_id=corr_id,
    )
    return JSONResponse(status_code=200, content=result, headers={"X-Correlation-ID": corr_id})

