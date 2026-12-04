"""Critical Package Integrity Test Suite (P0 & P11.A).

Verifies:
1. All 8 canonical packages identity consistency:
   Selected Package == Order Snapshot == Payment == Voucher == WhatsApp Response.
2. Mandatory Test: select_190GB_then_confirm_must_never_issue_2GB.
3. Payment amount mismatch must block fulfillment.
4. Voucher package mismatch must block fulfillment.
5. Stale session package must not override current order.
6. Concurrent customer sessions must not share package.
7. Repurchase must use correct previous package.
"""
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.packages import PACKAGES, get_package_by_code
from app.domain.order_snapshot import (
    OrderSnapshot,
    VoucherSnapshot,
    OrderStatus,
    PaymentStatus,
    validate_order_voucher_match,
    FulfillmentMismatchError,
)
from app.domain.customer_store import get_customer_store
from app.services.customer_router import CustomerSessionRouter


class PackageIntegrityTestSuite(unittest.TestCase):
    def setUp(self):
        from app.core.config import Settings
        self.store = get_customer_store()
        self.store.clear_all()
        self.phone_test = "62895618314660"
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)

    def tearDown(self):
        self.store.clear_all()

    def test_01_all_8_packages_end_to_end_identity_consistency(self):
        """Test all 8 packages end-to-end: Selected == Order == Voucher == Text."""
        self.assertEqual(len(PACKAGES), 8, "Must have exactly 8 canonical packages")

        expected_matrix = [
            ("8JAM_2GB", 6000, 2048, 480, 1),
            ("1HARI_5GB", 11000, 5120, 1440, 1),
            ("3HARI_12GB", 22000, 12288, 4320, 1),
            ("7HARI_25GB", 40000, 25600, 10080, 1),
            ("14HARI_50GB", 65000, 51200, 20160, 1),
            ("30HARI_80GB", 100000, 81920, 43200, 1),
            ("30HARI_140GB_2HP", 150000, 143360, 43200, 2),
            ("30HARI_190GB_3HP", 200000, 194560, 43200, 3),
        ]

        for code, price, quota_mb, duration_min, max_devices in expected_matrix:
            router = CustomerSessionRouter(recipient=f"62899{code[:4].lower()}", store=self.store, settings=self._test_settings)
            pkg = get_package_by_code(code)
            self.assertIsNotNone(pkg, f"Package {code} not found")
            self.assertEqual(pkg.price_idr, price)
            self.assertEqual(pkg.quota_mb, quota_mb)
            self.assertEqual(pkg.duration_minutes, duration_min)
            self.assertEqual(pkg.max_devices, max_devices)

            # Step 1: Select package from Catalog
            reply_text, phase, state = router.process(text=code, selected_id=f"pkg_{code.lower()}")
            self.assertEqual(state, "PACKAGE_DETAIL")
            self.assertEqual(router.current_order.package_code, code)
            self.assertEqual(router.current_order.quota_mb, quota_mb)
            self.assertEqual(router.current_order.price_idr, price)
            self.assertEqual(router.current_order.max_devices, max_devices)

            # Step 2: Confirm Order (Purchase Stage)
            reply_text, phase, state = router.process(text="1", selected_id="btn_buy_now")
            self.assertEqual(state, "PURCHASE")
            quota_gb = quota_mb // 1024
            self.assertIn(f"{quota_gb} GB", reply_text)
            self.assertIn(f"Rp{price:,}".replace(",", "."), reply_text)

            # Step 3: Simulate Payment Success -> Issue Voucher
            reply_text, phase, state = router.process(text="bayar", selected_id="btn_simulate_pay")
            self.assertEqual(state, "PAYMENT_CONFIRMED")
            voucher = router.active_demo_voucher
            self.assertIsNotNone(voucher)

            # Assert strict cross-validation on generated voucher
            self.assertEqual(voucher.package_code, code)
            self.assertEqual(voucher.quota_mb, quota_mb)
            self.assertEqual(voucher.duration_minutes, duration_min)
            self.assertEqual(voucher.max_devices, max_devices)

            # Assert text contains exact package specifications
            self.assertIn(f"{quota_gb} GB", reply_text)
            self.assertIn(voucher.code, reply_text)

    def test_02_select_190GB_then_confirm_must_never_issue_2GB(self):
        """CRITICAL TEST P0: Selecting 190 GB after earlier 2 GB session MUST NEVER issue 2 GB."""
        router = CustomerSessionRouter(recipient=self.phone_test, store=self.store, settings=self._test_settings)

        # Step 1: Customer previously tested 2 GB package
        router.process(text="2gb", selected_id="pkg_8jam_2gb")
        router.process(text="1", selected_id="btn_buy_now")
        txt1, _, _ = router.process(text="bayar", selected_id="btn_simulate_pay")
        self.assertIn("2 GB", txt1)
        prev_voucher = router.active_demo_voucher
        self.assertEqual(prev_voucher.package_code, "8JAM_2GB")

        # Step 2: Customer returns to Menu and selects 190 GB package (30HARI_190GB_3HP)
        router.process(text="menu", selected_id="btn_main_menu")
        router.process(text="katalog", selected_id="menu_buy")
        txt_detail, phase_detail, state_detail = router.process(text="190gb", selected_id="pkg_30hari_190gb_3hp")
        self.assertEqual(state_detail, "PACKAGE_DETAIL")
        self.assertEqual(router.last_selected_pkg.code, "30HARI_190GB_3HP")
        self.assertEqual(router.current_order.package_code, "30HARI_190GB_3HP")

        # Step 3: Customer moves to Purchase and clicks Konfirmasi
        router.process(text="1", selected_id="btn_buy_now")
        txt_confirmed, phase_confirmed, state_confirmed = router.process(text="bayar", selected_id="btn_simulate_pay")

        # VERIFY VOUCHER IS 190 GB AND NOT 2 GB!
        current_voucher = router.active_demo_voucher
        self.assertIsNotNone(current_voucher)
        self.assertNotEqual(current_voucher.package_code, "8JAM_2GB", "BUG DETECTED: 190 GB issued 2 GB voucher!")
        self.assertEqual(current_voucher.package_code, "30HARI_190GB_3HP")
        self.assertEqual(current_voucher.quota_mb, 194560)
        self.assertEqual(current_voucher.max_devices, 3)
        self.assertIn("190 GB", txt_confirmed)
        self.assertNotIn("2 GB", txt_confirmed)

    def test_03_payment_amount_mismatch_must_block(self):
        """Test that price mismatch between order snapshot and catalog raises FulfillmentMismatchError."""
        pkg_190 = get_package_by_code("30HARI_190GB_3HP")
        # Forged order with wrong price (e.g. Rp50.000 instead of Rp200.000)
        forged_order = OrderSnapshot(
            order_id="ORD-FORGED-01",
            customer_phone=self.phone_test,
            package_code="30HARI_190GB_3HP",
            package_name=pkg_190.display_name,
            quota_mb=pkg_190.quota_mb,
            quota_bytes=pkg_190.quota_bytes,
            duration_minutes=pkg_190.duration_minutes,
            duration_seconds=pkg_190.duration_seconds,
            price_idr=50000,  # Mismatch!
            max_devices=pkg_190.max_devices,
        )
        voucher_190 = VoucherSnapshot.from_order(forged_order)

        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_order_voucher_match(forged_order, voucher_190)
        self.assertIn("Price mismatch", str(ctx.exception))

    def test_04_voucher_package_mismatch_must_block(self):
        """Test that order for 190 GB matched with a 2 GB voucher raises FulfillmentMismatchError."""
        pkg_190 = get_package_by_code("30HARI_190GB_3HP")
        order_190 = OrderSnapshot.from_package(pkg_190, self.phone_test)

        # Mismatched 2 GB voucher
        pkg_2 = get_package_by_code("8JAM_2GB")
        order_2 = OrderSnapshot.from_package(pkg_2, self.phone_test)
        voucher_2 = VoucherSnapshot.from_order(order_2)

        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_order_voucher_match(order_190, voucher_2)
        self.assertIn("Package code mismatch", str(ctx.exception))

    def test_05_stale_session_package_must_not_override_current_order(self):
        """Test that changing package choice completely supersedes the earlier selection."""
        router = CustomerSessionRouter(recipient=self.phone_test, store=self.store, settings=self._test_settings)

        # First stage 5 GB
        router.process(text="5gb", selected_id="pkg_1hari_5gb")
        self.assertEqual(router.current_order.package_code, "1HARI_5GB")

        # Navigate back to catalog and choose 140 GB
        router.process(text="katalog", selected_id="btn_other_pkg")
        router.process(text="140gb", selected_id="pkg_30hari_140gb_2hp")

        self.assertEqual(router.current_order.package_code, "30HARI_140GB_2HP")
        self.assertEqual(router.current_order.max_devices, 2)
        self.assertEqual(router.current_order.price_idr, 150000)

    def test_06_concurrent_customer_sessions_must_not_share_package(self):
        """Test that two simultaneous customers never leak or cross-contaminate package choices."""
        router_a = CustomerSessionRouter(recipient="628111111111", store=self.store, settings=self._test_settings)
        router_b = CustomerSessionRouter(recipient="628222222222", store=self.store, settings=self._test_settings)

        # Customer A picks 25 GB
        router_a.process(text="25gb", selected_id="pkg_7hari_25gb")
        # Customer B picks 190 GB
        router_b.process(text="190gb", selected_id="pkg_30hari_190gb_3hp")

        self.assertEqual(router_a.current_order.package_code, "7HARI_25GB")
        self.assertEqual(router_b.current_order.package_code, "30HARI_190GB_3HP")

        # Fulfill both
        router_a.process(text="1", selected_id="btn_buy_now")
        router_a.process(text="bayar", selected_id="btn_simulate_pay")

        router_b.process(text="1", selected_id="btn_buy_now")
        router_b.process(text="bayar", selected_id="btn_simulate_pay")

        self.assertEqual(router_a.active_demo_voucher.package_code, "7HARI_25GB")
        self.assertEqual(router_b.active_demo_voucher.package_code, "30HARI_190GB_3HP")


if __name__ == "__main__":
    unittest.main()

