"""Integration Tests for DOKU Webhook Notification Handlers and Fulfillment Security."""
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import unittest
import uuid

from fastapi import HTTPException
from pydantic import SecretStr

from app.api.doku_webhook import (
    process_checkout_notification,
    process_snap_va_notification,
)
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.integrations.doku.checkout import checkout_signature
from app.integrations.doku.snap_auth import snap_symmetric_signature


class DokuNotificationWebhookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_db_path = Path(__file__).resolve().parent / "test_isolated_vault.sqlite"
        cls.store = CustomerDataStore(db_path=cls.test_db_path)

    def setUp(self):
        self.checkout_client_id = "MOCK-DOKU-CLIENT-ID"
        self.checkout_secret = SecretStr(secrets.token_urlsafe(32))
        self.snap_client_id = "MOCK-SNAP-CLIENT-ID"
        self.snap_secret = SecretStr(secrets.token_urlsafe(32))

        self.settings = Settings(
            environment="test",
            database_url=None,
            doku_mode="sandbox",
            doku_checkout_client_id=SecretStr(self.checkout_client_id),
            doku_checkout_secret_key=self.checkout_secret,
            doku_checkout_access_confirmed=True,
            doku_snap_client_id=SecretStr(self.snap_client_id),
            doku_snap_client_secret=self.snap_secret,
            doku_snap_access_confirmed=True,
        )

        # Create staged order
        self.pkg = get_package_by_code("3HARI_12GB")  # Rp22.000
        self.order_id = f"ORD-TEST-{uuid.uuid4().hex[:6].upper()}"
        self.order = OrderSnapshot.from_package(self.pkg, "6281299991111", self.order_id)
        self.store.save_order(self.order)

    def test_checkout_notification_valid_signature_transitions_paid_and_fulfills(self):
        body_dict = {
            "order": {
                "invoice_number": f"INV-{self.order_id}",
                "amount": 22000,
            },
            "transaction": {
                "status": "SUCCESS",
                "date": "2026-11-07T16:45:00Z",
            },
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = f"REQ-{uuid.uuid4().hex[:8]}"
        target_path = "/api/v1/payments/doku/notify"

        sig = checkout_signature(
            client_id=self.checkout_client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target=target_path,
            body=body_bytes,
            secret=self.checkout_secret,
        )

        headers = {
            "client-id": self.checkout_client_id,
            "request-id": request_id,
            "request-timestamp": timestamp,
            "signature": sig,
            "content-type": "application/json",
        }

        res = process_checkout_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["order_id"], self.order_id)

        # Verify database state
        saved_order = self.store.get_order(self.order_id)
        self.assertEqual(saved_order.payment_status, PaymentStatus.PAID)
        self.assertEqual(saved_order.order_status, OrderStatus.FULFILLED)

        # Verify voucher fulfilled
        voucher = self.store.get_voucher_by_order_id(self.order_id)
        self.assertIsNotNone(voucher)
        self.assertEqual(voucher.package_code, "3HARI_12GB")
        self.assertEqual(voucher.quota_mb, 12288)

        # Idempotent replay: sending same notification again returns 200 without creating duplicate
        replay_res = process_checkout_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )
        self.assertEqual(replay_res["status"], "SUCCESS")
        self.assertEqual(replay_res["message"], "Already processed")

    def test_checkout_notification_rejects_invalid_signature(self):
        body_dict = {
            "order": {"invoice_number": f"INV-{self.order_id}", "amount": 22000},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        headers = {
            "client-id": self.checkout_client_id,
            "request-id": "REQ-INVALID",
            "request-timestamp": timestamp,
            "signature": "HMACSHA256=FORGED_SIGNATURE_STRING",
            "content-type": "application/json",
        }

        with self.assertRaises(HTTPException) as ctx:
            process_checkout_notification(
                raw_body=body_bytes,
                headers=headers,
                target_path="/api/v1/payments/doku/notify",
                settings=self.settings,
                store=self.store,
            )
        self.assertEqual(ctx.exception.status_code, 403)

        # Order must remain unfulfilled
        saved_order = self.store.get_order(self.order_id)
        self.assertEqual(saved_order.payment_status, PaymentStatus.UNPAID)

    def test_checkout_notification_rejects_amount_mismatch(self):
        # Order requires Rp22.000, callback tries to pay Rp20.000
        body_dict = {
            "order": {
                "invoice_number": f"INV-{self.order_id}",
                "amount": 20000,
            },
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = f"REQ-{uuid.uuid4().hex[:8]}"
        target_path = "/api/v1/payments/doku/notify"

        sig = checkout_signature(
            client_id=self.checkout_client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target=target_path,
            body=body_bytes,
            secret=self.checkout_secret,
        )

        headers = {
            "client-id": self.checkout_client_id,
            "request-id": request_id,
            "request-timestamp": timestamp,
            "signature": sig,
            "content-type": "application/json",
        }

        with self.assertRaises(HTTPException) as ctx:
            process_checkout_notification(
                raw_body=body_bytes,
                headers=headers,
                target_path=target_path,
                settings=self.settings,
                store=self.store,
            )
        self.assertEqual(ctx.exception.status_code, 409)

        # Order is marked as FULFILLMENT_MISMATCH and never fulfilled
        saved_order = self.store.get_order(self.order_id)
        self.assertEqual(saved_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        voucher = self.store.get_voucher_by_order_id(self.order_id)
        self.assertIsNone(voucher)

    def test_snap_va_notification_transitions_paid_and_returns_snap_contract(self):
        target_path = "/api/v1/payments/doku/snap-va/notify"
        va_order_id = f"ORD-VA-{uuid.uuid4().hex[:6].upper()}"
        va_order = OrderSnapshot.from_package(self.pkg, "6281299992222", va_order_id)
        self.store.save_order(va_order)

        body_dict = {
            "partnerServiceId": "999",
            "customerNo": "81299992222",
            "virtualAccountNo": "99981299992222",
            "virtualAccountName": "BiConnect Hotspot",
            "trxId": va_order_id,
            "paidAmount": {
                "value": "22000.00",
                "currency": "IDR",
            },
            "paymentFlagStatus": "00",
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

        sig = snap_symmetric_signature(
            method="POST",
            path=target_path,
            token="",
            body=body_bytes,
            timestamp=timestamp,
            client_secret=self.snap_secret,
        )

        headers = {
            "x-partner-id": self.snap_client_id,
            "x-timestamp": timestamp,
            "x-signature": sig,
            "content-type": "application/json",
        }

        data = process_snap_va_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )

        self.assertEqual(data["responseCode"], "2002500")
        self.assertEqual(data["responseMessage"], "Successful")
        self.assertEqual(data["virtualAccountData"]["trxId"], va_order_id)

        # Verify database state
        saved_order = self.store.get_order(va_order_id)
        self.assertEqual(saved_order.payment_status, PaymentStatus.PAID)
        self.assertEqual(saved_order.order_status, OrderStatus.FULFILLED)

        # Verify voucher fulfilled
        voucher = self.store.get_voucher_by_order_id(va_order_id)
        self.assertIsNotNone(voucher)
        self.assertEqual(voucher.quota_mb, 12288)

        # Idempotent replay
        replay_data = process_snap_va_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )
        self.assertEqual(replay_data["responseCode"], "2002500")

    def test_snap_va_notification_rejects_invalid_signature(self):
        target_path = "/api/v1/payments/doku/snap-va/notify"
        va_order_id = f"ORD-VA-{uuid.uuid4().hex[:6].upper()}"
        va_order = OrderSnapshot.from_package(self.pkg, "6281299993333", va_order_id)
        self.store.save_order(va_order)

        body_dict = {
            "partnerServiceId": "999",
            "customerNo": "81299993333",
            "virtualAccountNo": "99981299993333",
            "trxId": va_order_id,
            "paidAmount": {"value": "22000.00", "currency": "IDR"},
            "paymentFlagStatus": "00",
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

        headers = {
            "x-partner-id": self.snap_client_id,
            "x-timestamp": timestamp,
            "x-signature": "tampered_signature_bytes",
            "content-type": "application/json",
        }

        with self.assertRaises(HTTPException) as ctx:
            process_snap_va_notification(
                raw_body=body_bytes,
                headers=headers,
                target_path=target_path,
                settings=self.settings,
                store=self.store,
            )
        self.assertEqual(ctx.exception.status_code, 403)

        saved_order = self.store.get_order(va_order_id)
        self.assertEqual(saved_order.payment_status, PaymentStatus.UNPAID)

    def test_snap_va_notification_rejects_amount_mismatch(self):
        target_path = "/api/v1/payments/doku/snap-va/notify"
        va_order_id = f"ORD-VA-{uuid.uuid4().hex[:6].upper()}"
        va_order = OrderSnapshot.from_package(self.pkg, "6281299994444", va_order_id)
        self.store.save_order(va_order)

        # Expected Rp22.000, but paying Rp15.000
        body_dict = {
            "partnerServiceId": "999",
            "customerNo": "81299994444",
            "virtualAccountNo": "99981299994444",
            "trxId": va_order_id,
            "paidAmount": {"value": "15000.00", "currency": "IDR"},
            "paymentFlagStatus": "00",
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

        sig = snap_symmetric_signature(
            method="POST",
            path=target_path,
            token="",
            body=body_bytes,
            timestamp=timestamp,
            client_secret=self.snap_secret,
        )

        headers = {
            "x-partner-id": self.snap_client_id,
            "x-timestamp": timestamp,
            "x-signature": sig,
            "content-type": "application/json",
        }

        with self.assertRaises(HTTPException) as ctx:
            process_snap_va_notification(
                raw_body=body_bytes,
                headers=headers,
                target_path=target_path,
                settings=self.settings,
                store=self.store,
            )
        self.assertEqual(ctx.exception.status_code, 409)

        saved_order = self.store.get_order(va_order_id)
        self.assertEqual(saved_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        voucher = self.store.get_voucher_by_order_id(va_order_id)
        self.assertIsNone(voucher)

    def test_checkout_notification_qris_with_snap_origin_api_format(self):
        """Verifies QRIS Non-SNAP webhook containing additional_info.origin.apiFormat='SNAP'."""
        qris_order_id = f"ORD-QRIS-{uuid.uuid4().hex[:6].upper()}"
        qris_order = OrderSnapshot.from_package(self.pkg, "6281299995555", qris_order_id)
        self.store.save_order(qris_order)

        body_dict = {
            "service": {"id": "ONLINE"},
            "channel": {"id": "QRIS"},
            "order": {
                "invoice_number": f"INV-{qris_order_id}",
                "amount": 22000,
            },
            "transaction": {
                "status": "SUCCESS",
                "date": "2026-11-07T16:45:00Z",
            },
            "additional_info": {
                "channelId": "QRIS",
                "origin": {
                    "source": "direct",
                    "system": "doku-payment-system",
                    "product": "CHECKOUT",
                    "apiFormat": "SNAP",
                },
            },
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = f"REQ-{uuid.uuid4().hex[:8]}"
        target_path = "/api/v1/payments/doku/notify"

        sig = checkout_signature(
            client_id=self.checkout_client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target=target_path,
            body=body_bytes,
            secret=self.checkout_secret,
        )

        headers = {
            "client-id": self.checkout_client_id,
            "request-id": request_id,
            "request-timestamp": timestamp,
            "signature": sig,
            "content-type": "application/json",
        }

        res = process_checkout_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["order_id"], qris_order_id)

        saved = self.store.get_order(qris_order_id)
        self.assertEqual(saved.payment_status, PaymentStatus.PAID)
        self.assertEqual(saved.order_status, OrderStatus.FULFILLED)

        voucher = self.store.get_voucher_by_order_id(qris_order_id)
        self.assertIsNotNone(voucher)
        self.assertEqual(voucher.quota_mb, 12288)

    def test_checkout_notification_virtual_account_payload(self):
        """Verifies Non-SNAP Virtual Account webhook containing virtual_account_info."""
        va_order_id = f"ORD-VA-NS-{uuid.uuid4().hex[:6].upper()}"
        va_order = OrderSnapshot.from_package(self.pkg, "6281299996666", va_order_id)
        self.store.save_order(va_order)

        body_dict = {
            "service": {"id": "ONLINE"},
            "acquirer": {"id": "BANK_MANDIRI"},
            "channel": {"id": "VIRTUAL_ACCOUNT"},
            "order": {
                "invoice_number": f"INV-{va_order_id}",
                "amount": 22000,
            },
            "virtual_account_info": {
                "virtual_account_number": "88880123456789",
            },
            "transaction": {
                "status": "SUCCESS",
                "date": "2026-11-07T16:45:00Z",
            },
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = f"REQ-{uuid.uuid4().hex[:8]}"
        target_path = "/api/v1/payments/doku/notify"

        sig = checkout_signature(
            client_id=self.checkout_client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target=target_path,
            body=body_bytes,
            secret=self.checkout_secret,
        )

        headers = {
            "client-id": self.checkout_client_id,
            "request-id": request_id,
            "request-timestamp": timestamp,
            "signature": sig,
            "content-type": "application/json",
        }

        res = process_checkout_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )

        self.assertEqual(res["status"], "SUCCESS")
        saved = self.store.get_order(va_order_id)
        self.assertEqual(saved.payment_status, PaymentStatus.PAID)
        voucher = self.store.get_voucher_by_order_id(va_order_id)
        self.assertIsNotNone(voucher)

    def test_checkout_notification_emoney_payload(self):
        """Verifies Non-SNAP E-Money / E-Wallet webhook containing emoney_info."""
        ewallet_order_id = f"ORD-EW-{uuid.uuid4().hex[:6].upper()}"
        ewallet_order = OrderSnapshot.from_package(self.pkg, "6281299997777", ewallet_order_id)
        self.store.save_order(ewallet_order)

        body_dict = {
            "service": {"id": "ONLINE"},
            "channel": {"id": "EMONEY"},
            "order": {
                "invoice_number": f"INV-{ewallet_order_id}",
                "amount": 22000,
            },
            "emoney_info": {
                "channel": "SHOPEEPAY",
            },
            "transaction": {
                "status": "SUCCESS",
                "date": "2026-11-07T16:45:00Z",
            },
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = f"REQ-{uuid.uuid4().hex[:8]}"
        target_path = "/api/v1/payments/doku/notify"

        sig = checkout_signature(
            client_id=self.checkout_client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target=target_path,
            body=body_bytes,
            secret=self.checkout_secret,
        )

        headers = {
            "client-id": self.checkout_client_id,
            "request-id": request_id,
            "request-timestamp": timestamp,
            "signature": sig,
            "content-type": "application/json",
        }

        res = process_checkout_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )

        self.assertEqual(res["status"], "SUCCESS")
        saved = self.store.get_order(ewallet_order_id)
        self.assertEqual(saved.payment_status, PaymentStatus.PAID)
        voucher = self.store.get_voucher_by_order_id(ewallet_order_id)
        self.assertIsNotNone(voucher)

    def test_checkout_notification_failed_status_does_not_fulfill(self):
        """Verifies that transaction status 'FAILED' does not mark order PAID or issue voucher."""
        failed_order_id = f"ORD-FAIL-{uuid.uuid4().hex[:6].upper()}"
        failed_order = OrderSnapshot.from_package(self.pkg, "6281299998888", failed_order_id)
        self.store.save_order(failed_order)

        body_dict = {
            "order": {
                "invoice_number": f"INV-{failed_order_id}",
                "amount": 22000,
            },
            "transaction": {
                "status": "FAILED",
                "date": "2026-11-07T16:45:00Z",
            },
        }
        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = f"REQ-{uuid.uuid4().hex[:8]}"
        target_path = "/api/v1/payments/doku/notify"

        sig = checkout_signature(
            client_id=self.checkout_client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target=target_path,
            body=body_bytes,
            secret=self.checkout_secret,
        )

        headers = {
            "client-id": self.checkout_client_id,
            "request-id": request_id,
            "request-timestamp": timestamp,
            "signature": sig,
            "content-type": "application/json",
        }

        res = process_checkout_notification(
            raw_body=body_bytes,
            headers=headers,
            target_path=target_path,
            settings=self.settings,
            store=self.store,
        )

        self.assertEqual(res["status"], "IGNORED")
        saved = self.store.get_order(failed_order_id)
        self.assertEqual(saved.payment_status, PaymentStatus.UNPAID)
        voucher = self.store.get_voucher_by_order_id(failed_order_id)
        self.assertIsNone(voucher)


if __name__ == "__main__":
    unittest.main()
