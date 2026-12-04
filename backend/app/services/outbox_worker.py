"""BiConnect Durable Notification Outbox & Reminder Worker Service.

Consumes durable rows from `notification_outbox` in `CustomerDataStore` and
safely dispatches customer WhatsApp notifications via API.CO.ID according to
configured provider gates (`MOCK`, `PILOT`, `LIVE`), atomic claims, and
exponential retry limits without ever leaking secrets or plaintext voucher codes in logs.
"""
from __future__ import annotations

import logging
import re
import signal
import time
from typing import Any, Callable

import httpx

from app.core.config import Settings, get_settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.integrations.whatsapp.channel_registry import sender_lease
from app.services.reminder_service import VoucherReminderManager

logger = logging.getLogger("biconnect.outbox_worker")


def _mask_phone(phone: str | None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return "***"


def format_outbox_message(notification_type: str, payload: dict[str, Any]) -> str:
    """Renders WhatsApp notification text from durable outbox payload."""
    if notification_type == "VOUCHER_ISSUED":
        code = payload.get("voucher_code", "-")
        pwd = payload.get("hotspot_password") or ""
        pkg_code = payload.get("package_code", "")
        quota_mb = int(payload.get("quota_mb") or 0)
        quota_gb = quota_mb // 1024 if quota_mb >= 1024 else quota_mb
        quota_unit = "GB" if quota_mb >= 1024 else "MB"
        dur_min = int(payload.get("duration_minutes") or 0)
        dur_str = f"{dur_min // 1440} Hari" if dur_min >= 1440 else f"{dur_min // 60} Jam"
        mode = str(payload.get("mode") or "MOCK").upper()
        order_id = payload.get("order_id", "-")
        is_sandbox = "MOCK" in mode or "SANDBOX" in mode or str(order_id).startswith(("ORD-SBX", "ORD-SIM"))

        header = (
            "✅ *VOUCHER HOTSPOT (SANDBOX / MOCK)*"
            if is_sandbox
            else "✅ *VOUCHER HOTSPOT BICONNECT AKTIF*"
        )
        lines = [
            header,
            "",
            f"Pesanan: *{order_id}*",
            f"Paket: *{pkg_code} ({quota_gb} {quota_unit} / {dur_str})*",
            f"Kode Voucher: *`{code}`*",
        ]
        if pwd:
            lines.append(f"Kata Sandi: *`{pwd}`*")
        if payload.get("is_queued"):
            lines.append("\n⏳ *Status:* Paket masuk antrean perpanjangan (berlaku setelah voucher aktif saat ini habis).")
        if is_sandbox:
            lines.append("\n⚠️ _Mode simulasi/sandbox — tidak aktif pada jaringan WiFi fisik._")
        else:
            lines.append("\nHubungkan perangkat ke *BiConnect Hotspot* dan login menggunakan voucher di atas.")
        return "\n".join(lines)

    msg = payload.get("message")
    if isinstance(msg, str) and msg.strip():
        return msg.strip()

    body = payload.get("body")
    if isinstance(body, dict) and isinstance(body.get("text"), str) and body["text"].strip():
        return body["text"].strip()

    order_id = payload.get("order_id", "")
    return f"Informasi BiConnect ({notification_type}): Pesanan {order_id}".strip()


class BiConnectOutboxWorker:
    """Processes durable notification outbox entries safely."""

    def __init__(
        self,
        settings: Settings | None = None,
        store: CustomerDataStore | None = None,
        sender_fn: Callable[[str, str], tuple[bool, str | None]] | None = None,
        max_retries: int = 5,
        direct_adapter_client: Any | None = None,
    ):
        self.settings = settings or get_settings()
        self.store = store or get_customer_store()
        self._custom_sender = sender_fn
        self.max_retries = max_retries
        self._direct_adapter_client = direct_adapter_client
        self._consecutive_errors = 0
        self._last_error: str | None = None

    def _send_via_direct_adapter(
        self,
        outbox_id: str,
        notif_type: str,
        clean_phone: str,
        payload: dict[str, Any],
    ) -> tuple[bool, str | None]:
        from app.integrations.whatsapp.direct_adapter_client import (
            DirectAdapterClient,
            DirectAdapterError,
            UnverifiedPaymentBypassError,
        )

        client = self._direct_adapter_client or DirectAdapterClient(settings=self.settings)
        if notif_type == "VOUCHER_ISSUED" and payload.get("order_id"):
            order = self.store.get_order(str(payload["order_id"]))
            voucher = self.store.get_voucher_by_order_id(str(payload["order_id"]))
            if not order or not voucher:
                return False, "ORDER_OR_VOUCHER_NOT_FOUND"
            try:
                client.deliver_voucher_notification(order, voucher, store=self.store)
                return True, None
            except UnverifiedPaymentBypassError:
                return False, "UNVERIFIED_PAYMENT_BLOCKED"
            except DirectAdapterError as exc:
                return False, f"DIRECT_ADAPTER_ERROR_{type(exc).__name__}"
            except Exception as exc:
                return False, f"NETWORK_ERROR_{type(exc).__name__}"

        # Non-voucher / general / reminder notification via signed direct adapter outbound
        import json

        text = format_outbox_message(notif_type, payload)
        req_payload = {
            "idempotency_key": f"OUTBOX-{outbox_id}",
            "recipient": clean_phone,
            "content": text,
            "message_type": "text",
            "metadata": {"outbox_id": outbox_id, "notification_type": notif_type},
        }
        body_bytes = json.dumps(req_payload, ensure_ascii=False).encode("utf-8")
        headers = client._sign_headers(body_bytes)
        try:
            with httpx.Client(transport=client._transport, timeout=client.timeout) as http_client:
                resp = http_client.post(f"{client.base_url}/v1/messages/outbound", headers=headers, content=body_bytes)
                if resp.status_code == 200:
                    return True, None
                return False, f"DIRECT_ADAPTER_HTTP_{resp.status_code}"
        except Exception as exc:
            return False, f"NETWORK_ERROR_{type(exc).__name__}"

    def _send_via_api_co_id(self, clean_phone: str, text: str) -> tuple[bool, str | None]:
        if self._custom_sender is not None:
            return self._custom_sender(clean_phone, text)

        cfg = self.settings
        mode_upper = (cfg.api_co_id_mode or "MOCK").upper()
        if mode_upper not in ("PILOT", "LIVE"):
            return True, "MOCK_DISPATCHED"

        allowed_recipient = cfg.api_co_id_test_recipient.get_secret_value() if cfg.api_co_id_test_recipient else ""
        if mode_upper == "PILOT":
            if not allowed_recipient or not allowed_recipient.strip():
                return False, "BLOCKED_PILOT_ALLOWLIST_MISSING"
            clean_allowed = re.sub(r"\D", "", allowed_recipient)
            if clean_phone != clean_allowed:
                return False, "BLOCKED_NOT_IN_PILOT_ALLOWLIST"

        api_key = cfg.api_co_id_api_key.get_secret_value() if cfg.api_co_id_api_key else ""
        sender_e164 = cfg.api_co_id_sender_e164.get_secret_value() if cfg.api_co_id_sender_e164 else ""
        phone_id = cfg.api_co_id_phone_number_id or ""
        if not (api_key and sender_e164 and phone_id):
            return False, "API_CO_ID_CREDENTIALS_MISSING"

        body = {
            "phone_number": clean_phone,
            "channel": "whatsapp",
            "message_type": "text",
            "content": text,
            "whatsapp_phone_number_id": phone_id,
        }

        try:
            with sender_lease(re.sub(r"\D", "", sender_e164), exclusive_host=True, provider="API_CO_ID"):
                with httpx.Client(timeout=8.0, follow_redirects=False, trust_env=False) as client:
                    resp = client.post(
                        "https://chat.api.co.id/api/v1/public/messages/send",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json=body,
                    )
                    if resp.status_code == 200 and resp.json().get("success", True):
                        return True, None
                    return False, f"HTTP_{resp.status_code}"
        except Exception as exc:
            return False, f"NETWORK_ERROR_{type(exc).__name__}"

    def process_once(self, batch_limit: int = 20) -> dict[str, int]:
        mode_upper = (self.settings.api_co_id_mode or "MOCK").upper()
        if mode_upper == "PILOT":
            # PILOT is never a business-notification mode, even when its durable
            # ingress flags are incomplete. Fail closed instead of falling back
            # to the legacy outbox sender.
            durable_enabled = (self.settings.api_co_id_native_enabled
                               and self.settings.api_co_id_native_webhook_mode == "PILOT")
            stats = {"scanned": 0, "sent": 0, "mock_sent": 0, "retried": 0,
                     "failed": 0, "skipped_claimed": 0}
            try:
                self.store.record_worker_heartbeat(
                    worker_name="outbox_worker", status="OK" if durable_enabled else "DEGRADED", stats=stats,
                    wa_mode="PILOT_INFORMATION_ONLY" if durable_enabled else "PILOT_BLOCKED", consecutive_errors=0,
                    last_error=None if durable_enabled else "DURABLE_PILOT_NOT_ENABLED",
                )
            except Exception as hb_exc:
                logger.warning("Outbox pilot-isolation heartbeat unavailable: %s", type(hb_exc).__name__)
            return stats
        try:
            self.store.recover_stale_sending_notifications()
            self.store.release_stale_reserved_inventory()
            self.store.process_due_renewal_activations()
        except Exception as maint_exc:
            logger.warning("Outbox maintenance cycle warning: %s", type(maint_exc).__name__)

        pending = self.store.get_pending_notifications(limit=batch_limit)
        stats = {"scanned": len(pending), "sent": 0, "mock_sent": 0, "retried": 0, "failed": 0, "skipped_claimed": 0}
        mode_upper = (self.settings.api_co_id_mode or "MOCK").upper()

        for row in pending:
            outbox_id = row["outbox_id"]
            if not self.store.claim_pending_notification(outbox_id):
                stats["skipped_claimed"] += 1
                continue

            notif_type = row.get("notification_type", "GENERAL")
            payload = row.get("payload") or {}
            clean_phone = re.sub(r"\D", "", str(row.get("customer_phone") or ""))
            if not clean_phone:
                self.store.mark_notification_failed(outbox_id, "EMPTY_PHONE")
                stats["failed"] += 1
                continue

            # Route explicitly via Direct Adapter when enabled/injected, respecting MOCK isolation
            use_direct_adapter = (
                self._custom_sender is None
                and (
                    self._direct_adapter_client is not None
                    or bool(getattr(self.settings, "direct_adapter_enabled", False))
                )
            )

            # In MOCK mode without custom test sender or direct adapter, mark MOCK_SENT cleanly without network call
            if mode_upper == "MOCK" and self._custom_sender is None and not use_direct_adapter:
                self.store.mark_notification_mock_sent(outbox_id)
                stats["mock_sent"] += 1
                v_masked = mask_voucher_code(payload.get("voucher_code"))
                logger.info(
                    "OUTBOX_MOCK_SENT id=%s type=%s phone=%s voucher=%s",
                    outbox_id,
                    notif_type,
                    _mask_phone(clean_phone),
                    v_masked,
                )
                continue

            if use_direct_adapter:
                ok, err = self._send_via_direct_adapter(outbox_id, notif_type, clean_phone, payload)
            else:
                text = format_outbox_message(notif_type, payload)
                ok, err = self._send_via_api_co_id(clean_phone, text)
            if ok:
                self.store.mark_notification_sent(outbox_id)
                stats["sent"] += 1
                self._consecutive_errors = 0
                self._last_error = None
                logger.info(
                    "OUTBOX_SENT id=%s type=%s phone=%s",
                    outbox_id,
                    notif_type,
                    _mask_phone(clean_phone),
                )
            else:
                self._consecutive_errors += 1
                self._last_error = str(err or "DISPATCH_ERROR")[:200]
                new_status = self.store.schedule_notification_retry(outbox_id, err or "DISPATCH_ERROR", max_retries=self.max_retries)
                if new_status == "FAILED":
                    stats["failed"] += 1
                    logger.error("OUTBOX_FAILED id=%s type=%s error=%s", outbox_id, notif_type, err)
                else:
                    stats["retried"] += 1
                    logger.warning("OUTBOX_RETRY_SCHEDULED id=%s type=%s error=%s", outbox_id, notif_type, err)

        try:
            hb_status = "DEGRADED" if (stats["failed"] > 0 or self._consecutive_errors >= 3) else "OK"
            self.store.record_worker_heartbeat(
                worker_name="outbox_worker",
                status=hb_status,
                stats=stats,
                wa_mode=self.settings.api_co_id_mode,
                consecutive_errors=self._consecutive_errors,
                last_error=self._last_error,
            )
        except Exception as hb_exc:
            logger.warning("Worker heartbeat persistence warning: %s", type(hb_exc).__name__)

        return stats


def run_worker_daemon(
    outbox_interval_seconds: float = 5.0,
    reminder_interval_seconds: float = 60.0,
    max_cycles: int | None = None,
) -> None:
    """Blocking worker loop suitable for `biconnect-worker.service`."""
    settings = get_settings()
    store = get_customer_store()
    outbox_worker = BiConnectOutboxWorker(settings=settings, store=store)
    reminder_manager = VoucherReminderManager(store=store)

    stop_requested = False

    def _handle_sig(_signum, _frame):
        nonlocal stop_requested
        logger.info("BiConnect worker shutdown signal received.")
        stop_requested = True

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    last_reminder_run = 0.0
    cycles = 0
    logger.info("BiConnect background worker initialized (env=%s, wa_mode=%s)", settings.environment, settings.api_co_id_mode)

    while not stop_requested:
        cycles += 1
        try:
            res = outbox_worker.process_once(batch_limit=20)
            if res["scanned"] > 0:
                logger.info("Outbox tick: %s", res)
            if (settings.api_co_id_mode == "PILOT" and settings.api_co_id_native_enabled
                    and settings.api_co_id_native_webhook_mode == "PILOT"):
                try:
                    from app.integrations.whatsapp.api_co_id_durable_pilot import process_worker_once
                    pilot_result = process_worker_once(settings)
                    if pilot_result.get("prepared") or pilot_result.get("sent") or (isinstance(pilot_result.get("reconciled"), dict) and pilot_result["reconciled"].get("updated")):
                        logger.info("API.CO.ID informational pilot tick: %s", pilot_result)
                except Exception as pilot_exc:
                    logger.warning("API.CO.ID informational pilot held: %s", type(pilot_exc).__name__)
        except Exception as exc:
            outbox_worker._consecutive_errors += 1
            outbox_worker._last_error = type(exc).__name__
            logger.error("Outbox worker exception: %s", exc, exc_info=True)
            try:
                store.record_worker_heartbeat(
                    worker_name="outbox_worker",
                    status="ERROR",
                    wa_mode=settings.api_co_id_mode,
                    consecutive_errors=outbox_worker._consecutive_errors,
                    last_error=outbox_worker._last_error,
                )
            except Exception:
                pass

        now_mono = time.monotonic()
        if (now_mono - last_reminder_run) >= reminder_interval_seconds:
            last_reminder_run = now_mono
            try:
                # Periodic stale reservation cleanup (TTL: 15 minutes = 900 seconds)
                stale_released = store.release_stale_reservations(ttl_seconds=900)
                if stale_released > 0:
                    logger.info("Stale inventory reservations released back to AVAILABLE: count=%s", stale_released)
            except Exception as stale_exc:
                logger.warning("Stale reservation cleanup warning: %s", stale_exc)

            try:
                def _enqueue_reminder(phone: str, payload: dict[str, Any]) -> None:
                    msg_text = (payload.get("body") or {}).get("text", "") if isinstance(payload, dict) else ""
                    if msg_text:
                        store.enqueue_notification(
                            customer_phone=phone,
                            notification_type="VOUCHER_REMINDER",
                            payload={"message": msg_text, "interactive": payload},
                        )

                rem_res = reminder_manager.poll_active_vouchers_and_remind(outbound_sender=_enqueue_reminder)
                if rem_res.get("low_quota_triggered") or rem_res.get("expiry_triggered"):
                    logger.info(
                        "Reminder poll: scanned=%s low_quota=%s expiry_h1=%s",
                        rem_res.get("total_scanned", 0),
                        rem_res.get("low_quota_triggered", 0),
                        rem_res.get("expiry_triggered", 0),
                    )
            except Exception as exc:
                logger.error("Reminder poll exception: %s", exc, exc_info=True)

        if max_cycles is not None and cycles >= max_cycles:
            break

        # Interruptible sleep
        sleep_until = time.monotonic() + outbox_interval_seconds
        while not stop_requested and time.monotonic() < sleep_until:
            time.sleep(min(0.5, max(0.0, sleep_until - time.monotonic())))

    logger.info("BiConnect background worker stopped cleanly.")
