from concurrent.futures import ThreadPoolExecutor
import io
import logging
import os
import secrets
from threading import Barrier, Lock
import unittest
import uuid

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.ruijie_mock import get_mock_recipient, get_voucher_adapter
from app.core.security import is_valid_hotspot_password
from app.db.models import HotspotCredential, MockCredentialDelivery, MockHotspotVoucher, MockProvisioningRequest, Order, OrderStatus
from app.domain.packages import PACKAGES
from app.integrations.ruijie_mock import MockCredentialRecipient, MockVoucherProvisioner, MockVoucherUnavailable
from app.integrations.ruijie_production import ProductionProvisioningDisabled, ProductionRuijieProvisioner
from app.main import create_app
import test_doku


class CountingAdapter(MockVoucherProvisioner):
    def __init__(self):
        self.calls = 0
        self.fail = False
        self.lock = Lock()

    def prepare(self, order_id):
        with self.lock:
            self.calls += 1
        if self.fail:
            raise MockVoucherUnavailable('private failure detail')
        return super().prepare(order_id)


class RecordingRecipient(MockCredentialRecipient):
    def __init__(self):
        self.calls = 0
        self.password = None
        self.fail = False
        self.lock = Lock()

    def deliver(self, delivery_id, username, password):
        with self.lock:
            self.calls += 1
        if self.fail:
            raise MockVoucherUnavailable('private delivery failure')
        self.password = password  # SecretStr, in test memory only.
        return super().deliver(delivery_id, username, password)


