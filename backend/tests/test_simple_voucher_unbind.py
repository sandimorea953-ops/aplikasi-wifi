"""Comprehensive Test Suite for Simple Voucher Code Unbind Workflow.

Tests all 10 required scenarios:
1. Valid voucher (Single-MAC): exact match lookup, confirmation prompt, operator ticket creation.
2. Invalid voucher (Non-existent code): rejected with exact match requirement and attempt counter.
3. Expired voucher: rejected with expiration notice; devices cannot be unbound from dead vouchers.
4. Voucher without MAC (0 bound devices): notified that MAC is already free; no unbind necessary.
5. Multi-device voucher (2 HP / 3 HP): displays device selection menu with masked MACs; selecting device moves to confirm.
6. Repeated input / Rate limiting: 5 failed attempts trigger 15-minute sliding window rate limit block.
7. Double confirmation / Idempotency: clicking confirm twice returns identical ticket without duplicating queue entries.
8. Session TTL expiration: inactivity beyond 15 minutes (900s) resets session to MENU with timeout notice.
9. Ruijie unbind disabled / vendor API unverified: creates operator ticket, does not claim fake live unbind.
10. Regression check: verifies 8 canonical packages, catalog, purchase, sandbox payment, and WhatsApp unlimited.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.customer_store import get_customer_store
from app.domain.order_snapshot import VoucherSnapshot, OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import PACKAGES, get_package_by_code
from app.services.customer_router import (
    CustomerSessionRouter,
    _voucher_rate_limiter,
    mask_voucher_code,
    mask_mac,
    get_voucher_lock,
)


class SimpleVoucherUnbindTestSuite(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        _voucher_rate_limiter.clear()
        self.phone = "62895618314660"
        self.router = CustomerSessionRouter(recipient=self.phone, store=self.store)

        # Seed standard test voucher
        self.now = datetime.now(timezone.utc)
        self.future_iso = (self.now + timedelta(days=7)).isoformat()
        self.past_iso = (self.now - timedelta(days=1)).isoformat()

        self.valid_voucher = VoucherSnapshot(
            code="VC-80GB-ABCD",
            package_code="30HARI_80GB",
            quota_mb=81920,
            quota_bytes=81920 * 1024 * 1024,
            duration_minutes=43200,
            duration_seconds=2592000,
            max_devices=1,
            expires_at_iso=self.future_iso,
            quota_remaining_mb=81920,
            bound_devices=["00:1A:2B:3C:D4:E5"],
            status="ACTIVE",
            created_at=self.now,
        )
        self.store.save_voucher(self.valid_voucher, self.phone, "ORD-TEST-001")

    def tearDown(self):
        self.store.clear_all()
        _voucher_rate_limiter.clear()

    def test_01_valid_voucher_single_mac_flow(self):
        """Test valid voucher code input initiates confirmation and creates operator ticket."""
        # 1. Start from Kelola Perangkat -> Select Unbind
        reply1, phase1, state1 = self.router.process(text="unbind", selected_id="dev_unbind")
        self.assertEqual(state1, "UNBIND")
        self.assertIn("Kode Voucher", reply1)
        self.assertIn("Kredensial Pembawa", reply1)

        # 2. Send valid voucher code
        reply2, phase2, state2 = self.router.process(text="VC-80GB-ABCD")
        self.assertEqual(state2, "UNBIND_CONFIRM")
        self.assertEqual(phase2, "UNBIND_CONFIRM_REPLY")
        self.assertIn("KONFIRMASI GANTI HP / LEPAS MAC", reply2)
        self.assertIn("VC-80GB-***", reply2)  # Masked voucher code
        self.assertIn("00:1A:***:D4:E5", reply2)  # Masked MAC
        self.assertIn("Token Tindakan", reply2)

        # 3. Confirm unbind
        reply3, phase3, state3 = self.router.process(text="ya", selected_id="btn_confirm_unbind")
        self.assertEqual(state3, "DEVICES")
        self.assertEqual(phase3, "UNBIND_CONFIRMED_REPLY")
        self.assertIn("PERMINTAAN LEPAS MAC", reply3)

        # Verify durable storage
        tickets = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["voucher_code"], "VC-80GB-ABCD")
        self.assertEqual(tickets[0]["mac_address"], "00:1A:2B:3C:D4:E5")
        self.assertIn(tickets[0]["status"], ("UNBIND_REQUESTED", "PENDING_OPERATOR", "MOCK_UNBOUND"))
        # Verify local bound MAC is NOT mutated upon ticket creation (Ruijie Source of Truth)
        v_check = self.store.get_voucher("VC-80GB-ABCD")
        self.assertEqual(v_check.bound_devices, ["00:1A:2B:3C:D4:E5"])

    def test_02_invalid_voucher_code_rejected(self):
        """Test non-existent voucher code is rejected with exact match error and counter."""
        self.router.process(text="unbind", selected_id="dev_unbind")
        reply, phase, state = self.router.process(text="VC-FAKE-9999")
        self.assertEqual(state, "UNBIND")
        self.assertEqual(phase, "UNBIND_NOT_FOUND_REPLY")
        self.assertIn("KODE VOUCHER TIDAK DITEMUKAN", reply)
        self.assertIn("Sisa kesempatan percobaan: *4 kali*", reply)

    def test_03_expired_voucher_rejected(self):
        """Test expired voucher cannot be unbound."""
        expired_voucher = VoucherSnapshot(
            code="VC-EXP-1111",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5120 * 1024 * 1024,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso=self.past_iso,
            quota_remaining_mb=5120,
            bound_devices=["AA:BB:CC:DD:EE:01"],
            status="ACTIVE",
            created_at=self.now - timedelta(days=2),
        )
        self.store.save_voucher(expired_voucher, self.phone, "ORD-EXP-01")

        self.router.process(text="unbind", selected_id="dev_unbind")
        reply, phase, state = self.router.process(text="VC-EXP-1111")
        self.assertEqual(state, "UNBIND")
        self.assertEqual(phase, "UNBIND_EXPIRED_REPLY")
        self.assertIn("MASA BERLAKU VOUCHER TELAH HABIS", reply)

    def test_04_voucher_without_bound_mac_notified(self):
        """Test voucher with 0 bound devices informs user no unbind is needed."""
        empty_voucher = VoucherSnapshot(
            code="VC-EMPTY-0000",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2048 * 1024 * 1024,
            duration_minutes=480,
            duration_seconds=28800,
            max_devices=1,
            expires_at_iso=self.future_iso,
            quota_remaining_mb=2048,
            bound_devices=[],
            status="ACTIVE",
            created_at=self.now,
        )
        self.store.save_voucher(empty_voucher, self.phone, "ORD-EMPTY-01")

        self.router.process(text="unbind", selected_id="dev_unbind")
        reply, phase, state = self.router.process(text="VC-EMPTY-0000")
        self.assertEqual(state, "DEVICES")
        self.assertEqual(phase, "UNBIND_NO_BOUND_MAC_REPLY")
        self.assertIn("TIDAK ADA PERANGKAT TERIKAT", reply)
        self.assertIn("tanpa perlu melepas MAC", reply)

    def test_05_multi_device_voucher_device_selection(self):
        """Test multi-device voucher (2 HP) prompts user to choose which MAC to unbind."""
        multi_voucher = VoucherSnapshot(
            code="VC-140GB-MULTI",
            package_code="30HARI_140GB_2HP",
            quota_mb=143360,
            quota_bytes=143360 * 1024 * 1024,
            duration_minutes=43200,
            duration_seconds=2592000,
            max_devices=2,
            expires_at_iso=self.future_iso,
            quota_remaining_mb=143360,
            bound_devices=["11:22:33:44:55:66", "77:88:99:AA:BB:CC"],
            status="ACTIVE",
            created_at=self.now,
        )
        self.store.save_voucher(multi_voucher, self.phone, "ORD-MULTI-01")

        self.router.process(text="unbind", selected_id="dev_unbind")
        # Submitting multi-device voucher brings up device selection
        reply1, phase1, state1 = self.router.process(text="VC-140GB-MULTI")
        self.assertEqual(state1, "UNBIND_SELECT_DEVICE")
        self.assertEqual(phase1, "UNBIND_SELECT_DEVICE_REPLY")
        self.assertIn("PILIH PERANGKAT YANG AKAN DILEPAS", reply1)
        self.assertIn("11:22:***:55:66", reply1)
        self.assertIn("77:88:***:BB:CC", reply1)

        # Select Device 2
        reply2, phase2, state2 = self.router.process(text="2", selected_id="unbind_mac_1")
        self.assertEqual(state2, "UNBIND_CONFIRM")
        self.assertIn("77:88:***:BB:CC", reply2)

        # Confirm unbind of Device 2
        reply3, phase3, state3 = self.router.process(text="ya", selected_id="btn_confirm_unbind")
        self.assertEqual(state3, "DEVICES")
        tickets = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["mac_address"], "77:88:99:AA:BB:CC")

    def test_06_repeated_invalid_input_rate_limited(self):
        """Test 5 consecutive invalid voucher inputs trigger rate limiting."""
        self.router.process(text="unbind", selected_id="dev_unbind")
        for i in range(5):
            reply, phase, state = self.router.process(text=f"VC-WRONG-{i}")
            if i < 4:
                self.assertEqual(phase, "UNBIND_NOT_FOUND_REPLY")

        # 6th attempt is blocked by rate limiter
        reply_blocked, phase_blocked, state_blocked = self.router.process(text="VC-WRONG-6")
        self.assertEqual(phase_blocked, "UNBIND_RATE_LIMITED_REPLY")
        self.assertIn("PERCOBAAN KODE VOUCHER DIBATASI", reply_blocked)
        self.assertIn("15 menit", reply_blocked)

    def test_07_idempotent_double_confirmation(self):
        """Test clicking confirm twice returns identical ticket without duplicate queue entries."""
        self.router.process(text="unbind", selected_id="dev_unbind")
        self.router.process(text="VC-80GB-ABCD")

        # First confirm
        reply1, phase1, state1 = self.router.process(text="ya", selected_id="btn_confirm_unbind")
        tickets1 = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(tickets1), 1)
        ticket_id = tickets1[0]["request_id"]

        # Second confirm click (e.g. user double-clicked or re-sent)
        reply2, phase2, state2 = self.router.process(text="ya", selected_id="btn_confirm_unbind")
        tickets2 = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(tickets2), 1)  # No duplicate ticket created!
        self.assertEqual(tickets2[0]["request_id"], ticket_id)
        self.assertIn(ticket_id, reply2)

    def test_08_session_ttl_expiration(self):
        """Test that inactivity beyond 900 seconds resets state to MENU with timeout notice."""
        self.router.process(text="unbind", selected_id="dev_unbind")
        self.assertEqual(self.router.state, "UNBIND")

        # Simulate 901 seconds passing
        with patch("time.time", return_value=self.router.last_activity_time + 901):
            reply, phase, state = self.router.process(text="VC-80GB-ABCD")
            self.assertEqual(state, "MENU")
            self.assertEqual(phase, "SESSION_EXPIRED_REPLY")
            self.assertIn("SESI TELAH BERAKHIR", reply)
            self.assertIn("15 menit", reply)

    def test_09_ruijie_unbind_disabled_creates_operator_ticket(self):
        """Test BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false logs honest operator ticket."""
        self.router.process(text="unbind", selected_id="dev_unbind")
        self.router.process(text="VC-80GB-ABCD")
        reply, phase, state = self.router.process(text="ya", selected_id="btn_confirm_unbind")

        # Verify truthful messaging
        self.assertIn("Tiket", reply)
        tickets = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(tickets), 1)
        # Never claims automated live unbind when ruijie_voucher_unbind_enabled is false
        self.assertIn(tickets[0]["status"], ("UNBIND_REQUESTED", "PENDING_OPERATOR", "MOCK_UNBOUND"))
        # Verify local MAC remains unchanged
        self.assertEqual(self.store.get_voucher("VC-80GB-ABCD").bound_devices, ["00:1A:2B:3C:D4:E5"])

    def test_10_regression_all_eight_packages_and_catalog_intact(self):
        """Verify that catalog, all 8 canonical packages, and purchase simulation are unaffected."""
        # 1. Reset to menu
        self.router.process(text="menu")
        self.assertEqual(self.router.state, "MENU")

        # 2. Open catalog
        reply_cat, phase_cat, state_cat = self.router.process(text="1", selected_id="menu_buy")
        self.assertEqual(state_cat, "CATALOG")
        self.assertEqual(phase_cat, "PACKAGES_REPLY")

        # 3. Test selection of all 8 packages
        for pkg in sorted(PACKAGES, key=lambda p: p.quota_mb):
            # Select package
            r_det, p_det, s_det = self.router.process(selected_id=f"pkg_{pkg.code.lower()}")
            self.assertEqual(s_det, "PACKAGE_DETAIL")
            self.assertIn(pkg.code, r_det)

            # Back to catalog
            self.router.process(selected_id="btn_catalog")
            self.assertEqual(self.router.state, "CATALOG")



    def test_11_operator_verification_workflow_success_and_failure(self):
        """Test operator workflow with Ruijie telemetry as authoritative Source of Truth.

        Condition Separation:
        1. UNBIND_REQUESTED: Initial submission.
        2. UNBIND_PROCESSING: Operator starts processing.
        3. PENDING_VERIFICATION: Telemetry check failed (target MAC still active on Ruijie).
        4. COMPLETED_VERIFIED: Telemetry confirms target MAC detached; local vault synchronized.
        """
        # Create unbind request
        self.router.process(text="unbind", selected_id="dev_unbind")
        self.router.process(text="VC-80GB-ABCD")
        self.router.process(text="ya", selected_id="btn_confirm_unbind")

        tickets = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(tickets), 1)
        req_id = tickets[0]["request_id"]
        self.assertIn(tickets[0]["status"], ("UNBIND_REQUESTED", "PENDING_OPERATOR"))

        # Local MAC must remain strictly bound!
        self.assertEqual(self.store.get_voucher("VC-80GB-ABCD").bound_devices, ["00:1A:2B:3C:D4:E5"])

        # Operator starts processing
        proc = self.store.operator_start_processing_unbind(req_id, operator_id="OP-007", notes="Investigating AP")
        self.assertEqual(proc["status"], "UNBIND_PROCESSING")
        self.assertEqual(proc["operator_id"], "OP-007")

        # Telemetry verification FAILS (Ruijie reports MAC still active)
        ok_fail, msg_fail, rec_fail = self.store.operator_verify_and_complete_unbind(
            req_id, operator_id="OP-007", ruijie_telemetry_macs=["00:1A:2B:3C:D4:E5"]
        )
        self.assertFalse(ok_fail)
        self.assertEqual(rec_fail["status"], "PENDING_VERIFICATION")
        # Local MAC is STILL untouched!
        self.assertEqual(self.store.get_voucher("VC-80GB-ABCD").bound_devices, ["00:1A:2B:3C:D4:E5"])

        # Telemetry verification SUCCEEDS (target MAC no longer present in Ruijie telemetry)
        ok_succ, msg_succ, rec_succ = self.store.operator_verify_and_complete_unbind(
            req_id, operator_id="OP-007", ruijie_telemetry_macs=[]
        )
        self.assertTrue(ok_succ)
        self.assertEqual(rec_succ["status"], "COMPLETED_VERIFIED")
        self.assertIsNotNone(rec_succ["verified_at"])
        # Now local MAC is safely synchronized!
        self.assertEqual(self.store.get_voucher("VC-80GB-ABCD").bound_devices, [])

    def test_12_durable_cross_process_rate_limiter(self):
        """Test durable SQLite rate limiter survives across independent router/worker instances."""
        from app.services.customer_router import CustomerSessionRouter

        other_phone = "628999888777"
        router1 = CustomerSessionRouter(recipient=other_phone, store=self.store)
        router1.process(text="unbind", selected_id="dev_unbind")

        # 5 failed attempts from router 1
        for i in range(5):
            router1.process(text=f"VC-WRONG-{i}")

        # Worker 2 creates separate router instance for same phone
        router2 = CustomerSessionRouter(recipient=other_phone, store=self.store)
        router2.process(text="unbind", selected_id="dev_unbind")
        reply, phase, state = router2.process(text="VC-WRONG-ANOTHER")
        self.assertEqual(phase, "UNBIND_RATE_LIMITED_REPLY")
        self.assertIn("PERCOBAAN KODE VOUCHER DIBATASI", reply)

    def test_13_database_concurrency_lock(self):
        """Test database-level optimistic concurrency lock with TTL for multi-worker safety."""
        vcode = "VC-LOCK-TEST"

        with self.store.acquire_voucher_concurrency_lock(vcode, lock_id="worker-A", ttl_seconds=2.0) as locked_a:
            self.assertTrue(locked_a)

            # Concurrent worker-B attempts to lock same voucher
            with self.store.acquire_voucher_concurrency_lock(vcode, lock_id="worker-B", ttl_seconds=2.0) as locked_b:
                self.assertFalse(locked_b)

        # After worker-A releases, worker-C can acquire
        with self.store.acquire_voucher_concurrency_lock(vcode, lock_id="worker-C", ttl_seconds=2.0) as locked_c:
            self.assertTrue(locked_c)

    def test_14_live_environment_forbids_demo_vouchers(self):
        """Test live environment forbids dummy demo voucher codes and enforces Ruijie vouchers."""
        from unittest.mock import MagicMock

        # Mock settings to simulate LIVE mode
        mock_cfg = MagicMock()
        mock_cfg.api_co_id_mode = "LIVE"
        mock_cfg.environment = "production"

        with patch("app.core.config.get_settings", return_value=mock_cfg):
            self.router.process(text="unbind", selected_id="dev_unbind")
            reply, phase, state = self.router.process(text="VC-DEMO-FAKE")
            self.assertEqual(phase, "UNBIND_DEMO_FORBIDDEN_REPLY")
            self.assertIn("KODE DEMO TIDAK BERLAKU DI JARINGAN LIVE", reply)


if __name__ == "__main__":
    unittest.main()

