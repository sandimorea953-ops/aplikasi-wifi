"""Dedicated P0 Test Suite: Payment Authorization Boundary & Bypass Prevention.

Verifies:
1. Production mode blocks customer text bypass ('bayar', 'lunas', '1', 'ok') from fulfilling vouchers.
2. Production mode blocks interactive button bypass ('btn_confirm_pay', 'btn_simulate_pay').
3. Production mode fulfills vouchers ONLY when store has authentic PaymentStatus.PAID.
4. Forged or mismatched amount callbacks are strictly rejected (FulfillmentMismatchError).
5. Duplicate callbacks are handled idempotently with zero double-issuance.
6. Sandbox simulation mode is strictly isolated and impossible to invoke in production.
"""

import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.order_snapshot import (
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    FulfillmentMismatchError,
    validate_order_voucher_match,
)
from app.domain.packages import PACKAGES, get_package_by_code
from app.services.customer_router import CustomerSessionRouter


class PaymentAuthorizationBoundaryTests(unittest.TestCase):
    def setUp(self):
        from app.core.config import Settings
        self.test_db_path = Path(__file__).resolve().parent / "test_auth_boundary.sqlite"
        if self.test_db_path.exists():
            self.test_db_path.unlink(missing_ok=True)
        self.store = CustomerDataStore(self.test_db_path)
        self.phone = "6281299990001"
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)

    def tearDown(self):
        if self.test_db_path.exists():
            self.test_db_path.unlink(missing_ok=True)

    def test_01_production_mode_blocks_customer_text_bypass(self):
        """In production mode, sending text 'bayar', 'lunas', '1', or 'ok' CANNOT issue a voucher."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self._test_settings,
        )
        self.assertFalse(router.allow_simulated_payment)

        # Step 1: Select 190 GB package
        text, reply_type, state = router.process(text="190gb", selected_id="pkg_30hari_190gb_3hp")
        self.assertEqual(state, "PACKAGE_DETAIL")
        self.assertEqual(router.last_selected_pkg.code, "30HARI_190GB_3HP")

        # Step 2: Confirm intent to buy -> goes to PURCHASE confirmation
        text, reply_type, state = router.process(text="1", selected_id="btn_buy_now")
        self.assertEqual(state, "PURCHASE")
        self.assertIsNotNone(router.current_order)
        order_id = router.current_order.order_id

        # Step 3: Adversarial text bypass attempt: customer types 'bayar'
        text, reply_type, state = router.process(text="bayar")
        # Must advance to WAITING_PAYMENT, NEVER to PAYMENT_CONFIRMED!
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("MENUNGGU PEMBAYARAN", text.upper())

        # Verify no voucher was created
        voucher = self.store.get_voucher_by_order_id(order_id)
        self.assertIsNone(voucher, "SECURITY BREACH: Voucher issued via text bypass in PURCHASE!")

        # Step 4: Another text bypass attempt while in WAITING_PAYMENT
        text, reply_type, state = router.process(text="lunas")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("BELUM TERDETEKSI", text.upper())

        # Still 0 vouchers in DB
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 0)

        # Step 5: Direct get_payment_confirmed_text call without DB PAID status must also reject
        reject_text = router.get_payment_confirmed_text()
        self.assertIn("PEMBAYARAN BELUM TERVERIFIKASI", reject_text)
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    def test_02_production_mode_blocks_button_bypass(self):
        """Interactive buttons 'btn_confirm_pay' or 'btn_simulate_pay' are rejected in production."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self._test_settings,
        )

        # Stage an order
        pkg = get_package_by_code("7HARI_25GB")
        order = router.stage_package(pkg)
        router.state = "WAITING_PAYMENT"

        # Customer tries sending btn_simulate_pay or btn_confirm_pay
        text, reply_type, state = router.process(selected_id="btn_simulate_pay")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("BELUM TERDETEKSI", text.upper())

        # Interactive confirmation helper directly rejects
        res = router.get_payment_confirmed_interactive()
        self.assertIn("PEMBAYARAN BELUM TERVERIFIKASI", res["body"]["text"])

        # DB order remains WAITING_PAYMENT or UNPAID
        db_order = self.store.get_order(order.order_id)
        self.assertNotEqual(db_order.payment_status, PaymentStatus.PAID)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_03_production_mode_fulfills_only_when_store_marked_paid(self):
        """When an authoritative external callback marks order as PAID, router fulfills voucher."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self._test_settings,
        )

        pkg = get_package_by_code("30HARI_190GB_3HP")
        order = router.stage_package(pkg)
        router.state = "WAITING_PAYMENT"

        # Simulate authoritative DOKU webhook completing successfully
        paid_order = order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(paid_order)

        # Customer checks payment status or sends message
        text, reply_type, state = router.process(text="cek status")
        self.assertEqual(state, "PAYMENT_CONFIRMED")
        self.assertIn("PEMBAYARAN BERHASIL", text.upper())
        self.assertIn("190 GB", text)

        # Voucher exists and strictly matches
        v = self.store.get_voucher_by_order_id(order.order_id)
        self.assertIsNotNone(v)
        self.assertEqual(v.package_code, "30HARI_190GB_3HP")
        self.assertEqual(v.quota_bytes, 190 * 1024 * 1024 * 1024)

    def test_04_forged_amount_callback_rejected(self):
        """Cross-validation prevents issuing a voucher if the order/voucher amount does not match."""
        pkg = get_package_by_code("30HARI_190GB_3HP")
        order = OrderSnapshot.from_package(pkg, customer_phone=self.phone)

        # Forged voucher snapshot with 2 GB instead of 190 GB
        forged_voucher = VoucherSnapshot(
            code="FORGED-VOUCHER",
            package_code="8JAM_2GB",
            quota_mb=2 * 1024,
            quota_bytes=2 * 1024 * 1024 * 1024,
            duration_minutes=8 * 60,
            duration_seconds=8 * 3600,
            max_devices=1,
            expires_at_iso="2026-12-31T00:00:00Z",
            quota_remaining_mb=2048,
        )

        with self.assertRaises(FulfillmentMismatchError):
            validate_order_voucher_match(order, forged_voucher)

    def test_05_duplicate_callback_idempotency(self):
        """Repeated callbacks or duplicate checks do not create multiple vouchers."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self._test_settings,
        )
        pkg = get_package_by_code("14HARI_50GB")
        order = router.stage_package(pkg)
        router.state = "WAITING_PAYMENT"

        # Mark paid
        self.store.save_order(order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID))

        # First query fulfills
        router.process(text="cek")
        vouchers_1 = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers_1), 1)

        # Subsequent query must be idempotent
        router.process(text="cek")
        vouchers_2 = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers_2), 1)
        self.assertEqual(vouchers_1[0].code, vouchers_2[0].code)

    def test_06_sandbox_mode_permits_simulation_only_when_explicitly_flagged(self):
        """In non-production sandbox environment, simulation button works when permitted."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=True,
        )
        pkg = get_package_by_code("1HARI_5GB")
        order = router.stage_package(pkg)
        router.state = "WAITING_PAYMENT"

        # Explicit UAT simulation button
        text, reply_type, state = router.process(selected_id="btn_simulate_pay")
        self.assertEqual(state, "PAYMENT_CONFIRMED")
        self.assertIn("PEMBAYARAN BERHASIL", text.upper())

        # Production env flag overrides allow_simulated_payment=True
        old_env = os.environ.get("BICONNECT_ENVIRONMENT")
        try:
            os.environ["BICONNECT_ENVIRONMENT"] = "production"
            prod_router = CustomerSessionRouter(
                recipient=self.phone,
                store=self.store,
                allow_simulated_payment=True,  # Even if True is passed
            )
            # Must be forced to False
            self.assertFalse(prod_router.allow_simulated_payment)
        finally:
            if old_env is not None:
                os.environ["BICONNECT_ENVIRONMENT"] = old_env
            else:
                os.environ.pop("BICONNECT_ENVIRONMENT", None)


if __name__ == "__main__":
    unittest.main()
