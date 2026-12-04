"""Unit Tests for DOKU Reconciliation Service.

Verifies:
1. Reconciling unknown order returns error.
2. Successful DOKU Check Status API response authorizes and fulfills order with 1 voucher.
3. Strict exact nominal verification: mismatch transitions to FULFILLMENT_MISMATCH and issues 0 vouchers.
4. Non-success gateway status leaves order unfulfilled.
5. Idempotent re-runs preserve single voucher without duplication.
6. Safe WhatsApp delivery allowlist boundary.
"""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.services.doku_reconciliation import DokuReconciliationService


class DokuReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db_path = Path(self.temp_dir.name) / "test_reconcile_vault.sqlite"
        self.store = CustomerDataStore(db_path=self.db_path)
        self.settings = Settings(
            environment="test",
            doku_mode="sandbox",
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=SecretStr("BRN-0263-TEST"),
            doku_checkout_secret_key=SecretStr("SK-TEST-SECRET-1234567890"),
            api_co_id_mode="PILOT",
            api_co_id_api_key=SecretStr("synthetic-api-key-not-a-real-credential"),
            api_co_id_sender_e164=SecretStr("6285121114667"),
            api_co_id_test_recipient=SecretStr("62895618314660"),
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
        )
        self.phone = "62895618314660"

    def tearDown(self):
        if self.db_path.exists():
            self.db_path.unlink(missing_ok=True)

    def test_01_reconcile_unknown_order_returns_error(self):
        service = DokuReconciliationService(settings=self.settings, store=self.store)
        res = service.reconcile_order("ORD-NON-EXISTENT-999")
        self.assertFalse(res["success"])
        self.assertEqual(res["error"], "ORDER_NOT_FOUND")

    def test_02_reconcile_success_authorizes_and_fulfills_voucher(self):
        # 1. Create order for 5GB (Rp11.000)
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-TEST11K").with_payment(
            "BRI_VA", payment_reference="INV-ORD-SBX-TEST11K"
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        # 2. Mock DOKU Check Status API response
        mock_doku_response = {
            "http_status": 200,
            "is_success": True,
            "order": {
                "invoice_number": "INV-ORD-SBX-TEST11K",
                "amount": 11000,
            },
            "transaction": {
                "status": "SUCCESS",
                "date": "2026-11-08T03:00:00Z",
            },
            "channel": {
                "id": "VIRTUAL_ACCOUNT_BRI",
            },
        }

        service = DokuReconciliationService(settings=self.settings, store=self.store)
        with patch.object(service, "query_status_api", return_value=mock_doku_response):
            res = service.reconcile_order(order.order_id)

        self.assertTrue(res["success"])
        self.assertTrue(res["reconciled"])
        self.assertFalse(res["already_paid"])
        self.assertTrue(res["voucher_created"])
        self.assertIsNotNone(res["voucher_code"])

        # Check vault state
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(db_order.payment_status, PaymentStatus.PAID)

        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 1)
        self.assertEqual(vouchers[0].quota_mb, 5120)

    def test_03_reconcile_idempotency_prevents_duplicate_vouchers(self):
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-IDEMP").with_payment(
            "BRI_VA", payment_reference="INV-ORD-SBX-IDEMP"
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        mock_doku_response = {
            "http_status": 200,
            "is_success": True,
            "order": {"invoice_number": "INV-ORD-SBX-IDEMP", "amount": 11000},
            "transaction": {"status": "SUCCESS"},
        }

        service = DokuReconciliationService(settings=self.settings, store=self.store)
        with patch.object(service, "query_status_api", return_value=mock_doku_response):
            # First run
            res1 = service.reconcile_order(order.order_id)
            self.assertTrue(res1["success"])
            self.assertTrue(res1["voucher_created"])

            # Second run (replay)
            res2 = service.reconcile_order(order.order_id)
            self.assertTrue(res2["success"])
            self.assertFalse(res2["reconciled"])
            self.assertTrue(res2["already_paid"])

        # Still exactly 1 voucher in store
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 1)

    def test_04_reconcile_amount_mismatch_blocks_fulfillment(self):
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-MISMATCH").with_payment(
            "BRI_VA", payment_reference="INV-ORD-SBX-MISMATCH"
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        # Gateway returns nominal 6000 instead of 11000
        mock_doku_response = {
            "http_status": 200,
            "is_success": True,
            "order": {"invoice_number": "INV-ORD-SBX-MISMATCH", "amount": 6000},
            "transaction": {"status": "SUCCESS"},
        }

        service = DokuReconciliationService(settings=self.settings, store=self.store)
        with patch.object(service, "query_status_api", return_value=mock_doku_response):
            res = service.reconcile_order(order.order_id)

        self.assertFalse(res["success"])
        self.assertEqual(res["error"], "AMOUNT_MISMATCH")

        # Order must be marked FULFILLMENT_MISMATCH, 0 vouchers
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(db_order.payment_status, PaymentStatus.FAILED)

        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 0)

    def test_05_reconcile_non_success_status_does_not_fulfill(self):
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-PENDING").with_payment(
            "BRI_VA", payment_reference="INV-ORD-SBX-PENDING"
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        mock_doku_response = {
            "http_status": 200,
            "is_success": True,
            "order": {"invoice_number": "INV-ORD-SBX-PENDING", "amount": 11000},
            "transaction": {"status": "PENDING"},
        }

        service = DokuReconciliationService(settings=self.settings, store=self.store)
        with patch.object(service, "query_status_api", return_value=mock_doku_response):
            res = service.reconcile_order(order.order_id)

        self.assertFalse(res["success"])
        self.assertEqual(res["error"], "PAYMENT_NOT_SUCCESS")

        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.WAITING_PAYMENT)
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    def test_06_reconcile_with_whatsapp_notification_dispatch(self):
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-WAOK").with_payment(
            "BRI_VA", payment_reference="INV-ORD-SBX-WAOK"
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        mock_doku_response = {
            "http_status": 200,
            "is_success": True,
            "order": {"invoice_number": "INV-ORD-SBX-WAOK", "amount": 11000},
            "transaction": {"status": "SUCCESS"},
        }

        service = DokuReconciliationService(settings=self.settings, store=self.store)
        with patch.object(service, "query_status_api", return_value=mock_doku_response), \
             patch("httpx.Client.post") as mock_post:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_post.return_value = mock_resp

            res = service.reconcile_order(order.order_id, notify_whatsapp=True)

            self.assertTrue(res["success"])
            self.assertTrue(res["whatsapp_dispatched"])
            self.assertIsNone(res["whatsapp_error"])
            mock_post.assert_called_once()
            call_kwargs = mock_post.call_args[1]
            self.assertIn("VC-5GB-", call_kwargs["json"]["content"])
            self.assertEqual(call_kwargs["json"]["phone_number"], self.phone)

    def test_07_reconcile_whatsapp_notification_blocked_for_unallowed_customer(self):
        # Order belongs to an unallowed phone number in PILOT mode
        unallowed_phone = "6281200008792"
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, unallowed_phone, "ORD-SBX-WABLOCK").with_payment(
            "BRI_VA", payment_reference="INV-ORD-SBX-WABLOCK"
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        mock_doku_response = {
            "http_status": 200,
            "is_success": True,
            "order": {"invoice_number": "INV-ORD-SBX-WABLOCK", "amount": 11000},
            "transaction": {"status": "SUCCESS"},
        }

        service = DokuReconciliationService(settings=self.settings, store=self.store)
        with patch.object(service, "query_status_api", return_value=mock_doku_response), \
             patch("httpx.Client.post") as mock_post:
            res = service.reconcile_order(order.order_id, notify_whatsapp=True)

            self.assertTrue(res["success"])
            self.assertFalse(res["whatsapp_dispatched"])
            self.assertEqual(res["whatsapp_error"], "RECIPIENT_NOT_IN_PILOT_ALLOWLIST")
            # Must NOT call external WhatsApp HTTP send
            mock_post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
