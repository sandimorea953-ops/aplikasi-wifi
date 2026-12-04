"""Unit tests for BiConnect stateful conversation router and breadcrumb navigation."""
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from scripts.biconnect_uat import CustomerSessionRouter
from app.core.config import Settings
from app.domain.packages import PACKAGES


class TestBiconnectNavigation(unittest.TestCase):
    def setUp(self):
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)
        self.router = CustomerSessionRouter(recipient="62895618314660", max_outbound=60, settings=self._test_settings)

    def test_initial_state_is_menu(self):
        self.assertEqual(self.router.state, "MENU")

    def test_halo_to_catalog_to_package_5_not_unbind(self):
        """Bug regression test: Halo -> 1 (Catalog) -> 5 must open Package 5 (50GB), NOT unbind."""
        # 1. Start with Halo
        text, step, state = self.router.process("Halo")
        self.assertEqual(step, "MENU_REPLY")
        self.assertEqual(state, "MENU")
        self.assertIn("Menu Utama Layanan WiFi", text)

        # 2. Select 1 (Katalog Paket)
        text, step, state = self.router.process("1")
        self.assertEqual(step, "PACKAGES_REPLY")
        self.assertEqual(state, "CATALOG")
        self.assertIn("Katalog 8 Paket Internet", text)

        # 3. Select 5 (must be 50 GB package, NOT UNBIND!)
        text, step, state = self.router.process("5")
        self.assertEqual(step, "DETAIL_REPLY")
        self.assertEqual(state, "PACKAGE_DETAIL")
        self.assertEqual(self.router.last_selected_pkg.code, "14HARI_50GB")
        self.assertEqual(self.router.last_selected_pkg.price_idr, 65000)
        self.assertIn("14HARI_50GB", text)
        self.assertIn("50 GB", text)
        self.assertIn("Rp65.000", text)
        self.assertNotIn("PERMINTAAN UNBIND MAC", text)

    def test_kembali_and_menu_navigation(self):
        """Verify breadcrumb navigation: Kembali goes back one step, Menu resets."""
        self.router.process("Halo")
        self.router.process("1")  # -> CATALOG
        self.assertEqual(self.router.state, "CATALOG")

        self.router.process("5")  # -> PACKAGE_DETAIL (50GB)
        self.assertEqual(self.router.state, "PACKAGE_DETAIL")

        # Kembali from detail returns to CATALOG
        text, step, state = self.router.process("Kembali")
        self.assertEqual(step, "PACKAGES_REPLY")
        self.assertEqual(state, "CATALOG")

        # Kembali from CATALOG returns to MENU
        text, step, state = self.router.process("Kembali")
        self.assertEqual(step, "MENU_REPLY")
        self.assertEqual(state, "MENU")

        # 5 from MENU opens UNBIND
        text, step, state = self.router.process("unbind")
        self.assertEqual(step, "UNBIND_REPLY")
        self.assertEqual(state, "UNBIND")
        self.assertIn("PERMINTAAN LEPAS MAC", text)

        # Menu from anywhere resets to MENU
        text, step, state = self.router.process("Menu")
        self.assertEqual(step, "MENU_REPLY")
        self.assertEqual(state, "MENU")

    def test_all_eight_packages_from_catalog(self):
        """Verify numbers 1 through 8 from CATALOG select each package in order of quota."""
        sorted_pkgs = sorted(PACKAGES, key=lambda p: p.quota_mb)
        for idx, expected_pkg in enumerate(sorted_pkgs, 1):
            r = CustomerSessionRouter(recipient="62895618314660", settings=self._test_settings)
            r.process("1")  # to CATALOG
            text, step, state = r.process(str(idx))
            self.assertEqual(step, "DETAIL_REPLY", f"Failed for index {idx} ({expected_pkg.code})")
            self.assertEqual(state, "PACKAGE_DETAIL")
            self.assertEqual(r.last_selected_pkg.code, expected_pkg.code)
            self.assertIn(expected_pkg.code, text)

    def test_purchase_simulation_flow(self):
        """Verify: Menu -> 2 (Beli) -> BAYAR -> Payment confirmed & Demo voucher issued."""
        self.router.process("Halo")
        self.router.process("1")  # -> CATALOG
        self.router.process("1")  # -> PACKAGE_DETAIL
        text, step, state = self.router.process("Beli")
        self.assertEqual(step, "BUY_SIMULATION_REPLY")
        self.assertEqual(state, "PURCHASE")
        self.assertIn("SIMULASI PEMBELIAN VOUCHER", text)

        text, step, state = self.router.process("BAYAR")
        self.assertEqual(step, "PAYMENT_CONFIRMED_REPLY")
        self.assertIn(state, ("PAYMENT_CONFIRMED", "PAYMENT_MOCK"))
        self.assertIn("SIMULASI PEMBAYARAN BERHASIL", text)
        self.assertIsNotNone(self.router.active_demo_voucher)
        self.assertTrue(self.router.active_demo_voucher["code"].startswith("VC-"))

        # Check quota for this voucher
        text, step, state = self.router.process("3")
        self.assertEqual(step, "QUOTA_REPLY")
        self.assertEqual(state, "QUOTA")
        self.assertIn(self.router.active_demo_voucher["code"], text)

    def test_admin_commands_rejected_for_customer(self):
        """Verify admin commands from customer tester phone are strictly denied."""
        admin_cmds = ["RINGKASAN_JARINGAN", "GATEWAY", "TOP_TRAFFIC", "INVENTORY"]
        for cmd in admin_cmds:
            text, step, state = self.router.process(cmd)
            self.assertEqual(step, "ADMIN_DENIED_REPLY", f"Admin command {cmd} was not denied")
            self.assertIn("AKSES DITOLAK", text)

    def test_stop_command(self):
        """Verify STOP command stops session gracefully."""
        text, step, state = self.router.process("STOP")
        self.assertEqual(step, "STOP_ACK")
        self.assertEqual(state, "STOPPED")


if __name__ == "__main__":
    unittest.main()

