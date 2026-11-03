import hashlib
import hmac
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from fastapi.testclient import TestClient
from pydantic import SecretStr
from app.core.config import Settings
from app.main import create_app
from app.integrations.whatsapp.channel_registry import sender_lease


class BridgeBoundaryTests(unittest.TestCase):
    def client(self, enabled=True):
        self.key = 'fixture-bridge-internal-' + 'a' * 40
        return TestClient(create_app(Settings(_env_file=None, environment='test', bridge_enabled=enabled,
            bridge_internal_key=SecretStr(self.key))))

    def signed(self, raw, stamp=None):
        stamp = str(int(time.time())) if stamp is None else stamp
        return {'X-Bridge-Time': stamp, 'X-Bridge-Signature': hmac.new(self.key.encode(), stamp.encode() + b'.' + raw, hashlib.sha256).hexdigest()}

    def test_disabled_unsigned_expired_and_mutation_denied(self):
        client = self.client(False)
        self.assertEqual(client.post('/bot/bridge/information', content=b'MENU', headers=self.signed(b'MENU')).status_code, 503)
        client = self.client()
        self.assertEqual(client.post('/bot/bridge/information', content=b'MENU').status_code, 403)
        self.assertEqual(client.post('/bot/bridge/information', content=b'MENU', headers=self.signed(b'MENU', '1')).status_code, 403)
        self.assertEqual(client.post('/bot/bridge/information', content=b'PAID', headers=self.signed(b'PAID')).status_code, 422)
        self.assertEqual(client.post('/bot/bridge/information', content=b'x' * 65, headers=self.signed(b'x' * 65)).status_code, 413)

    def test_signed_catalogue_has_no_commerce_or_identity_access(self):
        client = self.client()
        result = client.post('/bot/bridge/information', content=b'PACKAGES', headers=self.signed(b'PACKAGES'))
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()['commerce_enabled'])
        self.assertIn('1HARI_5GB', result.json()['reply'])
        self.assertNotIn(self.key, result.text)

    def test_cross_provider_exclusion_and_exception_release(self):
        with tempfile.TemporaryDirectory(prefix='biconnect-registry-test-') as directory:
            path = Path(directory) / 'registry.sqlite'
            with sender_lease('12025550111', path):
                with self.assertRaisesRegex(RuntimeError, 'ALREADY_ACTIVE'):
                    with sender_lease('12025550111', path): pass
                with sender_lease('12025550112', path): pass
            with sender_lease('12025550111', path): pass
            with sender_lease('12025550111', path, exclusive_host=True):
                with self.assertRaises(RuntimeError):
                    with sender_lease('12025550112', path, exclusive_host=True): pass

    def test_simultaneous_sender_lease_only_one_owner(self):
        with tempfile.TemporaryDirectory(prefix='biconnect-registry-test-') as directory:
            path = Path(directory) / 'registry.sqlite'
            ready, release = Event(), Event()
            def owner():
                with sender_lease('12025550111', path): ready.set(); release.wait(5)
            with ThreadPoolExecutor(max_workers=2) as pool:
                future = pool.submit(owner); self.assertTrue(ready.wait(3))
                try:
                    with self.assertRaises(RuntimeError):
                        with sender_lease('12025550111', path): pass
                finally: release.set(); future.result(5)

    def test_registry_failure_does_not_construct_provider_client(self):
        with patch('app.integrations.whatsapp.channel_registry.sqlite3.connect', side_effect=OSError('fixture')):
            with self.assertRaises(OSError):
                with sender_lease('12025550111', Path(tempfile.gettempdir()) / 'unused-biconnect-registry.sqlite'): self.fail('Gate bypassed')


if __name__ == '__main__': unittest.main()
