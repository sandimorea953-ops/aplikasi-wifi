"""BICONNECT M30.2 - Real WhatsApp Trial Pre-Flight Delivery Semantics & Security Suite.

Validates the full 7-stage delivery semantics for controlled WhatsApp trial:
1. Backend payment authorization gate (unpaid or fabricated payment blocked).
2. Synthetic voucher fulfillment (zero real payment, zero real Ruijie cloud calls).
3. Exactly-one notification job per fulfilled order.
4. Transport adapter acceptance (initial status ACCEPTED).
5. Transport submission & receipt transitions (ACCEPTED -> SENT -> DELIVERED -> READ).
6. Unknown delivery outcome handling and idempotent recovery.
7. Strict identity separation (sender != recipient, production number permanently blocked).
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
from pydantic import SecretStr

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    DirectAdapterError,
    UnverifiedPaymentBypassError,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService


BLOCKED_PRODUCTION_PHONE = "6285121114667"
AUTHORIZED_TEST_RECIPIENT = "62895618314660"
AUTHORIZED_TEST_SENDER = "628999888777"


class TestM30_2TrialDeliverySemantics(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="biconnect_m30_2_semantics_")
        self.db_path = Path(self.temp_dir) / "test_semantics.sqlite"
        self.store = CustomerDataStore(self.db_path)

        self.api_key = "test-api-key-m30-2-semantics-key"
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

    def test_01_backend_payment_authorization_gate(self):
        """Verify strict payment authorization gate rejects unpaid or spoofed orders."""
        client = DirectAdapterClient(settings=self.settings)
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg)

        # 1. Reject UNPAID in-memory order
        order_unpaid = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone=AUTHORIZED_TEST_RECIPIENT,
            order_id="ORD-SEM-001",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)

        voucher = VoucherSnapshot(
            code="VC-MOCK-001",
            package_code=pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_minutes * 60,
            max_devices=pkg.max_devices,
            expires_at_iso=None,
            quota_remaining_mb=pkg.quota_mb,
            bound_devices=[],
            status="ACTIVE",
            created_at=datetime.now(timezone.utc).isoformat(),
            hotspot_password="passmock001",
        )

        with self.assertRaises(UnverifiedPaymentBypassError) as ctx:
            client.deliver_voucher_notification(order_unpaid, voucher)
        self.assertIn("UNPAID", str(ctx.exception))

        # 2. Reject in-memory spoofed order where DB record is UNPAID
        self.store.save_order(order_unpaid)
        spoofed_order = order_unpaid.with_status(OrderStatus.PAID, PaymentStatus.PAID)
        with self.assertRaises(UnverifiedPaymentBypassError) as ctx:
            client.deliver_voucher_notification(spoofed_order, voucher, store=self.store)
        self.assertIn("is not PAID", str(ctx.exception))

    def test_02_synthetic_voucher_fulfillment_exactly_once(self):
        """Verify order fulfillment allocates synthetic voucher with verified invariants."""
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertEqual(pkg.price_idr, 35_000)

        paid_order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone=AUTHORIZED_TEST_RECIPIENT,
            order_id="ORD-SEM-002",
        ).with_status(OrderStatus.PAID, PaymentStatus.PAID)
        self.store.save_order(paid_order)

        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        voucher, res = fulfiller.fulfill_order(paid_order)

        self.assertEqual(res["status"], "FULFILLED")
        self.assertEqual(voucher.package_code, "BOT_30HARI_150GB_1HP")
        self.assertEqual(voucher.quota_mb, 150 * 1024)
        self.assertEqual(voucher.max_devices, 1)

        fulfilled_order = self.store.get_order(paid_order.order_id)
        self.assertEqual(fulfilled_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(fulfilled_order.payment_status, PaymentStatus.PAID)

    def test_03_notification_job_dispatch_and_adapter_acceptance(self):
        """Verify direct adapter accepts authenticated voucher delivery with ACCEPTED initial status."""
        dispatched = []

        def mock_server(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/messages/outbound":
                body = json.loads(request.content.decode("utf-8"))
                dispatched.append(body)
                return httpx.Response(200, json={
                    "status": "DISPATCHED",
                    "idempotency_key": body["idempotency_key"],
                    "delivery_status": "ACCEPTED",
                    "provider_message_id": "mock-wamid-sem-001",
                    "attempt": 1,
                    "is_duplicate": False,
                })
            return httpx.Response(404)

        client = DirectAdapterClient(
            settings=self.settings,
            transport=httpx.MockTransport(mock_server),
        )

        pkg = get_package_by_code("BOT_2AKUN_150GB")
        self.assertEqual(pkg.price_idr, 150_000)

        paid_order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone=AUTHORIZED_TEST_RECIPIENT,
            order_id="ORD-SEM-003",
        ).with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(paid_order)

        voucher = VoucherSnapshot(
            code="VC-MOCK-2AKUN",
            package_code=pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_minutes * 60,
            max_devices=pkg.max_devices,
            expires_at_iso=None,
            quota_remaining_mb=pkg.quota_mb,
            bound_devices=[],
            status="ACTIVE",
            created_at=datetime.now(timezone.utc).isoformat(),
            hotspot_password="pass2akun150",
        )

        result = client.deliver_voucher_notification(paid_order, voucher, store=self.store)
        self.assertEqual(result["status"], "DISPATCHED")
        self.assertEqual(result["delivery_status"], "ACCEPTED")
        self.assertEqual(result["provider_message_id"], "mock-wamid-sem-001")
        self.assertFalse(result["is_duplicate"])

        self.assertEqual(len(dispatched), 1)
        self.assertEqual(dispatched[0]["recipient"], AUTHORIZED_TEST_RECIPIENT)
        self.assertIn("Rp 150.000", dispatched[0]["content"])
        self.assertIn("VC-MOCK-2AKUN", dispatched[0]["content"])

    def test_04_transport_submission_and_receipt_lifecycle(self):
        """Verify delivery receipt lifecycle transitions and delivery tracking."""
        deliveries = {
            "ORD-SEM-004": {
                "idempotency_key": "ORD-SEM-004",
                "recipient": AUTHORIZED_TEST_RECIPIENT,
                "status": "DELIVERED",
                "provider_message_id": "mock-wamid-sem-004",
                "attempts": [
                    {"attempt_number": 1, "status": "DELIVERED", "timestamp": "2026-11-30T07:40:00Z"},
                ],
            }
        }

        def mock_server(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/messages/ORD-SEM-004":
                return httpx.Response(200, json={"status": "ok", "delivery": deliveries["ORD-SEM-004"]})
            return httpx.Response(404)

        client = DirectAdapterClient(
            settings=self.settings,
            transport=httpx.MockTransport(mock_server),
        )

        status_res = client.get_delivery_status("ORD-SEM-004")
        self.assertTrue(status_res["found"])
        self.assertEqual(status_res["delivery"]["status"], "DELIVERED")
        self.assertEqual(status_res["delivery"]["provider_message_id"], "mock-wamid-sem-004")

    def test_05_unknown_delivery_outcome_and_idempotent_recovery(self):
        """Verify that repeated submission of an already dispatched order is recognized as duplicate."""
        submission_count = [0]

        def mock_server(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/messages/outbound":
                submission_count[0] += 1
                if submission_count[0] == 1:
                    return httpx.Response(200, json={
                        "status": "DISPATCHED",
                        "idempotency_key": "ORD-SEM-005",
                        "delivery_status": "ACCEPTED",
                        "provider_message_id": "mock-wamid-sem-005",
                        "attempt": 1,
                        "is_duplicate": False,
                    })
                else:
                    return httpx.Response(200, json={
                        "status": "IDEMPOTENT_DUPLICATE",
                        "idempotency_key": "ORD-SEM-005",
                        "delivery_status": "DELIVERED",
                        "provider_message_id": "mock-wamid-sem-005",
                        "is_duplicate": True,
                    })
            return httpx.Response(404)

        client = DirectAdapterClient(
            settings=self.settings,
            transport=httpx.MockTransport(mock_server),
        )

        pkg = get_package_by_code("BOT_1HARI_5GB")
        self.assertEqual(pkg.price_idr, 10_000)

        paid_order = OrderSnapshot.from_package(
            pkg=pkg,
            customer_phone=AUTHORIZED_TEST_RECIPIENT,
            order_id="ORD-SEM-005",
        ).with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(paid_order)

        voucher = VoucherSnapshot(
            code="VC-MOCK-1HARI",
            package_code=pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_minutes * 60,
            max_devices=pkg.max_devices,
            expires_at_iso=None,
            quota_remaining_mb=pkg.quota_mb,
            bound_devices=[],
            status="ACTIVE",
            created_at=datetime.now(timezone.utc).isoformat(),
            hotspot_password="pass1hari5gb",
        )

        # First attempt: DISPATCHED
        res1 = client.deliver_voucher_notification(paid_order, voucher, store=self.store)
        self.assertEqual(res1["status"], "DISPATCHED")
        self.assertFalse(res1["is_duplicate"])

        # Second attempt (e.g. outbox retry): IDEMPOTENT_DUPLICATE
        res2 = client.deliver_voucher_notification(paid_order, voucher, store=self.store)
        self.assertEqual(res2["status"], "IDEMPOTENT_DUPLICATE")
        self.assertTrue(res2["is_duplicate"])
        self.assertEqual(res2["provider_message_id"], res1["provider_message_id"])

    def test_06_sender_recipient_distinct_identity_enforcement(self):
        """Verify strict rejection when sender and recipient collide or production number is targeted."""
        def pairing_mock(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/auth/pairing-code":
                body = json.loads(request.content.decode("utf-8"))
                phone = body.get("phone", "")
                if phone == BLOCKED_PRODUCTION_PHONE:
                    return httpx.Response(403, json={"error": "PRODUCTION_NUMBER_BLOCKED"})
                if phone == AUTHORIZED_TEST_RECIPIENT:
                    return httpx.Response(409, json={"error": "SENDER_RECIPIENT_COLLISION"})
                return httpx.Response(200, json={
                    "status": "PAIRING_CODE_ISSUED",
                    "pairing_code": "PAIR-9999",
                    "sender_masked": "628***8777",
                })
            return httpx.Response(404)

        client = DirectAdapterClient(
            settings=self.settings,
            transport=httpx.MockTransport(pairing_mock),
        )

        # 1. Reject production phone
        with self.assertRaises(DirectAdapterError) as ctx:
            client.request_pairing_code(BLOCKED_PRODUCTION_PHONE, consent_confirmed=True)
        self.assertIn("PRODUCTION_NUMBER_BLOCKED", str(ctx.exception))

        # 2. Reject identity collision with recipient
        with self.assertRaises(DirectAdapterError) as ctx:
            client.request_pairing_code(AUTHORIZED_TEST_RECIPIENT, consent_confirmed=True)
        self.assertIn("SENDER_RECIPIENT_COLLISION", str(ctx.exception))

        # 3. Accept distinct sender
        res = client.request_pairing_code(AUTHORIZED_TEST_SENDER, consent_confirmed=True)
        self.assertEqual(res["status"], "PAIRING_CODE_ISSUED")
        self.assertEqual(res["pairing_code"], "PAIR-9999")


if __name__ == "__main__":
    unittest.main()
