"""Unit and Functional Tests for Dynamic Payment Method Selection and Routing."""
from pathlib import Path
import sys
import unittest
from unittest import mock
import httpx

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.services.customer_router import CustomerSessionRouter


class PaymentMethodSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_db_path = Path(__file__).resolve().parent / "test_isolated_vault.sqlite"
        cls.store = CustomerDataStore(db_path=cls.test_db_path)

    def setUp(self):
        self.phone = "6281234567890"
        self.settings = get_settings().model_copy(
            update={
                "environment": "test",
                "stop_sale_enabled": False,
                "doku_checkout_enabled": True,
                "doku_bri_va_enabled": True,
                "doku_bjb_va_enabled": True,
            }
        )
        self.mock_post = mock.patch("httpx.Client.post")
        self.mock_get = mock.patch("httpx.Client.get")
        self.mock_post_fn = self.mock_post.start()
        self.mock_get_fn = self.mock_get.start()
        self.mock_post_fn.return_value = httpx.Response(
            200,
            json={"message": ["SUCCESS"], "response": {"payment": {"url": "https://staging.doku.com/checkout/mock-url-123"}}},
            request=httpx.Request("POST", "https://api-sandbox.doku.com/checkout/v1/payment"),
        )
        self.mock_get_fn.return_value = httpx.Response(
            200,
            json={"transaction": {"status": "PENDING"}},
            request=httpx.Request("GET", "https://api-sandbox.doku.com/orders/v1/status/INV-TEST"),
        )

    def tearDown(self):
        self.mock_post.stop()
        self.mock_get.stop()

    def test_2gb_package_below_10k_offers_only_qris_and_rejects_va(self):
        """2GB @ Rp6.000 is below the Rp10.000 VA minimum threshold."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self.settings,
        )

        # Select 2GB package
        pkg_2gb = get_package_by_code("8JAM_2GB")
        self.assertIsNotNone(pkg_2gb)
        self.assertEqual(pkg_2gb.price_idr, 6000)

        # Move to PACKAGE_DETAIL
        reply, tag, state = router.process(text="", selected_id="pkg_8JAM_2GB")
        self.assertEqual(state, "PACKAGE_DETAIL")

        # Proceed to PURCHASE / Order Confirmation
        reply, tag, state = router.process(text="", selected_id="btn_buy_now")
        self.assertEqual(state, "PURCHASE")
        self.assertIsNotNone(router.current_order)
        self.assertEqual(router.current_order.price_idr, 6000)

        # Verify payment methods interactive only offers QRIS (VA buttons are omitted)
        interactive = router.get_payment_methods_interactive()
        button_ids = [b["reply"]["id"] for b in interactive["action"]["buttons"]]
        self.assertIn("btn_pay_qris", button_ids)
        self.assertNotIn("btn_pay_briva", button_ids)
        self.assertNotIn("btn_pay_bjbva", button_ids)

        # If user explicitly tries to select BRI VA (e.g. by texting 'briva' or '2')
        reply, tag, state = router.process(text="briva", selected_id="")
        self.assertEqual(state, "PURCHASE")  # Must NOT proceed to WAITING_PAYMENT
        self.assertIn("Minimal Rp10.000", reply)
        self.assertIn("QRIS", reply)

        # User selects QRIS
        reply, tag, state = router.process(text="", selected_id="btn_pay_qris")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertEqual(router.current_order.payment_method, "QRIS")
        self.assertEqual(router.current_order.order_status, OrderStatus.WAITING_PAYMENT)

    def test_12gb_package_eligible_for_all_methods_and_briva_flow(self):
        """12GB @ Rp22.000 is >= Rp10.000, so QRIS, BRI VA, and BJB VA are all available."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self.settings,
        )

        # Select 12GB package
        pkg_12gb = get_package_by_code("3HARI_12GB")
        self.assertEqual(pkg_12gb.price_idr, 22000)

        # Move to PACKAGE_DETAIL
        router.process(text="", selected_id="pkg_3HARI_12GB")
        # Proceed to PURCHASE
        router.process(text="", selected_id="btn_buy_now")
        self.assertEqual(router.state, "PURCHASE")

        # Verify payment methods buttons contain QRIS, BRI VA, and BJB VA
        interactive = router.get_payment_methods_interactive()
        button_ids = [b["reply"]["id"] for b in interactive["action"]["buttons"]]
        self.assertIn("btn_pay_qris", button_ids)
        self.assertIn("btn_pay_briva", button_ids)
        self.assertIn("btn_pay_bjbva", button_ids)

        # Select BRI VA
        reply, tag, state = router.process(text="", selected_id="btn_pay_briva")
        self.assertEqual(state, "WAITING_PAYMENT")
        order = router.current_order
        self.assertIsNotNone(order)
        self.assertEqual(order.payment_method, "BRI_VA")
        self.assertTrue(order.va_number.startswith("999"))
        self.assertEqual(len(order.va_number), 13)
        self.assertIn("Nomor BRIVA", reply)
        self.assertIn(order.va_number, reply)

        # Check payment status before webhook: stays WAITING_PAYMENT
        reply, tag, state = router.process(text="", selected_id="btn_check_payment")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("belum terdeteksi", reply)

        # Change payment method -> transitions to PURCHASE with payment method selection
        reply, tag, state = router.process(text="", selected_id="btn_change_method")
        self.assertEqual(state, "PURCHASE")
        method_btn_ids = [b["reply"]["id"] for b in router.last_interactive["action"]["buttons"]]
        self.assertIn("btn_pay_bjbva", method_btn_ids)

        # Now select BJB VA
        reply, tag, state = router.process(text="", selected_id="btn_pay_bjbva")
        self.assertEqual(state, "WAITING_PAYMENT")
        order = router.current_order
        self.assertEqual(order.payment_method, "BJB_VA")
        self.assertTrue(order.va_number.startswith("888"))
        self.assertEqual(len(order.va_number), 13)
        self.assertIn("Nomor VA", reply)
        self.assertIn("bjb DIGI", reply)

        # Simulate authoritative webhook updating order to PAID in vault
        paid_order = order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(paid_order)
        voucher = VoucherSnapshot.from_order(paid_order)
        self.store.save_voucher(voucher, self.phone, order.order_id)

        # Customer checks payment again -> Transitions to PAYMENT_CONFIRMED & fulfills
        reply, tag, state = router.process(text="", selected_id="btn_check_payment")
        self.assertEqual(state, "PAYMENT_CONFIRMED")
        self.assertIn("PEMBAYARAN BERHASIL", reply)
        self.assertIn(voucher.code, reply)


if __name__ == "__main__":
    unittest.main()
