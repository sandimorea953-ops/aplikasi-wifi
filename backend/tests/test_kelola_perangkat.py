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
        """Test that unbind request is recorded in durable queue."""
        # Open unbind confirmation
        reply_unbind, phase_unbind, state_unbind = self.router.process(text="unbind", selected_id="dev_unbind")
        self.assertEqual(state_unbind, "UNBIND")
        self.assertIn("Token Tindakan", reply_unbind)

        # Confirm unbind
        reply_conf, phase_conf, state_conf = self.router.process(text="ya", selected_id="btn_confirm_unbind")
        self.assertEqual(state_conf, "DEVICES")
        self.assertIn("PERMINTAAN LEPAS MAC BERHASIL", reply_conf)

        # Check that record exists in customer store
        records = self.store.get_unbind_requests(self.phone)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["customer_phone"], self.phone)
        self.assertEqual(records[0]["status"], "MOCK_UNBOUND")

    def test_04_backward_compatibility_for_legacy_unbind_id(self):
        """Test that legacy row id 'menu_unbind' routes directly into Kelola Perangkat."""
        reply_text, phase, state = self.router.process(text="5", selected_id="menu_unbind")
        self.assertEqual(state, "DEVICES")
        self.assertIn("KELOLA PERANGKAT", reply_text)


if __name__ == "__main__":
    unittest.main()

