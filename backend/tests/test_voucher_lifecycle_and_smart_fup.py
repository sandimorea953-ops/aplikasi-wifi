"""Unit tests for VoucherLifecycle and SmartFupService."""
from datetime import datetime, timedelta, timezone
import unittest

from app.domain.voucher_lifecycle import (
    VoucherLifecycleState,
    VALID_TRANSITIONS,
    can_transition,
    validate_transition,
    is_usable_state,
    is_terminal_state,
    map_provider_status_to_lifecycle,
    VoucherLifecycleRecord,
)
from app.services.smart_fup import SmartFupService, SmartFupStatus


class VoucherLifecycleTests(unittest.TestCase):
    def test_canonical_states_exist(self):
        expected_states = {
            "AVAILABLE", "RESERVED", "ISSUING", "ISSUED", "ACTIVE",
            "FUP_ACTIVE", "EXHAUSTED", "EXPIRED", "REVOKED", "FAILED", "UNKNOWN"
        }
        actual_states = {s.value for s in VoucherLifecycleState}
        self.assertEqual(actual_states, expected_states)

    def test_valid_transitions(self):
        # AVAILABLE -> RESERVED
        self.assertTrue(can_transition(VoucherLifecycleState.AVAILABLE, VoucherLifecycleState.RESERVED))
        # RESERVED -> ISSUING
        self.assertTrue(can_transition(VoucherLifecycleState.RESERVED, VoucherLifecycleState.ISSUING))
        # ISSUING -> ISSUED
        self.assertTrue(can_transition(VoucherLifecycleState.ISSUING, VoucherLifecycleState.ISSUED))
        # ISSUED -> ACTIVE
        self.assertTrue(can_transition(VoucherLifecycleState.ISSUED, VoucherLifecycleState.ACTIVE))
        # ACTIVE -> FUP_ACTIVE
        self.assertTrue(can_transition(VoucherLifecycleState.ACTIVE, VoucherLifecycleState.FUP_ACTIVE))
        # FUP_ACTIVE -> EXHAUSTED
        self.assertTrue(can_transition(VoucherLifecycleState.FUP_ACTIVE, VoucherLifecycleState.EXHAUSTED))
        # EXHAUSTED -> EXPIRED
        self.assertTrue(can_transition(VoucherLifecycleState.EXHAUSTED, VoucherLifecycleState.EXPIRED))

    def test_invalid_transitions_raise(self):
        # EXPIRED cannot go directly to AVAILABLE
        self.assertFalse(can_transition(VoucherLifecycleState.EXPIRED, VoucherLifecycleState.AVAILABLE))
        with self.assertRaises(ValueError):
            validate_transition(VoucherLifecycleState.EXPIRED, VoucherLifecycleState.AVAILABLE)

        # AVAILABLE cannot jump directly to ACTIVE without reservation/issuing
        self.assertFalse(can_transition(VoucherLifecycleState.AVAILABLE, VoucherLifecycleState.ACTIVE))

    def test_usable_and_terminal_states(self):
        self.assertTrue(is_usable_state(VoucherLifecycleState.ACTIVE))
        self.assertTrue(is_usable_state(VoucherLifecycleState.FUP_ACTIVE))
        self.assertTrue(is_usable_state(VoucherLifecycleState.ISSUED))
        self.assertFalse(is_usable_state(VoucherLifecycleState.EXPIRED))
        self.assertFalse(is_usable_state(VoucherLifecycleState.RESERVED))

        self.assertTrue(is_terminal_state(VoucherLifecycleState.EXPIRED))
        self.assertTrue(is_terminal_state(VoucherLifecycleState.REVOKED))
        self.assertFalse(is_terminal_state(VoucherLifecycleState.ACTIVE))

    def test_provider_status_mapping(self):
        # In use / online
        self.assertEqual(map_provider_status_to_lifecycle("ONLINE"), VoucherLifecycleState.ACTIVE)
        # Expired flag overrides
        self.assertEqual(map_provider_status_to_lifecycle("ONLINE", is_expired=True), VoucherLifecycleState.EXPIRED)
        # FUP throttled
        self.assertEqual(map_provider_status_to_lifecycle("ONLINE", is_throttled=True), VoucherLifecycleState.FUP_ACTIVE)
        # Quota zero
        self.assertEqual(map_provider_status_to_lifecycle("ONLINE", remaining_quota_mb=0), VoucherLifecycleState.EXHAUSTED)
        # Unrecognized string maps to UNKNOWN
        self.assertEqual(map_provider_status_to_lifecycle("SOME_UNKNOWN_VENDOR_CODE"), VoucherLifecycleState.UNKNOWN)

    def test_lifecycle_record_audit_trail(self):
        record = VoucherLifecycleRecord(
            voucher_code="VC-TEST-001",
            order_id="ORD-001",
            customer_phone="628123456789",
            current_state=VoucherLifecycleState.AVAILABLE,
        )
        record.transition_to(VoucherLifecycleState.RESERVED, reason="Order created")
        self.assertEqual(record.current_state, VoucherLifecycleState.RESERVED)
        self.assertEqual(len(record.audit_trail), 1)
        self.assertEqual(record.audit_trail[0]["from_state"], "AVAILABLE")
        self.assertEqual(record.audit_trail[0]["to_state"], "RESERVED")


