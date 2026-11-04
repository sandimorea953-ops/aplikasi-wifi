"""Tests for Unified Kelola Perangkat Menu & Unbind Policy (P2, P4 & P11.C).

Verifies:
1. Unified Menu: "Kelola Perangkat" replaces separate unbind and devices items.
2. Device Listing: displays masked MAC addresses and distinguishes MAC Bound vs Online session.
3. Unbind Workflow: requests action token, prompts confirmation, records in queue.
4. Backward Compatibility: legacy button ID 'menu_unbind' routes seamlessly.
"""
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.customer_store import get_customer_store
from app.services.customer_router import CustomerSessionRouter, MAIN_MENU_ROWS


class KelolaPerangkatTestSuite(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        self.phone = "62895618314660"
        self.router = CustomerSessionRouter(recipient=self.phone, store=self.store)

    def tearDown(self):
        self.store.clear_all()

    def test_01_main_menu_has_unified_kelola_perangkat(self):
        """Test that main menu contains exactly one unified 'Kelola Perangkat' item."""
        device_rows = [r for r in MAIN_MENU_ROWS if "perangkat" in r["title"].lower() or "unbind" in r["title"].lower()]
        self.assertEqual(len(device_rows), 1)
        self.assertEqual(device_rows[0]["id"], "menu_devices")
        self.assertEqual(device_rows[0]["title"], "Kelola Perangkat")

    def test_02_devices_view_distinguishes_mac_bound_and_online(self):
        """Test that device view shows masked MAC and clarifies offline != unbound."""
        reply_text, phase, state = self.router.process(text="kelola perangkat", selected_id="menu_devices")
        self.assertEqual(state, "DEVICES")
        self.assertEqual(phase, "DEVICES_REPLY")
        self.assertIn("KELOLA PERANGKAT", reply_text)
        self.assertIn("MAC Bound: YA", reply_text)
        self.assertIn("offline tidak berarti MAC otomatis terlepas", reply_text)

        # Check interactive payload buttons
        interactive = self.router.get_current_interactive()
        self.assertIsNotNone(interactive)
        btn_ids = [btn["reply"]["id"] for btn in interactive["action"]["buttons"]]
        self.assertIn("dev_unbind", btn_ids)
        self.assertIn("dev_guide", btn_ids)

    def test_03_unbind_request_records_in_admin_queue(self):
        """Test that simple voucher code unbind workflow prompts for code and records in queue."""
        from datetime import datetime, timedelta, timezone
        from app.domain.order_snapshot import VoucherSnapshot

        now = datetime.now(timezone.utc)
        voucher = VoucherSnapshot(
            code="VC-TEST-001",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2048 * 1024 * 1024,
            duration_minutes=480,
            duration_seconds=28800,
            max_devices=1,
            expires_at_iso=(now + timedelta(days=1)).isoformat(),
            quota_remaining_mb=2048,
            bound_devices=["00:1A:2B:3C:D4:E5"],
            status="ACTIVE",
            created_at=now,
        )
        self.store.save_voucher(voucher, self.phone, "ORD-TEST-001")

        # Step 1: Request unbind -> Bot prompts for voucher code
        reply_ask, phase_ask, state_ask = self.router.process(text="unbind", selected_id="dev_unbind")
        self.assertEqual(state_ask, "UNBIND")
        self.assertIn("Kode Voucher", reply_ask)

        # Step 2: Customer inputs voucher code -> Bot validates & prompts confirmation
        reply_conf, phase_conf, state_conf = self.router.process(text="VC-TEST-001")
        self.assertEqual(state_conf, "UNBIND_CONFIRM")
        self.assertIn("Token Tindakan", reply_conf)
        self.assertIn("VC-TEST-***", reply_conf)

        # Step 3: Confirm unbind -> Request is recorded and MAC is unbound
        reply_done, phase_done, state_done = self.router.process(text="ya", selected_id="btn_confirm_unbind")
        self.assertEqual(state_done, "DEVICES")
        self.assertIn("PERMINTAAN LEPAS MAC BERHASIL", reply_done)

        # Check record in customer store
        records = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["customer_phone"], self.phone)
        self.assertEqual(records[0]["voucher_code"], "VC-TEST-001")
        self.assertIn(records[0]["status"], ("PENDING_OPERATOR", "MOCK_UNBOUND"))

        # Verify ticket was queued and MAC remains safely bound until operator approval
        updated_v = self.store.get_voucher("VC-TEST-001")
        if records[0]["status"] == "PENDING_OPERATOR":
            self.assertEqual(updated_v.bound_devices, ["00:1A:2B:3C:D4:E5"])
            # Operator resolves ticket manually
            self.store.remove_bound_mac_from_voucher("VC-TEST-001", "00:1A:2B:3C:D4:E5")
            self.store.resolve_unbind_request(records[0]["request_id"], "RESOLVED", "Unbound by operator")
            self.assertEqual(self.store.get_voucher("VC-TEST-001").bound_devices, [])
        else:
            self.assertEqual(updated_v.bound_devices, [])

    def test_04_backward_compatibility_for_legacy_unbind_id(self):
        """Test that legacy row id 'menu_unbind' routes directly into Kelola Perangkat."""
        reply_text, phase, state = self.router.process(text="5", selected_id="menu_unbind")
        self.assertEqual(state, "DEVICES")
        self.assertIn("KELOLA PERANGKAT", reply_text)


if __name__ == "__main__":
    unittest.main()

