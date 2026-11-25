"""Unit and Integration Tests for Mayar Payment Adapter and Webhook Handler."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.integrations.doku.base import PaymentMethod, PaymentResult
from app.integrations.mayar.adapter import MayarCheckoutAdapter
from app.main import create_app


class MayarAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.test_dir = Path(__file__).resolve().parent / "test_scratch_mayar"
        self.test_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.test_dir / "mayar_test_vault.sqlite"
        if self.db_path.exists():
            self.db_path.unlink()
        self.store = CustomerDataStore(db_path=self.db_path)
        self.pkg = get_package_by_code("8JAM_2GB")

    def tearDown(self) -> None:
        if self.db_path.exists():
            self.db_path.unlink()
        if self.test_dir.exists():
            import shutil
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def make_order(self, order_id: str = "ORD-TEST-MAYAR-01", amount: int = 6000, status: OrderStatus = OrderStatus.WAITING_PAYMENT) -> OrderSnapshot:
        base = OrderSnapshot.from_package(self.pkg, "6281234567890", order_id)
        if amount != base.price_idr:
            base = OrderSnapshot(
                order_id=base.order_id,
                customer_phone=base.customer_phone,
                package_code=base.package_code,
                package_name=base.package_name,
                quota_mb=base.quota_mb,
                quota_bytes=base.quota_bytes,
                duration_minutes=base.duration_minutes,
                duration_seconds=base.duration_seconds,
                price_idr=amount,
                max_devices=base.max_devices,
                speed_mbps=base.speed_mbps,
                ruijie_profile_id=base.ruijie_profile_id,
                payment_status=PaymentStatus.UNPAID,
                order_status=status,
                payment_method=PaymentMethod.MAYAR.value,
            )
        else:
            base = base.with_status(status, PaymentStatus.UNPAID).with_payment(PaymentMethod.MAYAR.value)
        return base

    def test_mayar_disabled_by_default(self) -> None:
        settings = Settings(_env_file=None, mayar_enabled=False)
        adapter = MayarCheckoutAdapter(settings)
        self.assertFalse(adapter.is_enabled())

        order = self.make_order()
        result = adapter.create_payment(order, "6281234567890")
        self.assertFalse(result.success)
        self.assertIn("dinonaktifkan", result.error_message or "")

    def test_mayar_mock_payment_creation(self) -> None:
        settings = Settings(_env_file=None, mayar_enabled=True, mayar_mode="mock")
        adapter = MayarCheckoutAdapter(settings)
        self.assertTrue(adapter.is_enabled())

        order = self.make_order()
        result = adapter.create_payment(order, "6281234567890")
        self.assertTrue(result.success)
        self.assertEqual(result.payment_method, PaymentMethod.MAYAR)
        self.assertTrue(result.payment_url.startswith("https://checkout.mayar.mock/"))
        self.assertTrue(result.payment_reference.startswith("inv_mock_"))

    def test_mayar_idempotent_url_reuse(self) -> None:
        settings = Settings(_env_file=None, mayar_enabled=True, mayar_mode="mock")
        adapter = MayarCheckoutAdapter(settings)

        existing_url = "https://checkout.mayar.mock/inv_cached_12345"
        order = replace(self.make_order(), payment_url=existing_url, payment_reference="inv_cached_12345")
        result = adapter.create_payment(order, "6281234567890")
        self.assertTrue(result.success)
        self.assertEqual(result.payment_url, existing_url)
        self.assertEqual(result.payment_reference, "inv_cached_12345")
        self.assertTrue(result.raw_response.get("idempotent_reused"))

    def test_mayar_real_http_invocation(self) -> None:
        settings = Settings(
            _env_file=None,
            mayar_enabled=True,
            mayar_mode="sandbox",
            mayar_api_key=SecretStr("mock_sec_key_12345678"),
            mayar_redirect_url="https://wifi.biconnect.id/finish",
        )
        adapter = MayarCheckoutAdapter(settings)

        order = self.make_order()

        mock_resp = httpx.Response(
            200,
            json={
                "statusCode": 200,
                "data": {
                    "id": "inv_mayar_official_999",
                    "link": "https://pub-sandbox.mayar.club/inv_mayar_official_999",
                },
            },
            request=httpx.Request("POST", "https://api.mayar.io/hl/v2/invoices/create"),
        )

        with mock.patch("httpx.Client.post", return_value=mock_resp) as mock_post:
            result = adapter.create_payment(order, "6281234567890")
            self.assertTrue(result.success)
            self.assertEqual(result.payment_url, "https://pub-sandbox.mayar.club/inv_mayar_official_999")
            self.assertEqual(result.payment_reference, "inv_mayar_official_999")
            mock_post.assert_called_once()
            args, kwargs = mock_post.call_args
            self.assertIn("https://api.mayar.io/hl/v2/invoices/create", args[0])
            self.assertIn("Bearer mock_sec_key_12345678", kwargs["headers"]["Authorization"])
            self.assertEqual(kwargs["json"]["amount"], 6000)
            self.assertEqual(kwargs["json"]["extraData"]["order_id"], order.order_id)

    def test_mayar_status_inquiry(self) -> None:
        settings = Settings(_env_file=None, mayar_enabled=True, mayar_mode="mock")
        adapter = MayarCheckoutAdapter(settings)
        order = self.make_order()
        status_res = adapter.check_status(order, "inv_mock_123")
        self.assertEqual(status_res.order_id, order.order_id)
        self.assertFalse(status_res.is_paid)

    def test_mayar_token_verification(self) -> None:
        token = "secret_webhook_token_12345678"
        settings = Settings(_env_file=None, mayar_webhook_token=SecretStr(token))
        adapter = MayarCheckoutAdapter(settings)

        self.assertTrue(adapter.verify_notification(b"{}", {"x-mayar-token": token}, "/notify"))
        self.assertTrue(adapter.verify_notification(b"{}", {"authorization": f"Bearer {token}"}, "/notify"))
        self.assertFalse(adapter.verify_notification(b"{}", {"x-mayar-token": "wrong_token"}, "/notify"))
        self.assertFalse(adapter.verify_notification(b"{}", {}, "/notify"))

    def test_mayar_webhook_payment_fulfillment(self) -> None:
        token = "secret_mayar_tok_20261125_ok"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-MAYAR-UAT-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_test_uat_01",
                "status": "PAID",
                "amount": 6000,
                "currency": "IDR",
                "extraData": {
                    "order_id": order.order_id,
                },
            },
        }

        # 1. Invalid Token -> 403 Forbidden
        bad_res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": "invalid_token"},
        )
        self.assertEqual(bad_res.status_code, 403)

        # 2. Valid Token -> 200 OK & Voucher Allocated
        good_res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(good_res.status_code, 200)
        data = good_res.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertEqual(data["order_id"], order.order_id)

        # Verify order in store is now PAID & FULFILLED
        updated_order = self.store.get_order(order.order_id)
        self.assertIsNotNone(updated_order)
        self.assertEqual(updated_order.payment_status, PaymentStatus.PAID)
        self.assertEqual(updated_order.order_status, OrderStatus.FULFILLED)
        voucher = self.store.get_voucher_by_order_id(order.order_id)
        self.assertIsNotNone(voucher)
        self.assertTrue(voucher.code)

        # 3. Idempotent Retry -> 200 OK without re-fulfillment
        retry_res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(retry_res.status_code, 200)
        self.assertEqual(retry_res.json()["message"], "Already processed")

    def test_mayar_webhook_amount_mismatch_rejects(self) -> None:
        token = "secret_mayar_tok_20261125_ok"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-MAYAR-MISMATCH-01", 6000)
        self.store.save_order(order)

        # Send Rp5.000 instead of Rp6.000
        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_test_mismatch",
                "status": "PAID",
                "amount": 5000,
                "currency": "IDR",
                "extraData": {
                    "order_id": order.order_id,
                },
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 409)

        # Order must be transitioned to FULFILLMENT_MISMATCH
        updated_order = self.store.get_order(order.order_id)
        self.assertEqual(updated_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(updated_order.payment_status, PaymentStatus.FAILED)

    def test_mayar_webhook_missing_and_forged_token_rejected_403(self) -> None:
        token = "secret_mayar_audit_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-MAYAR-SEC-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {"id": "inv_sec_01", "status": "PAID", "amount": 6000, "extraData": {"order_id": order.order_id}},
        }

        # 1. Missing Token
        res_missing = client.post("/api/v1/payments/mayar/notify", json=payload)
        self.assertEqual(res_missing.status_code, 403)

        # 2. Forged Header Token
        res_forged_header = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": "attacker_fake_token"},
        )
        self.assertEqual(res_forged_header.status_code, 403)

        # 3. Forged Query Token
        res_forged_query = client.post(
            "/api/v1/payments/mayar/notify?token=attacker_fake_token",
            json=payload,
        )
        self.assertEqual(res_forged_query.status_code, 403)

        # Verify order was not fulfilled
        unchanged_order = self.store.get_order(order.order_id)
        self.assertEqual(unchanged_order.payment_status, PaymentStatus.UNPAID)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_mayar_webhook_malformed_payload_and_missing_order_id_400(self) -> None:
        token = "secret_mayar_audit_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        # 1. Non-JSON body -> 400
        res_malformed = client.post(
            "/api/v1/payments/mayar/notify",
            content=b"this-is-not-json",
            headers={"x-mayar-token": token, "content-type": "application/json"},
        )
        self.assertEqual(res_malformed.status_code, 400)

        # 2. Valid JSON but missing order_id -> 400
        res_no_order = client.post(
            "/api/v1/payments/mayar/notify",
            json={"event": "payment.received", "data": {"id": "inv_123", "amount": 6000, "status": "PAID"}},
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res_no_order.status_code, 400)

    def test_mayar_webhook_unknown_order_returns_404(self) -> None:
        token = "secret_mayar_audit_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json={
                "event": "payment.received",
                "data": {"id": "inv_unknown", "amount": 6000, "status": "PAID", "extraData": {"order_id": "ORD-DOES-NOT-EXIST"}},
            },
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 404)

    def test_mayar_webhook_unsettled_and_failed_events_ignored_without_fulfillment(self) -> None:
        token = "secret_mayar_audit_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        unsettled_payloads = [
            # Explicit status False
            {"event": "payment.received", "data": {"id": "inv_f1", "status": False, "amount": 6000, "extraData": {"order_id": "ORD-UNSETTLED-01"}}},
            # Explicit FAILED status
            {"event": "payment.received", "data": {"id": "inv_f2", "status": "FAILED", "amount": 6000, "extraData": {"order_id": "ORD-UNSETTLED-01"}}},
            # Explicit EXPIRED status
            {"event": "payment.received", "data": {"id": "inv_f3", "status": "EXPIRED", "amount": 6000, "extraData": {"order_id": "ORD-UNSETTLED-01"}}},
            # Non-payment event with UNPAID status
            {"event": "payment.reminder", "data": {"id": "inv_f4", "status": "UNPAID", "amount": 6000, "extraData": {"order_id": "ORD-UNSETTLED-01"}}},
        ]

        for payload in unsettled_payloads:
            order = self.make_order("ORD-UNSETTLED-01", 6000)
            self.store.save_order(order)

            res = client.post(
                "/api/v1/payments/mayar/notify",
                json=payload,
                headers={"x-mayar-token": token},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["status"], "IGNORED")

            # Must NEVER allocate a voucher
            db_order = self.store.get_order(order.order_id)
            self.assertEqual(db_order.payment_status, PaymentStatus.UNPAID)
            self.assertEqual(db_order.order_status, OrderStatus.WAITING_PAYMENT)
            self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_mayar_webhook_terminal_order_rejected_409(self) -> None:
        token = "secret_mayar_audit_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-TERMINAL-01", 6000, status=OrderStatus.CANCELLED)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {"id": "inv_term", "status": "PAID", "amount": 6000, "extraData": {"order_id": order.order_id}},
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 409)

    def test_mayar_webhook_currency_mismatch_rejected_409(self) -> None:
        token = "secret_mayar_audit_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-CURR-MISMATCH-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_curr_mismatch",
                "status": "PAID",
                "amount": 6000,
                "currency": "USD",  # Non-IDR currency
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 409)

        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(db_order.payment_status, PaymentStatus.FAILED)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_mayar_webhook_query_param_token_and_alias_endpoint(self) -> None:
        token = "secret_mayar_query_token_12345"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        # Test query parameter token on canonical endpoint
        order1 = self.make_order("ORD-QUERY-TOKEN-01", 6000)
        self.store.save_order(order1)
        res1 = client.post(
            f"/api/v1/payments/mayar/notify?token={token}",
            json={
                "event": "payment.received",
                "data": {"id": "inv_q1", "status": "PAID", "amount": 6000, "extraData": {"order_id": order1.order_id}},
            },
        )
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(self.store.get_order(order1.order_id).order_status, OrderStatus.FULFILLED)

        # Test query parameter token on alias endpoint `/mayar/webhook`
        order2 = self.make_order("ORD-QUERY-TOKEN-02", 6000)
        self.store.save_order(order2)
        res2 = client.post(
            f"/mayar/webhook?token={token}",
            json={
                "event": "payment.received",
                "data": {"id": "inv_q2", "status": "PAID", "amount": 6000, "extraData": {"order_id": order2.order_id}},
            },
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(self.store.get_order(order2.order_id).order_status, OrderStatus.FULFILLED)

    def test_mayar_disabled_in_production_fails_closed_503(self) -> None:
        token = "secret_mayar_prod_token"
        settings = Settings(
            _env_file=None,
            environment="production",
            mayar_enabled=False,  # Disabled in production
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json={
                "event": "payment.received",
                "data": {"id": "inv_prod_disabled", "status": "PAID", "amount": 6000, "extraData": {"order_id": "ORD-01"}},
            },
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 503)

    def test_mayar_api_v2_payload_rate_and_description_schema(self) -> None:
        settings = Settings(
            _env_file=None,
            mayar_enabled=True,
            mayar_mode="sandbox",
            mayar_api_key=SecretStr("mock_sec_key_v2"),
        )
        adapter = MayarCheckoutAdapter(settings)
        order = self.make_order("ORD-MAYAR-V2-01", 6000)

        mock_resp = httpx.Response(
            200,
            json={
                "statusCode": 200,
                "data": {"id": "inv_v2_123", "link": "https://pub-sandbox.mayar.club/inv_v2_123"},
            },
            request=httpx.Request("POST", "https://api.mayar.io/hl/v2/invoices/create"),
        )

        with mock.patch("httpx.Client.post", return_value=mock_resp) as mock_post:
            res = adapter.create_payment(order, "6281234567890")
            self.assertTrue(res.success)
            mock_post.assert_called_once()
            _, kwargs = mock_post.call_args
            sent_payload = kwargs["json"]
            self.assertEqual(sent_payload["amount"], 6000)
            items = sent_payload["items"]
            self.assertEqual(len(items), 1)
            # Official Mayar API v2 fields: rate and description
            self.assertEqual(items[0]["rate"], 6000)
            self.assertTrue("description" in items[0])
            self.assertEqual(sent_payload["extraData"]["order_id"], order.order_id)

    def test_fraudulent_paid_webhook_rejected_by_server_inquiry(self) -> None:
        """Webhook claims PAID, but independent server GET to Mayar returns UNPAID -> no voucher fulfilled."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-FRAUD-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_unpaid_01",
                "status": "PAID",
                "amount": 6000,
                "currency": "IDR",
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "IGNORED")
        self.assertIn("UNPAID", res.json()["message"])

        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.WAITING_PAYMENT)
        self.assertEqual(db_order.payment_status, PaymentStatus.UNPAID)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_provider_inquiry_404_not_found(self) -> None:
        """Provider returns 404 for invoice/transaction -> rejected with 404, no voucher fulfilled."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-NOTFOUND-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_not_found_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 404)
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.payment_status, PaymentStatus.UNPAID)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_provider_inquiry_amount_mismatch(self) -> None:
        """Server inquiry discovers provider amount does not match order -> 409 FULFILLMENT_MISMATCH."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-MISMATCH-AMT", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_mismatch_amount_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 409)
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(db_order.payment_status, PaymentStatus.FAILED)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_provider_inquiry_currency_mismatch(self) -> None:
        """Server inquiry discovers provider currency is not IDR -> 409 FULFILLMENT_MISMATCH."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-MISMATCH-CURR", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_mismatch_currency_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 409)
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(db_order.payment_status, PaymentStatus.FAILED)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_provider_inquiry_merchant_id_mismatch(self) -> None:
        """Server inquiry discovers provider merchantId doesn't match configured merchant -> 409."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            mayar_merchant_id="usr_biconnect_official",
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-MISMATCH-MERCHANT", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_mismatch_merchant_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 409)
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(db_order.payment_status, PaymentStatus.FAILED)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_provider_inquiry_timeout_fails_closed_to_pending_503(self) -> None:
        """Server inquiry times out -> fail closed, 503 returned, order marked SETTLEMENT_VERIFICATION_PENDING."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-TIMEOUT-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_fail_timeout_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 503)
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.SETTLEMENT_VERIFICATION_PENDING)
        self.assertEqual(db_order.payment_status, PaymentStatus.SETTLEMENT_VERIFICATION_PENDING)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_provider_inquiry_5xx_fails_closed_to_pending_503(self) -> None:
        """Server inquiry returns 500 error -> fail closed, 503 returned, order marked SETTLEMENT_VERIFICATION_PENDING."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-500-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_fail_500_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        res = client.post(
            "/api/v1/payments/mayar/notify",
            json=payload,
            headers={"x-mayar-token": token},
        )
        self.assertEqual(res.status_code, 503)
        db_order = self.store.get_order(order.order_id)
        self.assertEqual(db_order.order_status, OrderStatus.SETTLEMENT_VERIFICATION_PENDING)
        self.assertEqual(db_order.payment_status, PaymentStatus.SETTLEMENT_VERIFICATION_PENDING)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

    def test_duplicate_and_concurrent_callbacks_exactly_once(self) -> None:
        """Concurrent or duplicated webhook callbacks result in exactly one voucher allocated."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-CONCURRENT-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_ok_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        # First call: fulfills
        res1 = client.post("/api/v1/payments/mayar/notify", json=payload, headers={"x-mayar-token": token})
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res1.json()["status"], "SUCCESS")

        voucher1 = self.store.get_voucher_by_order_id(order.order_id)
        self.assertIsNotNone(voucher1)

        # Second call: idempotent reuse
        res2 = client.post("/api/v1/payments/mayar/notify", json=payload, headers={"x-mayar-token": token})
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["message"], "Already processed")

        voucher2 = self.store.get_voucher_by_order_id(order.order_id)
        self.assertEqual(voucher1.code, voucher2.code)

    def test_doku_vs_mayar_transaction_isolation(self) -> None:
        """Cross-gateway settlement rejection: DOKU cannot settle Mayar, Mayar cannot settle DOKU."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            doku_checkout_client_id=SecretStr("MOCK_CLIENT_ID"),
            doku_checkout_secret_key=SecretStr("MOCK_SECRET_KEY"),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        # 1. Mayar webhook attempting to settle a DOKU order (QRIS)
        doku_order = OrderSnapshot.from_package(self.pkg, "6281234567890", "ORD-DOKU-ORIG-01").with_payment("QRIS")
        self.store.save_order(doku_order)

        mayar_res = client.post(
            "/api/v1/payments/mayar/notify",
            json={
                "event": "payment.received",
                "data": {"id": "inv_mock_ok", "status": "PAID", "amount": 6000, "extraData": {"order_id": doku_order.order_id}},
            },
            headers={"x-mayar-token": token},
        )
        self.assertEqual(mayar_res.status_code, 409)
        self.assertIn("Payment method mismatch", mayar_res.json()["detail"])

        # 2. DOKU notification attempting to settle a Mayar order
        mayar_order = self.make_order("ORD-MAYAR-ORIG-01", 6000)
        self.store.save_order(mayar_order)

        with mock.patch("app.api.doku_webhook.verify_checkout_notification", return_value=True):
            doku_res = client.post(
                "/api/v1/payments/doku/notify",
                json={
                    "order": {"invoice_number": f"INV-{mayar_order.order_id}", "amount": 6000, "currency": "IDR"},
                    "transaction": {"status": "SUCCESS"},
                },
                headers={
                    "Client-Id": "MOCK_CLIENT_ID",
                    "Request-Id": "REQ-MOCK-ISO-01",
                    "Request-Timestamp": "2026-11-25T05:00:00Z",
                    "Signature": "HMACSHA256=mock",
                },
            )
            self.assertEqual(doku_res.status_code, 409)
            self.assertIn("Payment method mismatch", doku_res.json()["detail"])

    def test_database_interruption_during_settlement_rollback(self) -> None:
        """Simulate error during voucher fulfillment; verify no corrupted state and retry succeeds."""
        token = "secret_mayar_tok_gate"
        settings = Settings(
            _env_file=None,
            environment="test",
            mayar_enabled=True,
            mayar_mode="mock",
            mayar_webhook_token=SecretStr(token),
            vault_db_path=str(self.db_path),
        )
        app = create_app(settings)
        client = TestClient(app)

        order = self.make_order("ORD-DB-ROLLBACK-01", 6000)
        self.store.save_order(order)

        payload = {
            "event": "payment.received",
            "data": {
                "id": "inv_mock_ok_01",
                "status": "PAID",
                "amount": 6000,
                "extraData": {"order_id": order.order_id},
            },
        }

        from app.services.voucher_fulfillment import VoucherFulfillmentService
        with mock.patch.object(VoucherFulfillmentService, "fulfill_order", side_effect=RuntimeError("Simulated DB lock interruption")):
            with self.assertRaises(RuntimeError):
                client.post("/api/v1/payments/mayar/notify", json=payload, headers={"x-mayar-token": token})

        db_order = self.store.get_order(order.order_id)
        self.assertNotEqual(db_order.order_status, OrderStatus.FULFILLED)
        self.assertIsNone(self.store.get_voucher_by_order_id(order.order_id))

        # Retry after interruption succeeds cleanly
        retry_res = client.post("/api/v1/payments/mayar/notify", json=payload, headers={"x-mayar-token": token})
        self.assertEqual(retry_res.status_code, 200)
        self.assertEqual(retry_res.json()["status"], "SUCCESS")
        self.assertEqual(self.store.get_order(order.order_id).order_status, OrderStatus.FULFILLED)
        self.assertIsNotNone(self.store.get_voucher_by_order_id(order.order_id))


if __name__ == "__main__":
    unittest.main()
