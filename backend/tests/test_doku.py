from concurrent.futures import ThreadPoolExecutor
import io
import json
import logging
import os
import secrets
from threading import Barrier, Lock
import time
import unittest
import uuid

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.doku import get_mock_provisioner
from app.db.models import DokuMockEvent, HotspotCredential, MockProvisioningRequest, Order, OrderStatus, Payment
from app.integrations.doku.mock import MockProvisioningUnavailable, MockRuijieProvisioner, mock_signature
from app.main import create_app
import test_orders


class CountingProvisioner(MockRuijieProvisioner):
    def __init__(self):
        self.calls = 0
        self.lock = Lock()

    def provision(self, request_id):
        with self.lock:
            self.calls += 1
        return super().provision(request_id)


class DokuTests(unittest.TestCase):
    postgres_url = None

    def make_client(self):
        config = self.settings.model_copy(update={'doku_mock_enabled': True,
            'doku_mock_webhook_secret': self.mock_secret, 'environment': 'test'})
        app = create_app(config)
        app.state.session_factory = self.factory
        doku = next(route.app for route in app.routes if getattr(route, 'path', None) == '/doku')
        doku.dependency_overrides[get_mock_provisioner] = lambda: self.provisioner
        return TestClient(app)

    def setUp(self):
        self.mock_secret = SecretStr(secrets.token_urlsafe(32))
        self.provisioner = CountingProvisioner()
        test_orders.OrderTests.setUp(self)
        created = self.client.post('/orders', headers=self.headers, json=self.payload)
        self.assertEqual(created.status_code, 201)
        self.order_id = created.json()['id']
        self.url = f'/doku/mock/orders/{self.order_id}'

    def start(self):
        return self.client.post(self.url + '/intent', headers=self.headers)

    def body(self, status='SUCCESS', **changes):
        body = {'simulation': True, 'event_id': str(uuid.uuid4()), 'order_id': self.order_id,
                'reference': 'sim-doku-' + uuid.UUID(self.order_id).hex,
                'amount_idr': 6000, 'currency': 'IDR', 'status': status}
        body.update(changes)
        return body

    def send(self, body, *, signature=None, timestamp=None, client=None):
        raw = json.dumps(body, separators=(',', ':')).encode()
        timestamp = timestamp or str(int(time.time()))
        headers = {'X-BiConnect-Mock-Timestamp': timestamp,
            'X-BiConnect-Mock-Signature': signature or mock_signature(raw, timestamp, self.mock_secret)}
        return (client or self.client).post('/doku/mock/notifications', content=raw, headers=headers)

    def counts(self):
        with self.factory() as session:
            return {model.__tablename__: session.scalar(select(func.count()).select_from(model))
                    for model in (Payment, DokuMockEvent, MockProvisioningRequest, HotspotCredential)}

    def state(self):
        with self.factory() as session:
            order = session.get(Order, uuid.UUID(self.order_id))
            payment = session.scalar(select(Payment).where(Payment.order_id == order.id))
            return order.status, payment.status, payment.paid_at

    def test_intent_is_explicit_mock_persistent_and_snapshot_priced(self):
        with self.factory() as session:
            session.get(Order, uuid.UUID(self.order_id)).price_idr = 7000
            session.commit()
        first = self.start()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertTrue(first.json()['simulation'])
        self.assertIn('bukan QRIS nyata', first.json()['warning'])
        self.assertIsNone(first.json()['payment_url'])
        self.assertEqual(first.json()['amount_idr'], 7000)
        self.client = self.make_client()
        self.assertEqual(self.start().json(), first.json())
        self.assertEqual(self.client.get(self.url + '/intent', headers=self.headers).json(), first.json())
        self.assertEqual(self.counts()['payments'], 1)

    def test_success_replay_and_new_event_are_exactly_once(self):
        self.start()
        body = self.body()
        first = self.send(body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertFalse(first.json()['duplicate'])
        paid_at = self.state()[2]
        self.assertEqual(self.state()[:2], (OrderStatus.PAID, 'SUCCESS'))
        self.assertIsNotNone(paid_at)
        self.client = self.make_client()
        self.assertTrue(self.send(body).json()['duplicate'])
        self.assertEqual(self.send({**body, 'event_id': str(uuid.uuid4())}).status_code, 200)
        self.assertEqual(self.state()[2], paid_at)
        self.assertEqual(self.counts()['mock_provisioning_requests'], 1)
        self.assertEqual(self.counts()['hotspot_credentials'], 0)
        self.assertEqual(self.provisioner.calls, 0)
        self.assertEqual(self.start().json()['status'], 'SUCCESS')

    def test_pending_expired_failed_and_terminal_conflicts(self):
        self.start()
        self.assertEqual(self.send(self.body('PENDING')).status_code, 200)
        event = self.body('EXPIRED')
        self.assertEqual(self.send(event).status_code, 200)
        self.assertTrue(self.send(event).json()['duplicate'])
        self.assertEqual(self.state()[0], OrderStatus.EXPIRED)
        self.assertEqual(self.send(self.body('SUCCESS')).status_code, 409)
        self.assertEqual(self.counts()['mock_provisioning_requests'], 0)
        created = self.client.post('/orders', headers={**self.headers, 'Idempotency-Key': 'failed-test'}, json=self.payload)
        self.order_id = created.json()['id']; self.url = f'/doku/mock/orders/{self.order_id}'
        self.start()
        self.assertEqual(self.send(self.body('FAILED')).status_code, 200)
        self.assertEqual(self.state()[0], OrderStatus.FAILED)

    def test_wrong_auth_reference_amount_unknown_order_and_invalid_data(self):
        self.start()
        self.assertEqual(self.send(self.body(), signature='0' * 64).status_code, 403)
        self.assertEqual(self.send(self.body(), timestamp=str(int(time.time()) - 400)).status_code, 403)
        for changes, expected in (({'reference': 'sim-doku-' + 'f' * 32}, 409),
                                  ({'amount_idr': 1}, 409), ({'order_id': str(uuid.uuid4())}, 404),
                                  ({'amount_idr': 6000.0}, 400), ({'amount_idr': True}, 400),
                                  ({'currency': 'USD'}, 400), ({'status': 'PAID'}, 400),
                                  ({'simulation': False}, 400)):
            with self.subTest(changes=changes):
                self.assertEqual(self.send(self.body(**changes)).status_code, expected)
        self.assertEqual(self.state()[0], OrderStatus.PENDING_PAYMENT)
        self.assertEqual(self.counts()['doku_mock_events'], 0)

    def test_duplicate_event_conflict_and_late_pending_rejected(self):
        self.start()
        event = self.body()
        self.assertEqual(self.send(event).status_code, 200)
        self.assertEqual(self.send({**event, 'status': 'FAILED'}).status_code, 409)
        self.assertEqual(self.send(self.body('PENDING')).status_code, 409)
        self.assertEqual(self.state()[0], OrderStatus.PAID)
        self.assertEqual(self.counts()['doku_mock_events'], 1)

    def test_provisioning_is_mock_only_and_idempotent(self):
        self.start()
        self.assertEqual(self.client.post(self.url + '/provision', headers=self.headers).status_code, 409)
        self.send(self.body())
        first = self.client.post(self.url + '/provision', headers=self.headers)
        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()['simulation'])
        self.assertTrue(first.json()['result_reference'].startswith('NOT-A-REAL-VOUCHER-'))
        self.assertEqual(self.client.post(self.url + '/provision', headers=self.headers).json(), first.json())
        self.assertEqual(self.provisioner.calls, 1)
        self.assertEqual(self.state()[0], OrderStatus.PAID)
        self.assertEqual(self.counts()['hotspot_credentials'], 0)

    def test_mock_provisioning_failure_retries_same_outbox_request(self):
        self.start(); self.send(self.body())
        class FailingProvisioner(MockRuijieProvisioner):
            def provision(self, request_id):
                raise MockProvisioningUnavailable('upstream test detail must stay private')
        self.provisioner = FailingProvisioner()
        response = self.client.post(self.url + '/provision', headers=self.headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('upstream test detail', response.text)
        with self.factory() as session:
            job = session.scalar(select(MockProvisioningRequest))
            request_id = job.id
            self.assertEqual(job.status, 'MOCK_QUEUED')
        self.provisioner = CountingProvisioner()
        retry = self.client.post(self.url + '/provision', headers=self.headers)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json()['request_id'], str(request_id))
        self.assertEqual(self.counts()['mock_provisioning_requests'], 1)

    def test_schema_limits_and_official_checkout_auth_are_isolated(self):
        self.start()
        self.assertEqual(self.client.post('/doku/mock/notifications', content=b'x' * 16385).status_code, 413)
        self.assertEqual(self.client.post('/doku/mock/notifications', json=self.body(), headers={'Signature': 'HMACSHA256=not-mock-auth'}).status_code, 403)
        from app.integrations.doku.checkout import checkout_signature
        config = self.settings.model_copy(update={'doku_checkout_access_confirmed': True,
            'doku_checkout_client_id': SecretStr('unit-checkout-client'), 'doku_checkout_secret_key': self.mock_secret})
        client = TestClient(create_app(config))
        self.assertEqual(client.post('/doku/checkout/notifications', content=b'{}').status_code, 403)
        stamp = '2026-10-25T00:00:00Z'
        signature = checkout_signature('unit-checkout-client', 'unit-request', stamp, '/doku/checkout/notifications', b'{}', self.mock_secret)
        response = client.post('/doku/checkout/notifications', content=b'{}', headers={
            'Client-Id': 'unit-checkout-client', 'Request-Id': 'unit-request', 'Request-Timestamp': stamp, 'Signature': signature})
        self.assertEqual(response.status_code, 503)  # Even valid auth never activates real processing.
        self.assertEqual(self.state()[0], OrderStatus.PENDING_PAYMENT)

    def test_auth_scope_and_disabled_or_production_fail_closed(self):
        self.assertEqual(self.client.post(self.url + '/intent').status_code, 401)
        self.assertEqual(self.client.get(self.url + '/intent').status_code, 401)
        self.assertEqual(self.client.post(self.url + '/provision').status_code, 401)
        for changes in ({}, {'doku_mock_enabled': True, 'environment': 'production', 'doku_mock_webhook_secret': self.mock_secret},
                        {'doku_mock_enabled': True}, {'doku_mock_enabled': True, 'doku_mock_webhook_secret': SecretStr(self.key)}):
            app = create_app(self.settings.model_copy(update=changes)); app.state.session_factory = self.factory
            self.assertEqual(TestClient(app).post(self.url + '/intent', headers=self.headers).status_code, 503)
        other_key = secrets.token_urlsafe(32)
        app = create_app(self.settings.model_copy(update={'order_api_key': SecretStr(other_key), 'doku_mock_enabled': True, 'doku_mock_webhook_secret': self.mock_secret}))
        app.state.session_factory = self.factory
        self.assertEqual(TestClient(app).post(self.url + '/intent', headers={'X-API-Key': other_key}).status_code, 404)

    def test_real_routes_never_use_simulator_or_accept_mock_auth(self):
        self.start()
        body = self.body()
        self.assertEqual(self.client.post('/doku/checkout/notifications', json=body).status_code, 503)
        self.assertEqual(self.client.post('/doku/qris-snap/notifications', json=body).status_code, 503)
        for product in ('checkout', 'qris-snap'):
            self.assertEqual(self.client.post(f'/doku/sandbox/{product}/orders/{self.order_id}/intent', headers=self.headers).status_code, 503)
        self.assertEqual(self.state()[0], OrderStatus.PENDING_PAYMENT)
        self.assertEqual(self.client.get('/doku/docs').status_code, 200)

    def test_cross_provider_switch_rejected_in_both_directions(self):
        from app.api.payments import get_midtrans
        from test_payments import FakeMidtrans
        gateway = FakeMidtrans()
        app = create_app(self.settings.model_copy(update={'doku_mock_enabled': True, 'doku_mock_webhook_secret': self.mock_secret}))
        app.state.session_factory = self.factory
        module = next(route.app for route in app.routes if getattr(route, 'path', None) == '/payments')
        module.dependency_overrides[get_midtrans] = lambda: gateway
        client = TestClient(app)
        self.start()
        self.assertEqual(client.post(f'/payments/orders/{self.order_id}/qris', headers=self.headers).status_code, 409)
        self.assertEqual(gateway.charge_count, 0)
        other = client.post('/orders', headers={**self.headers, 'Idempotency-Key': 'midtrans-only'}, json=self.payload).json()['id']
        self.assertEqual(client.post(f'/payments/orders/{other}/qris', headers=self.headers).status_code, 200)
        self.assertEqual(client.post(f'/doku/mock/orders/{other}/intent', headers=self.headers).status_code, 409)

    def test_webhook_atomic_rollback_includes_outbox(self):
        self.start()
        class FailingSession(Session):
            def commit(self):
                self.flush()
                raise IntegrityError('injected', None, Exception('test only'))
        app = create_app(self.settings.model_copy(update={'doku_mock_enabled': True, 'doku_mock_webhook_secret': self.mock_secret}))
        app.state.session_factory = sessionmaker(self.engine, class_=FailingSession)
        body = self.body()
        self.assertEqual(self.send(body, client=TestClient(app)).status_code, 503)
        self.assertEqual(self.state()[0], OrderStatus.PENDING_PAYMENT)
        self.assertEqual(self.counts()['mock_provisioning_requests'], 0)
        self.assertEqual(self.counts()['doku_mock_events'], 0)
        self.assertEqual(self.send(body).status_code, 200)

    def test_secret_masking_logs_and_safe_responses(self):
        stream = io.StringIO(); handler = logging.StreamHandler(stream)
        logger = logging.getLogger(); previous = logger.level
        logger.addHandler(handler); logger.setLevel(logging.DEBUG)
        try:
            first = self.start(); notification = self.send(self.body())
            for text in (first.text, notification.text, stream.getvalue()):
                self.assertNotIn(self.mock_secret.get_secret_value(), text)
                self.assertNotIn(self.key, text)
            self.assertNotIn(self.mock_secret.get_secret_value(), repr(self.settings.model_copy(update={'doku_mock_webhook_secret': self.mock_secret})))
        finally:
            logger.removeHandler(handler); logger.setLevel(previous)


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'PostgreSQL test URL not configured')
class PostgreSQLDokuTests(DokuTests):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')

    def parallel(self, action):
        barrier = Barrier(4)
        def run(_):
            with self.make_client() as client:
                barrier.wait(timeout=10)
                return action(client)
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(run, range(4)))

    def test_parallel_intents_share_one_payment(self):
        responses = self.parallel(lambda client: client.post(self.url + '/intent', headers=self.headers))
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        self.assertEqual(len({r.json()['payment_id'] for r in responses}), 1)
        self.assertEqual(self.counts()['payments'], 1)

    def test_parallel_webhooks_and_provisioning_exactly_one_request(self):
        self.start(); body = self.body()
        responses = self.parallel(lambda client: self.send(body, client=client))
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        self.assertEqual(sum(not r.json()['duplicate'] for r in responses), 1)
        self.assertEqual(self.counts()['mock_provisioning_requests'], 1)
        results = self.parallel(lambda client: client.post(self.url + '/provision', headers=self.headers))
        self.assertTrue(all(r.status_code == 200 for r in results))
        self.assertEqual(len({r.json()['request_id'] for r in results}), 1)
        self.assertEqual(self.provisioner.calls, 1)
        self.assertEqual(self.counts()['hotspot_credentials'], 0)

    def test_parallel_distinct_success_events_still_queue_one_request(self):
        self.start()
        responses = self.parallel(lambda client: self.send(self.body(), client=client))
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        self.assertEqual(self.counts()['doku_mock_events'], 4)
        self.assertEqual(self.counts()['mock_provisioning_requests'], 1)
        self.assertEqual(self.state()[0], OrderStatus.PAID)
