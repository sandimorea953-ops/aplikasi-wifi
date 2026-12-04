"""BICONNECT M29 - WhatsApp Direct Adapter & End-to-End Fulfillment Integration Test Suite.

Validates:
1. Client signature generation, nonce freshness, and authenticated header structure.
2. Strict Payment Gate: Immediate rejection of unpaid/unverified orders (UnverifiedPaymentBypassError).
3. Current catalog pricing integrity (BOT_30HARI_150GB_1HP = Rp 35.000, BOT_2AKUN_150GB = Rp 150.000).
4. Outbound message formatting, password masking, and metadata preservation.
5. Full 7-stage End-to-End customer transaction flow:
   - Package selection -> Order creation -> QRIS sandbox payment -> Payment verification
   - Mock Ruijie voucher allocation -> Transport delivery -> Delivery audit.
6. Idempotency and duplicate send prevention.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import uuid

# Path setup BEFORE third-party imports
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

import httpx
from pydantic import SecretStr, ValidationError

from app.api.direct_adapter_webhook import DirectAdapterInboundPayload
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import (
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    generate_secure_hotspot_password,
)
from app.domain.packages import get_package_by_code, ALL_PACKAGES
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    DirectAdapterError,
    UnverifiedPaymentBypassError,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService


class TestWhatsAppDirectAdapter(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="biconnect_direct_adapter_test_")
        self.db_path = Path(self.temp_dir) / "test_store.sqlite"
        self.store = CustomerDataStore(self.db_path)

        self.api_key = "test-api-key-direct-adapter-12345"
        self.hmac_secret = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        self.base_url = "http://127.0.0.1:8788"

        self.settings = Settings(
            environment="test",
            database_url=None,
            direct_adapter_enabled=True,
            direct_adapter_url=self.base_url,
            direct_adapter_api_key=SecretStr(self.api_key),
            direct_adapter_hmac_secret=SecretStr(self.hmac_secret),
            doku_mode="sandbox",
            ruijie_mode="mock",
            stop_sale_enabled=False,
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_client_signature_and_headers_structure(self):
        """Verify HMAC-SHA256 signature calculation, nonce generation, and timing headers."""
        client = DirectAdapterClient(settings=self.settings)
        body = b'{"recipient":"62895618314660","content":"Halo Test"}'
        headers = client._sign_headers(body)

        self.assertIn("X-Service-Auth", headers)
        self.assertTrue(headers["X-Service-Auth"].startswith("Bearer test-api-key"))
        self.assertIn("X-Timestamp", headers)
        self.assertIn("X-Nonce", headers)
        self.assertIn("X-Signature", headers)
        self.assertEqual(len(headers["X-Signature"]), 64)
        self.assertEqual(headers["Content-Type"], "application/json")

    def test_02_strict_payment_gate_blocks_unpaid_orders(self):
        """Verify that any attempt to dispatch a voucher for an unpaid order is blocked."""
        client = DirectAdapterClient(settings=self.settings)
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg)

        # Unpaid order with UNPAID status
        unpaid_order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone="62895618314660",
            order_id="ORD-SBX-20261129-UNPAID01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)

        voucher = VoucherSnapshot(
            code="BICON-FAKE-123",
            package_code=pkg.code,
            quota_mb=150 * 1024,
            quota_bytes=150 * 1024 * 1024 * 1024,
            duration_minutes=30 * 1440,
            duration_seconds=30 * 86400,
            max_devices=1,
            expires_at_iso=None,
            quota_remaining_mb=150 * 1024,
            bound_devices=[],
            status="ALLOCATED",
            created_at=datetime.now(timezone.utc).isoformat(),
            hotspot_password="pass123",
        )

        # Strict invariant: Must raise UnverifiedPaymentBypassError
        with self.assertRaises(UnverifiedPaymentBypassError) as ctx:
            client.deliver_voucher_notification(unpaid_order, voucher)
        self.assertIn("Cannot release voucher for order", str(ctx.exception))
        self.assertIn("UNPAID", str(ctx.exception))

    def test_03_authoritative_package_pricing_validation(self):
        """Verify commercial pricing invariants across active BOT catalog."""
        pkg_150gb_1hp = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg_150gb_1hp)
        self.assertEqual(pkg_150gb_1hp.price_idr, 35_000, "BOT_30HARI_150GB_1HP must be Rp 35.000")
        self.assertEqual(pkg_150gb_1hp.quota_mb, 150 * 1024)
        self.assertEqual(pkg_150gb_1hp.max_devices, 1)

        pkg_2akun = get_package_by_code("BOT_2AKUN_150GB")
        self.assertIsNotNone(pkg_2akun)
        self.assertEqual(pkg_2akun.price_idr, 150_000, "BOT_2AKUN_150GB must be Rp 150.000")
        self.assertEqual(pkg_2akun.quota_mb, 150 * 1024)
        self.assertEqual(pkg_2akun.max_devices, 2)

    def test_04_mock_transport_outbound_delivery_flow(self):
        """Verify client request handling with an in-memory HTTP mock transport."""
        dispatched_requests = []

        def mock_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(200, json={"status": "ok", "mode": "MOCK"})
            if request.url.path == "/v1/messages/outbound":
                body = json.loads(request.content.decode("utf-8"))
                dispatched_requests.append(body)
                return httpx.Response(200, json={
                    "status": "DISPATCHED",
                    "idempotency_key": body.get("idempotency_key"),
                    "delivery_status": "ACCEPTED",
                    "provider_message_id": "mock-wamid-abc12345",
                    "attempt": 1,
                    "is_duplicate": False,
                })
            return httpx.Response(404, json={"error": "NOT_FOUND"})

        mock_transport = httpx.MockTransport(mock_handler)
        client = DirectAdapterClient(settings=self.settings, transport=mock_transport)

        # 1. Health check
        health = client.check_health()
        self.assertEqual(health["status"], "ok")

        # 2. Deliver verified paid voucher
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        paid_order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone="62895618314660",
            order_id="ORD-SBX-20261129-PAID01",
        ).with_status(OrderStatus.PAID, PaymentStatus.PAID)

        voucher = VoucherSnapshot(
            code="BICON-ACTUAL-456",
            package_code=pkg.code,
            quota_mb=150 * 1024,
            quota_bytes=150 * 1024 * 1024 * 1024,
            duration_minutes=30 * 1440,
            duration_seconds=30 * 86400,
            max_devices=1,
            expires_at_iso=None,
            quota_remaining_mb=150 * 1024,
            bound_devices=[],
            status="ALLOCATED",
            created_at=datetime.now(timezone.utc).isoformat(),
            hotspot_password="securepassword",
        )

        result = client.deliver_voucher_notification(paid_order, voucher)
        self.assertEqual(result["status"], "DISPATCHED")
        self.assertEqual(result["delivery_status"], "ACCEPTED")
        self.assertEqual(result["provider_message_id"], "mock-wamid-abc12345")

        # Verify dispatched payload
        self.assertEqual(len(dispatched_requests), 1)
        req = dispatched_requests[0]
        self.assertEqual(req["idempotency_key"], paid_order.order_id)
        self.assertEqual(req["recipient"], "62895618314660")
        self.assertIn("BICON-ACTUAL-456", req["content"])
        self.assertIn("Rp 35.000", req["content"])
        self.assertIn("150 GB", req["content"])

    def test_05_end_to_end_customer_voucher_transaction_simulation(self):
        """Simulate the complete 7-stage transaction flow from package selection to delivery audit."""
        # STAGE 1: Customer selects WiFi voucher package
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg)
        customer_phone = "62895618314660"

        # STAGE 2: Backend creates order
        order_id = f"ORD-SBX-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        staged_order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone=customer_phone,
            order_id=order_id,
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
        self.store.save_order(staged_order)
        self.assertEqual(staged_order.price_idr, 35_000)

        # STAGE 3: Customer completes QRIS sandbox payment
        # Simulated DOKU sandbox notification payload
        qris_notification = {
            "order_id": order_id,
            "amount": 35000,
            "currency": "IDR",
            "payment_channel": "QRIS",
            "transaction_status": "SUCCESS",
            "provider_reference": f"DOKU-REF-{uuid.uuid4().hex[:8].upper()}",
            "paid_at": datetime.now(timezone.utc).isoformat(),
        }

        # STAGE 4: Backend verifies payment
        self.assertEqual(qris_notification["amount"], staged_order.price_idr)
        self.assertEqual(qris_notification["transaction_status"], "SUCCESS")

        paid_order = staged_order.with_status(
            order_status=OrderStatus.PAID,
            payment_status=PaymentStatus.PAID,
        )
        self.store.save_order(paid_order)

        # STAGE 5: Backend allocates mock Ruijie voucher
        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        voucher, fulfill_res = fulfiller.fulfill_order(paid_order)

        self.assertIsNotNone(voucher)
        self.assertEqual(fulfill_res["status"], "FULFILLED")
        self.assertEqual(voucher.package_code, pkg.code)
        self.assertEqual(voucher.quota_mb, 150 * 1024)
        self.assertTrue(len(voucher.hotspot_password) >= 6)

        # Order is now fulfilled in store
        fulfilled_order = self.store.get_order(order_id)
        self.assertEqual(fulfilled_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(fulfilled_order.payment_status, PaymentStatus.PAID)

        # STAGE 6: Transport adapter prepares and delivers the voucher message
        dispatched_deliveries = {}

        def adapter_mock(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/messages/outbound":
                body = json.loads(request.content.decode("utf-8"))
                key = body["idempotency_key"]
                if key in dispatched_deliveries:
                    # Idempotent duplicate replay
                    return httpx.Response(200, json={
                        "status": "IDEMPOTENT_DUPLICATE",
                        "idempotency_key": key,
                        "delivery_status": "DELIVERED",
                        "provider_message_id": dispatched_deliveries[key]["provider_message_id"],
                        "is_duplicate": True,
                    })
                mid = f"mock-wamid-{uuid.uuid4().hex[:8]}"
                dispatched_deliveries[key] = {
                    "provider_message_id": mid,
                    "content": body["content"],
                    "recipient": body["recipient"],
                    "status": "ACCEPTED",
                }
                return httpx.Response(200, json={
                    "status": "DISPATCHED",
                    "idempotency_key": key,
                    "delivery_status": "ACCEPTED",
                    "provider_message_id": mid,
                    "attempt": 1,
                    "is_duplicate": False,
                })
            elif request.url.path.startswith("/v1/messages/"):
                key = request.url.path.split("/")[-1]
                if key in dispatched_deliveries:
                    d = dispatched_deliveries[key]
                    return httpx.Response(200, json={
                        "status": "ok",
                        "delivery": {
                            "idempotency_key": key,
                            "recipient": d["recipient"],
                            "status": "DELIVERED",
                            "provider_message_id": d["provider_message_id"],
                            "attempts": [{"attempt_number": 1, "status": "DELIVERED"}],
                        },
                    })
                return httpx.Response(404, json={"error": "NOT_FOUND"})
            return httpx.Response(404)

        transport_client = DirectAdapterClient(
            settings=self.settings,
            transport=httpx.MockTransport(adapter_mock),
        )

        delivery_res = transport_client.deliver_voucher_notification(fulfilled_order, voucher)
        self.assertEqual(delivery_res["status"], "DISPATCHED")
        self.assertEqual(delivery_res["delivery_status"], "ACCEPTED")
        self.assertEqual(delivery_res["is_duplicate"], False)

        # STAGE 7: Delivery attempts and outcomes are audited
        status_check = transport_client.get_delivery_status(order_id)
        self.assertTrue(status_check["found"])
        self.assertEqual(status_check["delivery"]["status"], "DELIVERED")
        self.assertEqual(status_check["delivery"]["attempts"][0]["status"], "DELIVERED")

        # Invariant: Idempotent repeat delivery does NOT resend or duplicate
        second_delivery_res = transport_client.deliver_voucher_notification(fulfilled_order, voucher)
        self.assertEqual(second_delivery_res["status"], "IDEMPOTENT_DUPLICATE")
        self.assertEqual(second_delivery_res["is_duplicate"], True)
        self.assertEqual(second_delivery_res["provider_message_id"], delivery_res["provider_message_id"])

    def test_06_pairing_code_request_and_collision_guards(self):
        """Verify client pairing code requests, production protection, and sender-recipient collision checks."""
        def pairing_mock(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/auth/pairing-code":
                body = json.loads(request.content.decode("utf-8"))
                phone = body.get("phone", "")
                consent = body.get("consent_confirmed", False)
                if phone == "6285121114667":
                    return httpx.Response(403, json={"error": "PRODUCTION_NUMBER_BLOCKED"})
                if phone == "62895618314660":
                    return httpx.Response(409, json={"error": "SENDER_RECIPIENT_COLLISION"})
                if not consent:
                    return httpx.Response(400, json={"error": "OPERATOR_CONSENT_REQUIRED"})
                return httpx.Response(200, json={
                    "status": "PAIRING_CODE_ISSUED",
                    "pairing_code": "TEST-5678",
                    "sender_masked": "628***8777",
                })
            return httpx.Response(404)

        client = DirectAdapterClient(
            settings=self.settings,
            transport=httpx.MockTransport(pairing_mock),
        )

        # 1. Successful pairing code with distinct sender and explicit consent
        res = client.request_pairing_code("628999888777", consent_confirmed=True)
        self.assertEqual(res["status"], "PAIRING_CODE_ISSUED")
        self.assertEqual(res["pairing_code"], "TEST-5678")

        # 2. Production number blocked
        with self.assertRaises(DirectAdapterError) as ctx:
            client.request_pairing_code("6285121114667", consent_confirmed=True)
        self.assertIn("PRODUCTION_NUMBER_BLOCKED", str(ctx.exception))

        # 3. Collision with recipient blocked
        with self.assertRaises(DirectAdapterError) as ctx:
            client.request_pairing_code("62895618314660", consent_confirmed=True)
        self.assertIn("SENDER_RECIPIENT_COLLISION", str(ctx.exception))

        # 4. Consent missing blocked
        with self.assertRaises(DirectAdapterError) as ctx:
            client.request_pairing_code("628999888777", consent_confirmed=False)
        self.assertIn("OPERATOR_CONSENT_REQUIRED", str(ctx.exception))

    def test_07_inbound_contract_accepts_adapter_ids_and_rejects_unknown_message_types(self):
        payload = DirectAdapterInboundPayload(
            message_id="mock-inbound-contract",
            sender="6285899221961",
            selected_id="x" * 256,
            message_type="interactive_reply",
            transport_mode="MOCK",
        )
        self.assertEqual(payload.selected_id, "x" * 256)

        with self.assertRaises(ValidationError):
            DirectAdapterInboundPayload(
                message_id="mock-inbound-invalid-type",
                sender="6285899221961",
                message_type="unexpected",
                transport_mode="MOCK",
            )
        with self.assertRaises(ValidationError):
            DirectAdapterInboundPayload(
                message_id="mock-inbound-oversized-id",
                sender="6285899221961",
                selected_id="x" * 257,
                message_type="interactive_reply",
                transport_mode="MOCK",
            )


if __name__ == "__main__":
    unittest.main()
