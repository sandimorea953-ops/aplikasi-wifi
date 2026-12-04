"""BiConnect M32.2 — Isolated Staging Official-Channel Webhook Ingress.

Designed so staging tests can exercise cryptographic signature verification,
replay protection, bot/customer role enforcement, DOKU sandbox billing, and mock
voucher fulfillment without ever touching the active production webhook:
    https://api.biconnect.click/webhooks/api-co-id/native

Strictly forbidden in production (returns 404 when environment == 'production').
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import threading
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
import httpx

from app.api.api_co_id_webhook import CustomerRateLimiter, verify_api_co_id_signature
from app.api.meta_webhook import verify_meta_request
from app.core.config import (
    APPROVED_TEST_CUSTOMER_E164,
    BOT_NUMBER_E164,
    REVOKED_TEST_CUSTOMERS_E164,
    Settings,
    get_settings,
)
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.integrations.whatsapp.gateway import MetaCloudAdapter
from app.integrations.whatsapp.meta_webhook_parser import parse_meta_webhook
from app.services.customer_router import CustomerSessionRouter

router = APIRouter(prefix="/webhooks/staging", tags=["staging-webhooks"])

_REPLAY_NONCE_LOCK = threading.Lock()
_REPLAY_NONCES: dict[str, float] = {}
_REPLAY_NONCE_ORDER: deque[tuple[str, float]] = deque()
_STAGING_RATE_LIMITER = CustomerRateLimiter()
_STAGING_SESSIONS: dict[str, CustomerSessionRouter] = {}
_STAGING_AUDIT_EVENTS: list[dict[str, Any]] = []


def reset_staging_webhook_state() -> None:
    global _STAGING_RATE_LIMITER
    with _REPLAY_NONCE_LOCK:
        _REPLAY_NONCES.clear()
        _REPLAY_NONCE_ORDER.clear()
    _STAGING_RATE_LIMITER = CustomerRateLimiter()
    _STAGING_SESSIONS.clear()
    _STAGING_AUDIT_EVENTS.clear()


def get_staging_audit_events() -> list[dict[str, Any]]:
    return list(_STAGING_AUDIT_EVENTS)


def _get_config(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _mask_phone(phone: str | None) -> str:
    d = _digits(phone)
    return (d[:3] + "***" + d[-4:]) if len(d) >= 7 else "***"


def _record_audit(event: str, *, customer: str = "", reason: str = "", extra: dict[str, Any] | None = None) -> None:
    _STAGING_AUDIT_EVENTS.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "customer_masked": _mask_phone(customer) if customer else None,
            "reason": reason,
            "extra": extra or {},
        }
    )
    if len(_STAGING_AUDIT_EVENTS) > 500:
        del _STAGING_AUDIT_EVENTS[:100]


def _enforce_non_production_and_tls(request: Request, settings: Settings) -> None:
    if settings.environment == "production":
        raise HTTPException(status_code=404, detail="Not found")
    # In explicit staging mode behind TLS proxy headers, require HTTPS scheme
    if settings.environment == "staging":
        proto = (request.headers.get("x-forwarded-proto") or "").strip().lower()
        if proto and proto != "https":
            _record_audit("STAGING_TLS_REJECTED", reason="non_https_forwarded_proto")
            raise HTTPException(status_code=403, detail="HTTPS required for staging webhook")


def _enforce_staging_safety_locks(settings: Settings) -> None:
    if (
        settings.doku_mode != "sandbox"
        or settings.doku_production_enabled
        or settings.ruijie_mode != "mock"
        or settings.ruijie_production_enabled
        or not settings.live_writes_disabled
        or settings.experimental_baileys_enabled
    ):
        _record_audit("STAGING_UNSAFE_MODE_BLOCKED", reason="unsafe_commerce_or_transport_flags")
        raise HTTPException(status_code=503, detail="Staging safety locks require sandbox DOKU, mock Ruijie, and live writes disabled")


def _check_replay_nonce(nonce: str | None) -> None:
    if not nonce:
        return
    now = time.monotonic()
    clean = nonce.strip()
    if len(clean) < 8 or len(clean) > 128:
        raise HTTPException(status_code=400, detail="Invalid replay nonce")
    with _REPLAY_NONCE_LOCK:
        while _REPLAY_NONCE_ORDER and now - _REPLAY_NONCE_ORDER[0][1] > 600:
            old_n, _ = _REPLAY_NONCE_ORDER.popleft()
            _REPLAY_NONCES.pop(old_n, None)
        if clean in _REPLAY_NONCES:
            _record_audit("STAGING_REPLAY_NONCE_REJECTED", reason="duplicate_nonce")
            raise HTTPException(status_code=409, detail="Replay nonce already used")
        _REPLAY_NONCES[clean] = now
        _REPLAY_NONCE_ORDER.append((clean, now))


def _resolve_allowlist(settings: Settings) -> set[str]:
    configured = [_digits(p) for p in (settings.pilot_customer_allowlist or []) if _digits(p)]
    if configured:
        return set(configured)
    api_recip = _digits(settings.api_co_id_test_recipient.get_secret_value() if settings.api_co_id_test_recipient else "")
    meta_list = [_digits(p) for p in (settings.meta_test_recipient_allowlist or []) if _digits(p)]
    if api_recip:
        return {api_recip}
    if meta_list:
        return set(meta_list)
    # Fail closed to ONLY the approved M32.2 passive customer if unset
    return {APPROVED_TEST_CUSTOMER_E164}


def _enforce_customer_allowlist(customer_digits: str, settings: Settings) -> None:
    if not customer_digits:
        raise HTTPException(status_code=403, detail="Missing customer identity")
    if customer_digits == BOT_NUMBER_E164:
        _record_audit("STAGING_ROLE_VIOLATION_BLOCKED", customer=customer_digits, reason="bot_number_cannot_act_as_customer")
        raise HTTPException(status_code=403, detail="BOT_NUMBER cannot be spoofed as customer")
    if customer_digits in REVOKED_TEST_CUSTOMERS_E164:
        _record_audit("STAGING_REVOKED_CUSTOMER_BLOCKED", customer=customer_digits, reason="revoked_customer")
        raise HTTPException(status_code=403, detail="Customer number is revoked for staging pilot")
    allowed = _resolve_allowlist(settings)
    if customer_digits not in allowed:
        _record_audit("STAGING_UNLISTED_CUSTOMER_BLOCKED", customer=customer_digits, reason="not_in_staging_allowlist")
        raise HTTPException(status_code=403, detail="Customer not in staging allowlist")


def _enforce_staging_rate_limit(customer_digits: str, settings: Settings) -> None:
    allowed, reason = _STAGING_RATE_LIMITER.check_and_record(
        customer_digits,
        per_minute=getattr(settings, "api_co_id_customer_rate_limit_per_minute", 20),
        burst_limit=getattr(settings, "api_co_id_customer_burst_limit", 5),
        global_per_second=getattr(settings, "api_co_id_global_rate_limit_per_second", 10.0),
    )
    if not allowed:
        _record_audit("STAGING_RATE_LIMITED", customer=customer_digits, reason=reason)
        raise HTTPException(status_code=429, detail=f"Staging rate limit exceeded ({reason})")


def _get_staging_store(settings: Settings) -> CustomerDataStore:
    if settings.vault_db_path:
        return CustomerDataStore(db_path=settings.vault_db_path)
    return get_customer_store()


def _get_staging_router(customer_digits: str, settings: Settings) -> CustomerSessionRouter:
    store = _get_staging_store(settings)
    router_obj = _STAGING_SESSIONS.get(customer_digits)
    if router_obj is None:
        router_obj = CustomerSessionRouter(
            recipient=customer_digits,
            store=store,
            settings=settings,
            allow_simulated_payment=False,
        )
        _STAGING_SESSIONS[customer_digits] = router_obj
    else:
        router_obj.settings = settings
        router_obj.store = store
    return router_obj


async def _read_bounded_body(request: Request) -> bytes:
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > 65536:
            raise HTTPException(status_code=413, detail="Payload exceeds 64KB limit")
        buf.extend(chunk)
    return bytes(buf)


@router.get("/health")
def staging_webhook_health(request: Request, settings: Settings = Depends(_get_config)):
    _enforce_non_production_and_tls(request, settings)
    return {
        "status": "ready",
        "isolated_staging": True,
        "bot_number": BOT_NUMBER_E164,
        "stop_sale_enabled": bool(settings.stop_sale_enabled),
        "live_writes_disabled": bool(settings.live_writes_disabled),
        "doku_mode": settings.doku_mode,
        "ruijie_mode": settings.ruijie_mode,
        "experimental_baileys_enabled": bool(settings.experimental_baileys_enabled),
    }


@router.get("/meta")
def staging_meta_verify(
    request: Request,
    hub_mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    hub_verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    hub_challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
    settings: Settings = Depends(_get_config),
):
    _enforce_non_production_and_tls(request, settings)
    if not settings.meta_verify_token or len(settings.meta_verify_token.get_secret_value()) < 32:
        raise HTTPException(status_code=503, detail="Meta verify token not configured")
    if hub_mode != "subscribe" or not hub_verify_token:
        raise HTTPException(status_code=403, detail="Invalid hub parameters")
    if not hmac.compare_digest(hub_verify_token.strip(), settings.meta_verify_token.get_secret_value().strip()):
        raise HTTPException(status_code=403, detail="Verification token mismatch")
    if not hub_challenge or len(hub_challenge) > 256:
        raise HTTPException(status_code=400, detail="Invalid hub challenge")
    return PlainTextResponse(content=hub_challenge, status_code=200)


@router.post("/api-co-id")
async def staging_api_co_id_inbound(
    request: Request,
    x_webhook_signature: Annotated[str | None, Header(alias="X-Webhook-Signature")] = None,
    x_webhook_nonce: Annotated[str | None, Header(alias="X-Webhook-Nonce")] = None,
    settings: Settings = Depends(_get_config),
):
    _enforce_non_production_and_tls(request, settings)
    _enforce_staging_safety_locks(settings)
    raw_body = await _read_bounded_body(request)

    if not settings.api_co_id_webhook_secret or not settings.api_co_id_webhook_secret.get_secret_value():
        raise HTTPException(status_code=503, detail="Staging API.CO.ID webhook secret not configured")
    if not verify_api_co_id_signature(raw_body, x_webhook_signature, settings.api_co_id_webhook_secret):
        _record_audit("STAGING_SIGNATURE_REJECTED", reason="invalid_api_co_id_hmac")
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    _check_replay_nonce(x_webhook_nonce)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed JSON")

    data = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else {}
    device_id = str(data.get("whatsapp_phone_number_id") or "").strip()
    expected_device = (settings.api_co_id_phone_number_id or "").strip()
    if device_id and expected_device and device_id != expected_device:
        _record_audit("STAGING_BOT_MISMATCH", reason="device_id_mismatch")
        raise HTTPException(status_code=403, detail="Bot device identity mismatch")

    raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
    wamid = str(raw.get("id") or data.get("message_id") or "").strip()
    customer_digits = _digits(str(raw.get("from") or data.get("customer_phone") or ""))
    _enforce_customer_allowlist(customer_digits, settings)

    if not wamid:
        raise HTTPException(status_code=400, detail="Missing message identifier")

    store = _get_staging_store(settings)
    is_dup = store.record_inbound_wamid_if_new(f"STG_APICOID:{wamid}", customer_phone=customer_digits)
    if is_dup:
        _record_audit("STAGING_DUPLICATE_IGNORED", customer=customer_digits, reason="duplicate_wamid")
        return {"status": "duplicate", "wamid": wamid}

    _enforce_staging_rate_limit(customer_digits, settings)

    text_body = ""
    selected_id = ""
    if isinstance(raw.get("text"), dict):
        text_body = str(raw["text"].get("body") or "")
    elif isinstance(data.get("content"), str):
        text_body = data["content"]
    if isinstance(raw.get("interactive"), dict):
        inter = raw["interactive"]
        btn = inter.get("button_reply") or {}
        lst = inter.get("list_reply") or {}
        selected_id = str(btn.get("id") or lst.get("id") or "")
        text_body = str(btn.get("title") or lst.get("title") or text_body)

    fsm = _get_staging_router(customer_digits, settings)
    reply_text, reply_phase, new_state = fsm.process_input(text=text_body, selected_id=selected_id)

    _record_audit(
        "STAGING_INBOUND_PROCESSED",
        customer=customer_digits,
        reason=reply_phase,
        extra={"state": new_state, "mode": settings.api_co_id_mode},
    )
    return {
        "status": "ok",
        "isolated_staging": True,
        "bot_number": BOT_NUMBER_E164,
        "customer_masked": _mask_phone(customer_digits),
        "reply_phase": reply_phase,
        "state": new_state,
        "outbound_status": "MOCK_DISPATCHED" if settings.api_co_id_mode == "MOCK" else "STAGING_HELD_NO_LIVE_SEND",
        "reply_text": reply_text,
    }


@router.post("/meta")
async def staging_meta_inbound(
    request: Request,
    x_hub_signature_256: Annotated[str | None, Header(alias="X-Hub-Signature-256")] = None,
    x_webhook_nonce: Annotated[str | None, Header(alias="X-Webhook-Nonce")] = None,
    settings: Settings = Depends(_get_config),
):
    _enforce_non_production_and_tls(request, settings)
    _enforce_staging_safety_locks(settings)
    raw_body = await _read_bounded_body(request)

    if not verify_meta_request(raw_body, x_hub_signature_256, settings.meta_app_secret):
        _record_audit("STAGING_SIGNATURE_REJECTED", reason="invalid_meta_signature")
        raise HTTPException(status_code=403, detail="Invalid Meta webhook signature")

    _check_replay_nonce(x_webhook_nonce)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
        batch = parse_meta_webhook(payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Malformed Meta payload: {exc}")

    expected_phone_id = (settings.meta_phone_number_id or "").strip()
    if batch.phone_number_id and expected_phone_id and batch.phone_number_id != expected_phone_id:
        _record_audit("STAGING_BOT_MISMATCH", reason="meta_phone_number_id_mismatch")
        raise HTTPException(status_code=403, detail="Bot phone_number_id mismatch")

    transport = getattr(request.app.state, "whatsapp_transport", None)
    if transport is None:
        transport = httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"messages": [{"id": "wamid.STAGING_MOCK"}]})
        )

    store = _get_staging_store(settings)
    processed = 0
    duplicates = 0
    replies_dispatched = 0
    last_phase = None
    last_state = None

    for msg in batch.messages:
        customer_digits = _digits(msg.sender_e164)
        _enforce_customer_allowlist(customer_digits, settings)
        is_dup = store.record_inbound_wamid_if_new(f"STG_META:{msg.wamid}", customer_phone=customer_digits)
        if is_dup:
            duplicates += 1
            _record_audit("STAGING_DUPLICATE_IGNORED", customer=customer_digits, reason="duplicate_wamid")
            continue

        _enforce_staging_rate_limit(customer_digits, settings)
        fsm = _get_staging_router(customer_digits, settings)
        reply_text, reply_phase, new_state = fsm.process_input(
            text=msg.text or "",
            selected_id=msg.selected_id or "",
        )
        processed += 1
        last_phase = reply_phase
        last_state = new_state

        if reply_text and isinstance(transport, httpx.MockTransport) and settings.meta_phone_number_id:
            adapter = MetaCloudAdapter(
                phone_number_id=settings.meta_phone_number_id,
                access_token=settings.meta_access_token or "STAGING_MOCK_TOKEN",
                graph_version=settings.meta_graph_api_version or "v18.0",
                transport=transport,
                sender_e164=BOT_NUMBER_E164,
                enforce_lease=False,
            )
            adapter.send_text(customer_digits, reply_text)
            replies_dispatched += 1

        _record_audit(
            "STAGING_INBOUND_PROCESSED",
            customer=customer_digits,
            reason=reply_phase,
            extra={"state": new_state, "dispatched_mock": replies_dispatched},
        )

    return {
        "status": "ok",
        "isolated_staging": True,
        "bot_number": BOT_NUMBER_E164,
        "messages_processed": processed,
        "duplicates_ignored": duplicates,
        "replies_dispatched": replies_dispatched,
        "reply_phase": last_phase,
        "state": last_state,
    }
