"""Automatic Reminder Service for BiConnect Hotspot Vouchers.

Implements:
- P5: Low Quota Reminder (10% of original quota threshold).
- P6: Expiry Reminder H-1 (24 hours before expiration).
- P7: WhatsApp Official Notification Templates (`biconnect_quota_low_10`, `biconnect_expiry_h1`).
- Deduplication and Opt-in / Opt-out consent management.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.order_snapshot import VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.domain.interactive_messages import buttons_message

logger = logging.getLogger("biconnect.reminder_service")


@dataclass
class LowQuotaEvaluation:
    triggered: bool
    voucher_code: str
    original_quota_mb: int
    used_quota_mb: int
    remaining_quota_mb: int
    threshold_mb: float
    percentage_remaining: float


@dataclass
class ExpiryEvaluation:
    triggered: bool
    voucher_code: str
    expires_at: datetime
    hours_remaining: float


def evaluate_low_quota(voucher: VoucherSnapshot, actual_used_quota_mb: int) -> LowQuotaEvaluation:
    """P5: Evaluate low quota condition:
    remaining_quota = original_quota - actual_used_quota
    trigger = remaining_quota <= original_quota * 0.10
    """
    original_mb = voucher.quota_mb
    used_mb = max(0, actual_used_quota_mb)
    remaining_mb = max(0, original_mb - used_mb)
    threshold_mb = original_mb * 0.10

    # Trigger strictly when remaining <= 10.0% of original quota
    triggered = remaining_mb <= threshold_mb
    pct = (remaining_mb / original_mb) * 100.0 if original_mb > 0 else 0.0

    return LowQuotaEvaluation(
        triggered=triggered,
        voucher_code=voucher.code,
        original_quota_mb=original_mb,
        used_quota_mb=used_mb,
        remaining_quota_mb=remaining_mb,
        threshold_mb=threshold_mb,
        percentage_remaining=round(pct, 2),
    )


def evaluate_expiry_h1(voucher: VoucherSnapshot, current_time: datetime | None = None) -> ExpiryEvaluation:
    """P6: Evaluate H-1 expiry condition (within 24 hours of expiry)."""
    now = current_time or datetime.now(timezone.utc)
    # Parse expires_at_iso (format: "%d-%m-%Y %H:%M WIB" or standard ISO)
    exp_str = voucher.expires_at_iso
    try:
        if "WIB" in exp_str:
            clean_str = exp_str.replace(" WIB", "").strip()
            # WIB is UTC+7
            wib_dt = datetime.strptime(clean_str, "%d-%m-%Y %H:%M")
            exp_utc = wib_dt.replace(tzinfo=timezone(timedelta(hours=7))).astimezone(timezone.utc)
        else:
            exp_utc = datetime.fromisoformat(exp_str)
            if exp_utc.tzinfo is None:
                exp_utc = exp_utc.replace(tzinfo=timezone.utc)
    except Exception:
        # Fallback using duration minutes from voucher creation
        exp_utc = voucher.created_at + timedelta(minutes=voucher.duration_minutes)

    delta = exp_utc - now
    hours_left = delta.total_seconds() / 3600.0
    # Trigger when 0 < hours_left <= 24.0
    triggered = 0.0 < hours_left <= 24.0

    return ExpiryEvaluation(
        triggered=triggered,
        voucher_code=voucher.code,
        expires_at=exp_utc,
        hours_remaining=round(hours_left, 1),
    )


class VoucherReminderManager:
    def __init__(self, store: CustomerDataStore | None = None):
        self.store = store or get_customer_store()

    def build_low_quota_template_payload(
        self,
        customer_phone: str,
        voucher: VoucherSnapshot,
        remaining_mb: int,
    ) -> dict:
        """P7: Official template payload for biconnect_quota_low_10."""
        orig_gb = voucher.quota_mb // 1024
        sisa_gb = remaining_mb / 1024
        dur_str = f"{voucher.duration_minutes // 1440} Hari" if voucher.duration_minutes >= 1440 else f"{voucher.duration_minutes // 60} Jam"

        body = (
            "⚠️ *BICONNECT WIFI — KUOTA HAMPIR HABIS*\n\n"
            f"Sisa kuota voucher Anda tersisa *{sisa_gb:.2f} GB* (kurang dari 10%).\n\n"
            f"• Kode Voucher: *`{voucher.code}`*\n"
            f"• Paket Asal: *{orig_gb} GB / {dur_str}*\n"
            f"• Sisa Kuota: *{sisa_gb:.2f} GB*\n\n"
            "Segera beli paket perpanjangan agar koneksi internet Anda tetap lancar."
        )
        buttons = [
            ("btn_buy_more", "Beli Lagi"),
            ("btn_quota", "Cek Kuota"),
            ("btn_support", "Bantuan"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def build_expiry_h1_template_payload(
        self,
        customer_phone: str,
        voucher: VoucherSnapshot,
        hours_remaining: float,
    ) -> dict:
        """P7: Official template payload for biconnect_expiry_h1."""
        orig_gb = voucher.quota_mb // 1024
        dur_str = f"{voucher.duration_minutes // 1440} Hari" if voucher.duration_minutes >= 1440 else f"{voucher.duration_minutes // 60} Jam"

        body = (
            "⏳ *BICONNECT WIFI — MASA AKTIF HAMPIR BERAKHIR*\n\n"
            "Masa berlaku paket internet Anda akan berakhir dalam *1 hari*.\n\n"
            f"• Kode Voucher: *`{voucher.code}`*\n"
            f"• Paket: *{orig_gb} GB / {dur_str}*\n"
            f"• Berakhir Pada: *{voucher.expires_at_iso}*\n"
            f"• Sisa Waktu: *~{hours_remaining:.0f} Jam*\n\n"
            "Perbarui paket sekarang untuk melanjutkan akses tanpa jeda."
        )
        buttons = [
            ("btn_buy_more", "Beli Lagi"),
            ("btn_quota", "Cek Masa Aktif"),
            ("btn_support", "Bantuan"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def process_voucher_reminders(
        self,
        customer_phone: str,
        voucher: VoucherSnapshot,
        actual_used_quota_mb: int,
        current_time: datetime | None = None,
    ) -> dict[str, Any]:
        """Processes and sends reminders with deduplication and consent check."""
        results = {
            "low_quota": {"triggered": False, "sent": False, "reason": None},
            "expiry_h1": {"triggered": False, "sent": False, "reason": None},
        }

        # Check customer opt-in consent (P7)
        if not self.store.is_notification_opted_in(customer_phone):
            results["low_quota"]["reason"] = "CUSTOMER_OPTED_OUT"
            results["expiry_h1"]["reason"] = "CUSTOMER_OPTED_OUT"
            return results

        # 1. Evaluate Low Quota (10%)
        lq = evaluate_low_quota(voucher, actual_used_quota_mb)
        results["low_quota"]["triggered"] = lq.triggered
        if lq.triggered:
            reminder_key = f"REM_LQ10_{voucher.code}"
            if self.store.is_reminder_already_sent(reminder_key):
                results["low_quota"]["reason"] = "ALREADY_SENT_DEDUPLICATED"
            else:
                payload = self.build_low_quota_template_payload(customer_phone, voucher, lq.remaining_quota_mb)
                self.store.record_reminder_sent(reminder_key, voucher.code, customer_phone, "LOW_QUOTA_10")
                results["low_quota"]["sent"] = True
                results["low_quota"]["payload"] = payload

        # 2. Evaluate Expiry H-1 (24 Hours)
        exp = evaluate_expiry_h1(voucher, current_time)
        results["expiry_h1"]["triggered"] = exp.triggered
        if exp.triggered:
            reminder_key = f"REM_EXPH1_{voucher.code}"
            if self.store.is_reminder_already_sent(reminder_key):
                results["expiry_h1"]["reason"] = "ALREADY_SENT_DEDUPLICATED"
            else:
                payload = self.build_expiry_h1_template_payload(customer_phone, voucher, exp.hours_remaining)
                self.store.record_reminder_sent(reminder_key, voucher.code, customer_phone, "EXPIRY_H1")
                results["expiry_h1"]["sent"] = True
                results["expiry_h1"]["payload"] = payload

        return results

    def poll_active_vouchers_and_remind(
        self,
        usage_provider: Any = None,
        outbound_sender: Any = None,
        current_time: datetime | None = None,
    ) -> dict[str, Any]:
        """P5-P7: Polling worker function that iterates over all active vouchers,
        evaluates usage & expiry, checks deduplication and consent, and records reminders."""
        active_records = self.store.get_all_active_vouchers()
        summary = {
            "timestamp": (current_time or datetime.now(timezone.utc)).isoformat(),
            "total_scanned": len(active_records),
            "low_quota_triggered": 0,
            "low_quota_sent": 0,
            "expiry_triggered": 0,
            "expiry_sent": 0,
            "deduplicated_count": 0,
            "opted_out_count": 0,
            "details": [],
        }

        for customer_phone, voucher in active_records:
            # 1. Determine actual used quota
            if callable(usage_provider):
                used_mb = usage_provider(voucher)
            elif voucher.quota_remaining_mb is not None:
                used_mb = max(0, voucher.quota_mb - voucher.quota_remaining_mb)
            else:
                used_mb = 0

            # 2. Process reminders
            res = self.process_voucher_reminders(
                customer_phone=customer_phone,
                voucher=voucher,
                actual_used_quota_mb=used_mb,
                current_time=current_time,
            )

            # 3. Track metrics
            if res["low_quota"]["reason"] == "CUSTOMER_OPTED_OUT":
                summary["opted_out_count"] += 2
            else:
                if res["low_quota"]["triggered"]:
                    summary["low_quota_triggered"] += 1
                    if res["low_quota"]["sent"]:
                        summary["low_quota_sent"] += 1
                        if callable(outbound_sender):
                            try:
                                outbound_sender(customer_phone, res["low_quota"]["payload"])
                            except Exception as e:
                                masked_log_phone = f"{customer_phone[:3]}***{customer_phone[-4:]}" if len(customer_phone) >= 8 else "***"
                                logger.error(f"Failed to dispatch low quota reminder to {masked_log_phone}: {e}")
                    elif res["low_quota"]["reason"] == "ALREADY_SENT_DEDUPLICATED":
                        summary["deduplicated_count"] += 1

                if res["expiry_h1"]["triggered"]:
                    summary["expiry_triggered"] += 1
                    if res["expiry_h1"]["sent"]:
                        summary["expiry_sent"] += 1
                        if callable(outbound_sender):
                            try:
                                outbound_sender(customer_phone, res["expiry_h1"]["payload"])
                            except Exception as e:
                                masked_log_phone = f"{customer_phone[:3]}***{customer_phone[-4:]}" if len(customer_phone) >= 8 else "***"
                                logger.error(f"Failed to dispatch expiry reminder to {masked_log_phone}: {e}")
                    elif res["expiry_h1"]["reason"] == "ALREADY_SENT_DEDUPLICATED":
                        summary["deduplicated_count"] += 1

            from app.core.voucher_crypto import mask_voucher_code
            masked_phone = f"{customer_phone[:3]}***{customer_phone[-4:]}" if len(customer_phone) >= 8 else "***"
            summary["details"].append({
                "voucher_code": mask_voucher_code(voucher.code),
                "phone": masked_phone,
                "low_quota_triggered": res["low_quota"]["triggered"],
                "expiry_h1_triggered": res["expiry_h1"]["triggered"],
            })

        return summary


class ReminderSchedulerWorker:
    """Asynchronous background scheduler worker for BiConnect voucher reminders."""
    _instance: "ReminderSchedulerWorker | None" = None

    def __init__(self, manager: VoucherReminderManager | None = None, interval_seconds: int = 60):
        self.manager = manager or VoucherReminderManager()
        self.interval_seconds = interval_seconds
        self._task: Any = None
        self._running = False
        self.total_cycles = 0
        self.last_run_timestamp: str | None = None
        self.last_cycle_summary: dict[str, Any] | None = None

    @classmethod
    def get_instance(cls) -> "ReminderSchedulerWorker":
        if cls._instance is None:
            cls._instance = ReminderSchedulerWorker()
        return cls._instance

    async def _run_loop(self):
        import asyncio
        logger.info(f"ReminderSchedulerWorker started (interval={self.interval_seconds}s)")
        self._running = True
        try:
            while self._running:
                try:
                    summary = self.manager.poll_active_vouchers_and_remind()
                    self.total_cycles += 1
                    self.last_run_timestamp = datetime.now(timezone.utc).isoformat()
                    self.last_cycle_summary = {
                        k: v for k, v in summary.items() if k != "details"
                    }
                    logger.debug(f"ReminderScheduler cycle #{self.total_cycles}: scanned {summary['total_scanned']} vouchers")
                except Exception as exc:
                    logger.error(f"Error in ReminderSchedulerWorker cycle: {exc}", exc_info=True)
                await asyncio.sleep(self.interval_seconds)
        except asyncio.CancelledError:
            logger.info("ReminderSchedulerWorker task cancelled")
        finally:
            self._running = False

    def start(self, interval_seconds: int | None = None) -> bool:
        import asyncio
        if interval_seconds:
            self.interval_seconds = interval_seconds
        if self._task is not None and not self._task.done():
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        self._task = loop.create_task(self._run_loop())
        return True

    def stop(self):
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()

    def get_status(self) -> dict[str, Any]:
        return {
            "is_running": self._running,
            "interval_seconds": self.interval_seconds,
            "total_cycles": self.total_cycles,
            "last_run_timestamp": self.last_run_timestamp,
            "last_cycle_summary": {
                k: v for k, v in self.last_cycle_summary.items() if k != "details"
            } if isinstance(self.last_cycle_summary, dict) else None,
        }


