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
- Enterprise UNLIMITED conversation mode with robust rate limiting & guardrails.
- WAMID deduplication & idempotency with TTL.
- Webhook loop and self-message echo prevention.
- HTTP retry with exponential backoff on transient errors.
- Cost and usage monitoring with alert thresholds.
- Audit trail logged to .private/api_co_id_live_audit.jsonl.
"""
from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from pathlib import Path
import re
import time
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
_total_interactive_sent: int = 0
_total_text_fallback_sent: int = 0
_total_rate_limited: int = 0
_total_inbound_processed: int = 0
_cost_alert_triggered: bool = False
_active_sessions: dict[str, CustomerSessionRouter] = {}


class WamidTracker:
    """Tracks processed message IDs with durable SQLite dedup, TTL, and bounded memory cache."""

    def __init__(self, ttl_seconds: float = 86400.0, max_capacity: int = 20000):
        self.ttl_seconds = ttl_seconds
        self.max_capacity = max_capacity
        self._wamids: dict[str, float] = {}

    def is_duplicate_or_record(
        self,
        wamid: str,
        customer_phone: str = "",
        persist: bool = True,
    ) -> bool:
        now = time.time()
        if wamid in self._wamids:
            ts = self._wamids[wamid]
            if now - ts <= self.ttl_seconds:
                return True

        if persist and wamid:
            try:
                from app.domain.customer_store import get_customer_store

                is_dup = get_customer_store().record_inbound_wamid_if_new(
                    wamid=wamid,
                    customer_phone=customer_phone,
                    ttl_seconds=self.ttl_seconds,
                )
                self._wamids[wamid] = now
                if is_dup:
                    return True
                return False
            except Exception as exc:
                logger.warning("Durable WAMID dedup fallback to memory: %s", type(exc).__name__)

        self._wamids[wamid] = now
        if len(self._wamids) > self.max_capacity:
            cutoff = now - self.ttl_seconds
            self._wamids = {w: t for w, t in self._wamids.items() if t > cutoff}
            if len(self._wamids) > self.max_capacity:
                sorted_items = sorted(self._wamids.items(), key=lambda x: x[1])
                self._wamids = dict(sorted_items[len(sorted_items) // 2 :])
        return False

    def clear(self):
        self._wamids.clear()


class CustomerRateLimiter:
    """Per-customer and global rate limiter for WhatsApp messaging."""

    def __init__(
        self,
        per_minute: int = 20,
        burst_limit: int = 5,
        burst_window_seconds: float = 5.0,
        global_per_second: float = 10.0,
    ):
        self.per_minute = per_minute
        self.burst_limit = burst_limit
        self.burst_window_seconds = burst_window_seconds
        self.global_per_second = global_per_second
        self._customer_history: dict[str, deque[float]] = {}
        self._global_history: deque[float] = deque()

    def check_and_record(
        self,
        customer_id: str,
        per_minute: int | None = None,
        burst_limit: int | None = None,
        global_per_second: float | None = None,
    ) -> tuple[bool, str]:
        now = time.monotonic()
        pm = per_minute if per_minute is not None else self.per_minute
        bl = burst_limit if burst_limit is not None else self.burst_limit
        gps = global_per_second if global_per_second is not None else self.global_per_second

        # 1. Global throughput limiter (sliding 1-second window)
        while self._global_history and now - self._global_history[0] > 1.0:
            self._global_history.popleft()
        if len(self._global_history) >= gps:
            return False, "GLOBAL_RATE_LIMIT_EXCEEDED"

        # 2. Per-customer sliding window (60 seconds)
        history = self._customer_history.setdefault(customer_id, deque())
        while history and now - history[0] > 60.0:
            history.popleft()

        # Burst check (within burst_window_seconds)
        burst_count = sum(1 for t in history if now - t <= self.burst_window_seconds)
        if burst_count >= bl:
            return False, "CUSTOMER_BURST_LIMIT_EXCEEDED"

        # Minute limit check
        if len(history) >= pm:
            return False, "CUSTOMER_MINUTE_RATE_LIMIT_EXCEEDED"

        # Record event
        self._global_history.append(now)
        history.append(now)

        # Periodic dictionary cleanup to prevent unbounded growth
        if len(self._customer_history) > 5000:
            empty_keys = [k for k, v in self._customer_history.items() if not v]
            for k in empty_keys:
                del self._customer_history[k]

        return True, "ALLOWED"

    def reset(self):
        self._customer_history.clear()
        self._global_history.clear()


_wamid_tracker = WamidTracker()
_rate_limiter = CustomerRateLimiter()


def reset_in_memory_webhook_cache():
    """Clears in-memory session and WAMID caches while leaving SQLite vault intact (for restart recovery tests)."""
    _active_sessions.clear()
    _wamid_tracker.clear()
    _rate_limiter.reset()


def reset_webhook_state(clear_persistent_test_state: bool = True):
    """Reset webhook in-memory counters, rate limiters, sessions, and deduplication for testing."""
    global _total_outbound_sent, _total_interactive_sent, _total_text_fallback_sent
    global _total_rate_limited, _total_inbound_processed, _cost_alert_triggered
    _total_outbound_sent = 0
    _total_interactive_sent = 0
    _total_text_fallback_sent = 0
    _total_rate_limited = 0
    _total_inbound_processed = 0
    _cost_alert_triggered = False
    _active_sessions.clear()
    _wamid_tracker.clear()
    _rate_limiter.reset()
    if clear_persistent_test_state:
        try:
            from app.domain.customer_store import get_customer_store

            get_customer_store().clear_webhook_runtime_for_test()
        except Exception:
            pass


def _post_with_retry(
    client: httpx.Client,
    url: str,
    headers: dict,
    json_body: dict,
    max_retries: int = 2,
    initial_backoff: float = 0.5,
) -> httpx.Response:
    """Send HTTP POST with exponential backoff on transient 5xx or network errors."""
    attempt = 0
    while True:
        try:
            resp = client.post(url, headers=headers, json=json_body)
            if resp.status_code >= 500 and attempt < max_retries:
                attempt += 1
                time.sleep(initial_backoff * (2 ** (attempt - 1)))
                continue
            return resp
        except (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.NetworkError) as exc:
            if attempt < max_retries:
                attempt += 1
                time.sleep(initial_backoff * (2 ** (attempt - 1)))
                continue
            raise exc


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


_MAX_ACTIVE_SESSIONS = 5000


def _hydrate_router_from_store(router_obj: CustomerSessionRouter, recipient_digits: str) -> None:
    """Restores persisted WhatsApp FSM session state from SQLite on cold cache / restart."""
    try:
        saved = router_obj.store.load_customer_session(recipient_digits)
        if not saved:
            return
        from app.domain.packages import get_package_by_code

        router_obj.state = saved.get("state") or "MENU"
        pkg_code = saved.get("current_package_code")
        if pkg_code:
            router_obj.last_selected_pkg = get_package_by_code(pkg_code)
        order_id = saved.get("current_order_id")
        if order_id:
            router_obj.current_order = router_obj.store.get_order(order_id)
        router_obj.pending_unbind_voucher = saved.get("pending_unbind_voucher")
        router_obj.pending_unbind_mac = saved.get("pending_unbind_mac")
        router_obj.last_unbind_req_id = saved.get("last_unbind_req_id")
        router_obj.last_unbind_voucher = saved.get("last_unbind_voucher")
        router_obj.last_activity_time = float(saved.get("last_activity_time") or time.time())

        if router_obj.state == "MENU":
            router_obj.last_interactive = router_obj.get_menu_interactive()
        elif router_obj.state == "CATALOG":
            router_obj.last_interactive = router_obj.get_packages_interactive()
        elif router_obj.state == "PACKAGE_DETAIL" and router_obj.last_selected_pkg is not None:
            router_obj.last_interactive = router_obj.get_detail_interactive(router_obj.last_selected_pkg)
        elif router_obj.state == "PURCHASE" and router_obj.last_selected_pkg is not None:
            router_obj.last_interactive = router_obj.get_buy_simulation_interactive()
        elif router_obj.state == "WAITING_PAYMENT":
            router_obj.last_interactive = router_obj.get_waiting_payment_interactive()
    except Exception as exc:
        logger.warning("Session hydration fallback for %s: %s", _mask_phone(recipient_digits), type(exc).__name__)


def _persist_router_state(recipient_digits: str, router_obj: CustomerSessionRouter) -> None:
    """Persists WhatsApp FSM session state into SQLite so restarts recover mid-flow."""
    try:
        router_obj.store.save_customer_session(
            customer_phone=recipient_digits,
            state=router_obj.state,
            current_package_code=router_obj.last_selected_pkg.code if router_obj.last_selected_pkg else None,
            current_order_id=router_obj.current_order.order_id if router_obj.current_order else None,
            pending_unbind_voucher=router_obj.pending_unbind_voucher,
            pending_unbind_mac=router_obj.pending_unbind_mac,
            last_unbind_req_id=router_obj.last_unbind_req_id,
            last_unbind_voucher=router_obj.last_unbind_voucher,
            last_activity_time=router_obj.last_activity_time,
        )
    except Exception as exc:
        logger.warning("Session persistence warning for %s: %s", _mask_phone(recipient_digits), type(exc).__name__)


def get_or_create_router(
    recipient_e164: str,
    max_outbound: int = 60,
    unlimited: bool = False,
    allow_simulated_payment: bool = False,
    settings: Settings | None = None,
) -> CustomerSessionRouter:
    clean = re.sub(r"\D", "", recipient_e164)
    if clean not in _active_sessions:
        if len(_active_sessions) >= _MAX_ACTIVE_SESSIONS:
            # Evict oldest inserted session cleanly to prevent unbounded heap growth
            _active_sessions.pop(next(iter(_active_sessions)))
        router_obj = CustomerSessionRouter(
            recipient=clean,
            max_outbound=max_outbound,
            unlimited=unlimited,
            allow_simulated_payment=allow_simulated_payment,
            settings=settings,
        )
        _hydrate_router_from_store(router_obj, clean)
        _active_sessions[clean] = router_obj
    else:
        _active_sessions[clean].unlimited = unlimited
        _active_sessions[clean].allow_simulated_payment = allow_simulated_payment
        if settings is not None:
            _active_sessions[clean].settings = settings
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
    mode = getattr(settings, "api_co_id_outbound_limit_mode", "LIMITED_PILOT") if settings else "LIMITED_PILOT"
    limit = getattr(settings, "api_co_id_pilot_max_replies", 3) if settings else 3
    remaining = max(0, limit - _total_outbound_sent) if mode == "LIMITED_PILOT" else None
    return {
        "limit_mode": mode,
        "sent": _total_outbound_sent,
        "limit": limit if mode == "LIMITED_PILOT" else "UNLIMITED",
        "remaining": remaining,
        "exhausted": (_total_outbound_sent >= limit) if mode == "LIMITED_PILOT" else False,
        "interactive_sent": _total_interactive_sent,
        "text_fallback_sent": _total_text_fallback_sent,
        "rate_limited_count": _total_rate_limited,
        "inbound_processed": _total_inbound_processed,
        "cost_alert_threshold": getattr(settings, "api_co_id_cost_alert_threshold", 500) if settings else 500,
        "cost_alert_triggered": _cost_alert_triggered,
    }


@router.get("/webhooks/api-co-id/native")
@router.get("/webhooks/api-co-id")
@router.get("/bot/webhooks/api-co-id/native")
def api_co_id_webhook_health(settings: Settings = Depends(get_config)):
    """Health check endpoint for API.CO.ID webhook integration."""
    from app.services.reminder_service import ReminderSchedulerWorker
    from app.services.whatsapp_health import WhatsAppReliabilityMonitor

    worker = ReminderSchedulerWorker.get_instance()
    mode_upper = (settings.api_co_id_mode or "MOCK").upper()
    sender_ok = bool(settings.api_co_id_sender_e164)
    secret_ok = bool(settings.api_co_id_webhook_secret)
    phone_id_ok = bool(settings.api_co_id_phone_number_id)
    readiness = WhatsAppReliabilityMonitor(settings=settings).get_readiness_report(probe_provider=False)
    live_cfg_ready = mode_upper == "MOCK" or (sender_ok and secret_ok and phone_id_ok)
    return {
        "status": "ready" if live_cfg_ready else "degraded",
        "overall_24_7_status": readiness.get("overall_status"),
        "service": "BiConnect API.CO.ID Native Webhook",
        "sender_configured": sender_ok,
        "secret_configured": secret_ok,
        "phone_number_id": settings.api_co_id_phone_number_id,
        "mode": settings.api_co_id_mode,
        "outbound_limit_mode": getattr(settings, "api_co_id_outbound_limit_mode", "LIMITED_PILOT"),
        "pilot_budget": get_pilot_budget_status(settings),
        "worker_alive": readiness["worker"].get("worker_alive"),
        "outbox_stats": readiness["worker"].get("outbox_stats"),
        "reminder_scheduler": worker.get_status(),
    }


def _check_cost_alert(settings: Settings, corr_id: str | None = None):
    global _cost_alert_triggered
    cost_threshold = getattr(settings, "api_co_id_cost_alert_threshold", 500)
    if _total_outbound_sent >= cost_threshold and not _cost_alert_triggered:
        _cost_alert_triggered = True
        _audit_log("COST_MONITORING", "COST_ALERT_THRESHOLD_REACHED", {
            "sent_count": _total_outbound_sent,
            "threshold": cost_threshold,
        }, corr_id=corr_id, error_code="COST_ALERT")
        logger.warning(
            f"BiConnect Cost Alert: Outbound message count reached threshold ({_total_outbound_sent} >= {cost_threshold})"
        )


def process_api_co_id_webhook(
    raw_body: bytes,
    signature_header: str | None,
    settings: Settings,
    corr_id: str | None = None,
    dry_run: bool = False,
) -> dict:
    global _total_outbound_sent, _total_interactive_sent, _total_text_fallback_sent
    global _total_rate_limited, _total_inbound_processed, _cost_alert_triggered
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

    # Ignore delivery and read receipts (log failures clearly for ops observability)
    if event in ("message.sent", "message.delivered", "message.read", "message.failed"):
        if event == "message.failed":
            logger.warning("WHATSAPP_DELIVERY_FAILED_RECEIPT corr_id=%s", corr_id)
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

    # 6. Self-Message / Webhook Loop Prevention. This is a non-mutating check,
    # so perform it before pilot allowlist rejection (and preserve echo status).
    sender_e164 = settings.api_co_id_sender_e164.get_secret_value() if settings.api_co_id_sender_e164 else None
    clean_sender = re.sub(r"\D", "", sender_e164) if sender_e164 else ""
    if clean_sender and clean_customer == clean_sender:
        _audit_log("PARSE_PAYLOAD", "WEBHOOK_LOOP_SELF_MESSAGE_DROPPED", {
            "sender": _mask_phone(clean_customer),
            "reason": "self_message_echo_prevention",
        }, corr_id=corr_id, error_code="LOOP_PREVENTED")
        return {"status": "IGNORED", "reason": "self_message_loop_prevention"}

    # Pilot traffic from outside the single authorized test recipient must not
    # create deduplication records or mutate a customer FSM session. Checking
    # only at outbound dispatch would still let arbitrary signed senders alter
    # persistent state.
    mode_upper = (settings.api_co_id_mode or "MOCK").upper()
    if mode_upper == "PILOT":
        allowed_recipient = (
            settings.api_co_id_test_recipient.get_secret_value()
            if settings.api_co_id_test_recipient
            else None
        )
        clean_allowed_recipient = re.sub(r"\D", "", allowed_recipient or "")
        if not clean_allowed_recipient:
            _audit_log("INBOUND_INGEST", "INBOUND_BLOCKED_ALLOWLIST_MISSING", {
                "sender": _mask_phone(clean_customer),
            }, corr_id=corr_id, error_code="ALLOWLIST_MISSING")
            return {"status": "ok", "message": "ignored_unapproved_recipient", "outbound": "blocked_allowlist_missing"}
        if clean_customer != clean_allowed_recipient:
            _audit_log("INBOUND_INGEST", "INBOUND_BLOCKED_ALLOWLIST", {
                "sender": _mask_phone(clean_customer),
            }, corr_id=corr_id, error_code="ALLOWLIST_BLOCKED")
            return {"status": "ok", "message": "ignored_unapproved_recipient", "outbound": "blocked_allowlist"}

    _total_inbound_processed += 1

    # 7. Deduplication Check with WAMID Tracker
    wamid = raw.get("id") or data.get("message_id") or uuid.uuid4().hex
    wamid_hash = _hash_id(wamid)

    if _wamid_tracker.is_duplicate_or_record(wamid, customer_phone=clean_customer):
        _audit_log("DEDUPLICATION", "INBOUND_MESSAGE_DUPLICATE_SKIPPED", {"wamid_hash": wamid_hash}, corr_id=corr_id)
        return {"status": "duplicate", "wamid_hash": wamid_hash}

    # 8. Extract text and interactive reply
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

    # 9. Process through CustomerSessionRouter
    is_unlimited = getattr(settings, "api_co_id_outbound_limit_mode", "LIMITED_PILOT") == "UNLIMITED"
    session_router = get_or_create_router(clean_customer, unlimited=is_unlimited, settings=settings)
    reply_text, reply_phase, new_state = session_router.process_input(
        text=raw_text,
        selected_id=selected_id,
    )
    interactive_payload = session_router.get_current_interactive()
    _persist_router_state(clean_customer, session_router)

    _audit_log("FSM_ROUTE", "FSM_ROUTER_RESULT", {
        "wamid_hash": wamid_hash,
        "reply_phase": reply_phase,
        "has_interactive": bool(interactive_payload),
        "interactive_type": interactive_payload.get("type") if interactive_payload else None,
        "reply_length": len(reply_text) if reply_text else 0,
        "new_state": new_state,
    }, corr_id=corr_id, error_code=200)

    # 10. Outbound Response Handling
    outbound_status = "NOT_ATTEMPTED"
    if reply_text or interactive_payload:
        mode_upper = (settings.api_co_id_mode or "MOCK").upper()

        # Check recipient allowlist in PILOT mode (fail-closed if unconfigured)
        allowed_recipient = settings.api_co_id_test_recipient.get_secret_value() if settings.api_co_id_test_recipient else None
        if mode_upper == "PILOT" and (not allowed_recipient or not allowed_recipient.strip()):
            _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_BLOCKED_ALLOWLIST_MISSING", {
                "wamid_hash": wamid_hash,
                "sender": _mask_phone(clean_customer),
                "reason": "pilot_allowlist_not_configured",
            }, corr_id=corr_id, error_code="ALLOWLIST_MISSING")
            return {
                "status": "ok",
                "message": "processed_inbound",
                "outbound": "blocked_allowlist_missing",
            }
        if mode_upper == "PILOT" and allowed_recipient and clean_customer != re.sub(r"\D", "", allowed_recipient):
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

        # Check mode: PILOT or LIVE vs MOCK
        if mode_upper in ("PILOT", "LIVE") and not dry_run:
            limit_mode = getattr(settings, "api_co_id_outbound_limit_mode", "LIMITED_PILOT")
            if mode_upper == "LIVE" and limit_mode == "LIMITED_PILOT":
                # In LIVE commerce mode, enforce per-customer & global rate limits instead of static 3-reply cap
                limit_mode = "UNLIMITED"

            # A. LIMITED_PILOT Mode: Enforce fixed pilot budget
            if limit_mode == "LIMITED_PILOT":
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

            # B. UNLIMITED Mode: Enforce per-customer & global rate limiters
            elif limit_mode == "UNLIMITED":
                allowed, reason = _rate_limiter.check_and_record(
                    clean_customer,
                    per_minute=getattr(settings, "api_co_id_customer_rate_limit_per_minute", 20),
                    burst_limit=getattr(settings, "api_co_id_customer_burst_limit", 5),
                    global_per_second=getattr(settings, "api_co_id_global_rate_limit_per_second", 10.0),
                )
                if not allowed:
                    _total_rate_limited += 1
                    _audit_log("OUTBOUND_DISPATCH", "OUTBOUND_RATE_LIMITED", {
                        "wamid_hash": wamid_hash,
                        "sender": _mask_phone(clean_customer),
                        "reason": reason,
                    }, corr_id=corr_id, error_code="RATE_LIMITED")
                    return {
                        "status": "ok",
                        "event": event,
                        "wamid_hash": wamid_hash,
                        "reply_phase": reply_phase,
                        "interactive_type": interactive_payload.get("type") if interactive_payload else None,
                        "outbound_status": "RATE_LIMITED",
                        "reason": reason,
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
                                resp = _post_with_retry(
                                    client=client,
                                    url="https://chat.api.co.id/api/v1/public/messages/send",
                                    headers={"Authorization": f"Bearer {api_key}"},
                                    json_body=interactive_body,
                                )
                                if resp.status_code == 200 and resp.json().get("success"):
                                    outbound_mid = resp.json().get("data", {}).get("message_id")
                                    _total_outbound_sent += 1
                                    _check_cost_alert(settings, corr_id)
                                    _total_interactive_sent += 1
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
                                resp_fb = _post_with_retry(
                                    client=client,
                                    url="https://chat.api.co.id/api/v1/public/messages/send",
                                    headers={"Authorization": f"Bearer {api_key}"},
                                    json_body=fallback_body,
                                )
                                if resp_fb.status_code == 200 and resp_fb.json().get("success"):
                                    outbound_mid = resp_fb.json().get("data", {}).get("message_id")
                                    _total_outbound_sent += 1
                                    _check_cost_alert(settings, corr_id)
                                    if interactive_payload:
                                        _total_text_fallback_sent += 1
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
    x_dry_run: Annotated[str | None, Header(alias="X-Dry-Run")] = None,
    settings: Settings = Depends(get_config),
):
    """API.CO.ID Webhook POST endpoint for inbound WhatsApp messages."""
    mode_upper = (settings.api_co_id_mode or "MOCK").upper()
    if mode_upper == "LIVE":
        # Broad commerce/live mode is outside the bounded informational pilot.
        raise HTTPException(status_code=503, detail="API.CO.ID LIVE mode is not available on this webhook")
    if mode_upper == "PILOT" and settings.api_co_id_native_enabled:
        if settings.api_co_id_native_webhook_mode != "PILOT":
            raise HTTPException(status_code=503, detail="Durable API.CO.ID pilot webhook is disabled")
        from app.integrations.whatsapp.api_co_id_durable_pilot import receive_webhook
        result = await receive_webhook(request, settings)
        return JSONResponse(status_code=200, content=result, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
    if settings.environment == "production" and mode_upper == "PILOT":
        raise HTTPException(status_code=503, detail="Production API.CO.ID PILOT requires the durable native pipeline")
    corr_id = uuid.uuid4().hex[:8]
    body_buf = bytearray()
    async for chunk in request.stream():
        if len(body_buf) + len(chunk) > 65536:
            _audit_log("INBOUND_INGEST", "WEBHOOK_PAYLOAD_TOO_LARGE", {"size": len(body_buf) + len(chunk)}, corr_id=corr_id, error_code=413)
            raise HTTPException(status_code=413, detail="Payload exceeds 64KB limit")
        body_buf.extend(chunk)
    raw_body = bytes(body_buf)
    dry_run_flag = (x_dry_run or "").lower() in ("true", "1", "yes")
    result = process_api_co_id_webhook(
        raw_body=raw_body,
        signature_header=x_webhook_signature,
        settings=settings,
        corr_id=corr_id,
        dry_run=dry_run_flag,
    )
    return JSONResponse(status_code=200, content=result, headers={"X-Correlation-ID": corr_id})
