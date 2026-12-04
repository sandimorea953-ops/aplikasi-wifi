"""Loopback Authenticated Webhook for WhatsApp Direct Adapter Inbound Events (M32).

Connects the isolated WhatsApp Direct Adapter Node.js bridge cleanly into FastAPI's
stateful `CustomerSessionRouter` and `CustomerDataStore`, preserving:
- Loopback-only + Bearer service token + HMAC-SHA256 replay-protected authentication
- Durable inbound message ID deduplication (`inbound_wamid_dedup`)
- Canonical BOT catalog routing (`MENU`, `PAKET`, `BELI`, `CEK PESANAN`, `CEK VOUCHER`, `STATUS`, `BANTUAN`)
- Persistent session recovery across server restarts (`customer_sessions`)
- Zero automatic live WhatsApp transmission (reply returned to adapter bridge, subject to pilot budget)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from app.api.api_co_id_webhook import _hydrate_router_from_store, _persist_router_state
from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.integrations.whatsapp.direct_adapter_client import (
    DEFAULT_DEV_ADAPTER_API_KEY,
    DEFAULT_DEV_ADAPTER_HMAC_SECRET,
)
from app.services.customer_router import CustomerSessionRouter

router = APIRouter(tags=["Direct Adapter Inbound Bridge"], include_in_schema=False)

_SEEN_NONCES: dict[str, float] = {}
_NONCE_TTL_SECONDS = 300.0
_ACTIVE_ADAPTER_SESSIONS: dict[str, CustomerSessionRouter] = {}


class DirectAdapterInboundPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message_id: str = Field(min_length=1, max_length=160)
    sender: str = Field(min_length=8, max_length=32)
    text: str = Field(default="", max_length=2048)
    selected_id: str | None = Field(default=None, max_length=256)
    message_type: Literal["text", "interactive_reply", "unsupported_media"] = "text"
    timestamp: str | None = None
    transport_mode: Literal["MOCK", "EXPERIMENTAL_BAILEYS"] = "MOCK"


class DirectAdapterConnectionUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    connection_status: str = Field(min_length=1, max_length=32)
    authenticated_account: str | None = Field(default=None, max_length=64)
    session_valid: bool = True
    session_id: str | None = Field(default=None, max_length=128)


class DirectAdapterPilotActivatePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    pilot_id: str = Field(min_length=3, max_length=64)
    approval_reference: str = Field(min_length=3, max_length=120)
    max_outbound_replies: int = Field(default=2, ge=1, le=2)
    duration_minutes: int = Field(default=10, ge=1, le=10)
    allow_emergency_stop_pilot_exception: bool = False


class DirectAdapterPilotRevokePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(default="OPERATOR_REVOKED", min_length=2, max_length=120)


class DirectAdapterPilotDispatchRecordPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipient: str = Field(min_length=8, max_length=32)
    message_id: str = Field(min_length=1, max_length=160)
    permitted: bool = True
    error_message: str | None = Field(default=None, max_length=256)


def clear_direct_adapter_bridge_caches() -> None:
    """Clears in-memory session & nonce caches cleanly (for restart-recovery tests)."""
    _ACTIVE_ADAPTER_SESSIONS.clear()
    _SEEN_NONCES.clear()


def _resolve_auth_credentials(settings: Settings) -> tuple[str, str]:
    api_key = (
        settings.direct_adapter_api_key.get_secret_value().strip()
        if settings.direct_adapter_api_key
        else ""
    )
    hmac_secret = (
        settings.direct_adapter_hmac_secret.get_secret_value().strip()
        if settings.direct_adapter_hmac_secret
        else ""
    )
    env_name = (settings.environment or "development").lower()
    if env_name in ("development", "test"):
        api_key = api_key or DEFAULT_DEV_ADAPTER_API_KEY
        hmac_secret = hmac_secret or DEFAULT_DEV_ADAPTER_HMAC_SECRET
    return api_key, hmac_secret


def _verify_signed_request(
    raw_body: bytes,
    auth_header: str | None,
    sig_header: str | None,
    ts_header: str | None,
    nonce_header: str | None,
    api_key: str,
    hmac_secret: str,
) -> None:
    if not api_key or not hmac_secret:
        raise HTTPException(status_code=503, detail="Direct adapter inbound credentials not configured")

    expected_token = f"Bearer {api_key}".encode("utf-8")
    provided_token = (auth_header or "").strip().encode("utf-8")
    if not hmac.compare_digest(provided_token, expected_token):
        raise HTTPException(status_code=401, detail="Invalid direct adapter service token")

    if not (sig_header and ts_header and nonce_header):
        raise HTTPException(status_code=403, detail="Missing request signature headers")

    try:
        ts_val = int(ts_header)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Invalid timestamp header") from exc

    now_sec = time.time()
    if abs(now_sec - ts_val) > 60:
        raise HTTPException(status_code=403, detail="Signature timestamp drift exceeded")

    # Nonce replay guard
    cutoff = now_sec - _NONCE_TTL_SECONDS
    for k in [k for k, v in _SEEN_NONCES.items() if v < cutoff]:
        _SEEN_NONCES.pop(k, None)
    if nonce_header in _SEEN_NONCES:
        raise HTTPException(status_code=409, detail="Replay nonce detected")

    canonical = f"{ts_header}.{nonce_header}.{raw_body.decode('utf-8')}"
    expected_sig = hmac.new(hmac_secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_sig.lower(), sig_header.strip().lower()):
        raise HTTPException(status_code=403, detail="Invalid direct adapter HMAC signature")

    _SEEN_NONCES[nonce_header] = now_sec


def get_or_hydrate_adapter_router(
    sender_digits: str,
    settings: Settings,
    store: CustomerDataStore,
) -> CustomerSessionRouter:
    if sender_digits in _ACTIVE_ADAPTER_SESSIONS:
        router_obj = _ACTIVE_ADAPTER_SESSIONS[sender_digits]
        router_obj.settings = settings
        return router_obj

    effective_settings = settings
    if getattr(settings, "catalog_mode", None) is None and os.getenv("BICONNECT_CATALOG_MODE", "").upper() != "LEGACY":
        effective_settings = settings.model_copy(update={"catalog_mode": "BOT"})

    router_obj = CustomerSessionRouter(
        recipient=sender_digits,
        store=store,
        settings=effective_settings,
    )
    _hydrate_router_from_store(router_obj, sender_digits)
    _ACTIVE_ADAPTER_SESSIONS[sender_digits] = router_obj
    return router_obj


def get_config_dep(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.post("/webhooks/direct-adapter/inbound")
async def direct_adapter_inbound(
    request: Request,
    x_service_auth: Annotated[str | None, Header(alias="X-Service-Auth")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    x_timestamp: Annotated[str | None, Header(alias="X-Timestamp")] = None,
    x_nonce: Annotated[str | None, Header(alias="X-Nonce")] = None,
    settings: Settings = Depends(get_config_dep),
):
    """Ingests authenticated loopback inbound WhatsApp events from the direct adapter."""
    client_host = request.client.host if request.client else "unknown"
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Loopback client required")

    raw_body = await request.body()
    api_key, hmac_secret = _resolve_auth_credentials(settings)
    _verify_signed_request(raw_body, x_service_auth, x_signature, x_timestamp, x_nonce, api_key, hmac_secret)

    payload = DirectAdapterInboundPayload.model_validate_json(raw_body)
    clean_sender = re.sub(r"\D", "", payload.sender)
    if not re.fullmatch(r"628[0-9]{7,12}", clean_sender):
        raise HTTPException(status_code=422, detail="Invalid Indonesian E.164 sender")

    store = get_customer_store()
    fingerprint = {
        "message_id": payload.message_id,
        "sender": clean_sender,
        "text": payload.text,
        "selected_id": payload.selected_id,
        "message_type": payload.message_type,
        "timestamp": payload.timestamp,
        "transport_mode": payload.transport_mode,
    }
    payload_hash = hashlib.sha256(
        json.dumps(fingerprint, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    claim_token = uuid.uuid4().hex
    claim_status, cached_response = store.claim_direct_adapter_inbound(
        message_id=payload.message_id,
        customer_phone=clean_sender,
        payload_hash=payload_hash,
        claim_token=claim_token,
    )
    if claim_status == "CONFLICT":
        raise HTTPException(status_code=409, detail="DIRECT_ADAPTER_EVENT_IDENTITY_CONFLICT")
    if claim_status == "IN_PROGRESS":
        raise HTTPException(
            status_code=503,
            detail="DIRECT_ADAPTER_EVENT_PROCESSING",
            headers={"Retry-After": "1"},
        )
    if claim_status == "AMBIGUOUS":
        raise HTTPException(status_code=409, detail="DIRECT_ADAPTER_EVENT_OUTCOME_UNKNOWN")
    if claim_status == "REPLAY":
        return JSONResponse(
            content=cached_response,
            headers={"X-Direct-Adapter-Replay": "true"},
        )
    if claim_status != "CLAIMED":
        raise HTTPException(status_code=500, detail="DIRECT_ADAPTER_EVENT_CLAIM_INVALID")

    try:
        if payload.message_type == "unsupported_media":
            response = {
                "status": "ok",
                "duplicate": False,
                "message_id": payload.message_id,
                "reply_phase": "UNSUPPORTED_MEDIA_REJECTED",
                "reply_text": "Maaf, sistem hanya mendukung pesan teks atau pilihan menu paket WiFi.",
            }
        else:
            mgr = getattr(request.app.state, "baileys_lifecycle", None)
            if mgr is not None and getattr(settings, "baileys_bot_catalog_enabled", False):
                bot_res = mgr.handle_customer_message(
                    sender_phone=clean_sender,
                    message_id=payload.message_id,
                    text=payload.text,
                    selected_id=payload.selected_id,
                )
                if not bot_res.get("accepted"):
                    response = {
                        "status": "ok",
                        "duplicate": bool(bot_res.get("duplicate")),
                        "message_id": payload.message_id,
                        "reply_phase": bot_res.get("reason") or "INBOUND_REJECTED",
                        "reply_text": None,
                    }
                else:
                    outbound_ok = bool(bot_res.get("outbound_permitted"))
                    response = {
                        "status": "ok",
                        "duplicate": False,
                        "message_id": payload.message_id,
                        "state": bot_res.get("state"),
                        "reply_phase": "BAILEYS_CATALOG_REPLY" if outbound_ok else (bot_res.get("outbound_block_reason") or "PILOT_COMMAND_BLOCKED"),
                        "reply_text": (bot_res.get("baileys_message") or {}).get("text") if outbound_ok else None,
                        "interactive": (bot_res.get("baileys_message") or {}).get("interactive") if outbound_ok else None,
                        "outbound_permitted": outbound_ok,
                        "outbound_block_reason": bot_res.get("outbound_block_reason"),
                    }
            else:
                bot_router = get_or_hydrate_adapter_router(clean_sender, settings, store)
                reply_text, reply_phase, new_state = bot_router.process(
                    text=payload.text,
                    selected_id=payload.selected_id or "",
                )
                _persist_router_state(clean_sender, bot_router)
                response = {
                    "status": "ok",
                    "duplicate": False,
                    "message_id": payload.message_id,
                    "state": new_state,
                    "reply_phase": reply_phase,
                    "reply_text": reply_text,
                    "interactive": bot_router.get_current_interactive(),
                    "order_id": bot_router.current_order.order_id if bot_router.current_order else None,
                }
    except Exception as exc:
        store.mark_direct_adapter_inbound_ambiguous(
            payload.message_id,
            payload_hash,
            claim_token,
            type(exc).__name__,
        )
        raise

    if not store.complete_direct_adapter_inbound(
        payload.message_id,
        payload_hash,
        claim_token,
        response,
    ):
        raise HTTPException(status_code=503, detail="DIRECT_ADAPTER_EVENT_COMPLETION_LOST")
    return response


@router.post("/webhooks/direct-adapter/connection-update")
async def direct_adapter_connection_update(
    request: Request,
    x_service_auth: Annotated[str | None, Header(alias="X-Service-Auth")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    x_timestamp: Annotated[str | None, Header(alias="X-Timestamp")] = None,
    x_nonce: Annotated[str | None, Header(alias="X-Nonce")] = None,
    settings: Settings = Depends(get_config_dep),
):
    """Receives authenticated loopback Baileys connection.update events for automatic catalog init."""
    client_host = request.client.host if request.client else "unknown"
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Loopback client required")

    raw_body = await request.body()
    api_key, hmac_secret = _resolve_auth_credentials(settings)
    _verify_signed_request(raw_body, x_service_auth, x_signature, x_timestamp, x_nonce, api_key, hmac_secret)

    payload = DirectAdapterConnectionUpdatePayload.model_validate_json(raw_body)
    from pathlib import Path
    from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager

    mgr = getattr(request.app.state, "baileys_lifecycle", None)
    if mgr is None:
        mgr = BaileysCatalogLifecycleManager(
            settings=settings,
            store=CustomerDataStore(db_path=getattr(settings, "vault_db_path", None)),
            repo_root=Path(__file__).resolve().parents[3],
        )
        request.app.state.baileys_lifecycle = mgr

    result = mgr.handle_connection_update(
        connection_status=payload.connection_status,
        authenticated_account=payload.authenticated_account,
        session_valid=payload.session_valid,
        session_id=payload.session_id,
    )
    return {
        "status": "ok",
        **result,
        "health": mgr.get_whatsapp_health(),
    }


def _resolve_lifecycle_for_webhook(request: Request, settings: Settings):
    from pathlib import Path
    from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager

    mgr = getattr(request.app.state, "baileys_lifecycle", None)
    if mgr is None:
        mgr = BaileysCatalogLifecycleManager(
            settings=settings,
            store=CustomerDataStore(db_path=getattr(settings, "vault_db_path", None)),
            repo_root=Path(__file__).resolve().parents[3],
        )
        request.app.state.baileys_lifecycle = mgr
    return mgr


@router.post("/webhooks/direct-adapter/pilot/activate")
async def direct_adapter_pilot_activate(
    request: Request,
    x_service_auth: Annotated[str | None, Header(alias="X-Service-Auth")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    x_timestamp: Annotated[str | None, Header(alias="X-Timestamp")] = None,
    x_nonce: Annotated[str | None, Header(alias="X-Nonce")] = None,
    settings: Settings = Depends(get_config_dep),
):
    client_host = request.client.host if request.client else "unknown"
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Loopback client required")

    raw_body = await request.body()
    api_key, hmac_secret = _resolve_auth_credentials(settings)
    _verify_signed_request(raw_body, x_service_auth, x_signature, x_timestamp, x_nonce, api_key, hmac_secret)

    payload = DirectAdapterPilotActivatePayload.model_validate_json(raw_body)
    mgr = _resolve_lifecycle_for_webhook(request, settings)
    res = mgr.activate_scoped_pilot(
        pilot_id=payload.pilot_id,
        approval_reference=payload.approval_reference,
        max_outbound_replies=payload.max_outbound_replies,
        duration_minutes=payload.duration_minutes,
        permitted_commands=("Halo", "Katalog"),
        allow_emergency_stop_pilot_exception=payload.allow_emergency_stop_pilot_exception,
    )
    if not res.get("authorized"):
        raise HTTPException(status_code=403, detail=res.get("reason") or "PILOT_ACTIVATION_REJECTED")
    return {"status": "ok", **res, "health": mgr.get_whatsapp_health()}


@router.post("/webhooks/direct-adapter/pilot/revoke")
async def direct_adapter_pilot_revoke(
    request: Request,
    x_service_auth: Annotated[str | None, Header(alias="X-Service-Auth")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    x_timestamp: Annotated[str | None, Header(alias="X-Timestamp")] = None,
    x_nonce: Annotated[str | None, Header(alias="X-Nonce")] = None,
    settings: Settings = Depends(get_config_dep),
):
    client_host = request.client.host if request.client else "unknown"
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Loopback client required")

    raw_body = await request.body()
    api_key, hmac_secret = _resolve_auth_credentials(settings)
    _verify_signed_request(raw_body, x_service_auth, x_signature, x_timestamp, x_nonce, api_key, hmac_secret)

    payload = DirectAdapterPilotRevokePayload.model_validate_json(raw_body)
    mgr = _resolve_lifecycle_for_webhook(request, settings)
    res = mgr.revoke_pilot(reason=payload.reason)
    return {"status": "ok", **res, "health": mgr.get_whatsapp_health()}


@router.post("/webhooks/direct-adapter/pilot/record-dispatch")
async def direct_adapter_pilot_record_dispatch(
    request: Request,
    x_service_auth: Annotated[str | None, Header(alias="X-Service-Auth")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    x_timestamp: Annotated[str | None, Header(alias="X-Timestamp")] = None,
    x_nonce: Annotated[str | None, Header(alias="X-Nonce")] = None,
    settings: Settings = Depends(get_config_dep),
):
    client_host = request.client.host if request.client else "unknown"
    if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Loopback client required")

    raw_body = await request.body()
    api_key, hmac_secret = _resolve_auth_credentials(settings)
    _verify_signed_request(raw_body, x_service_auth, x_signature, x_timestamp, x_nonce, api_key, hmac_secret)

    payload = DirectAdapterPilotDispatchRecordPayload.model_validate_json(raw_body)
    mgr = _resolve_lifecycle_for_webhook(request, settings)
    if not payload.permitted:
        res = mgr.revoke_pilot(reason=f"TRANSPORT_FAILURE_LOCK:{payload.error_message or 'UNKNOWN'}")
        return {"status": "locked", **res, "health": mgr.get_whatsapp_health()}

    res = mgr.record_outbound_dispatch(payload.recipient, payload.message_id)
    return {"status": "ok", **res, "health": mgr.get_whatsapp_health()}
