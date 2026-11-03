from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import os
from threading import Barrier, Lock
import unittest
import uuid

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.payments import get_midtrans
from app.core.config import Settings
from app.db.models import Order, OrderStatus, Payment, PaymentEvent
from app.integrations.midtrans import MidtransNotFound, MidtransUnavailable, SandboxMidtrans, Transaction
from app.main import create_app
import test_orders

KEY = "SB-Mid-server-payment-test-only"


class FakeMidtrans:
    def __init__(self):
        self.transactions = {}
        self.charge_count = 0
        self.status_count = 0
        self.lock = Lock()
        self.unavailable = False

    def status(self, merchant_order_id):
        with self.lock:
            self.status_count += 1
            if self.unavailable:
                raise MidtransUnavailable()
            if merchant_order_id not in self.transactions:
                raise MidtransNotFound()
            return self.transactions[merchant_order_id]

    def charge(self, merchant_order_id, amount_idr):
        with self.lock:
            self.charge_count += 1
            self.transactions.setdefault(merchant_order_id, Transaction(
                merchant_order_id, uuid.uuid4().hex, amount_idr, "pending", "201", "accept",
                "https://api.sandbox.midtrans.com/v2/qris/mock-transaction/qr-code"))
            return self.transactions[merchant_order_id]


class PaymentTests(unittest.TestCase):
    postgres_url = None

    def make_client(self):
        config = self.settings.model_copy(update={"midtrans_enabled": True, "midtrans_server_key": SecretStr(KEY)})
        app = create_app(config)
        app.state.session_factory = self.factory
        # The mounted module owns its dependency overrides, sharing backend state.
        payment_app = next(route.app for route in app.routes if getattr(route, "path", None) == "/payments")
        payment_app.dependency_overrides[get_midtrans] = lambda: self.gateway
        return TestClient(app)

    def setUp(self):
        self.gateway = FakeMidtrans()
        test_orders.OrderTests.setUp(self)
        response = self.client.post("/orders", json=self.payload, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        self.order_id = response.json()["id"]
        self.url = f"/payments/orders/{self.order_id}/qris"
        self.merchant_id = "bc-" + uuid.UUID(self.order_id).hex

    def start(self):
        return self.client.post(self.url, headers=self.headers)

    def set_status(self, status, **changes):
        current = self.gateway.transactions[self.merchant_id]
        code = "200" if status == "settlement" else "202" if status in ("expire", "cancel", "deny", "failure") else "201"
        self.gateway.transactions[self.merchant_id] = replace(current, status=status, status_code=code, **changes)

    def notification(self, **changes):
        tx = self.gateway.transactions[self.merchant_id]
        data = {"order_id": self.merchant_id, "transaction_id": tx.transaction_id,
                "gross_amount": str(tx.amount_idr) + ".00", "transaction_status": tx.status,
                "status_code": tx.status_code, "currency": "IDR", "payment_type": "qris"}
        data.update(changes)
        data["signature_key"] = hashlib.sha512((data["order_id"] + data["status_code"] + data["gross_amount"] + KEY).encode()).hexdigest()
        return data

    def notify(self, payload=None):
        return self.client.post("/payments/midtrans/webhook", json=payload or self.notification())

    def status(self):
        with self.factory() as session:
            order = session.get(Order, uuid.UUID(self.order_id))
            payment = session.scalar(select(Payment).where(Payment.order_id == order.id))
            return order.status, payment.status, payment.paid_at

    def test_start_uses_snapshot_and_replays_one_payment(self):
        first = self.start()
        self.assertEqual(first.status_code, 200, first.text)
        second = self.start()
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.gateway.charge_count, 1)
        self.assertEqual(first.json()["amount_idr"], 6000)
        with self.factory() as session:
            payment = session.scalar(select(Payment))
            self.assertEqual(payment.amount_idr, 6000)
            self.assertEqual(payment.merchant_order_id, self.merchant_id)
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 200)

    def test_charge_amount_is_database_snapshot(self):
        with self.factory() as session:
            order = session.get(Order, uuid.UUID(self.order_id))
            order.price_idr = 7001
            session.commit()
        response = self.client.post(self.url, headers=self.headers, json={"gross_amount": 1, "status": "PAID"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["amount_idr"], 7001)
        self.assertEqual(self.gateway.transactions[self.merchant_id].amount_idr, 7001)
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)

    def test_unauthorized_scope_missing_and_disabled(self):
        self.assertEqual(self.client.post(self.url).status_code, 401)
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.post(f"/payments/orders/{uuid.uuid4()}/qris", headers=self.headers).status_code, 404)
        app = create_app(self.settings)
        app.state.session_factory = self.factory
        self.assertEqual(TestClient(app).post(self.url, headers=self.headers).status_code, 503)
        other_key = "other-caller-" + "b" * 40
        app = create_app(self.settings.model_copy(update={"order_api_key": SecretStr(other_key)}))
        app.state.session_factory = self.factory
        module = next(r.app for r in app.routes if getattr(r, "path", None) == "/payments")
        module.dependency_overrides[get_midtrans] = lambda: self.gateway
        other = TestClient(app)
        headers = {"X-API-Key": other_key}
        self.assertEqual(other.post(self.url, headers=headers).status_code, 404)
        self.assertEqual(other.get(self.url, headers=headers).status_code, 404)

    def test_settlement_verified_atomic_and_duplicate(self):
        self.start()
        self.set_status("settlement")
        first = self.notify()
        self.assertEqual(first.status_code, 200, first.text)
        paid_at = self.status()[2]
        self.assertEqual(self.status()[:2], (OrderStatus.PAID, "SETTLEMENT"))
        self.assertIsNotNone(paid_at)
        self.assertTrue(self.notify().json()["duplicate"])
        self.assertEqual(self.status()[2], paid_at)
        self.assertIsNone(self.client.get(self.url, headers=self.headers).json()["qr_code_url"])
        self.assertEqual(self.start().status_code, 409)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Payment)), 1)
            self.assertEqual(session.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.verified_status == "settlement")), 1)

    def test_signature_forgery_and_signed_status_tampering_do_not_pay(self):
        self.start()
        forged = self.notification(transaction_status="settlement", status_code="200")
        forged["signature_key"] = "0" * 128
        calls = self.gateway.status_count
        self.assertEqual(self.notify(forged).status_code, 403)
        self.assertEqual(self.gateway.status_count, calls)
        # A valid signature does NOT sign transaction_status. GET still says pending.
        tampered = self.notification(transaction_status="settlement", status_code="200")
        self.assertEqual(self.notify(tampered).status_code, 200)
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)

    def test_wrong_amount_identity_and_currency_rejected(self):
        self.start()
        for changes in ({"gross_amount": "1.00"}, {"transaction_id": "other-id"},
                        {"order_id": "bc-" + "f" * 32}, {"currency": "USD"}, {"payment_type": "credit_card"}):
            with self.subTest(changes=changes):
                self.assertIn(self.notify(self.notification(**changes)).status_code, (400, 404, 409))
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)

    def test_verified_server_amount_mismatch_rejected(self):
        self.start()
        original = self.notification()
        self.set_status("settlement", amount_idr=1)
        self.assertEqual(self.notify(original).status_code, 409)
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)

    def test_pending_and_terminal_statuses(self):
        self.start()
        self.assertEqual(self.notify().status_code, 200)
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)
        self.set_status("expire")
        self.assertEqual(self.notify().status_code, 200)
        self.assertEqual(self.status()[:2], (OrderStatus.EXPIRED, "EXPIRED"))
        self.set_status("settlement")
        self.assertEqual(self.notify().status_code, 409)
        self.assertEqual(self.status()[0], OrderStatus.EXPIRED)

    def test_cancel_deny_and_failure(self):
        for index, (state, expected) in enumerate((("cancel", OrderStatus.CANCELLED), ("deny", OrderStatus.FAILED), ("failure", OrderStatus.FAILED))):
            headers = {**self.headers, "Idempotency-Key": "terminal-" + str(index)}
            created = self.client.post("/orders", json=self.payload, headers=headers)
            self.order_id = created.json()["id"]
            self.merchant_id = "bc-" + uuid.UUID(self.order_id).hex
            self.url = f"/payments/orders/{self.order_id}/qris"
            self.start()
            self.set_status(state, fraud_status="deny" if state == "deny" else "accept")
            self.assertEqual(self.notify().status_code, 200)
            self.assertEqual(self.status()[0], expected)

    def test_capture_and_fraud_never_mark_paid(self):
        self.start()
        self.set_status("capture")
        self.assertEqual(self.notify().status_code, 409)
        self.set_status("settlement", fraud_status="deny")
        self.assertEqual(self.notify().status_code, 409)
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)

    def test_stale_notification_uses_latest_server_status(self):
        self.start()
        pending = self.notification()
        self.set_status("settlement")
        self.assertEqual(self.notify(pending).status_code, 200)
        self.assertEqual(self.status()[0], OrderStatus.PAID)
        self.set_status("pending")
        self.assertEqual(self.notify(pending).status_code, 200)
        self.assertEqual(self.status()[0], OrderStatus.PAID)

    def test_verified_denial_after_paid_requires_reconciliation(self):
        self.start()
        self.set_status("settlement")
        self.assertEqual(self.notify().status_code, 200)
        self.set_status("deny", fraud_status="deny")
        self.assertEqual(self.notify().status_code, 409)
        self.assertEqual(self.status()[:2], (OrderStatus.PAID, "SETTLEMENT"))

    def test_provider_timeout_keeps_reservation_for_retry(self):
        self.gateway.unavailable = True
        self.assertEqual(self.start().status_code, 503)
        with self.factory() as session:
            payment = session.scalar(select(Payment))
            payment_id = payment.id
            self.assertEqual(payment.status, "CREATED")
        self.gateway.unavailable = False
        self.assertEqual(self.start().status_code, 200)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(Payment.id)), payment_id)
        self.set_status("settlement")
        self.gateway.unavailable = True
        self.assertEqual(self.notify().status_code, 503)
        self.assertEqual(self.status()[0], OrderStatus.PENDING_PAYMENT)

    def test_lost_charge_response_recovers_same_transaction(self):
        gateway = self.gateway
        original_charge = gateway.charge
        def lost_response(merchant, amount):
            original_charge(merchant, amount)
            raise MidtransUnavailable()
        gateway.charge = lost_response
        self.assertEqual(self.start().status_code, 503)
        self.assertEqual(gateway.charge_count, 1)
        gateway.charge = original_charge
        response = self.start()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(gateway.charge_count, 1)
        with self.factory() as session:
            payment = session.scalar(select(Payment))
            self.assertEqual(payment.external_transaction_id, gateway.transactions[self.merchant_id].transaction_id)

    def test_commit_failure_after_charge_is_reconciled(self):
        class FailingSecondCommit(Session):
            commits = 0
            def commit(self):
                self.commits += 1
                if self.commits == 2:
                    self.flush()
                    raise IntegrityError("injected", None, Exception("test only"))
                return super().commit()
        app = create_app(self.settings.model_copy(update={"midtrans_enabled": True, "midtrans_server_key": SecretStr(KEY)}))
        app.state.session_factory = sessionmaker(self.engine, class_=FailingSecondCommit)
        module = next(r.app for r in app.routes if getattr(r, "path", None) == "/payments")
        module.dependency_overrides[get_midtrans] = lambda: self.gateway
        self.assertEqual(TestClient(app).post(self.url, headers=self.headers).status_code, 503)
        self.assertEqual(self.gateway.charge_count, 1)
        self.assertEqual(self.status()[:2], (OrderStatus.PENDING_PAYMENT, "CREATED"))
        self.assertEqual(self.start().status_code, 200)
        self.assertEqual(self.gateway.charge_count, 1)

    def test_service_with_actual_adapter_and_mock_http(self):
        import httpx
        import json
        methods = []
        state = {"created": False, "status": "pending"}
        tx_id = uuid.uuid4().hex
        def handler(request):
            methods.append(request.method)
            if request.method == "POST":
                self.assertEqual(json.loads(request.content)["transaction_details"]["gross_amount"], 6000)
                state["created"] = True
            elif not state["created"]:
                return httpx.Response(404, json={"status_code": "404"})
            return httpx.Response(200, json={
                "order_id": self.merchant_id, "transaction_id": tx_id,
                "gross_amount": "6000.00", "currency": "IDR", "payment_type": "qris",
                "transaction_status": state["status"],
                "status_code": "200" if state["status"] == "settlement" else "201",
            })
        self.gateway = SandboxMidtrans(SecretStr(KEY), transport=httpx.MockTransport(handler))
        self.client = self.make_client()
        self.assertEqual(self.start().status_code, 200)
        self.assertEqual(methods, ["GET", "POST"])
        state["status"] = "settlement"
        body = {"order_id": self.merchant_id, "transaction_id": tx_id,
                "gross_amount": "6000.00", "status_code": "200", "currency": "IDR",
                "payment_type": "qris", "transaction_status": "settlement"}
        body["signature_key"] = hashlib.sha512((self.merchant_id + "200" + "6000.00" + KEY).encode()).hexdigest()
        self.assertEqual(self.notify(body).status_code, 200)
        self.assertEqual(methods, ["GET", "POST", "GET"])
        self.assertEqual(self.status()[0], OrderStatus.PAID)

    def test_webhook_rollback_is_atomic(self):
        self.start()
        self.set_status("settlement")
        class FailingSession(Session):
            def commit(self):
                self.flush()
                raise IntegrityError("injected", None, Exception("test only"))
        app = create_app(self.settings.model_copy(update={"midtrans_enabled": True, "midtrans_server_key": SecretStr(KEY)}))
        app.state.session_factory = sessionmaker(self.engine, class_=FailingSession)
        module = next(r.app for r in app.routes if getattr(r, "path", None) == "/payments")
        module.dependency_overrides[get_midtrans] = lambda: self.gateway
        failed = TestClient(app).post("/payments/midtrans/webhook", json=self.notification())
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(self.status()[:2], (OrderStatus.PENDING_PAYMENT, "PENDING"))
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.verified_status == "settlement")), 0)
        self.assertEqual(self.notify().status_code, 200)

    def test_no_secrets_or_signature_reflected(self):
        self.start()
        body = self.notification()
        for response in (self.notify(body), self.client.post("/payments/midtrans/webhook", json={**body, "currency": 7}),
                         self.client.get(self.url, headers=self.headers), self.start()):
            for secret in (KEY, self.key, body["signature_key"]):
                self.assertNotIn(secret, response.text)
        self.assertEqual(self.client.post("/payments/midtrans/webhook", content="not-json").status_code, 400)
        self.assertEqual(self.client.post("/payments/midtrans/webhook", content="x" * 65537).status_code, 413)


@unittest.skipUnless(os.getenv("BICONNECT_TEST_POSTGRES_URL"), "PostgreSQL test URL not configured")
class PostgreSQLPaymentTests(PaymentTests):
    postgres_url = os.getenv("BICONNECT_TEST_POSTGRES_URL")

    def test_parallel_charge_only_once(self):
        barrier = Barrier(4)
        def submit(_):
            with self.make_client() as client:
                barrier.wait(timeout=10)
                return client.post(self.url, headers=self.headers)
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(submit, range(4)))
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        self.assertEqual(len({r.json()["id"] for r in responses}), 1)
        self.assertEqual(self.gateway.charge_count, 1)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Payment)), 1)

    def test_parallel_webhooks_one_settlement_event(self):
        self.start()
        self.set_status("settlement")
        payload = self.notification()
        barrier = Barrier(4)
        def submit(_):
            with self.make_client() as client:
                barrier.wait(timeout=10)
                return client.post("/payments/midtrans/webhook", json=payload)
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(submit, range(4)))
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        self.assertEqual(sum(not r.json()["duplicate"] for r in responses), 1)
        self.assertEqual(self.status()[0], OrderStatus.PAID)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.verified_status == "settlement")), 1)
