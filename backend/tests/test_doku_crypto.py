import base64
import hashlib
import hmac
import json
import secrets
import time
import unittest
from unittest.mock import patch

from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.integrations.doku.checkout import (
    CheckoutSandboxClient, DokuNotReady, checkout_signature, verify_checkout_notification,
)
from app.integrations.doku.mock import mock_signature, verify_mock
from app.integrations.doku.snap import SnapQrisSandboxClient, snap_request_signature


class DokuCryptoTests(unittest.TestCase):
    def setUp(self):
        self.secret = SecretStr(secrets.token_urlsafe(32))

    def test_checkout_documented_canonical_string_and_body_binding(self):
        body = b'{"order":{"amount":6000}}'
        digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
        canonical = ('Client-Id:unit-client\nRequest-Id:unit-request\n'
                     'Request-Timestamp:2026-10-25T00:00:00Z\nRequest-Target:/doku/checkout/notifications\nDigest:' + digest)
        expected = 'HMACSHA256=' + base64.b64encode(hmac.new(self.secret.get_secret_value().encode(), canonical.encode(), hashlib.sha256).digest()).decode()
        headers = {'Client-Id': 'unit-client', 'Request-Id': 'unit-request',
                   'Request-Timestamp': '2026-10-25T00:00:00Z', 'Signature': expected}
        self.assertEqual(checkout_signature('unit-client', 'unit-request', headers['Request-Timestamp'], '/doku/checkout/notifications', body, self.secret), expected)
        self.assertTrue(verify_checkout_notification(body, headers, '/doku/checkout/notifications', SecretStr('unit-client'), self.secret))
        for modified_body, target, client in ((body + b' ', '/doku/checkout/notifications', 'unit-client'),
                                             (body, '/other', 'unit-client'),
                                             (body, '/doku/checkout/notifications', 'wrong-client')):
            self.assertFalse(verify_checkout_notification(modified_body, headers, target, SecretStr(client), self.secret))
        self.assertFalse(verify_checkout_notification(body, {}, '/doku/checkout/notifications', SecretStr('unit-client'), self.secret))

    def test_snap_signing_is_separate_and_binds_token(self):
        body = {'amount': {'value': '6000.00', 'currency': 'IDR'}}
        token = SecretStr('unit-token-not-a-real-credential')
        compact = json.dumps(body, separators=(',', ':')).encode()
        canonical = 'POST:/snap-adapter/b2b/v1.0/qr/qr-mpm-generate:' + token.get_secret_value() + ':' + hashlib.sha256(compact).hexdigest() + ':unit-timestamp'
        expected = base64.b64encode(hmac.new(self.secret.get_secret_value().encode(), canonical.encode(), hashlib.sha512).digest()).decode()
        actual = snap_request_signature('POST', '/snap-adapter/b2b/v1.0/qr/qr-mpm-generate', token, body, 'unit-timestamp', self.secret)
        self.assertEqual(actual, expected)
        self.assertNotEqual(actual, snap_request_signature('POST', '/snap-adapter/b2b/v1.0/qr/qr-mpm-generate', SecretStr('other-unit-token'), body, 'unit-timestamp', self.secret))

    def test_mock_has_its_own_domain_and_expiring_auth(self):
        timestamp = str(int(time.time()))
        body = b'{"simulation":true}'
        signature = mock_signature(body, timestamp, self.secret)
        self.assertTrue(verify_mock(body, timestamp, signature, self.secret))
        self.assertFalse(verify_mock(body + b' ', timestamp, signature, self.secret))
        stale = str(int(time.time()) - 301)
        self.assertFalse(verify_mock(body, stale, mock_signature(body, stale, self.secret), self.secret))
        future = str(int(time.time()) + 301)
        self.assertFalse(verify_mock(body, future, mock_signature(body, future, self.secret), self.secret))
        official = checkout_signature('test', 'test', 'test', '/test', body, self.secret)
        self.assertFalse(verify_mock(body, timestamp, official, self.secret))

    def test_real_clients_fail_closed_and_prepare_checkout_without_io(self):
        config = Settings(_env_file=None)
        with patch('socket.create_connection', side_effect=AssertionError('No network allowed')):
            with self.assertRaises(DokuNotReady):
                CheckoutSandboxClient(config).prepare_payment('UNIT-ONLY', 6000, 'unit-id', '2026-10-25T00:00:00Z')
            with self.assertRaises(DokuNotReady):
                SnapQrisSandboxClient(config).create_intent()
            config = config.model_copy(update={'doku_checkout_access_confirmed': True,
                'doku_checkout_client_id': SecretStr('unit-client'), 'doku_checkout_secret_key': self.secret})
            client = CheckoutSandboxClient(config)
            prepared = client.prepare_payment('UNIT-ONLY', 6000, 'unit-id', '2026-10-25T00:00:00Z')
            self.assertEqual(prepared.url, 'https://api-sandbox.doku.com/checkout/v1/payment')
            self.assertEqual(json.loads(prepared.body)['order'], {'invoice_number': 'UNIT-ONLY', 'amount': 6000})
            self.assertNotIn(self.secret.get_secret_value(), repr(prepared))
            with self.assertRaises(DokuNotReady):
                client.create_intent()
            with self.assertRaises(ValidationError):
                Settings(_env_file=None, doku_mode='production')
