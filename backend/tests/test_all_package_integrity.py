"""Comprehensive Full 8-Package Integrity and 64-Transition Combinatorial Test Suite.

Verifies:
1. All 8 canonical packages across catalog, OrderSnapshot, simulated payment, demo voucher,
   Ruijie mapping, and WhatsApp display.
2. Complete 64-transition matrix (8x8 pairs A -> B) ensuring package switching never defaults
   or preserves stale package data.
3. Zero-fallback guard against silent defaulting to 5 GB.
4. Idempotency on repeated confirmation clicks (identical voucher returned, no duplicates).
5. Changing package during pending payment / QRIS waiting.
6. Payment amount mismatch rejection and fulfillment mismatch guard.
7. Concurrent customer isolation (e.g. 190 GB vs 2 GB simultaneous buyers).
8. Session restart / database recovery from vault.
9. Repurchase based on order history.
10. Tampering and negative validation guards.
"""
from datetime import datetime, timezone
import tempfile
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

from app.core.config import Settings
from app.domain.packages import PACKAGES, PACKAGE_BY_CODE, get_package_by_code, InternetPackage
from app.domain.order_snapshot import (
    OrderSnapshot,
    VoucherSnapshot,
    OrderStatus,
    PaymentStatus,
    FulfillmentMismatchError,
    validate_order_voucher_match,
    validate_payment_amount,
)
from app.domain.customer_store import CustomerDataStore
from app.services.customer_router import CustomerSessionRouter


class PackageMatrixIntegrityTests(unittest.TestCase):
    """Test 1: Verify all 8 individual canonical packages end-to-end."""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.phone = "62895618314660"
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_01_all_8_packages_catalog_contracts(self):
        """Verify each of the 8 packages has exact expected specs."""
        self.assertEqual(len(PACKAGES), 8, "Expected exactly 8 canonical packages in catalog")
        
        expected_specs = {
            "8JAM_2GB": {"quota_gb": 2, "quota_mb": 2048, "minutes": 480, "price": 6000, "hp": 1, "ugid": 430324},
            "1HARI_5GB": {"quota_gb": 5, "quota_mb": 5120, "minutes": 1440, "price": 11000, "hp": 1, "ugid": 436676},
            "3HARI_12GB": {"quota_gb": 12, "quota_mb": 12288, "minutes": 4320, "price": 22000, "hp": 1, "ugid": 484370},
            "7HARI_25GB": {"quota_gb": 25, "quota_mb": 25600, "minutes": 10080, "price": 40000, "hp": 1, "ugid": 430317},
            "14HARI_50GB": {"quota_gb": 50, "quota_mb": 51200, "minutes": 20160, "price": 65000, "hp": 1, "ugid": 430316},
            "30HARI_80GB": {"quota_gb": 80, "quota_mb": 81920, "minutes": 43200, "price": 100000, "hp": 1, "ugid": 430305},
            "30HARI_140GB_2HP": {"quota_gb": 140, "quota_mb": 143360, "minutes": 43200, "price": 150000, "hp": 2, "ugid": None},
            "30HARI_190GB_3HP": {"quota_gb": 190, "quota_mb": 194560, "minutes": 43200, "price": 200000, "hp": 3, "ugid": None},
        }

        for pkg in PACKAGES:
            self.assertIn(pkg.code, expected_specs, f"Unexpected package code: {pkg.code}")
            spec = expected_specs[pkg.code]
            self.assertEqual(pkg.quota_mb, spec["quota_mb"])
            self.assertEqual(pkg.quota_bytes, spec["quota_mb"] * 1024 * 1024)
            self.assertEqual(pkg.duration_minutes, spec["minutes"])
            self.assertEqual(pkg.duration_seconds, spec["minutes"] * 60)
            self.assertEqual(pkg.price_idr, spec["price"])
            self.assertEqual(pkg.max_devices, spec["hp"])
            self.assertEqual(pkg.speed_mbps, 5)
            if spec["ugid"] is not None:
                self.assertEqual(pkg.user_group_id, spec["ugid"])

    def test_02_all_8_individual_packages_order_to_voucher_pipeline(self):
        """Verify for every package that OrderSnapshot -> Payment -> Voucher is 100% consistent."""
        for pkg in PACKAGES:
            router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
            
            # 1. Selection
            text_rep, phase, state = router.process(selected_id=f"pkg_{pkg.code.lower()}")
            self.assertEqual(state, "PACKAGE_DETAIL")
            self.assertEqual(router.last_selected_pkg.code, pkg.code)
            self.assertEqual(router.current_order.package_code, pkg.code)

            # 2. Proceed to Buy
            text_rep, phase, state = router.process(text="beli")
            self.assertEqual(state, "PURCHASE")
            self.assertEqual(router.current_order.package_code, pkg.code)
            self.assertEqual(router.current_order.price_idr, pkg.price_idr)

            # 3. Confirm Payment
            text_rep, phase, state = router.process(text="bayar")
            self.assertEqual(state, "PAYMENT_CONFIRMED")
            
            # Cross-verify order and voucher
            order = router.current_order
            voucher = router.active_demo_voucher
            self.assertIsNotNone(order)
            self.assertIsNotNone(voucher)
            self.assertEqual(order.package_code, pkg.code)
            self.assertEqual(voucher.package_code, pkg.code)
            self.assertEqual(order.quota_bytes, pkg.quota_bytes)
            self.assertEqual(voucher.quota_bytes, pkg.quota_bytes)
            self.assertEqual(order.duration_seconds, pkg.duration_seconds)
            self.assertEqual(voucher.duration_seconds, pkg.duration_seconds)
            self.assertEqual(order.price_idr, pkg.price_idr)
            self.assertEqual(order.max_devices, pkg.max_devices)
            self.assertEqual(voucher.max_devices, pkg.max_devices)
            self.assertTrue(validate_order_voucher_match(order, voucher))

            # Verify WhatsApp text contains correct quota and order ID
            q_gb = pkg.quota_mb // 1024
            self.assertIn(f"{q_gb} GB", text_rep)
            self.assertIn(order.order_id, text_rep)
            self.assertIn(voucher.code, text_rep)

            # Verify Quota inquiry
            q_text, q_phase, q_state = router.process(text="kuota")
            self.assertIn(f"{q_gb} GB", q_text)
            self.assertIn(voucher.code, q_text)


