import json
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import test_api_co_id as fixtures
from app.integrations.whatsapp.api_co_id import LocalQueue, ProviderProblem, create_ingress
from app.integrations.whatsapp.api_co_id_pilot import PilotAdapter, PilotApproval, authorize_pilot, bounded_process


class PilotTests(unittest.TestCase):
    setUp = fixtures.ApiCoIdTests.setUp
    event = fixtures.ApiCoIdTests.event
    sign = fixtures.ApiCoIdTests.sign

    def pilot(self):
        from pydantic import SecretStr
        config = self.config.model_copy(update={
            'api_co_id_mode': 'PILOT', 'api_co_id_sender_e164': SecretStr('6280000000001'),
            'api_co_id_approval_reference': 'offline-test-approval',
            'api_co_id_consent_reference': 'offline-test-consent',
            'api_co_id_expires_at': (datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat()})
        self.queue = LocalQueue(self.path, config)
        return config, PilotApproval(True, True)

    def make_adapter(self, config, approval):
        def handler(request):
            self.sent.append(json.loads(request.content))
            return httpx.Response(200, json={'success': True, 'data': {'message_id': 'offline-pilot'}})
        return PilotAdapter(config, approval, httpx.MockTransport(handler))

    def test_runtime_pipeline_and_audit(self):
        config, approval = self.pilot()
        body = self.event()
        with patch('httpx.HTTPTransport', side_effect=AssertionError('no socket')):
            with TestClient(create_ingress(config, self.queue, approval)) as client:
                self.assertEqual(client.post('/webhooks/api-co-id', content=body, headers={'X-Webhook-Signature': self.sign(body)}).status_code, 200)
            self.assertTrue(bounded_process(self.queue, self.make_adapter(config, approval)))
        with self.queue.connect() as db:
            self.assertEqual([row[0] for row in db.execute('SELECT action FROM api_co_id_audit ORDER BY seq')], ['QUEUED', 'SENDING', 'MOCK_SENT'])
        self.assertEqual(len(self.sent), 1)

    def test_authorization_denied_before_socket(self):
        config, approval = self.pilot()
        with patch('httpx.HTTPTransport', side_effect=AssertionError('no socket')):
            for permit in (None, PilotApproval(), PilotApproval(True, False)):
                with self.assertRaises(ProviderProblem):
                    self.make_adapter(config, permit)
            for changes in ({'environment': 'production'}, {'api_co_id_mode': 'LIVE'},
                            {'api_co_id_consent_reference': None}, {'api_co_id_sender_e164': None},
                            {'api_co_id_expires_at': '2020-01-01T00:00:00Z'}, {'ruijie_production_enabled': True}):
                with self.assertRaises(ProviderProblem):
                    self.make_adapter(config.model_copy(update=changes), approval)
            with self.assertRaises(ProviderProblem):
                PilotAdapter(config, approval)  # test environment cannot construct sockets

    def test_ingress_without_send_permission(self):
        config, _ = self.pilot()
        with TestClient(create_ingress(config, self.queue, PilotApproval(True, False))) as client:
            body = self.event()
            self.assertEqual(client.post('/webhooks/api-co-id', content=body, headers={'X-Webhook-Signature': self.sign(body)}).status_code, 200)
        self.assertEqual(self.sent, [])

    def test_budget_and_cooldown_restart(self):
        config, approval = self.pilot()
        body = self.event(); self.queue.ingest(body, self.sign(body))
        adapter = self.make_adapter(config, approval)
        self.assertTrue(bounded_process(self.queue, adapter))
        body = self.event('katalog').replace(b'offline-1', b'offline-2')
        self.queue.ingest(body, self.sign(body))
        self.assertFalse(bounded_process(LocalQueue(self.path, config), adapter))
        with self.queue.connect() as db:
            db.execute('UPDATE api_co_id_pilot_budget SET attempts=10,last_at=0')
        self.assertFalse(bounded_process(self.queue, adapter))
        self.assertEqual(len(self.sent), 1)

    def test_stop_persists(self):
        config, approval = self.pilot()
        body = self.event('STOP'); self.queue.ingest(body, self.sign(body))
        adapter = self.make_adapter(config, approval)
        self.assertTrue(bounded_process(self.queue, adapter))
        body = self.event().replace(b'offline-1', b'offline-2'); self.queue.ingest(body, self.sign(body))
        self.assertFalse(bounded_process(LocalQueue(self.path, config), adapter))
        self.assertEqual(self.sent, [])

    def test_stale_queue_not_sent(self):
        body = self.event(); self.queue.ingest(body, self.sign(body))
        with self.queue.connect() as db:
            db.execute('UPDATE api_co_id_queue SET created=?', (time.time()-3600,))
        self.assertFalse(self.queue.process_one(self.adapter))
        self.assertEqual(self.sent, [])

    def test_existing_key_is_not_replaced(self):
        from cryptography.fernet import Fernet
        from pydantic import SecretStr
        with self.assertRaises(ProviderProblem):
            LocalQueue(self.path, self.config.model_copy(update={'api_co_id_queue_key': SecretStr(Fernet.generate_key().decode())}))
        # Original configuration remains usable; no reset or replacement.
        self.assertIsInstance(LocalQueue(self.path, self.config), LocalQueue)

    def test_real_loopback_ingress_smoke_and_shutdown(self):
        import threading
        import socket
        import uvicorn
        # Only loopback sockets; no vendor transport constructed.
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_ingress(self.config, self.queue), log_level='critical', access_log=False, lifespan='off'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.02)
            self.assertTrue(server.started)
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False) as client:
                for path in ('/docs', '/admin', '/orders', '/health', '/'):
                    self.assertEqual(client.get(path).status_code, 404)
                body = self.event()
                self.assertEqual(client.post('/webhooks/api-co-id', content=body, headers={'X-Webhook-Signature': self.sign(body)}).status_code, 200)
                self.assertEqual(client.post('/webhooks/api-co-id', content=body).status_code, 403)
        finally:
            server.should_exit = True
            thread.join(5)
            listener.close()
        self.assertFalse(thread.is_alive())