class VoucherTests(unittest.TestCase):
    postgres_url = None

    def make_client(self):
        config = self.settings.model_copy(update={
            'doku_mock_enabled': True, 'doku_mock_webhook_secret': self.mock_secret,
            'environment': 'test', 'ruijie_mock_enabled': True, 'ruijie_mock_encryption_key': self.encryption_key})
        app = create_app(config)
        app.state.session_factory = self.factory
        module = next(r.app for r in app.routes if getattr(r, 'path', None) == '/ruijie')
        module.dependency_overrides[get_voucher_adapter] = lambda: self.adapter
        module.dependency_overrides[get_mock_recipient] = lambda: self.recipient
        return TestClient(app)

    def setUp(self):
        self.encryption_key = SecretStr(Fernet.generate_key().decode())
        self.adapter = CountingAdapter()
        self.recipient = RecordingRecipient()
        test_doku.DokuTests.setUp(self)

    def endpoint(self, suffix='voucher'):
        return f'/ruijie/mock/orders/{self.order_id}/{suffix}'

    def pay(self):
        intent = self.client.post(f'/doku/mock/orders/{self.order_id}/intent', headers=self.headers)
        self.assertEqual(intent.status_code, 200)
        body = test_doku.DokuTests.body(self, amount_idr=intent.json()['amount_idr'])
        response = test_doku.DokuTests.send(self, body)
        self.assertEqual(response.status_code, 200, response.text)
        return body

    def create_for(self, package, index):
        response = self.client.post('/orders', headers={**self.headers, 'Idempotency-Key': f'voucher-{index}'},
            json={'whatsapp_number': self.payload['whatsapp_number'], 'package_code': package.code})
        self.assertEqual(response.status_code, 201)
        self.order_id = response.json()['id']
        return self.pay()

    def count(self, model):
        with self.factory() as session:
            return session.scalar(select(func.count()).select_from(model))

    def test_all_six_profiles_encrypted_passwords_and_unique_usernames(self):
        expected = [430305, 430316, 430317, 484370, 436676, 430324, None, None]
        usernames = set()
        for index, package in enumerate(PACKAGES):
            with self.subTest(package=package.code):
                self.assertEqual(package.user_group_id, expected[index])
                self.create_for(package, index)
                response = self.client.post(self.endpoint(), headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertTrue(data['simulation'])
                self.assertEqual((data['user_group_id'], data['quota_mb'], data['duration_minutes'], data['speed_mbps'], data['max_devices']),
                                 (expected[index], package.quota_mb, package.duration_minutes, 5, package.max_devices))
                usernames.add(data['username'])
                self.assertNotIn('password', data)
                self.assertNotIn('password_ciphertext', data)
                with self.factory() as session:
                    voucher = session.get(MockHotspotVoucher, uuid.UUID(data['id']))
                    plain = Fernet(self.encryption_key.get_secret_value().encode()).decrypt(voucher.password_ciphertext.encode()).decode()
                    self.assertTrue(is_valid_hotspot_password(plain))
                    self.assertNotEqual(voucher.password_ciphertext, plain)
                for route in (self.endpoint(), f'/orders/{self.order_id}', f'/doku/mock/orders/{self.order_id}/intent'):
                    self.assertNotIn(plain, self.client.get(route, headers=self.headers).text)
        self.assertEqual(len(usernames), 8)
        self.assertEqual(self.count(MockHotspotVoucher), 8)
        self.assertEqual(self.count(MockCredentialDelivery), 8)
        self.assertEqual(self.count(HotspotCredential), 0)

    def test_every_package_failure_and_retry_creates_one_voucher(self):
        for index, package in enumerate(PACKAGES):
            self.create_for(package, index)
            self.adapter.fail = True
            response = self.client.post(self.endpoint(), headers=self.headers)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn('private failure detail', response.text)
            self.assertEqual(self.count(MockHotspotVoucher), index)
            self.adapter.fail = False
            first = self.client.post(self.endpoint(), headers=self.headers)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).json(), first.json())
            self.assertEqual(self.count(MockHotspotVoucher), index + 1)

    def test_duplicate_webhooks_restart_and_legacy_provisioning_reuse_same_job(self):
        body = self.pay()
        legacy = self.client.post(f'/doku/mock/orders/{self.order_id}/provision', headers=self.headers)
        self.assertEqual(legacy.status_code, 200)
        first = self.client.post(self.endpoint(), headers=self.headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()['job_id'], legacy.json()['request_id'])
        self.client = self.make_client()
        self.assertTrue(test_doku.DokuTests.send(self, body).json()['duplicate'])
        self.assertEqual(test_doku.DokuTests.send(self, {**body, 'event_id': str(uuid.uuid4())}).status_code, 200)
        self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).json(), first.json())
        self.assertEqual(self.adapter.calls, 1)
        self.assertEqual(self.count(MockHotspotVoucher), 1)
        self.assertEqual(self.count(MockProvisioningRequest), 1)

    def test_pending_or_unverified_paid_order_cannot_provision(self):
        self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).status_code, 409)
        with self.factory() as session:
            session.get(Order, uuid.UUID(self.order_id)).status = OrderStatus.PAID
            session.commit()
        self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).status_code, 409)
        self.assertEqual(self.adapter.calls, 0)

    def test_mismatched_profile_is_rejected_before_adapter(self):
        self.pay()
        with self.factory() as session:
            session.get(Order, uuid.UUID(self.order_id)).user_group_id = 1
            session.commit()
        self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).status_code, 409)
        self.assertEqual(self.adapter.calls, 0)

    def test_mock_delivery_decrypts_only_in_memory_and_retries_same_record(self):
        self.pay(); self.client.post(self.endpoint(), headers=self.headers)
        self.recipient.fail = True
        self.assertEqual(self.client.post(self.endpoint('delivery'), headers=self.headers).status_code, 503)
        self.recipient.fail = False
        delivered = self.client.post(self.endpoint('delivery'), headers=self.headers)
        self.assertEqual(delivered.status_code, 200)
        self.assertEqual(delivered.json()['status'], 'MOCK_DELIVERED')
        self.assertIsInstance(self.recipient.password, SecretStr)
        password = self.recipient.password.get_secret_value()
        self.assertTrue(is_valid_hotspot_password(password))
        self.assertNotIn(password, delivered.text)
        calls = self.recipient.calls
        self.assertEqual(self.client.post(self.endpoint('delivery'), headers=self.headers).json(), delivered.json())
        self.assertEqual(self.recipient.calls, calls)
        self.assertEqual(self.count(MockCredentialDelivery), 1)

    def test_wrong_encryption_key_does_not_regenerate_voucher(self):
        self.pay(); first = self.client.post(self.endpoint(), headers=self.headers)
        original_key = self.encryption_key
        self.encryption_key = SecretStr(Fernet.generate_key().decode())
        self.client = self.make_client()
        self.assertEqual(self.client.post(self.endpoint('delivery'), headers=self.headers).status_code, 503)
        self.assertEqual(self.client.get(self.endpoint(), headers=self.headers).json(), first.json())
        self.assertEqual(self.adapter.calls, 1)
        self.encryption_key = original_key; self.client = self.make_client()
        self.assertEqual(self.client.post(self.endpoint('delivery'), headers=self.headers).status_code, 200)

    def test_auth_scope_production_and_missing_key_fail_closed(self):
        self.pay()
        self.assertEqual(self.client.post(self.endpoint()).status_code, 401)
        self.assertEqual(self.client.get(self.endpoint()).status_code, 401)
        for changes in ({}, {'ruijie_mock_enabled': True},
                        {'ruijie_mock_enabled': True, 'ruijie_mock_encryption_key': SecretStr('invalid')},
                        {'ruijie_mock_enabled': True, 'ruijie_mock_encryption_key': self.encryption_key, 'environment': 'production'},
                        {'ruijie_mock_enabled': True, 'ruijie_mock_encryption_key': self.encryption_key, 'ruijie_mode': 'production'},
                        {'ruijie_mock_enabled': True, 'ruijie_mock_encryption_key': self.encryption_key, 'ruijie_production_enabled': True}):
            app = create_app(self.settings.model_copy(update=changes)); app.state.session_factory = self.factory
            self.assertEqual(TestClient(app).post(self.endpoint(), headers=self.headers).status_code, 503)
        config = self.client.app.state.settings.model_copy(update={'order_api_key': SecretStr('other-' + secrets.token_urlsafe(32))})
        app = create_app(config); app.state.session_factory = self.factory
        headers = {'X-API-Key': config.order_api_key.get_secret_value()}
        self.assertEqual(TestClient(app).post(self.endpoint(), headers=headers).status_code, 404)
        with self.assertRaises(ProductionProvisioningDisabled):
            ProductionRuijieProvisioner().prepare()

    def test_commit_failure_rolls_back_voucher_delivery_and_job(self):
        self.pay()
        class FailingSession(Session):
            def commit(self):
                self.flush()
                raise IntegrityError('injected', None, Exception('test only'))
        self.client.app.state.session_factory = sessionmaker(self.engine, class_=FailingSession)
        self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).status_code, 503)
        self.assertEqual(self.count(MockHotspotVoucher), 0)
        self.assertEqual(self.count(MockCredentialDelivery), 0)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(MockProvisioningRequest.status)), 'MOCK_QUEUED')
        self.client = self.make_client()
        self.assertEqual(self.client.post(self.endpoint(), headers=self.headers).status_code, 200)

    def test_password_and_ciphertext_absent_from_logs_and_status(self):
        self.pay()
        stream = io.StringIO(); handler = logging.StreamHandler(stream)
        logger = logging.getLogger(); level = logger.level
        logger.addHandler(handler); logger.setLevel(logging.DEBUG)
        try:
            created = self.client.post(self.endpoint(), headers=self.headers)
            delivered = self.client.post(self.endpoint('delivery'), headers=self.headers)
            with self.factory() as session:
                ciphertext = session.scalar(select(MockHotspotVoucher.password_ciphertext))
            password = self.recipient.password.get_secret_value()
            for value in (password, ciphertext, self.encryption_key.get_secret_value()):
                for text in (created.text, delivered.text, stream.getvalue()):
                    self.assertNotIn(value, text)
            self.assertNotIn(password, repr(self.recipient.password))
        finally:
            logger.removeHandler(handler); logger.setLevel(level)


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'PostgreSQL test URL not configured')
class PostgreSQLVoucherTests(VoucherTests):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')

    def parallel(self, action):
        barrier = Barrier(4)
        def run(_):
            with self.make_client() as client:
                barrier.wait(timeout=10)
                return action(client)
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(run, range(4)))

    def test_parallel_vouchers_deliveries_and_webhook_replay(self):
        body = self.pay()
        responses = self.parallel(lambda client: client.post(self.endpoint(), headers=self.headers))
        self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
        self.assertEqual(len({r.json()['id'] for r in responses}), 1)
        self.assertEqual(self.adapter.calls, 1)
        notifications = self.parallel(lambda client: test_doku.DokuTests.send(self, body, client=client))
        self.assertTrue(all(r.status_code == 200 for r in notifications))
        deliveries = self.parallel(lambda client: client.post(self.endpoint('delivery'), headers=self.headers))
        self.assertTrue(all(r.status_code == 200 for r in deliveries))
        self.assertEqual(len({r.json()['delivery_id'] for r in deliveries}), 1)
        self.assertEqual(self.recipient.calls, 1)
        self.assertEqual(self.count(MockHotspotVoucher), 1)
        self.assertEqual(self.count(MockCredentialDelivery), 1)