class Combinatorial64TransitionTests(unittest.TestCase):
    """Test 2: Complete 64-Transition Matrix ($8 \\times 8$ pairs $A \\rightarrow B$)."""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_transitions.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.phone = "62895618314660"
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_all_64_transitions(self):
        """Execute all 64 combinations of package switching A -> B.
        Verify that voucher strictly matches package B and never package A (unless A == B)."""
        sorted_pkgs = sorted(PACKAGES, key=lambda p: p.quota_mb)
        
        transition_results = []
        
        for idx_a, pkg_a in enumerate(sorted_pkgs, 1):
            for idx_b, pkg_b in enumerate(sorted_pkgs, 1):
                pair_name = f"T{idx_a}{idx_b}: {pkg_a.code} -> {pkg_b.code}"
                router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)

                # Step 1: Customer selects Package A
                router.process(selected_id=f"pkg_{pkg_a.code.lower()}")
                self.assertEqual(router.current_order.package_code, pkg_a.code)
                order_a_id = router.current_order.order_id

                # Step 2: Customer goes to purchase stage of Package A
                router.process(text="beli")
                self.assertEqual(router.state, "PURCHASE")
                self.assertEqual(router.current_order.package_code, pkg_a.code)

                # Step 3: Customer changes mind and selects Package B
                # Test switching via 'btn_other_pkg' then selecting Package B
                router.process(selected_id="btn_other_pkg")
                self.assertEqual(router.state, "CATALOG")
                
                router.process(selected_id=f"pkg_{pkg_b.code.lower()}")
                self.assertEqual(router.state, "PACKAGE_DETAIL")
                self.assertEqual(router.current_order.package_code, pkg_b.code)

                # If A != B, verify order A was cancelled in store
                if pkg_a.code != pkg_b.code:
                    stored_order_a = self.store.get_order(order_a_id)
                    self.assertIsNotNone(stored_order_a)
                    self.assertEqual(
                        stored_order_a.order_status,
                        OrderStatus.CANCELLED,
                        f"Prior order {order_a_id} for package A must be CANCELLED",
                    )

                # Step 4: Proceed to purchase Package B
                router.process(text="beli")
                self.assertEqual(router.state, "PURCHASE")
                self.assertEqual(router.current_order.package_code, pkg_b.code)
                self.assertEqual(router.current_order.price_idr, pkg_b.price_idr)

                # Step 5: Complete payment
                text_rep, phase, state = router.process(text="bayar")
                self.assertEqual(state, "PAYMENT_CONFIRMED")

                # STRICT VERIFICATION:
                order_b = router.current_order
                voucher_b = router.active_demo_voucher
                self.assertIsNotNone(order_b, f"Order B missing in {pair_name}")
                self.assertIsNotNone(voucher_b, f"Voucher B missing in {pair_name}")

                # Must be B, NOT A (unless A == B)
                self.assertEqual(order_b.package_code, pkg_b.code, f"Order code mismatch in {pair_name}")
                self.assertEqual(voucher_b.package_code, pkg_b.code, f"Voucher code mismatch in {pair_name}")
                self.assertEqual(voucher_b.quota_bytes, pkg_b.quota_bytes, f"Voucher quota mismatch in {pair_name}")
                self.assertEqual(voucher_b.duration_seconds, pkg_b.duration_seconds, f"Voucher duration mismatch in {pair_name}")
                self.assertEqual(voucher_b.max_devices, pkg_b.max_devices, f"Voucher max devices mismatch in {pair_name}")
                self.assertEqual(order_b.price_idr, pkg_b.price_idr, f"Order price mismatch in {pair_name}")

                # Cross-validation domain guard
                self.assertTrue(validate_order_voucher_match(order_b, voucher_b))

                # Display text verification
                q_gb_b = pkg_b.quota_mb // 1024
                self.assertIn(f"{q_gb_b} GB", text_rep, f"Display text missing {q_gb_b} GB in {pair_name}")
                self.assertIn(order_b.order_id, text_rep)
                self.assertIn(voucher_b.code, text_rep)

                # Quota inquiry verification
                q_text, _, _ = router.process(text="kuota")
                self.assertIn(f"{q_gb_b} GB", q_text)
                self.assertIn(voucher_b.code, q_text)

                transition_results.append((pkg_a.code, pkg_b.code, "PASS"))

        self.assertEqual(len(transition_results), 64, "All 64 transitions must be executed")


