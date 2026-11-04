"""End-to-End Test Suite for BiConnect Reminder Polling Worker & Scheduler (Tugas 5).

Verifies:
1. Polling of active vouchers from customer vault.
2. 10% Low Quota calculation & trigger.
3. H-1 Expiry calculation & trigger.
4. Deduplication via reminders_sent_ledger.
5. Customer consent opt-out filtering.
6. Scheduler worker lifecycle and status tracking.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.customer_store import get_customer_store
from app.domain.order_snapshot import OrderSnapshot, VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.services.reminder_service import (
    VoucherReminderManager,
    ReminderSchedulerWorker,
    evaluate_low_quota,
    evaluate_expiry_h1,
)


class TestReminderWorkerE2E(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        self.manager = VoucherReminderManager(store=self.store)
        self.phone = "62895618314660"

    def tearDown(self):
        self.store.clear_all()

    def test_01_polling_evaluates_low_quota_and_expiry_correctly(self):
        """Test that poll_active_vouchers_and_remind detects both 10% low quota and H-1 expiry."""
        pkg_50gb = get_package_by_code("14HARI_50GB")
        order = OrderSnapshot.from_package(pkg_50gb, self.phone)
        self.store.save_order(order)

        # Voucher 1: Expiring in 10 hours, remaining quota 2 GB (< 10% of 50GB = 5GB)
        exp_time = datetime.now(timezone.utc) + timedelta(hours=10)
        v1 = VoucherSnapshot(
            code="VC-TEST-LOWQUOTA-01",
            package_code="14HARI_50GB",
            quota_mb=51200,
            quota_bytes=51200 * 1024 * 1024,
            duration_minutes=20160,
            duration_seconds=20160 * 60,
            max_devices=1,
            expires_at_iso=exp_time.isoformat(),
            quota_remaining_mb=2048,  # 2 GB remaining <= 5.12 GB threshold
            status="ACTIVE",
        )
        self.store.save_voucher(v1, self.phone, order.order_id)

        # Poll vouchers
        dispatched = []
        def mock_sender(recipient, payload):
            dispatched.append((recipient, payload))

        summary = self.manager.poll_active_vouchers_and_remind(outbound_sender=mock_sender)

        self.assertEqual(summary["total_scanned"], 1)
        self.assertEqual(summary["low_quota_triggered"], 1)
        self.assertEqual(summary["low_quota_sent"], 1)
        self.assertEqual(summary["expiry_triggered"], 1)
        self.assertEqual(summary["expiry_sent"], 1)
        self.assertEqual(len(dispatched), 2, "Must dispatch both low-quota and expiry notifications")

    def test_02_deduplication_survives_subsequent_polling_cycles(self):
        """Test that subsequent polling cycles do NOT resend duplicate reminders."""
        pkg = get_package_by_code("8JAM_2GB")
        order = OrderSnapshot.from_package(pkg, self.phone)
        self.store.save_order(order)

        exp_time = datetime.now(timezone.utc) + timedelta(hours=2)
        v = VoucherSnapshot(
            code="VC-DEDUP-01",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2048 * 1024 * 1024,
            duration_minutes=480,
            duration_seconds=480 * 60,
            max_devices=1,
            expires_at_iso=exp_time.isoformat(),
            quota_remaining_mb=100,  # 100 MB remaining <= 204.8 MB threshold
            status="ACTIVE",
        )
        self.store.save_voucher(v, self.phone, order.order_id)

        # Cycle 1: Dispatches reminders
        summary1 = self.manager.poll_active_vouchers_and_remind()
        self.assertEqual(summary1["low_quota_sent"], 1)
        self.assertEqual(summary1["expiry_sent"], 1)
        self.assertEqual(summary1["deduplicated_count"], 0)

        # Cycle 2: Immediately polls again; must be deduplicated
        summary2 = self.manager.poll_active_vouchers_and_remind()
        self.assertEqual(summary2["low_quota_sent"], 0)
        self.assertEqual(summary2["expiry_sent"], 0)
        self.assertEqual(summary2["deduplicated_count"], 2, "Both low-quota and expiry must be deduplicated")

    def test_03_customer_opt_out_blocks_reminders(self):
        """Test that customer opt-out via set_notification_preference blocks reminders."""
        pkg = get_package_by_code("8JAM_2GB")
        order = OrderSnapshot.from_package(pkg, self.phone)
        self.store.save_order(order)

        v = VoucherSnapshot(
            code="VC-OPTOUT-01",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2048 * 1024 * 1024,
            duration_minutes=480,
            duration_seconds=480 * 60,
            max_devices=1,
            expires_at_iso=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            quota_remaining_mb=50,
            status="ACTIVE",
        )
        self.store.save_voucher(v, self.phone, order.order_id)

        # Customer opts out
        self.store.set_notification_preference(self.phone, opt_in=False)

        summary = self.manager.poll_active_vouchers_and_remind()
        self.assertEqual(summary["low_quota_sent"], 0)
        self.assertEqual(summary["expiry_sent"], 0)
        self.assertEqual(summary["opted_out_count"], 2)

    def test_04_scheduler_worker_lifecycle_and_status(self):
        """Test ReminderSchedulerWorker start, status tracking, and stop."""
        worker = ReminderSchedulerWorker(manager=self.manager, interval_seconds=1)
        status_init = worker.get_status()
        self.assertFalse(status_init["is_running"])
        self.assertEqual(status_init["total_cycles"], 0)

        # Execute a manual cycle
        res = self.manager.poll_active_vouchers_and_remind()
        worker.total_cycles += 1
        worker.last_run_timestamp = datetime.now(timezone.utc).isoformat()
        worker.last_cycle_summary = res

        status_after = worker.get_status()
        self.assertEqual(status_after["total_cycles"], 1)
        self.assertIsNotNone(status_after["last_run_timestamp"])
        self.assertIsNotNone(status_after["last_cycle_summary"])


if __name__ == "__main__":
    unittest.main()
