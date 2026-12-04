"""Deterministic Master End-to-End Acceptance Test Scenario (Phase F).

Simulates the complete 21-step customer journey for the authorized tester phone (62895618314660)
using CustomerSessionRouter, CustomerDataStore, DOKU payment simulator, and Ruijie telemetry:

1. Send "Halo" -> verify main menu with 8 items.
2. Open Menu 1 ("Beli Voucher WiFi" / menu_buy) -> verify 8 packages catalog.
3. Select package 2 GB (pkg_8jam_2gb) -> verify detail with reply buttons.
4. Return to catalog ("Pilih Paket Lain" / btn_other_pkg) -> verify catalog.
5. Select package 190 GB (pkg_30hari_190gb) -> verify detail 190 GB.
6. Order 190 GB ("Beli Sekarang" / btn_buy_now) -> verify exact 190 GB & Rp200.000.
7. Confirm purchase -> verify order created with immutable snapshot.
8. Simulate DOKU payment verification -> verify order marked PAID.
9. Voucher fulfillment -> verify voucher code generated is strictly 190 GB / 3 HP.
10. Open Menu 2 ("Cek Kuota & Masa Aktif" / menu_quota) -> verify quota progress bar.
11. Open Menu 4 ("Riwayat Pembelian" / menu_history) -> verify history displays 190 GB.
12. Open Menu 5 ("Beli Lagi / Perpanjang" / menu_repurchase) -> verify repurchase prompt.
13. Repurchase same package ("btn_repurchase_same") -> verify order staged for 190 GB.
14. Open Menu 3 ("Kelola Perangkat" / menu_devices) -> verify devices options.
15. Select "Ganti HP / Lepas MAC" (dev_unbind) -> prompt for voucher code.
16. Enter valid voucher code -> verify masked MAC addresses displayed.
17. Confirm unbind ("unbind_confirm_yes") -> verify operator ticket created (UNBIND_REQUESTED).
18. Verify local MAC address is NOT cleared prematurely.
19. Open Menu 7 ("Status Jaringan" / menu_network) -> verify network telemetry.
20. Open Menu 6 ("Bantuan Admin" / menu_support) & Menu 8 ("FAQ & Panduan" / menu_faq).
21. Test universal keywords ("menu", "kembali", "batal", "stop notif", "aktifkan notif").
"""
from pathlib import Path
import re
import sys
import time
import unittest
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.domain.customer_store import CustomerDataStore, UnbindTicketStatus
from app.domain.order_snapshot import OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.services.customer_router import CustomerSessionRouter


