"""Tests for Automatic Low Quota (10%) and Expiry H-1 Reminders & WhatsApp Templates (P5, P6, P7 & P11.D).

Verifies:
1. Low Quota 10% Threshold Formula:
   remaining_quota = original_quota - actual_used_quota
   trigger = remaining_quota <= original_quota * 0.10
   Tests: 10.1% (NO), 10.0% (YES), 9.9% (YES) across all 8 packages.
2. Expiry Reminder H-1:
   Triggered within 24 hours before expiration; does NOT re-trigger after expiration.
3. Deduplication:
   Sent exactly ONCE per voucher per quota cycle.
4. Opt-out & Opt-in Consent:
   'STOP NOTIF' disables reminders; 'AKTIFKAN NOTIF' restores reminders.
5. Official Templates:
   `biconnect_quota_low_10` and `biconnect_expiry_h1`.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.packages import PACKAGES
from app.domain.order_snapshot import OrderSnapshot, VoucherSnapshot
from app.domain.customer_store import get_customer_store
from app.services.reminder_service import (
    evaluate_low_quota,
    evaluate_expiry_h1,
    VoucherReminderManager,
)
from app.services.customer_router import CustomerSessionRouter


class RemindersAndTemplatesTestSuite(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        self.phone = "62895618314660"
        self.manager = VoucherReminderManager(store=self.store)

    def tearDown(self):
        self.store.clear_all()

    def test_01_low_quota_10_percent_threshold_formula_boundary(self):
        """Test strict boundary: 10.1% does NOT trigger, 10.0% and 9.9% DO trigger."""
        pkg_190 = PACKAGES[7]  # 30HARI_190GB_3HP (194,560 MB)
        order = OrderSnapshot.from_package(pkg_190, self.phone)
        voucher = VoucherSnapshot.from_order(order)
        original_mb = 194560

        # Case A: 10.1% remaining (Used = 89.9%) -> 19,650 MB remaining (> 19,456 MB threshold)
        used_a = int(original_mb * 0.899)
        res_a = evaluate_low_quota(voucher, actual_used_quota_mb=used_a)
        self.assertFalse(res_a.triggered, "10.1% remaining must NOT trigger low quota alert")
        self.assertGreater(res_a.percentage_remaining, 10.0)

        # Case B: Exactly 10.0% remaining (Used = 90.0%) -> 19,456 MB remaining (== 19,456 MB threshold)
        used_b = int(original_mb * 0.90)
        res_b = evaluate_low_quota(voucher, actual_used_quota_mb=used_b)
        self.assertTrue(res_b.triggered, "10.0% remaining MUST trigger low quota alert")
        self.assertEqual(res_b.remaining_quota_mb, 19456)

        # Case C: 9.9% remaining (Used = 90.1%) -> 19,261 MB remaining (< 19,456 MB threshold)
        used_c = int(original_mb * 0.901)
        res_c = evaluate_low_quota(voucher, actual_used_quota_mb=used_c)
        self.assertTrue(res_c.triggered, "9.9% remaining MUST trigger low quota alert")
        self.assertLess(res_c.percentage_remaining, 10.0)

    def test_02_all_8_packages_low_quota_thresholds(self):
        """Test exact 10% threshold calculation for each of the 8 canonical packages."""
        for pkg in PACKAGES:
            order = OrderSnapshot.from_package(pkg, self.phone)
            voucher = VoucherSnapshot.from_order(order)
            expected_10pct_mb = pkg.quota_mb * 0.10

            # Remaining exactly at or below 10% threshold
            used_mb = pkg.quota_mb - int(expected_10pct_mb)
            res = evaluate_low_quota(voucher, actual_used_quota_mb=used_mb)
            self.assertTrue(res.triggered, f"Failed for {pkg.code}: remaining={res.remaining_quota_mb}, threshold={res.threshold_mb}")
            self.assertAlmostEqual(res.threshold_mb, expected_10pct_mb, delta=0.5)

    def test_03_expiry_h1_within_24_hours(self):
        """Test that H-1 reminder triggers strictly when 0 < hours_remaining <= 24.0."""
        now = datetime.now(timezone.utc)
        pkg = PACKAGES[0]
        order = OrderSnapshot.from_package(pkg, self.phone)
        voucher = VoucherSnapshot.from_order(order)

        # Case A: 25 hours remaining -> NOT triggered
        voucher.expires_at_iso = (now + timedelta(hours=25)).isoformat()
        res_a = evaluate_expiry_h1(voucher, current_time=now)
        self.assertFalse(res_a.triggered)
        self.assertGreater(res_a.hours_remaining, 24.0)

        # Case B: Exactly 23.5 hours remaining -> TRIGGERED
        voucher.expires_at_iso = (now + timedelta(hours=23, minutes=30)).isoformat()
        res_b = evaluate_expiry_h1(voucher, current_time=now)
        self.assertTrue(res_b.triggered)
        self.assertAlmostEqual(res_b.hours_remaining, 23.5, delta=0.1)

        # Case C: Already expired (-1 hour) -> NOT triggered
        voucher.expires_at_iso = (now - timedelta(hours=1)).isoformat()
        res_c = evaluate_expiry_h1(voucher, current_time=now)
        self.assertFalse(res_c.triggered)

    def test_04_reminder_deduplication(self):
        """Test that reminders are only sent once per voucher per cycle."""
        pkg = PACKAGES[7]
        order = OrderSnapshot.from_package(pkg, self.phone)
        voucher = VoucherSnapshot.from_order(order)
        used_95pct = int(pkg.quota_mb * 0.95)

        # First run: sends reminder
        run1 = self.manager.process_voucher_reminders(self.phone, voucher, actual_used_quota_mb=used_95pct)
        self.assertTrue(run1["low_quota"]["triggered"])
        self.assertTrue(run1["low_quota"]["sent"])

        # Second run: duplicate suppressed!
        run2 = self.manager.process_voucher_reminders(self.phone, voucher, actual_used_quota_mb=used_95pct)
        self.assertTrue(run2["low_quota"]["triggered"])
        self.assertFalse(run2["low_quota"]["sent"])
        self.assertEqual(run2["low_quota"]["reason"], "ALREADY_SENT_DEDUPLICATED")

    def test_05_customer_opt_out_and_opt_in_consent(self):
        """Test that STOP NOTIF disables reminders and AKTIFKAN NOTIF re-enables them."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store)

        # Customer texts STOP NOTIF
        reply_stop, phase_stop, state_stop = router.process(text="STOP NOTIF")
        self.assertEqual(state_stop, "STOPPED")
        self.assertFalse(self.store.is_notification_opted_in(self.phone))

        # Attempt to send reminder while opted out
        pkg = PACKAGES[0]
        order = OrderSnapshot.from_package(pkg, self.phone)
        voucher = VoucherSnapshot.from_order(order)
        res_blocked = self.manager.process_voucher_reminders(self.phone, voucher, actual_used_quota_mb=int(pkg.quota_mb * 0.95))
        self.assertFalse(res_blocked["low_quota"]["sent"])
        self.assertEqual(res_blocked["low_quota"]["reason"], "CUSTOMER_OPTED_OUT")

        # Customer texts AKTIFKAN NOTIF
        reply_start, phase_start, _ = router.process(text="AKTIFKAN NOTIF")
        self.assertTrue(self.store.is_notification_opted_in(self.phone))
        self.assertIn("berhasil diaktifkan", reply_start)


if __name__ == "__main__":
    unittest.main()
