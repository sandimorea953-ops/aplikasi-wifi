"""Approval, ownership, crash/replay and unchanged accounting; no external I/O."""
import os
import uuid
from datetime import timedelta
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from app.db.models import BotOutbox
from app.services import bot
import test_session_recovery as fixtures


class MacRequestsTests(fixtures.RecoveryTests):
    def make_client(self):
        client = super().make_client()
        from app.api.session_recovery import get_recovery_adapter
        admin = next(r.app for r in client.app.routes if getattr(r, 'path', None) == '/admin')
        admin.dependency_overrides[get_recovery_adapter] = lambda: self.recovery_adapter
        return client
    # Reuse fixtures only: inherited recovery regression is run in its own module.
    def request(self, key='request-one', reason='MAC_STILL_BOUND'):
        return self.client.post(self.endpoint('/vouchers/' + self.voucher_id + '/mac-requests'),
            headers=self.headers_bot(), json={'request_key': key, 'reason': reason})

    def decide(self, identifier, action='APPROVED', note='Reviewed ownership and offline session'):
        return self.client.post('/admin/mac-requests/' + identifier + '/decision',
            auth=('recovery-admin', self.password),
            headers={'X-Simulator-Key': self.config.bot_simulator_key.get_secret_value()},
            json={'decision': action, 'note': note, 'confirmed': True})

    def test_mac_offline_approval_replay_preserves_accounting(self):
        before = self.seed('BOUND_OFFLINE'); immutable = self.immutable_rows()
        request = self.request(); self.assertEqual(request.status_code, 200, request.text)
        identifier = request.json()['id']
        for _ in range(2):
            result = self.decide(identifier); self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()['status'], 'MOCK_COMPLETED')
        after = self.inspect()['snapshot']
        self.assertIsNone(after['bound_mac']); self.assertEqual(self.recovery_adapter.unbinds, 1)
        for field in ('quota_total_bytes', 'quota_used_bytes', 'expires_at', 'activated_at', 'package_code'):
            self.assertEqual(before[field], after[field])
        self.assertEqual(immutable, self.immutable_rows())
        with self.factory() as session:
            rows = session.scalars(select(BotOutbox).where(BotOutbox.kind.in_(['MAC_REQUEST', 'MAC_DECISION']))).all()
            self.assertEqual(len(rows), 2)
            self.assertTrue(all('MAC_STILL_BOUND' not in row.body_ciphertext for row in rows))
            self.assertEqual(sum('MAC_STILL_BOUND' in bot.decrypt(self.config, row.body_ciphertext) for row in rows), 1)

    def test_mac_concurrent_submission_conflict_and_rejection(self):
        self.seed('BOUND_OFFLINE')
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: self.request(), range(4)))
        self.assertTrue(all(r.status_code == 200 for r in responses))
        self.assertEqual(len({r.json()['id'] for r in responses}), 1)
        self.assertEqual(self.request(reason='CHANGE_DEVICE').status_code, 409)
        identifier = responses[0].json()['id']
        self.assertEqual(self.decide(identifier, 'REJECTED').json()['status'], 'REJECTED')
        self.assertEqual(self.decide(identifier).status_code, 409)
        self.assertEqual(self.recovery_adapter.unbinds, 0)

    def test_mac_active_unknown_and_stale_never_auto_kick(self):
        self.seed('ACTIVE_TRAFFIC')
        identifier = self.request().json()['id']
        result = self.decide(identifier)
        self.assertEqual(result.json()['status'], 'MANUAL_ACTION_REQUIRED')
        self.assertEqual((self.recovery_adapter.kicks, self.recovery_adapter.unbinds), (0, 0))

    def test_mac_missing_snapshot_remains_manual_after_restart(self):
        identifier = self.request().json()['id']
        self.assertEqual(self.decide(identifier).json()['status'], 'MANUAL_ACTION_REQUIRED')
        listing = self.client.get('/admin/mac-requests', auth=('recovery-admin', self.password))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()['items'][0]['status'], 'MANUAL_ACTION_REQUIRED')

    def test_mac_wrong_owner_and_admin_confirmation(self):
        snap = self.seed('BOUND_OFFLINE'); identifier = self.request().json()['id']
        self.assertEqual(self.client.get('/admin/mac-requests').status_code, 401)
        result = self.client.post('/admin/mac-requests/' + identifier + '/decision',
            auth=('recovery-admin', self.password), json={'decision': 'APPROVED', 'note': 'Reviewed offline state', 'confirmed': True})
        self.assertEqual(result.status_code, 403)
        # A customer can select their own recovery idempotency keys. They must
        # not be able to forge a successful admin receipt using a public UUID.
        with patch('app.services.session_recovery.clock', return_value=fixtures.recovery.clock()-timedelta(seconds=61)):
            spoof = self.call('kick-offline', self.action_payload(snap, 'mac-' + uuid.UUID(identifier).hex))
        self.assertEqual(spoof.status_code, 200)
        self.assertEqual(spoof.json()['result'], 'ALREADY_OFFLINE')
        result = self.decide(identifier)
        self.assertEqual(result.json()['status'], 'MOCK_COMPLETED')
        self.assertIsNone(self.inspect()['snapshot']['bound_mac'])
        self.assertEqual(self.recovery_adapter.unbinds, 1)
        self.new_session(); self.assertEqual(self.request().status_code, 404)
        self.assertEqual(self.client.get(self.endpoint('/mac-requests'), headers=self.headers_bot()).json()['items'], [])


# Avoid running inherited tests twice in this additional fixture subclass.
for _name in list(dir(fixtures.RecoveryTests)):
    if _name.startswith('test_') and not _name.startswith('test_mac_'):
        setattr(MacRequestsTests, _name, None)


class PostgresMacRequestsTests(MacRequestsTests):
    postgres_url = os.environ.get('BICONNECT_TEST_POSTGRES_URL')

    @classmethod
    def setUpClass(cls):
        if not cls.postgres_url:
            import unittest
            raise unittest.SkipTest('PostgreSQL test database not configured')
        super().setUpClass()
