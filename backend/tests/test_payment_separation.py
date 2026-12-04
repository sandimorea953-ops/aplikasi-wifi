"""Tests for Payment Flow Separation (P1 & P11.A).

Verifies:
1. Stage 1 (Select Package) -> Stage 2 (Confirm Order) -> Stage 3 (Payment Request / WAITING_PAYMENT).
2. Clicking "Bayar QRIS Sandbox" does NOT immediately issue a voucher.
3. Voucher is ONLY provisioned after payment confirmation (webhook or tester simulation).
4. Order and payment statuses update atomically.
"""
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.packages import get_package_by_code
from app.domain.order_snapshot import OrderStatus, PaymentStatus
from app.domain.customer_store import get_customer_store
from app.services.customer_router import CustomerSessionRouter


class PaymentSeparationTestSuite(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        from app.core.config import Settings
        self.phone = "62895618314660"
        self.router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            settings=Settings(_env_file=None, environment="test", stop_sale_enabled=False),
        )

    def tearDown(self):
        self.store.clear_all()

    def test_01_confirm_does_not_issue_voucher_until_paid(self):
        """Test that selecting Bayar QRIS leaves order in WAITING_PAYMENT without issuing voucher."""
        # 1. Select 50 GB package
        self.router.process(text="50gb", selected_id="pkg_14hari_50gb")
        self.assertEqual(self.router.state, "PACKAGE_DETAIL")

        # 2. Proceed to Purchase stage
        self.router.process(text="1", selected_id="btn_buy_now")
        self.assertEqual(self.router.state, "PURCHASE")
        self.assertEqual(self.router.current_order.order_status, OrderStatus.DRAFT)
        self.assertIsNone(self.router.active_demo_voucher)

        # 3. Click "Bayar QRIS" -> Moves to WAITING_PAYMENT
        reply_text, phase, state = self.router.process(text="qris", selected_id="btn_confirm_pay")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertEqual(self.router.current_order.order_status, OrderStatus.WAITING_PAYMENT)
        self.assertEqual(self.router.current_order.payment_status, PaymentStatus.WAITING_CONFIRMATION)

        # CRITICAL ASSERTION: No voucher has been issued yet!
        self.assertIsNone(self.router.active_demo_voucher)
        self.assertIn("MENUNGGU PEMBAYARAN", reply_text)
        self.assertNotIn("VC-", reply_text)

        # 4. Check payment status while still pending
        reply_check, _, state_check = self.router.process(text="cek", selected_id="btn_check_payment")
        self.assertEqual(state_check, "WAITING_PAYMENT")
        self.assertIsNone(self.router.active_demo_voucher)
        self.assertIn("MENUNGGU PEMBAYARAN", reply_check)

        # 5. Tester completes simulation / verified payment webhook arrives
        reply_paid, phase_paid, state_paid = self.router.process(text="simulasi", selected_id="btn_simulate_pay")
        self.assertEqual(state_paid, "PAYMENT_CONFIRMED")
        self.assertEqual(phase_paid, "PAYMENT_CONFIRMED_REPLY")
        self.assertEqual(self.router.current_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(self.router.current_order.payment_status, PaymentStatus.PAID)

        # NOW voucher is issued and matches 50 GB!
        voucher = self.router.active_demo_voucher
        self.assertIsNotNone(voucher)
        self.assertEqual(voucher.package_code, "14HARI_50GB")
        self.assertEqual(voucher.quota_mb, 51200)
        self.assertIn("50 GB", reply_paid)
        self.assertIn(voucher.code, reply_paid)


if __name__ == "__main__":
    unittest.main()

