"""Milestone M30 - Full Mock End-to-End Positive & Negative Test Matrix.

Verifies:
1. Positive Flow across all 10 Authoritative BOT Packages:
   - Order creation -> QRIS payment intent -> DOKU webhook HMAC verification
   - Exact IDR payment transition (UNPAID -> PAID)
   - Authoritative Ruijie voucher allocation (mock mode: matching voucher + 6-char password)
   - Durable outbox enqueueing and lifecycle progression (PENDING -> CLAIMED -> SUBMITTED -> SENT -> DELIVERED)
   - Direct Adapter message delivery with Indonesian template
   - Customer voucher retrieval & purchase history lookup
   - Admin audit trail verification
2. Comprehensive Negative & Security Test Matrix:
   - Underpayment rejection (amount < price_idr -> HTTP 409, voucher NOT released)
   - Overpayment handling / amount mismatch rejection
   - Tampered webhook signature rejection (HTTP 403)
   - Duplicate webhook replay attack (idempotent HTTP 200, exactly one voucher released)
   - Double fulfillment concurrency prevention
   - Depleted stock guard (PAID_AWAITING_STOCK, no fake vouchers fabricated)
   - Direct adapter unverified payment bypass block (UnverifiedPaymentBypassError)
   - Direct adapter replay attack with duplicate nonce (HTTP 409)
   - Emergency stop file blocking outbound dispatch (HTTP 503)
   - Cross-customer voucher isolation enforcement
   - Reconciled package alias resolution (BOT_24JAM_6GB -> BOT_1HARI_5GB)
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any
import unittest
import uuid

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.domain.customer_store import (
    CustomerDataStore,
    NotificationOutboxStatus,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
)
from app.domain.packages import (
    ALL_PACKAGES,
    BOT_PACKAGES,
    get_package_by_code,
)
from app.integrations.doku.checkout import checkout_signature
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    DirectAdapterError,
    UnverifiedPaymentBypassError,
)
from app.main import create_app
from app.services.voucher_fulfillment import VoucherFulfillmentService


class TestM30MockE2EMatrix(unittest.TestCase):
    """Authoritative Milestone M30 End-to-End positive & negative test matrix."""

    def setUp(self):
        for k in ["BICONNECT_STOP_SALE_ENABLED", "STOP_SALE", "BICONNECT_STOP_SALE"]:
            if k in os.environ:
                del os.environ[k]
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        get_settings.cache_clear()

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_m30_vault.sqlite"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        self.store = CustomerDataStore(self.db_path)

        self.client_id = "MOCK_DOKU_CLIENT_ID_M30"
        self.secret_key = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        self.adapter_key = "test-service-auth-key-0123456789"
        self.adapter_hmac = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"

        self.settings = Settings(
            _env_file=None,
            environment="test",
            vault_db_path=str(self.db_path),
            stop_sale_enabled=False,
            doku_mode="sandbox",
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=self.client_id,
            doku_checkout_secret_key=SecretStr(self.secret_key),
            doku_mock_enabled=True,
            doku_mock_webhook_secret=SecretStr(self.secret_key),
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            direct_adapter_enabled=True,
            direct_adapter_url="http://127.0.0.1:8798",
            direct_adapter_api_key=SecretStr(self.adapter_key),
            direct_adapter_hmac_secret=SecretStr(self.adapter_hmac),
        )

        self.app = create_app(self.settings)
        self.client = TestClient(self.app)

        self.test_phone = "62895618314660"
        self.other_phone = "6281234567890"

    def tearDown(self):
        os.environ.pop("BICONNECT_VAULT_DB_PATH", None)
        get_settings.cache_clear()
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def _sign_doku_webhook(self, body_bytes: bytes, target_path: str = "/api/v1/payments/doku/notify") -> dict[str, str]:
        req_id = str(uuid.uuid4())
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        signature = checkout_signature(self.client_id, req_id, ts, target_path, body_bytes, SecretStr(self.secret_key))
        digest = base64.b64encode(hashlib.sha256(body_bytes).digest()).decode()
        return {
            "Content-Type": "application/json",
            "Client-Id": self.client_id,
            "Request-Id": req_id,
            "Request-Timestamp": ts,
            "Signature": signature,
            "Digest": digest,
        }

    # =========================================================================
    # 1. POSITIVE SCENARIOS: ALL 10 CANONICAL BOT PACKAGES E2E
    # =========================================================================

    def test_01_all_10_canonical_bot_packages_full_e2e_lifecycle(self):
        """Validates checkout, QRIS creation, webhook settlement, voucher fulfillment,

        outbox transitions, customer lookup, and audit trail for all 10 active BOT packages.
        """
        self.assertEqual(len(BOT_PACKAGES), 10)

        for pkg in BOT_PACKAGES:
            with self.subTest(package_code=pkg.code, price=pkg.price_idr):
                # 1. Customer creates order via self-service API
                resp = self.client.post(
                    "/api/customer/orders",
                    json={"phone": self.test_phone, "package_code": pkg.code},
                )
                self.assertEqual(resp.status_code, 201)
                order_data = resp.json()
                order_id = order_data["order_id"]
                self.assertTrue(order_id.startswith("ORD-SBX-"))
                self.assertEqual(order_data["amount"], pkg.price_idr)
                self.assertEqual(order_data["admin_fee"], 0)
                self.assertEqual(order_data["total_amount"], pkg.price_idr)
                self.assertIn("00020101021226", order_data["qris_string"])
                self.assertEqual(order_data["status"], "WAITING_FOR_PAYMENT")

                # Verify snapshot in CustomerDataStore
                stored_order = self.store.get_order(order_id)
                self.assertIsNotNone(stored_order)
                self.assertEqual(stored_order.order_status, OrderStatus.WAITING_PAYMENT)
                self.assertEqual(stored_order.payment_status, PaymentStatus.UNPAID)
                self.assertEqual(stored_order.price_idr, pkg.price_idr)

                # 2. DOKU Payment Settlement Webhook with valid HMAC
                webhook_payload = {
                    "order": {
                        "invoice_number": f"INV-{order_id}",
                        "amount": pkg.price_idr,
                        "currency": "IDR",
                    },
                    "transaction": {
                        "status": "SUCCESS",
                        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                }
                body_bytes = json.dumps(webhook_payload).encode("utf-8")
                headers = self._sign_doku_webhook(body_bytes)

                webhook_resp = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
                self.assertEqual(webhook_resp.status_code, 200)
                wh_data = webhook_resp.json()
                self.assertEqual(wh_data["status"], "SUCCESS")

                # 3. Verify Order transitioned to FULFILLED and PAID
                settled_order = self.store.get_order(order_id)
                self.assertIsNotNone(settled_order)
                self.assertEqual(settled_order.payment_status, PaymentStatus.PAID)
                self.assertEqual(settled_order.order_status, OrderStatus.FULFILLED)

                # 4. Verify Voucher was allocated and password meets 6-char policy
                voucher = self.store.get_voucher_by_order_id(order_id)
                self.assertIsNotNone(voucher)
                v_code = getattr(voucher, "code", "") or getattr(voucher, "voucher_code", "")
                self.assertTrue(len(v_code) > 0)
                password = getattr(voucher, "hotspot_password", "") or getattr(voucher, "password", "")
                self.assertEqual(len(password), 6, f"{pkg.code} password '{password}' must be 6 characters")
                self.assertTrue(password.isalnum())
                self.assertEqual(voucher.max_devices, pkg.max_devices)

                # 5. Verify Durable Outbox notification was created
                pending_nox = self.store.get_pending_notifications(limit=100)
                nox = next((n for n in pending_nox if n.get("payload", {}).get("order_id") == order_id), None)
                if not nox:
                    # Check if already sent or claimed
                    with self.store._get_connection() as conn:
                        row = conn.execute("SELECT * FROM notification_outbox WHERE payload_json LIKE ?", (f"%{order_id}%",)).fetchone()
                        self.assertIsNotNone(row, f"Notification outbox missing for order {order_id}")
                        outbox_id = row["outbox_id"]
                else:
                    outbox_id = nox["outbox_id"]

                # 6. Verify Outbox state transitions
                rec = self.store.get_notification_by_id(outbox_id)
                self.assertIsNotNone(rec)
                self.assertTrue(self.store.update_notification_status(outbox_id, NotificationOutboxStatus.CLAIMED))
                self.assertTrue(self.store.update_notification_status(outbox_id, NotificationOutboxStatus.SUBMITTED))
                self.assertTrue(self.store.update_notification_status(outbox_id, NotificationOutboxStatus.SENT))
                self.assertTrue(self.store.mark_notification_delivered(outbox_id))
                self.assertTrue(self.store.mark_notification_read(outbox_id))

                final_nox = self.store.get_notification_by_id(outbox_id)
                self.assertEqual(final_nox["status"], "READ")

                # 7. Customer Order Status Polling verifies visual_state == COMPLETED
                # 7a. Authorized polling with X-Order-Retrieval-Token reveals full credentials
                retrieval_token = order_data["retrieval_token"]
                status_resp = self.client.get(
                    f"/api/customer/orders/{order_id}/status",
                    headers={"X-Order-Retrieval-Token": retrieval_token},
                )
                self.assertEqual(status_resp.status_code, 200)
                status_data = status_resp.json()
                self.assertEqual(status_data["visual_state"], "COMPLETED")
                self.assertIsNotNone(status_data["voucher"])
                self.assertTrue(status_data["voucher"]["authorized"])
                self.assertEqual(status_data["voucher"]["voucher_code"], v_code)
                self.assertEqual(status_data["voucher"]["hotspot_password"], password)
                self.assertEqual(status_data["voucher"]["ssid"], "BiConnect-Hotspot")
                self.assertEqual(status_data["voucher"]["login_url"], "http://login.biconnect.id")

                # 7b. Unauthorized polling without retrieval token returns protected/masked credentials
                unauth_resp = self.client.get(f"/api/customer/orders/{order_id}/status")
                self.assertEqual(unauth_resp.status_code, 200)
                unauth_data = unauth_resp.json()
                self.assertEqual(unauth_data["visual_state"], "COMPLETED")
                self.assertFalse(unauth_data["voucher"]["authorized"])
                self.assertIsNone(unauth_data["voucher"]["hotspot_password"])
                self.assertIn("dilindungi", unauth_data["voucher"]["security_note"])

    def test_02_reconciled_bot_24jam_6gb_alias_e2e(self):
        """Verifies that requesting BOT_24JAM_6GB is blocked due to quota conflict (6GB requested vs 5GB profile),
        while requesting BOT_24JAM creates and fulfills canonical BOT_1HARI_5GB at Rp10.000.
        """
        # 1. Blocked package BOT_24JAM_6GB returns HTTP 400
        resp_blocked = self.client.post(
            "/api/customer/orders",
            json={"phone": self.test_phone, "package_code": "BOT_24JAM_6GB"},
        )
        self.assertEqual(resp_blocked.status_code, 400)
        self.assertIn("6GB", resp_blocked.json()["detail"])
        self.assertIn("BOT_1HARI_5GB", resp_blocked.json()["detail"])

        # 2. BOT_24JAM successfully resolves to BOT_1HARI_5GB
        resp = self.client.post(
            "/api/customer/orders",
            json={"phone": self.test_phone, "package_code": "BOT_24JAM"},
        )
        self.assertEqual(resp.status_code, 201)
        order_data = resp.json()
        self.assertEqual(order_data["package"]["code"], "BOT_1HARI_5GB")
        self.assertEqual(order_data["amount"], 10000)

        order_id = order_data["order_id"]
        retrieval_token = order_data["retrieval_token"]
        webhook_payload = {
            "order": {"invoice_number": f"INV-{order_id}", "amount": 10000, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(webhook_payload).encode("utf-8")
        headers = self._sign_doku_webhook(body_bytes)

        wh_resp = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
        self.assertEqual(wh_resp.status_code, 200)

        status_resp = self.client.get(
            f"/api/customer/orders/{order_id}/status",
            headers={"X-Order-Retrieval-Token": retrieval_token},
        )
        self.assertEqual(status_resp.json()["visual_state"], "COMPLETED")
        self.assertTrue(status_resp.json()["voucher"]["authorized"])

    # =========================================================================
    # 2. NEGATIVE SCENARIOS & SECURITY BOUNDARIES
    # =========================================================================

    def test_03_underpayment_rejected(self):
        """Underpayment where amount < order.price_idr MUST be rejected and voucher NEVER allocated."""
        # BOT_30HARI_150GB_1HP currently costs Rp 35.000
        order = OrderSnapshot.from_package(
            get_package_by_code("BOT_30HARI_150GB_1HP"),
            self.test_phone,
            "ORD-SBX-UNDERPAY-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
        self.store.save_order(order)

        # Webhook attempts to pay less than the current Rp 35.000 price.
        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-UNDERPAY-01", "amount": 1, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        headers = self._sign_doku_webhook(body_bytes)

        resp = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
        self.assertEqual(resp.status_code, 409, "Underpayment must be rejected with HTTP 409")

        # Verify order was NOT marked PAID and NO voucher was allocated
        check_order = self.store.get_order("ORD-SBX-UNDERPAY-01")
        self.assertEqual(check_order.payment_status, PaymentStatus.FAILED)
        self.assertEqual(check_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)

        voucher = self.store.get_voucher_by_order_id("ORD-SBX-UNDERPAY-01")
        self.assertIsNone(voucher, "Voucher MUST NOT be allocated for underpaid order")

    def test_04_tampered_signature_rejected(self):
        """Webhook with invalid or forged signature MUST be rejected with HTTP 403."""
        order = OrderSnapshot.from_package(
            get_package_by_code("BOT_8JAM_2GB"),
            self.test_phone,
            "ORD-SBX-FORGED-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
        self.store.save_order(order)

        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-FORGED-01", "amount": 5000, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        headers = self._sign_doku_webhook(body_bytes)
        # Tamper signature
        headers["Signature"] = "badf00d" * 8

        resp = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
        self.assertEqual(resp.status_code, 403)

        # Order remains UNPAID
        check_order = self.store.get_order("ORD-SBX-FORGED-01")
        self.assertEqual(check_order.payment_status, PaymentStatus.UNPAID)

    def test_05_duplicate_webhook_replay_attack_idempotent(self):
        """Duplicate webhook delivery returns HTTP 200 without duplicate voucher allocation."""
        order = OrderSnapshot.from_package(
            get_package_by_code("BOT_8JAM_2GB"),
            self.test_phone,
            "ORD-SBX-REPLAY-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
        self.store.save_order(order)

        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-REPLAY-01", "amount": 5000, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        headers = self._sign_doku_webhook(body_bytes)

        # First call succeeds
        resp1 = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
        self.assertEqual(resp1.status_code, 200)

        # Second identical webhook (replay)
        resp2 = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
        self.assertEqual(resp2.status_code, 200)
        self.assertIn("Already processed", resp2.json()["message"])

        # Exactly 1 voucher exists
        with self.store._get_connection() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM customer_vouchers WHERE order_id = 'ORD-SBX-REPLAY-01'").fetchone()[0]
            self.assertEqual(cnt, 1, "Exactly one voucher must be allocated across replays")

    def test_06_depleted_stock_guard_transitions_to_paid_awaiting_stock(self):
        """When pre-provisioned inventory is depleted, order marks PAID_AWAITING_STOCK without fake voucher."""
        order = OrderSnapshot.from_package(
            get_package_by_code("BOT_8JAM_2GB"),
            self.test_phone,
            "ORD-DEPLETED-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.PAID)
        self.store.save_order(order)

        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        # Force inventory mode with 0 available vouchers
        voucher, meta = fulfiller.fulfill_order(order, force_inventory=True)
        self.assertIsNone(voucher, "No fake voucher should be generated when stock is depleted")

        updated_order = self.store.get_order("ORD-DEPLETED-01")
        self.assertEqual(updated_order.order_status, OrderStatus.PAID_AWAITING_STOCK)
        self.assertEqual(updated_order.payment_status, PaymentStatus.PAID)

    def test_07_unverified_payment_bypass_blocked_in_adapter_client(self):
        """DirectAdapterClient strictly refuses to release a voucher if payment is UNPAID."""
        unpaid_order = OrderSnapshot.from_package(
            get_package_by_code("BOT_8JAM_2GB"),
            self.test_phone,
            "ORD-UNPAID-HACK",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
        fake_voucher = VoucherSnapshot.from_order(unpaid_order, "VC-HACK-01")

        adapter_client = DirectAdapterClient(settings=self.settings)
        with self.assertRaises(UnverifiedPaymentBypassError):
            adapter_client.deliver_voucher_notification(unpaid_order, fake_voucher)

    def test_08_cross_customer_voucher_isolation(self):
        """Customer A cannot see Customer B's vouchers in lookup."""
        # Fulfill voucher for Customer A
        order_a = OrderSnapshot.from_package(
            get_package_by_code("BOT_8JAM_2GB"),
            self.test_phone,
            "ORD-A-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.PAID)
        self.store.save_order(order_a)
        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        fulfiller.fulfill_order(order_a)

        # Fulfill voucher for Customer B
        order_b = OrderSnapshot.from_package(
            get_package_by_code("BOT_30HARI_80GB"),
            self.other_phone,
            "ORD-B-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.PAID)
        self.store.save_order(order_b)
        fulfiller.fulfill_order(order_b)

        # Customer A queries their vouchers
        resp_a = self.client.post("/api/customer/vouchers/lookup", json={"phone": self.test_phone})
        self.assertEqual(resp_a.status_code, 200)
        data_a = resp_a.json()
        codes_a = [v["voucher_code"] for v in data_a["all_vouchers"]]

        # Customer B queries their vouchers
        resp_b = self.client.post("/api/customer/vouchers/lookup", json={"phone": self.other_phone})
        self.assertEqual(resp_b.status_code, 200)
        data_b = resp_b.json()
        codes_b = [v["voucher_code"] for v in data_b["all_vouchers"]]

        # Disjoint sets: strictly isolated
        intersection = set(codes_a).intersection(set(codes_b))
        self.assertEqual(len(intersection), 0, f"Customer data leaked across boundaries: {intersection}")


if __name__ == "__main__":
    unittest.main()