class SpecialScenariosIntegrityTests(unittest.TestCase):
    """Test 3: Specialized Scenarios (Idempotency, QRIS switch, Mismatch Guard, Restart, Concurrency)."""

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_special.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.phone = "62895618314660"
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_01_idempotent_confirmation_and_payment_clicks(self):
        """Clicking confirmation / payment 5 times in a row returns identical voucher code and 1 DB record."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        pkg = PACKAGE_BY_CODE["30HARI_190GB_3HP"]
        
        router.process(selected_id="pkg_30hari_190gb_3hp")
        router.process(text="beli")
        
        # 1st payment click
        text1, _, _ = router.process(text="bayar")
        v1 = router.active_demo_voucher
        self.assertIsNotNone(v1)

        # 4 subsequent repeated clicks
        for i in range(2, 6):
            # Send repeated confirmation button or simulated payment
            text_i, _, _ = router.process(selected_id="btn_confirm_pay")
            v_i = router.active_demo_voucher
            self.assertEqual(v_i.code, v1.code, f"Repeated click #{i} generated new voucher code!")
            self.assertEqual(v_i.package_code, "30HARI_190GB_3HP")
            self.assertIn(v1.code, text_i)

        # Verify exactly 1 voucher exists in customer vault for this order
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 1, "Duplicate vouchers created in database!")
        self.assertEqual(vouchers[0].code, v1.code)

    def test_02_package_switching_during_waiting_payment_qris(self):
        """Customer changes package while waiting for QRIS payment."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        
        # Customer selects 2 GB package
        router.process(selected_id="pkg_8jam_2gb")
        router.process(text="beli")
        
        # Customer requests QRIS
        text_qris, phase, state = router.process(text="qris")
        self.assertEqual(state, "WAITING_PAYMENT")
        order_1 = router.current_order
        self.assertEqual(order_1.package_code, "8JAM_2GB")
        self.assertEqual(order_1.order_status, OrderStatus.WAITING_PAYMENT)

        # While waiting payment, customer clicks 80 GB package directly
        router.process(selected_id="pkg_30hari_80gb")
        self.assertEqual(router.state, "PACKAGE_DETAIL")
        self.assertEqual(router.current_order.package_code, "30HARI_80GB")
        
        # Order 1 must be marked CANCELLED
        stored_1 = self.store.get_order(order_1.order_id)
        self.assertEqual(stored_1.order_status, OrderStatus.CANCELLED)

        # Customer completes purchase for 80 GB
        router.process(text="beli")
        text_rep, _, state = router.process(text="bayar")
        self.assertEqual(state, "PAYMENT_CONFIRMED")
        self.assertEqual(router.active_demo_voucher.package_code, "30HARI_80GB")
        self.assertIn("80 GB", text_rep)

    def test_03_payment_amount_mismatch_rejection(self):
        """Payment amount mismatch is rejected and triggers FulfillmentMismatchError."""
        pkg = PACKAGE_BY_CODE["30HARI_190GB_3HP"]
        order = OrderSnapshot.from_package(pkg, self.phone)
        
        # Exact price passes
        self.assertTrue(validate_payment_amount(order, 200000))
        
        # Underpayment fails
        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order, 10000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))

        # Overpayment fails
        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order, 250000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))

    def test_04_fulfillment_mismatch_guard_blocks_voucher(self):
        """Cross-validation mismatch blocks voucher delivery and marks order FULFILLMENT_MISMATCH."""
        pkg_190 = PACKAGE_BY_CODE["30HARI_190GB_3HP"]
        order_190 = OrderSnapshot.from_package(pkg_190, self.phone)
        
        # Maliciously created voucher with 2 GB code
        voucher_mismatch = VoucherSnapshot(
            code="VC-2GB-TAMPER",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2048 * 1024 * 1024,
            duration_minutes=480,
            duration_seconds=480 * 60,
            max_devices=1,
            expires_at_iso="05-11-2026 12:00 WIB",
            quota_remaining_mb=2048,
        )

        with self.assertRaises(FulfillmentMismatchError):
            validate_order_voucher_match(order_190, voucher_mismatch)

    def test_05_concurrent_customers_isolation(self):
        """Simultaneous customers buying 190 GB and 2 GB do not cross-contaminate state."""
        phone_a = "6281111111"
        phone_b = "6282222222"
        
        router_a = CustomerSessionRouter(recipient=phone_a, store=self.store, settings=self._test_settings)
        router_b = CustomerSessionRouter(recipient=phone_b, store=self.store, settings=self._test_settings)

        # Customer A chooses 190 GB
        router_a.process(selected_id="pkg_30hari_190gb_3hp")
        # Customer B chooses 2 GB
        router_b.process(selected_id="pkg_8jam_2gb")

        # Interleaved steps
        router_a.process(text="beli")
        router_b.process(text="beli")

        text_b, _, _ = router_b.process(text="bayar")
        text_a, _, _ = router_a.process(text="bayar")

        # Verify A is 190 GB
        self.assertEqual(router_a.active_demo_voucher.package_code, "30HARI_190GB_3HP")
        self.assertEqual(router_a.active_demo_voucher.quota_mb, 194560)
        self.assertIn("190 GB", text_a)

        # Verify B is 2 GB
        self.assertEqual(router_b.active_demo_voucher.package_code, "8JAM_2GB")
        self.assertEqual(router_b.active_demo_voucher.quota_mb, 2048)
        self.assertIn("2 GB", text_b)

        # Vault records
        v_a = self.store.get_active_vouchers_for_customer(phone_a)
        v_b = self.store.get_active_vouchers_for_customer(phone_b)
        self.assertEqual(len(v_a), 1)
        self.assertEqual(len(v_b), 1)
        self.assertEqual(v_a[0].package_code, "30HARI_190GB_3HP")
        self.assertEqual(v_b[0].package_code, "8JAM_2GB")

    def test_06_database_session_recovery_after_restart(self):
        """Process restart recovery loads historical order and voucher from sqlite vault."""
        # 1. Complete order on router 1
        router1 = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        router1.process(selected_id="pkg_30hari_80gb")
        router1.process(text="beli")
        router1.process(text="bayar")
        v1_code = router1.active_demo_voucher.code

        # 2. Simulate server restart: discard router1 completely
        del router1
        
        # 3. New router instance created for same customer
        router2 = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        
        # Checking kuota queries persistent vault
        q_text, _, _ = router2.process(text="kuota")
        self.assertIn(v1_code, q_text)
        self.assertIn("80 GB", q_text)

        # Repurchase queries persistent vault
        rep_text, _, state = router2.process(text="beli lagi")
        self.assertEqual(state, "REPURCHASE")
        self.assertIn("80 GB", rep_text)

    def test_07_repurchase_based_on_history(self):
        """Repurchase flow correctly re-stages previous package with immutable snapshot."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        
        # Buy 140 GB
        router.process(selected_id="pkg_30hari_140gb_2hp")
        router.process(text="beli")
        router.process(text="bayar")

        # Repurchase same package
        router.process(selected_id="btn_repurchase_same")
        self.assertEqual(router.state, "PURCHASE")
        self.assertEqual(router.current_order.package_code, "30HARI_140GB_2HP")
        self.assertEqual(router.current_order.price_idr, 150000)
        self.assertEqual(router.current_order.max_devices, 2)

    def test_08_zero_default_fallback_verification(self):
        """Unselected state NEVER falls back to default 5 GB or auto-stages a package."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        
        # Router has no selected package initially
        self.assertIsNone(router.last_selected_pkg)
        self.assertIsNone(router.current_order)

        # Directly requesting purchase simulation without picking a package
        interactive = router.get_buy_simulation_interactive()
        body_text = interactive["body"]["text"] if isinstance(interactive["body"], dict) else interactive["body"]
        self.assertIn("TIDAK ADA PESANAN AKTIF", body_text)
        self.assertIsNone(router.current_order)
        self.assertIsNone(router.last_selected_pkg)

        # Directly requesting waiting payment interactive
        interactive_pay = router.get_waiting_payment_interactive()
        body_pay = interactive_pay["body"]["text"] if isinstance(interactive_pay["body"], dict) else interactive_pay["body"]
        self.assertIn("TIDAK ADA PEMBAYARAN MENUNGGU", body_pay)

        # Directly requesting payment confirmed interactive
        interactive_conf = router.get_payment_confirmed_interactive()
        body_conf = interactive_conf["body"]["text"] if isinstance(interactive_conf["body"], dict) else interactive_conf["body"]
        self.assertIn("TIDAK ADA PESANAN UNTUK DIKONFIRMASI", body_conf)

        # Text counterparts
        self.assertIn("TIDAK ADA PESANAN AKTIF", router.get_buy_simulation_text())
        self.assertIn("TIDAK ADA PEMBAYARAN MENUNGGU", router.get_waiting_payment_text())
        self.assertIn("TIDAK ADA PESANAN UNTUK DIKONFIRMASI", router.get_payment_confirmed_text())

    def test_09_breadcrumb_navigation_and_order_cleanup(self):
        """Cancelling order clears draft order snapshot and returns to catalog."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        
        router.process(selected_id="pkg_7hari_25gb")
        router.process(text="beli")
        self.assertIsNotNone(router.current_order)

        # Cancel order
        text, phase, state = router.process(text="batal")
        self.assertEqual(state, "CATALOG")
        self.assertIsNone(router.current_order)

    def test_10_stale_or_invalid_selection_id_handled_gracefully(self):
        """Clicking stale or unknown selection ID returns fallback prompt safely."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
        text, phase, state = router.process(selected_id="invalid_stale_button_xyz")
        self.assertEqual(phase, "FALLBACK_REPLY")


if __name__ == "__main__":
    unittest.main()
