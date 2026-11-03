import hashlib
import hmac
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.whatsapp.api_co_id import ApiCoIdAdapter, LocalQueue, ProviderProblem, create_ingress


class ApiCoIdTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.config = Settings(_env_file=None, environment='test', api_co_id_api_key='offline-fixture',
            api_co_id_webhook_secret='offline-signature-fixture', api_co_id_queue_key=Fernet.generate_key().decode(),
            api_co_id_phone_number_id='offline-business', api_co_id_test_recipient='6280000000000')
        self.path = Path(self.directory.name)/'queue.sqlite'
        self.queue = LocalQueue(self.path, self.config)
        self.sent = []
        def handler(request):
            self.sent.append(json.loads(request.content))
            self.assertEqual(request.url.path, '/api/v1/public/messages/send')
            self.assertEqual(request.headers['Authorization'], 'Bearer offline-fixture')
            return httpx.Response(200, json={'success': True, 'data': {'message_id': 'mock-id'}})
        self.adapter = ApiCoIdAdapter(self.config, httpx.MockTransport(handler))

    def event(self, text='Halo', **changes):
        value = {'event': 'message.received', 'timestamp': datetime.now(timezone.utc).isoformat(),
            'data': {'message_id': 'offline-1', 'customer_phone': '6280000000000', 'channel': 'whatsapp',
                     'direction': 'inbound', 'message_type': 'text', 'content': text}}
        value.update(changes)
        return json.dumps(value).encode()

    def sign(self, body):
        return hmac.new(b'offline-signature-fixture', body, hashlib.sha256).hexdigest()

    def test_halo_catalog_help_end_to_end_without_sockets(self):
        with patch('httpx.HTTPTransport', side_effect=AssertionError('socket forbidden')):
            for index, text in enumerate(('Halo', 'katalog', 'bantuan')):
                body = self.event(text).replace(b'offline-1', f'offline-{index}'.encode())
                with TestClient(create_ingress(self.config, self.queue)) as client:
                    self.assertEqual(client.post('/webhooks/api-co-id', content=body, headers={'X-Webhook-Signature': self.sign(body)}).status_code, 200)
                self.assertTrue(self.queue.process_one(self.adapter))
        self.assertEqual(len(self.sent), 3)
        self.assertIn('Halo!', self.sent[0]['content'])
        self.assertIn('8JAM_2GB', self.sent[1]['content'])
        self.assertIn('Bantuan', self.sent[2]['content'])

    def test_restart_and_replay(self):
        body = self.event()
        self.queue.ingest(body, self.sign(body))
        queue = LocalQueue(self.path, self.config)
        self.assertTrue(queue.ingest(body, self.sign(body))['duplicate'])
        queue.process_one(self.adapter)
        self.assertFalse(LocalQueue(self.path, self.config).process_one(self.adapter))
        self.assertEqual(len(self.sent), 1)

    def test_concurrent_duplicates(self):
        body = self.event()
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: self.queue.ingest(body, self.sign(body)), range(4)))
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.queue.process_one(self.adapter), range(4)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.sent), 1)

    def test_invalid_signature(self):
        with self.assertRaises(HTTPException) as error:
            self.queue.ingest(self.event(), '00'*32)
        self.assertEqual(error.exception.status_code, 403)

    def test_stale_replay(self):
        body = self.event(timestamp=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat())
        with self.assertRaises(HTTPException):
            self.queue.ingest(body, self.sign(body))

    def test_conflicting_id(self):
        body = self.event()
        self.queue.ingest(body, self.sign(body))
        other = self.event('bantuan')
        with self.assertRaises(HTTPException) as error:
            self.queue.ingest(other, self.sign(other))
        self.assertEqual(error.exception.status_code, 409)

    def test_wrong_recipient_and_channel(self):
        for key, value in [('customer_phone', '6281111111111'), ('channel', 'instagram'), ('direction', 'outbound')]:
            event = json.loads(self.event()); event['data'][key] = value
            body = json.dumps(event).encode()
            with self.assertRaises(HTTPException):
                self.queue.ingest(body, self.sign(body))

    def test_live_blocked_before_socket(self):
        config = self.config.model_copy(update={'api_co_id_mode': 'LIVE'})
        with patch('httpx.HTTPTransport', side_effect=AssertionError('socket forbidden')):
            with self.assertRaises(ProviderProblem):
                ApiCoIdAdapter(config, None)
            with TestClient(create_ingress(config, self.queue)) as client:
                self.assertEqual(client.post('/webhooks/api-co-id').status_code, 503)

    def test_only_webhook_exposed(self):
        with TestClient(create_ingress(self.config, self.queue)) as client:
            for path in ('/admin', '/docs', '/orders', '/health'):
                self.assertEqual(client.get(path).status_code, 404)
            self.assertEqual(client.post('/webhooks/api-co-id', content=b'x'*65537).status_code, 413)

    def test_queue_encrypted(self):
        body = self.event('unique-private-content')
        self.queue.ingest(body, self.sign(body))
        raw = self.path.read_bytes()
        for secret in (b'unique-private-content', b'6280000000000', b'offline-signature-fixture'):
            self.assertNotIn(secret, raw)

    def test_ambiguous_send_not_retried_after_restart(self):
        body = self.event()
        self.queue.ingest(body, self.sign(body))
        def timeout(request):
            raise httpx.ReadTimeout('sensitive-vendor-body')
        adapter = ApiCoIdAdapter(self.config, httpx.MockTransport(timeout))
        with self.assertRaises(ProviderProblem) as error:
            self.queue.process_one(adapter)
        self.assertNotIn('sensitive', str(error.exception))
        self.assertFalse(LocalQueue(self.path, self.config).process_one(self.adapter))

    def test_default_ingress_denied(self):
        with TestClient(create_ingress(self.config)) as client:
            self.assertEqual(client.post('/webhooks/api-co-id').status_code, 503)

    def test_crash_after_claim_never_resends(self):
        body = self.event()
        self.queue.ingest(body, self.sign(body))
        with self.queue.connect() as db:
            db.execute("UPDATE api_co_id_queue SET status='SENDING'")
        self.assertFalse(LocalQueue(self.path, self.config).process_one(self.adapter))
        self.assertEqual(self.sent, [])

    def test_vendor_errors_redacted_without_retry(self):
        for status in (401, 403, 429, 500, 302):
            calls = []
            def handler(request):
                calls.append(1)
                return httpx.Response(status, text='private-provider-body')
            adapter = ApiCoIdAdapter(self.config, httpx.MockTransport(handler))
            with self.assertRaises(ProviderProblem) as error:
                adapter.send('6280000000000', 'Halo')
            self.assertNotIn('private-provider-body', str(error.exception))
            self.assertEqual(len(calls), 1)

    def test_invalid_payload_and_missing_config(self):
        for body in (b'null', b'{}', b'invalid', b'[]'):
            with self.assertRaises(HTTPException):
                self.queue.ingest(body, self.sign(body))
        with self.assertRaises(ProviderProblem):
            ApiCoIdAdapter(Settings(_env_file=None), httpx.MockTransport(lambda r: httpx.Response(200)))

    def test_persistence_failure_does_not_acknowledge(self):
        import sqlite3
        body = self.event()
        with patch.object(self.queue, 'connect', side_effect=sqlite3.OperationalError('private-location')):
            with TestClient(create_ingress(self.config, self.queue)) as client:
                response = client.post('/webhooks/api-co-id', content=body, headers={'X-Webhook-Signature': self.sign(body)})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private-location', response.text)