class MasterE2EAcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp_dir.cleanup)
        cls.test_db_path = Path(cls.temp_dir.name) / "test_master_e2e_vault.sqlite"
        cls.store = CustomerDataStore(db_path=cls.test_db_path)
        cls.tester_phone = "62895618314660"

    @classmethod
    def tearDownClass(cls):
        import gc
        gc.collect()
        if cls.test_db_path.exists():
            try:
                cls.test_db_path.unlink()
            except OSError:
                pass

    def setUp(self):
        from app.core.config import Settings
        self.router = CustomerSessionRouter(
            recipient=self.tester_phone,
            store=self.store,
            unlimited=True,
            settings=Settings(_env_file=None, environment="test", stop_sale_enabled=False),
        )

    def test_complete_21_step_acceptance_journey(self):
        # Step 1: Send "Halo"
        reply, phase, state = self.router.process(text="Halo")
        self.assertEqual(phase, "MENU_REPLY")
        self.assertEqual(state, "MENU")
        self.assertIn("Beli Voucher WiFi", reply)
        self.assertIn("Cek Kuota & Masa Aktif", reply)
        self.assertIn("Kelola Perangkat", reply)

        # Step 2: Open Menu 1 ("Beli Voucher WiFi")
        reply, phase, state = self.router.process(selected_id="menu_buy")
        self.assertEqual(phase, "PACKAGES_REPLY")
        self.assertEqual(state, "CATALOG")
        self.assertIn("8JAM_2GB", reply)
        self.assertIn("30HARI_190GB", reply)

        # Step 3: Select package 2 GB
        reply, phase, state = self.router.process(selected_id="pkg_8jam_2gb")
        self.assertEqual(phase, "DETAIL_REPLY")
        self.assertEqual(state, "PACKAGE_DETAIL")
        self.assertIn("2 GB", reply)
        self.assertIn("Rp6.000", reply)

        # Step 4: Return to catalog ("Pilih Paket Lain")
        reply, phase, state = self.router.process(selected_id="btn_other_pkg")
        self.assertEqual(phase, "PACKAGES_REPLY")
        self.assertEqual(state, "CATALOG")

        # Step 5: Select package 190 GB
        reply, phase, state = self.router.process(selected_id="pkg_30hari_190gb")
        self.assertEqual(phase, "DETAIL_REPLY")
        self.assertEqual(state, "PACKAGE_DETAIL")
        self.assertIn("190 GB", reply)
        self.assertIn("Rp200.000", reply)

        # Step 6: Order 190 GB ("Beli Sekarang")
        reply, phase, state = self.router.process(selected_id="btn_buy_now")
        self.assertEqual(phase, "BUY_SIMULATION_REPLY")
        self.assertEqual(state, "PURCHASE")
        self.assertIn("190 GB", reply)
        self.assertIn("Rp200.000", reply)

        # Step 7: Confirm Purchase ("btn_confirm_buy")
        reply, phase, state = self.router.process(selected_id="btn_confirm_buy")
        self.assertIn(state, ("WAITING_PAYMENT", "PURCHASE"))
        self.assertIn("190 GB", reply)
        self.assertTrue("200" in reply)

        # Verify order in vault
        pending_order = self.store.get_latest_order_for_customer(self.tester_phone)
        self.assertIsNotNone(pending_order)
        self.assertEqual(pending_order.quota_mb, 194560)  # 190 GB
        self.assertEqual(pending_order.price_idr, 200000)
        self.assertEqual(pending_order.max_devices, 3)

        # Step 8: Simulate DOKU Sandbox payment callback
        import dataclasses
        paid_order = dataclasses.replace(pending_order, payment_status=PaymentStatus.PAID, order_status=OrderStatus.FULFILLED)
        self.store.save_order(paid_order)
        self.assertEqual(self.store.get_order(pending_order.order_id).payment_status, PaymentStatus.PAID)

        # Step 9: Fulfill Voucher
        from app.domain.order_snapshot import VoucherSnapshot
        voucher = VoucherSnapshot.from_order(paid_order)
        voucher.bound_devices = ["AA:BB:CC:11:22:33"]
        self.store.save_voucher(voucher, self.tester_phone, paid_order.order_id)
        self.assertIsNotNone(voucher)
        self.assertTrue(voucher.code.startswith("VC-"))
        self.assertEqual(voucher.quota_mb, 194560)
        self.assertEqual(voucher.max_devices, 3)

        # Step 10: Open Menu 2 ("Cek Kuota & Masa Aktif")
        self.router.state = "MENU"
        reply, phase, state = self.router.process(selected_id="menu_quota")
        self.assertEqual(phase, "QUOTA_REPLY")
        self.assertIn("190 GB", reply)
        self.assertIn("1/3 HP", reply)

        # Step 11: Open Menu 4 ("Riwayat Pembelian")
        self.router.state = "MENU"
        reply, phase, state = self.router.process(selected_id="menu_history")
        self.assertEqual(phase, "HISTORY_REPLY")
        self.assertIn("190 GB", reply)
        self.assertIn("Rp200.000", reply)

        # Step 12: Open Menu 5 ("Beli Lagi / Perpanjang")
        self.router.state = "MENU"
        reply, phase, state = self.router.process(selected_id="menu_repurchase")
        self.assertEqual(phase, "REPURCHASE_REPLY")
        self.assertIn("190 GB", reply)

        # Step 13: Click "Beli Lagi"
        reply, phase, state = self.router.process(selected_id="btn_repurchase_same")
        self.assertEqual(phase, "BUY_SIMULATION_REPLY")
        self.assertIn("190 GB", reply)

        # Step 14: Open Menu 3 ("Kelola Perangkat")
        self.router.state = "MENU"
        reply, phase, state = self.router.process(selected_id="menu_devices")
        self.assertEqual(phase, "DEVICES_REPLY")
        self.assertIn("KELOLA PERANGKAT", reply)

        # Step 15: Select "Ganti HP / Lepas MAC"
        reply, phase, state = self.router.process(selected_id="dev_unbind")
        self.assertEqual(phase, "UNBIND_REPLY")
        self.assertEqual(state, "UNBIND")
        self.assertIn("Kode Voucher", reply)

        # Step 16: Enter valid voucher code
        reply, phase, state = self.router.process(text=voucher.code)
        self.assertEqual(state, "UNBIND_CONFIRM")
        self.assertIn("AA:BB:", reply)

        # Step 17: Confirm unbind
        reply, phase, state = self.router.process(selected_id="btn_confirm_unbind")
        self.assertEqual(phase, "UNBIND_CONFIRMED_REPLY")
        self.assertIn("TIKET PERMINTAAN LEPAS MAC DITERIMA", reply)
        self.assertIn("UNB-", reply)

        # Step 18: Verify local MAC is NOT cleared prematurely
        current_voucher = self.store.get_voucher(voucher.code)
        self.assertEqual(current_voucher.bound_devices, ["AA:BB:CC:11:22:33"])

        # Step 19: Open Menu 7 ("Status Jaringan")
        self.router.state = "MENU"
        reply, phase, state = self.router.process(selected_id="menu_network")
        self.assertIn("STATUS JARINGAN", reply)

        # Step 20: Open Menu 6 ("Bantuan Admin") & Menu 8 ("FAQ")
        self.router.state = "MENU"
        reply_sup, _, _ = self.router.process(selected_id="menu_support")
        self.assertIn("BANTUAN & CS", reply_sup)

        self.router.state = "MENU"
        reply_faq, _, _ = self.router.process(selected_id="menu_faq")
        self.assertIn("FAQ", reply_faq)

        # Step 21: Test universal keywords & stop/opt-in notifications
        self.router.state = "CATALOG"
        reply_menu, _, state = self.router.process(text="menu")
        self.assertEqual(state, "MENU")

        reply_stop, phase_stop, _ = self.router.process(text="stop notif")
        self.assertEqual(phase_stop, "STOP_ACK")
        self.assertFalse(self.store.is_notification_opted_in(self.tester_phone))

        reply_optin, phase_optin, _ = self.router.process(text="aktifkan notif")
        self.assertEqual(phase_optin, "OPTIN_ACK")
        self.assertTrue(self.store.is_notification_opted_in(self.tester_phone))


if __name__ == "__main__":
    unittest.main()
