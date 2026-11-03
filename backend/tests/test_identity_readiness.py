from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
import secrets
import unittest
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
import httpx
from pydantic import SecretStr
from sqlalchemy import text

from app.core.admin_auth import hash_admin_password
from app.core.individual_identity import IndividualIdentity, digest
from app.integrations.ruijie_open_api.client import RuijieTokenManager
from app.integrations.ruijie_open_api.fake_token_cache import FakeAccessToken, FakeSharedTokenCache
from app.integrations.ruijie_open_api.offline_gate import GateDenied, execute_offline_gate
from app.integrations.ruijie_open_api.operational_offline import FencedMockRefresh, grant_test_executor
import test_ruijie_production_boundary as boundary


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'PostgreSQL test URL not configured')
class IdentityReadinessTests(unittest.TestCase):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')
    def make_client(self):return None
    @classmethod
    def setUpClass(cls):
        cls.password = SecretStr(secrets.token_urlsafe(32))
        cls.encoded = hash_admin_password(cls.password.get_secret_value())

    def setUp(self):
        boundary.PostgreSQLBoundaryTests.setUp(self)
        self.identity = IndividualIdentity(self.config, self.engine)
        self.users, self.sessions = {}, {}
        for role in ('operator','approver','executor'):
            key = str(uuid4())
            with self.engine.begin() as c:
                c.execute(text('INSERT INTO ruijie_individuals(id,username,password_hash,role,tenant,network) VALUES (:i,:u,:p,:r,\'fixture-tenant\',8141116)'),
                    dict(i=key, u=key, p=self.encoded, r=role))
            self.users[role] = key
            self.sessions[role] = self.identity.login(key, self.password)

    def approved(self):
        key = self.identity.request(self.sessions['operator'], self.plan)
        self.identity.approve(self.sessions['approver'], key, self.plan)
        return key

    def assert_no_token(self, context):
        calls = []
        with patch.object(RuijieTokenManager, 'get') as token, patch('httpx.HTTPTransport') as live:
            with self.assertRaises(GateDenied):
                execute_offline_gate(self.config, self.authority, self.permit, self.plan,
                    identity=context, shared=self.store, wire=httpx.MockTransport(lambda r:calls.append(r)))
            token.assert_not_called();live.assert_not_called()
        self.assertEqual(calls, [])

    def test_individual_login_roles_and_secret_storage(self):
        for role in self.sessions:
            self.assertEqual(self.identity.whoami(self.sessions[role])['role'], role)
        with self.assertRaises(GateDenied):self.identity.login(self.users['operator'], SecretStr(secrets.token_urlsafe(32)))
        with self.engine.connect() as c:
            raw = str(c.execute(text('SELECT * FROM ruijie_identity_audit')).all())
            self.assertNotIn(self.password.get_secret_value(), raw)
            for token in self.sessions.values():self.assertNotIn(token.get_secret_value(), raw)

    def test_server_role_cannot_be_escalated_by_modified_whoami(self):
        claimed = self.identity.whoami(self.sessions['operator']);claimed['role'] = 'approver'
        key = self.identity.request(self.sessions['operator'], self.plan)
        with self.assertRaises(GateDenied):self.identity.approve(self.sessions['operator'], key, self.plan)
        self.assert_no_token(self.identity.context(key, self.sessions['executor']))

    def test_forged_and_shared_basic_identity_denied(self):
        key = self.approved()
        for claimed in (SecretStr('administrator'), SecretStr(secrets.token_urlsafe(48)), {'role':'executor'}):
            self.assert_no_token(self.identity.context(key, claimed))

    def test_self_approval_denied_even_if_server_role_changes(self):
        key = self.identity.request(self.sessions['operator'], self.plan)
        with self.engine.begin() as c:c.execute(text("UPDATE ruijie_individuals SET role='approver' WHERE id=:i"), {'i': self.users['operator']})
        with self.assertRaises(GateDenied):self.identity.approve(self.sessions['operator'], key, self.plan)
        self.assert_no_token(self.identity.context(key, self.sessions['executor']))

    def test_role_revocation_immediately_blocks_existing_approval(self):
        key = self.approved()
        self.identity.revoke_identity(self.sessions['approver'], self.users['operator'])
        self.assert_no_token(self.identity.context(key, self.sessions['executor']))

    def test_approver_permission_revoked(self):
        key = self.approved()
        with self.engine.begin() as c:c.execute(text("UPDATE ruijie_individuals SET role='operator',auth_epoch=auth_epoch+1 WHERE id=:i"), {'i': self.users['approver']})
        self.assert_no_token(self.identity.context(key, self.sessions['executor']))

    def test_expired_authentication_and_logout(self):
        key = self.approved()
        self.identity.logout(self.sessions['executor'])
        self.assert_no_token(self.identity.context(key, self.sessions['executor']))
        with self.engine.begin() as c:c.execute(text("UPDATE ruijie_identity_sessions SET expires_at=clock_timestamp()-interval '1 second'"))
        with self.assertRaises(GateDenied):self.identity.whoami(self.sessions['operator'])

    def test_cross_tenant_network_denied_before_token(self):
        key = self.approved()
        for field, value in (('tenant','other-tenant'), ('network',1)):
            with self.engine.begin() as c:c.execute(text(f'UPDATE ruijie_individuals SET {field}=:v WHERE id=:i'), dict(v=value, i=self.users['executor']))
            self.assert_no_token(self.identity.context(key, self.sessions['executor']))

    def test_identity_audit_failure_rolls_back_approval_consumption(self):
        key = self.approved()
        with patch.object(self.identity, 'audit', side_effect=RuntimeError('audit unavailable')):
            self.assert_no_token(self.identity.context(key, self.sessions['executor']))
        with self.engine.connect() as c:self.assertFalse(c.scalar(text('SELECT consumed FROM ruijie_identity_approvals WHERE id=:i'), {'i': key}))

    def test_identity_context_consumption_single_use_under_concurrency(self):
        key = self.approved()
        def run(_):
            try:
                self.identity.context(key, self.sessions['executor']).consume(self.plan, uuid4())
                return True
            except GateDenied:return False
        with ThreadPoolExecutor(max_workers=3) as pool:self.assertEqual(sum(pool.map(run, range(3))), 1)

    def test_integrated_identity_gate_success_and_replay_denied(self):
        key = self.approved();context = self.identity.context(key, self.sessions['executor'])
        with patch('httpx.HTTPTransport') as live:
            report = execute_offline_gate(self.config, self.authority, self.permit, self.plan, shared=self.store, identity=context)
            live.assert_not_called()
        self.assertEqual(report.status, 'PASS');self.assertEqual(report.network_requests, 0)
        self.assert_no_token(context)

    def test_identity_database_unavailable_and_production_disabled(self):
        key = self.approved()
        with patch.object(self.engine, 'begin', side_effect=RuntimeError('unavailable')):
            self.assert_no_token(self.identity.context(key, self.sessions['executor']))
        with self.assertRaises(GateDenied):IndividualIdentity(self.config.model_copy(update={'environment':'production'}), self.engine)

    def test_reproducible_executor_recipe_denies_identity_and_historical_audit_access(self):
        with self.engine.connect() as c:
            transaction = c.begin()
            try:
                role = 'test_ruijie_' + uuid4().hex
                schema = c.scalar(text('SELECT current_schema()'))
                c.exec_driver_sql(f'CREATE ROLE "{role}" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT')
                grant_test_executor(c, self.config, schema, role)
                c.exec_driver_sql(f'SET LOCAL ROLE "{role}"')
                for sql in ('SELECT password_hash FROM ruijie_individuals', 'SELECT digest FROM ruijie_identity_sessions',
                        'DELETE FROM ruijie_identity_audit', 'UPDATE ruijie_offline_security_audit SET outcome=\'DENY\''):
                    with self.assertRaises(Exception):
                        with c.begin_nested():c.exec_driver_sql(sql)
            finally:transaction.rollback()

    def cache(self):
        return FakeSharedTokenCache(self.store, SecretStr(Fernet.generate_key().decode()))

    def test_fake_cache_refresh_concurrent_atomic_publication_and_no_plaintext(self):
        self.store.consume(self.permit, self.plan, uuid4())
        cache = self.cache();self.assertIsNone(cache.get(self.permit))
        def refresh(_):
            owner = uuid4()
            try:
                fence = FencedMockRefresh(self.store).acquire(self.permit, owner)
                cache.publish(self.permit, owner, fence, FakeAccessToken.generate())
                return True
            except GateDenied:return False
        with ThreadPoolExecutor(max_workers=4) as pool:self.assertEqual(sum(pool.map(refresh, range(4))), 1)
        token = cache.get(self.permit)
        with self.engine.connect() as c:
            self.assertNotIn(token.value.get_secret_value(), c.scalar(text('SELECT ciphertext FROM ruijie_offline_token_cache')))
            self.assertNotIn(token.value.get_secret_value(), str(c.execute(text('SELECT * FROM ruijie_offline_security_audit')).all()))

    def test_fake_cache_stale_owner_cannot_overwrite_takeover(self):
        self.store.consume(self.permit, self.plan, uuid4());cache = self.cache()
        owner = uuid4();old = FencedMockRefresh(self.store).acquire(self.permit, owner)
        # Deterministic expired fixture; actual elapsed recovery is tested in operational suite.
        with self.engine.begin() as c:c.execute(text("UPDATE ruijie_offline_refresh_lease SET lease_until=clock_timestamp()-interval '1 second'"))
        current = uuid4();new = FencedMockRefresh(self.store).acquire(self.permit, current)
        value = FakeAccessToken.generate();cache.publish(self.permit, current, new, value)
        with self.assertRaises(GateDenied):cache.publish(self.permit, owner, old, FakeAccessToken.generate())
        self.assertEqual(cache.get(self.permit).value, value.value)

    def test_fake_cache_missing_key_and_audit_failure_are_closed(self):
        with self.assertRaises(GateDenied):FakeSharedTokenCache(self.store, None)
        self.store.consume(self.permit, self.plan, uuid4());cache = self.cache()
        owner = uuid4();fence = FencedMockRefresh(self.store).acquire(self.permit, owner)
        with patch.object(self.store, '_audit', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(GateDenied):cache.publish(self.permit, owner, fence, FakeAccessToken.generate())
        self.assertIsNone(cache.get(self.permit))
