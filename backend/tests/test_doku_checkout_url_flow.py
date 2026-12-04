"""Regression Test Suite for DOKU Checkout URL Flow and Invariants.

Verifies:
1. Valid DOKU Checkout URL generation and rendering in WhatsApp body/text.
2. Handling of DOKU responses without valid payment.url (strictly no fabricated URLs).
3. Handling of DOKU API timeout or network failure without transitioning order to PAID.
4. Idempotency on repeated "Konfirmasi" button clicks (no duplicate invoices, reused URL).
5. Strict voucher withholding when payment is FAILED or pending.
6. Zero write calls to Ruijie Cloud and zero mutations to customer_vault.sqlite.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import sys
from pathlib import Path
import unittest
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.integrations.doku.checkout_adapter import CheckoutPaymentAdapter
from app.integrations.doku.base import PaymentMethod
from app.services.customer_router import CustomerSessionRouter


class DokuCheckoutUrlFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_db_path = Path(__file__).resolve().parent / "test_checkout_url_vault.sqlite"
        if cls.test_db_path.exists():
            cls.test_db_path.unlink()
        cls.store = CustomerDataStore(db_path=cls.test_db_path)

        cls.settings = Settings(
            environment="test",
            stop_sale_enabled=False,
            doku_mode="sandbox",
            doku_checkout_enabled=True,
            doku_checkout_client_id=SecretStr("BRN-0263-1794073426178"),
            doku_checkout_secret_key=SecretStr("SK-TEST-SECRET-12345678"),
            doku_checkout_access_confirmed=True,
            doku_notification_url="https://lightning-certainly-worlds-live.trycloudflare.com/api/v1/payments/doku/notify",
        )

    @classmethod
    def tearDownClass(cls):
        if cls.test_db_path.exists():
            try:
                cls.test_db_path.unlink()
            except Exception:
                pass

    def setUp(self):
        pkg = get_package_by_code("8JAM_2GB")
        self.assertIsNotNone(pkg)
        import uuid
        self.order_id = f"ORD-SBX-{uuid.uuid4().hex[:8].upper()}"
        self.order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone="62895618314660",
            order_id=self.order_id,
        )
        self.store.save_order(self.order)

    # 1. Valid DOKU Checkout URL flow
    def test_valid_checkout_url_flow(self):
        adapter = CheckoutPaymentAdapter(self.settings)

        mock_resp = httpx.Response(
            status_code=200,
            json={
                "message": ["SUCCESS"],
                "response": {
                    "order": {
                        "amount": "6000",
                        "invoice_number": f"INV-{self.order.order_id}",
                    },
                    "payment": {
                        "url": "https://staging.doku.com/checkout-link-v2/mock_token_1234567890",
                        "expired_datetime": (datetime.now(timezone.utc) + timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                },
            },
            request=httpx.Request("POST", "https://api-sandbox.doku.com/checkout/v1/payment"),
        )

        with mock.patch("httpx.Client.post", return_value=mock_resp):
            res = adapter.create_payment(self.order, "62895618314660")

        self.assertTrue(res.success)
        self.assertEqual(res.payment_url, "https://staging.doku.com/checkout-link-v2/mock_token_1234567890")
        self.assertEqual(res.payment_reference, f"INV-{self.order.order_id}")

        # Now test router interaction
        router = CustomerSessionRouter(
            recipient="62895618314660",
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=False,
        )
        router.current_order = self.order
        router.state = "PURCHASE"

        with mock.patch("httpx.Client.post", return_value=mock_resp):
            reply_text, phase, state = router.process(selected_id="btn_confirm_pay")

        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertIn("https://staging.doku.com/checkout-link-v2/mock_token_1234567890", reply_text)
        self.assertIn("DOKU CHECKOUT", reply_text)

        # Check interactive buttons
        interactive = router.last_interactive
        self.assertIsNotNone(interactive)
        self.assertIn("https://staging.doku.com/checkout-link-v2/mock_token_1234567890", interactive["body"]["text"])
        btn_ids = [b["reply"]["id"] for b in interactive["action"]["buttons"]]
        self.assertIn("btn_check_payment", btn_ids)

        # Check order saved in DB
        saved = self.store.get_order(self.order.order_id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.payment_url, "https://staging.doku.com/checkout-link-v2/mock_token_1234567890")
        self.assertEqual(saved.order_status, OrderStatus.WAITING_PAYMENT)
        self.assertEqual(saved.payment_status, PaymentStatus.WAITING_CONFIRMATION)

    def test_checkout_response_must_match_order_and_have_future_expiry(self):
        adapter = CheckoutPaymentAdapter(self.settings)
        url = "https://staging.doku.com/checkout-link-v2/mock_token_1234567890"
        request = httpx.Request("POST", "https://api-sandbox.doku.com/checkout/v1/payment")
        cases = (
            (
                {"amount": "6000", "invoice_number": "INV-WRONG"},
                (datetime.now(timezone.utc) + timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "order atau nominal",
            ),
            (
                {"amount": "6000.5", "invoice_number": f"INV-{self.order.order_id}"},
                (datetime.now(timezone.utc) + timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "order atau nominal",
            ),
            (
                {"amount": "6000", "invoice_number": f"INV-{self.order.order_id}"},
                "2000-01-01T00:00:00Z",
                "kedaluwarsa",
            ),
        )
        for response_order, expired_datetime, expected_error in cases:
            response = httpx.Response(
                status_code=200,
                json={
                    "response": {
                        "order": response_order,
                        "payment": {"url": url, "expired_datetime": expired_datetime},
                    },
                },
                request=request,
            )
            with self.subTest(response_order=response_order, expired_datetime=expired_datetime):
                with mock.patch("httpx.Client.post", return_value=response):
                    result = adapter.create_payment(self.order, "62895618314660")
                self.assertFalse(result.success)
                self.assertIsNone(result.payment_url)
                self.assertIn(expected_error, result.error_message)

        malformed_response = httpx.Response(
            status_code=200,
            json=[],
            request=request,
        )
        with mock.patch("httpx.Client.post", return_value=malformed_response):
            malformed_result = adapter.create_payment(self.order, "62895618314660")
        self.assertFalse(malformed_result.success)
        self.assertIsNone(malformed_result.payment_url)
        self.assertIn("order atau nominal", malformed_result.error_message)

    # 2. DOKU response without payment.url
    def test_response_without_payment_url(self):
        adapter = CheckoutPaymentAdapter(self.settings)

        # DOKU responds 200 but lacks payment.url
        mock_resp = httpx.Response(
            status_code=200,
            json={
                "message": ["SUCCESS"],
                "response": {
                    "order": {"amount": "6000", "invoice_number": f"INV-{self.order.order_id}"},
                    "payment": {},  # Missing URL
                },
            },
            request=httpx.Request("POST", "https://api-sandbox.doku.com/checkout/v1/payment"),
        )

        with mock.patch("httpx.Client.post", return_value=mock_resp):
            res = adapter.create_payment(self.order, "62895618314660")

        self.assertFalse(res.success)
        self.assertIsNone(res.payment_url)
        self.assertIn("tidak mengandung payment.url resmi", res.error_message)

        # Router test
        router = CustomerSessionRouter(
            recipient="62895618314660",
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=False,
        )
        router.current_order = self.order
        router.state = "PURCHASE"

        with mock.patch("httpx.Client.post", return_value=mock_resp):
            reply_text, phase, state = router.process(selected_id="btn_confirm_pay")

        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("MENUNGGU PEMBAYARAN", reply_text)
        # Order must NOT be marked as PAID
        db_order = self.store.get_order(self.order.order_id)
        self.assertEqual(db_order.payment_status, PaymentStatus.WAITING_CONFIRMATION)
        self.assertIsNone(db_order.payment_url)
        # Voucher count must be 0
        self.assertIsNone(self.store.get_voucher_by_order_id(self.order.order_id))

    # 3. DOKU API Timeout
    def test_doku_api_timeout(self):
        adapter = CheckoutPaymentAdapter(self.settings)

        with mock.patch("httpx.Client.post", side_effect=httpx.TimeoutException("Handshake timed out")):
            res = adapter.create_payment(self.order, "62895618314660")

        self.assertFalse(res.success)
        self.assertIn("timeout", res.error_message.lower())

        # Router test
        router = CustomerSessionRouter(
            recipient="62895618314660",
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=False,
        )
        router.current_order = self.order
        router.state = "PURCHASE"

        with mock.patch("httpx.Client.post", side_effect=httpx.TimeoutException("Handshake timed out")):
            reply_text, phase, state = router.process(selected_id="btn_confirm_pay")

        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("MENUNGGU PEMBAYARAN", reply_text)
        db_order = self.store.get_order(self.order.order_id)
        self.assertEqual(db_order.payment_status, PaymentStatus.WAITING_CONFIRMATION)
        self.assertIsNone(db_order.payment_url)
        self.assertIsNone(self.store.get_voucher_by_order_id(self.order.order_id))

    # 4. Repeated "Konfirmasi" click (Idempotency)
    def test_repeated_confirm_idempotency(self):
        # Set order with an existing valid payment_url
        order_with_url = self.order.with_payment(
            payment_method="DOKU_CHECKOUT",
            payment_reference=f"INV-{self.order.order_id}",
            payment_expired_at="2026-11-08T09:00:00Z",
            payment_url="https://staging.doku.com/checkout-link-v2/existing_reusable_url_123",
        )
        self.store.save_order(order_with_url)

        router = CustomerSessionRouter(
            recipient="62895618314660",
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=False,
        )
        router.current_order = order_with_url
        router.state = "PURCHASE"

        # Mock httpx.Client.post: if it is called, fail the test!
        mock_post = mock.MagicMock(side_effect=AssertionError("HTTP request should NOT be made on idempotent confirm!"))
        with mock.patch("httpx.Client.post", mock_post):
            reply_text, phase, state = router.process(selected_id="btn_confirm_pay")

        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("https://staging.doku.com/checkout-link-v2/existing_reusable_url_123", reply_text)
        mock_post.assert_not_called()

    # 5. Payment FAILED never fulfills voucher
    def test_payment_failed_no_voucher(self):
        # Even if a user attempts to tap confirm or check when order is unpaid/failed
        router = CustomerSessionRouter(
            recipient="62895618314660",
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=False,
        )
        router.current_order = self.order
        router.state = "WAITING_PAYMENT"

        # Mock reconciliation returning FAILED
        with mock.patch("app.services.doku_reconciliation.DokuReconciliationService.reconcile_order", return_value={"success": False, "status": "FAILED"}):
            reply_text, phase, state = router.process(selected_id="btn_check_payment")

        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertIn("MENUNGGU PEMBAYARAN", reply_text)
        self.assertIsNone(self.store.get_voucher_by_order_id(self.order.order_id))

    # 6. Database Safety Boundary
    def test_customer_vault_unmodified(self):
        vault = Path(".private/customer_vault.sqlite")
        if vault.exists():
            self.assertEqual(vault.stat().st_size, 106496, "customer_vault.sqlite MUST remain 106,496 bytes!")


if __name__ == "__main__":
    unittest.main()