class SmartFupServiceTests(unittest.TestCase):
    def setUp(self):
        self.service = SmartFupService(default_fup_speed_kbps=512)

    def test_normal_status_when_main_quota_remains(self):
        report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=81920,
            consumed_quota_mb=20480,  # 20 GB used, 60 GB left
        )
        self.assertEqual(report.status, SmartFupStatus.NORMAL)
        self.assertEqual(report.remaining_main_quota_mb, 61440)
        self.assertFalse(report.is_throttled)
        self.assertIn("Kecepatan Normal", report.display_title)

    def test_fup_active_when_main_exhausted_and_additional_quota_available(self):
        report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=81920,
            consumed_quota_mb=81920,  # main exhausted
            additional_fup_quota_mb=5120,  # 5 GB bonus
            consumed_fup_quota_mb=1024,   # 1 GB used of bonus
            user_group_policy_fup_enabled=True,
        )
        self.assertEqual(report.status, SmartFupStatus.FUP_ACTIVE)
        self.assertTrue(report.is_throttled)
        self.assertEqual(report.throttled_speed_kbps, 512)
        self.assertEqual(report.remaining_fup_quota_mb, 4096)
        self.assertIn("FUP Aktif", report.display_title)

    def test_quota_exhausted_when_all_quotas_consumed(self):
        report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=81920,
            consumed_quota_mb=81920,
            additional_fup_quota_mb=5120,
            consumed_fup_quota_mb=5120,  # FUP also fully consumed
            user_group_policy_fup_enabled=True,
        )
        self.assertEqual(report.status, SmartFupStatus.QUOTA_EXHAUSTED)
        self.assertTrue(report.is_throttled)
        self.assertEqual(report.remaining_main_quota_mb, 0)
        self.assertEqual(report.remaining_fup_quota_mb, 0)

    def test_expired_overrides_remaining_quota(self):
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=81920,
            consumed_quota_mb=1024,
            expires_at_iso=past,
        )
        self.assertEqual(report.status, SmartFupStatus.EXPIRED)
        self.assertEqual(report.remaining_seconds, 0)

    def test_telemetry_unavailable_returns_unknown(self):
        report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=81920,
            consumed_quota_mb=0,
            provider_telemetry_available=False,
        )
        self.assertEqual(report.status, SmartFupStatus.UNKNOWN)
        self.assertFalse(report.fup_policy_verifiable)

    def test_reminder_evaluation(self):
        # 1. Low quota (10% left)
        low_report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=10000,
            consumed_quota_mb=9000,
        )
        events = self.service.evaluate_reminder_events(low_report, warn_at_percent=0.20)
        self.assertIn("QUOTA_LOW_WARNING", events)

        # 2. Expiry approaching (3 hours left)
        future = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
        exp_report = self.service.evaluate(
            package_code="30HARI_80GB",
            total_quota_mb=10000,
            consumed_quota_mb=1000,
            expires_at_iso=future,
        )
        events = self.service.evaluate_reminder_events(exp_report, warn_at_hours_remaining=6.0)
        self.assertIn("EXPIRY_APPROACHING_WARNING", events)


if __name__ == "__main__":
    unittest.main()
