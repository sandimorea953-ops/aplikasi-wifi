"""Milestone M30.1 - Comprehensive Checkout Credential Retrieval Security Suite.

Verifies:
1. High-entropy, time-limited, order-scoped retrieval token generated at checkout.
2. Polling /orders/{id}/status requires retrieval token for unmasked credentials.
3. Phone number matching alone at /vouchers/lookup NEVER reveals unmasked credentials (passwords masked).
4. Providing valid order retrieval token unlocks unmasked voucher credentials.
5. Cross-customer access attempts fail (Token for Order A cannot unlock Order B).
6. Token guessing / brute force rejection (timing-safe HMAC comparison).
7. Expired token rejection (outside 24h lifetime window).
8. Token reuse / repeated retrieval allowed within lifetime window.
9. Unpaid order token presentation does NOT reveal voucher credentials.
10. DirectAdapterClient authoritative database validation prevents client-fabricated in-memory PAID bypass.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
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
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.domain.customer_store import (
    CustomerDataStore,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
)
from app.domain.packages import get_package_by_code
from app.integrations.doku.checkout import checkout_signature
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    UnverifiedPaymentBypassError,
)
from app.main import create_app
from app.services.voucher_fulfillment import VoucherFulfillmentService


class TestM301CheckoutSecurity(unittest.TestCase):
    """Rigorous security verification for customer checkout credential scoping and retrieval."""

    def setUp(self):
        for k in ["BICONNECT_STOP_SALE_ENABLED", "STOP_SALE", "BICONNECT_STOP_SALE"]:
            os.environ.pop(k, None)
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        get_settings.cache_clear()

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_m30_1_vault.sqlite"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        self.store = CustomerDataStore(self.db_path)

        self.client_id = "MOCK_DOKU_CLIENT_ID_M30_1"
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

        self.phone_a = "62895618314660"
        self.phone_b = "6281234567890"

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

    def _create_and_fulfill_order(self, phone: str, package_code: str = "BOT_8JAM_2GB") -> tuple[str, str, VoucherSnapshot]:
        """Helper to create an order, settle payment via DOKU webhook, and return order_id, token, and voucher."""
        resp = self.client.post("/api/customer/orders", json={"phone": phone, "package_code": package_code})
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        order_id = data["order_id"]
        retrieval_token = data["retrieval_token"]
        pkg = get_package_by_code(package_code)

        # Settle via webhook
        payload = {
            "order": {"invoice_number": f"INV-{order_id}", "amount": pkg.price_idr, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        headers = self._sign_doku_webhook(body_bytes)
        wh_resp = self.client.post("/api/v1/payments/doku/notify", content=body_bytes, headers=headers)
        self.assertEqual(wh_resp.status_code, 200)

        voucher = self.store.get_voucher_by_order_id(order_id)
        self.assertIsNotNone(voucher)
        return order_id, retrieval_token, voucher

    # =========================================================================
    # TESTS
    # =========================================================================

    def test_01_token_generation_at_checkout(self):
        """High-entropy, 256-bit URL-safe retrieval token generated at checkout with 24h TTL."""
        resp = self.client.post("/api/customer/orders", json={"phone": self.phone_a, "package_code": "BOT_8JAM_2GB"})
        self.assertEqual(resp.status_code, 201)
        data = resp.json()

        self.assertIn("retrieval_token", data)
        self.assertIn("retrieval_token_expires_at", data)
        token = data["retrieval_token"]
        # URL-safe base64 of 32 bytes gives 43 characters
        self.assertGreaterEqual(len(token), 32)

        # Verify token in database
        order_id = data["order_id"]
        is_valid, reason = self.store.validate_order_retrieval_token(order_id, token)
        self.assertTrue(is_valid)
        self.assertEqual(reason, "VALID")

        # Expiry is ~24 hours from now
        exp_dt = datetime.fromisoformat(data["retrieval_token_expires_at"])
        delta = exp_dt - datetime.now(timezone.utc)
        self.assertGreater(delta.total_seconds(), 86000)
        self.assertLessEqual(delta.total_seconds(), 86400)

    def test_02_polling_status_requires_token_for_unmasked_credentials(self):
        """Polling /orders/{id}/status without token redacts credentials; valid token discloses them."""
        order_id, token, voucher = self._create_and_fulfill_order(self.phone_a)

        # 1. Without Token: Masked credentials, password is None
        resp_unauthed = self.client.get(f"/api/customer/orders/{order_id}/status")
        self.assertEqual(resp_unauthed.status_code, 200)
        data_unauthed = resp_unauthed.json()
        self.assertEqual(data_unauthed["visual_state"], "COMPLETED")
        self.assertFalse(data_unauthed["voucher"]["authorized"])
        self.assertIsNone(data_unauthed["voucher"]["hotspot_password"])
        self.assertIn("dilindungi", data_unauthed["voucher"]["security_note"])
        self.assertIn("***", data_unauthed["voucher"]["voucher_code"])

        # 2. With Token in Header: Full unmasked credentials
        resp_header = self.client.get(
            f"/api/customer/orders/{order_id}/status",
            headers={"X-Order-Retrieval-Token": token},
        )
        self.assertEqual(resp_header.status_code, 200)
        data_header = resp_header.json()
        self.assertTrue(data_header["voucher"]["authorized"])
        self.assertEqual(data_header["voucher"]["voucher_code"], voucher.code)
        self.assertEqual(data_header["voucher"]["hotspot_password"], voucher.hotspot_password)

        # 3. With Token in Query Param: Full unmasked credentials
        resp_query = self.client.get(f"/api/customer/orders/{order_id}/status?token={token}")
        self.assertEqual(resp_query.status_code, 200)
        data_query = resp_query.json()
        self.assertTrue(data_query["voucher"]["authorized"])
        self.assertEqual(data_query["voucher"]["hotspot_password"], voucher.hotspot_password)

    def test_03_phone_only_lookup_masks_hotspot_password(self):
        """Phone number matching alone NEVER reveals unmasked credentials at /vouchers/lookup."""
        order_id, _, voucher = self._create_and_fulfill_order(self.phone_a)

        resp = self.client.post("/api/customer/vouchers/lookup", json={"phone": self.phone_a})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertFalse(data["authorized"])
        self.assertIsNotNone(data["security_notice"])
        self.assertIn("dilindungi", data["security_notice"])

        for v in data["active_vouchers"]:
            self.assertTrue(v["credentials_protected"])
            self.assertIsNone(v["hotspot_password"])
            self.assertIn("***", v["voucher_code"])

        for v in data["all_vouchers"]:
            self.assertTrue(v["credentials_protected"])
            self.assertIsNone(v["hotspot_password"])

    def test_04_token_lookup_unlocks_voucher(self):
        """Providing valid order_id + retrieval_token unlocks unmasked credentials in lookup."""
        order_id, token, voucher = self._create_and_fulfill_order(self.phone_a)

        resp = self.client.post(
            "/api/customer/vouchers/lookup",
            json={"phone": self.phone_a, "order_id": order_id, "retrieval_token": token},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertTrue(data["authorized"])
        self.assertEqual(data["status"], "AUTHORIZED")
        self.assertIn("voucher", data)
        self.assertEqual(data["voucher"]["voucher_code"], voucher.code)
        self.assertEqual(data["voucher"]["hotspot_password"], voucher.hotspot_password)

    def test_05_cross_customer_access_blocked(self):
        """Token issued for Order A cannot unlock Order B."""
        order_id_a, token_a, _ = self._create_and_fulfill_order(self.phone_a, "BOT_8JAM_2GB")
        order_id_b, token_b, voucher_b = self._create_and_fulfill_order(self.phone_b, "BOT_30HARI_80GB")

        # Attacker presents token_a for order_id_b in status polling
        resp = self.client.get(
            f"/api/customer/orders/{order_id_b}/status",
            headers={"X-Order-Retrieval-Token": token_a},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["voucher"]["authorized"])
        self.assertEqual(data["voucher"]["reason"], "TOKEN_MISMATCH")
        self.assertIsNone(data["voucher"]["hotspot_password"])

        # In lookup endpoint: presenting mismatched token_a for order_id_b raises HTTP 401
        resp_lookup = self.client.post(
            "/api/customer/vouchers/lookup",
            json={"phone": self.phone_b, "order_id": order_id_b, "retrieval_token": token_a},
        )
        self.assertEqual(resp_lookup.status_code, 401)
        self.assertIn("TOKEN_MISMATCH", resp_lookup.json()["detail"])

    def test_06_token_guessing_rejected(self):
        """Forged or random tokens fail validation and do not disclose credentials."""
        order_id, _, _ = self._create_and_fulfill_order(self.phone_a)

        fake_tokens = [
            "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            "fake-token-123",
            "1" * 43,
            "",
            "   ",
        ]
        for fake in fake_tokens:
            with self.subTest(fake_token=fake):
                resp = self.client.get(
                    f"/api/customer/orders/{order_id}/status",
                    headers={"X-Order-Retrieval-Token": fake},
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertFalse(data["voucher"]["authorized"])
                self.assertIsNone(data["voucher"]["hotspot_password"])

    def test_07_token_expiration_enforced(self):
        """Expired tokens reject credential retrieval."""
        order_id, token, _ = self._create_and_fulfill_order(self.phone_a)

        # Manually backdate token expiration in DB to simulate passage of 25 hours
        past_time = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                "UPDATE order_retrieval_tokens SET expires_at = ? WHERE order_id = ?",
                (past_time, order_id),
            )

        # Validate through store directly
        is_valid, reason = self.store.validate_order_retrieval_token(order_id, token)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "TOKEN_EXPIRED")

        # Validate through status endpoint
        resp = self.client.get(
            f"/api/customer/orders/{order_id}/status",
            headers={"X-Order-Retrieval-Token": token},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["voucher"]["authorized"])
        self.assertEqual(data["voucher"]["reason"], "TOKEN_EXPIRED")
        self.assertIsNone(data["voucher"]["hotspot_password"])

    def test_08_unpaid_order_token_withheld(self):
        """Valid token presented for UNPAID order does NOT reveal voucher credentials."""
        resp = self.client.post("/api/customer/orders", json={"phone": self.phone_a, "package_code": "BOT_8JAM_2GB"})
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        order_id = data["order_id"]
        token = data["retrieval_token"]

        # Order is UNPAID; status must be WAITING_FOR_PAYMENT and voucher must be None
        status_resp = self.client.get(
            f"/api/customer/orders/{order_id}/status",
            headers={"X-Order-Retrieval-Token": token},
        )
        self.assertEqual(status_resp.status_code, 200)
        status_data = status_resp.json()
        self.assertEqual(status_data["visual_state"], "WAITING_FOR_PAYMENT")
        self.assertIsNone(status_data["voucher"])

    def test_09_repeated_retrieval_within_window(self):
        """Valid token can be presented repeatedly within the 24h validity window."""
        order_id, token, voucher = self._create_and_fulfill_order(self.phone_a)

        for attempt in range(5):
            resp = self.client.get(
                f"/api/customer/orders/{order_id}/status",
                headers={"X-Order-Retrieval-Token": token},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertTrue(data["voucher"]["authorized"], f"Attempt {attempt} failed")
            self.assertEqual(data["voucher"]["voucher_code"], voucher.code)
            self.assertEqual(data["voucher"]["hotspot_password"], voucher.hotspot_password)

    def test_10_client_supplied_paid_bypass_blocked_in_adapter(self):
        """DirectAdapterClient strictly queries DB store and rejects in-memory spoofed PAID status."""
        unpaid_order = OrderSnapshot.from_package(
            get_package_by_code("BOT_8JAM_2GB"),
            self.phone_a,
            "ORD-SPOOF-01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
        # Save UNPAID order to DB
        self.store.save_order(unpaid_order)

        # Attacker crafts spoofed in-memory snapshot with payment_status=PAID
        import dataclasses
        spoofed_in_memory_order = dataclasses.replace(unpaid_order, payment_status=PaymentStatus.PAID)
        fake_voucher = VoucherSnapshot.from_order(unpaid_order, "VC-SPOOF-01")

        adapter_client = DirectAdapterClient(settings=self.settings)

        # Passing store forces authoritative DB verification which catches the spoof
        with self.assertRaises(UnverifiedPaymentBypassError) as ctx:
            adapter_client.deliver_voucher_notification(spoofed_in_memory_order, fake_voucher, store=self.store)
        self.assertIn("Authoritative database record", str(ctx.exception))
        self.assertIn("not PAID", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
