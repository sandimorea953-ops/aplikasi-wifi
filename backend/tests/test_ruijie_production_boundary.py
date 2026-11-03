from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import text

from app.core.approver_identity import AdminPrincipal, authenticated_admin_principal, require_ruijie_approver
from app.core.config import Settings
from app.integrations.ruijie_open_api.client import RuijieApiError, RuijieTokenManager
from app.integrations.ruijie_open_api.http_transport import ReadOnlyHttpTransport, AuthenticationHttpTransport
from app.integrations.ruijie_open_api.read_only_client import RuijieReadOnlyHttpClient
from app.integrations.ruijie_open_api.read_only_policy import LiveReadOnlyAuthorization
from app.integrations.ruijie_open_api.offline_gate import AppendOnlyAudit, OfflineAuthority, GateDenied, smoke_plan, execute_offline_gate
from app.integrations.ruijie_open_api.shared_offline import SharedOfflineCoordinator
import test_orders


class RuntimeBoundaryTests(unittest.TestCase):
    def test_manually_constructed_legacy_live_capability_cannot_open_any_transport(self):
        config = Settings.model_construct(ruijie_open_api_transport_mode='LIVE', ruijie_open_api_readonly_enabled=True,
            ruijie_open_api_approval_reference='fixture', ruijie_open_api_expected_tenant_id='fixture-tenant',
            ruijie_open_api_app_id=SecretStr('fixture-app'), ruijie_open_api_secret=SecretStr('fixture-secret'),
            ruijie_open_api_bootstrap_marker=SecretStr('fixture-marker'))
        permit = LiveReadOnlyAuthorization('fixture', 'fixture-tenant', 8141116,
            datetime.now(timezone.utc)+timedelta(minutes=5), True, True, frozenset({'tenant_identity'}))
        with patch('httpx.HTTPTransport') as live, patch.object(RuijieTokenManager, 'get') as token:
            for constructor in (ReadOnlyHttpTransport, AuthenticationHttpTransport, RuijieReadOnlyHttpClient):
                with self.assertRaises(RuijieApiError):
                    constructor(config, permit)
            token.assert_not_called()
            live.assert_not_called()

    def test_read_identity_is_not_approver_and_forged_roles_are_denied(self):
        principal = authenticated_admin_principal('administrator')
        self.assertEqual(principal.permissions, frozenset({'admin:read'}))
        self.assertFalse(principal.individual_identity_verified)
        for claimed in (None, principal, AdminPrincipal('claimed', 'claimed', frozenset({'ruijie:approve'}), True)):
            with self.assertRaises(HTTPException):
                require_ruijie_approver(claimed)
        with self.assertRaises(HTTPException):
            authenticated_admin_principal('claimed')

    def test_missing_shared_coordination_cannot_activate_live(self):
        with patch('httpx.HTTPTransport') as live:
            with self.assertRaises(RuijieApiError):
                RuijieReadOnlyHttpClient(Settings.model_construct(ruijie_open_api_transport_mode='LIVE'))
            live.assert_not_called()


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'PostgreSQL test URL not configured')
class PostgreSQLBoundaryTests(unittest.TestCase):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')
    def make_client(self):
        return None

    def setUp(self):
        test_orders.OrderTests.setUp(self)
        self.config = Settings.model_construct(environment='test', ruijie_open_api_transport_mode='MOCK')
        self.authority = OfflineAuthority(self.config, AppendOnlyAudit(Path(self.temp.name)/'audit.log'))
        self.plan = smoke_plan()
        self.permit = self.authority.issue_fixture(self.plan)
        self.store = SharedOfflineCoordinator(self.config, self.engine)
        self.store.register_fixture(self.permit)

    def count(self, action):
        with self.engine.connect() as c:
            return c.scalar(text('SELECT count(*) FROM ruijie_offline_security_audit WHERE action=:a'), dict(a=action))

    def test_parallel_connections_only_one_consumption(self):
        barrier = Barrier(4)
        def run(_):
            worker = SharedOfflineCoordinator(self.config, self.engine)
            barrier.wait()
            try:
                worker.consume(self.permit, self.plan, uuid4())
                return True
            except GateDenied:
                return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(run, range(4))), 1)
        self.assertEqual(self.count('CONSUME'), 1)

    def test_shared_rate_reservation_allows_only_one_permit(self):
        other = self.authority.issue_fixture(self.plan)
        self.store.register_fixture(other)
        barrier = Barrier(2)
        def run(permit):
            barrier.wait()
            try:
                SharedOfflineCoordinator(self.config, self.engine).consume(permit, self.plan, uuid4())
                return True
            except GateDenied:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(run, [self.permit, other])), 1)
        self.assertEqual(self.count('CONSUME'), 1)

    def test_revocation_serializes_with_consumption_and_blocks_later_attempts(self):
        barrier = Barrier(2)
        def consume():
            barrier.wait()
            try:self.store.consume(self.permit, self.plan, uuid4())
            except GateDenied:pass
        def revoke():
            barrier.wait()
            SharedOfflineCoordinator(self.config, self.engine).revoke(self.permit)
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(consume), pool.submit(revoke)]
            for task in tasks:task.result()
        with self.assertRaises(GateDenied):self.store.attempt(self.permit, self.plan, uuid4())
        self.assertEqual(self.count('REVOKE'), 1)

    def test_audit_failure_rolls_back_consumption_and_rate_reservation(self):
        with patch.object(self.store, '_audit', side_effect=RuntimeError('private detail')):
            with self.assertRaises(GateDenied):self.store.consume(self.permit, self.plan, uuid4())
        with self.engine.connect() as c:
            self.assertFalse(c.scalar(text('SELECT consumed FROM ruijie_offline_permits')))
            self.assertEqual(c.scalar(text('SELECT reserved FROM ruijie_offline_scope_budget')), 0)
        self.store.consume(self.permit, self.plan, uuid4())

    def test_shared_cooldown_blocks_before_token(self):
        self.store.cooldown(self.permit, 60)
        with patch.object(RuijieTokenManager, 'get') as token:
            with self.assertRaises(GateDenied):
                execute_offline_gate(self.config, self.authority, self.permit, self.plan, shared=self.store)
            token.assert_not_called()

    def test_shared_missing_storage_fails_closed_before_token(self):
        with patch.object(self.engine, 'begin', side_effect=RuntimeError('storage unavailable')):
            with patch.object(RuijieTokenManager, 'get') as token:
                with self.assertRaises(GateDenied):
                    execute_offline_gate(self.config, self.authority, self.permit, self.plan, shared=self.store)
                token.assert_not_called()

    def test_rehearsal_uses_shared_audit_and_masks_output(self):
        with patch('httpx.HTTPTransport') as live, patch('socket.socket.connect', side_effect=AssertionError('No Ruijie')):
            # PostgreSQL's driver uses its own local transport; reuse pooled connection.
            result = execute_offline_gate(self.config, self.authority, self.permit, self.plan, shared=self.store)
            live.assert_not_called()
        self.assertEqual(result.status, 'PASS')
        self.assertEqual(result.network_requests, 0)
        self.assertEqual(self.count('ATTEMPT'), 7)

    def test_audit_update_delete_and_truncate_are_blocked(self):
        for statement in ('UPDATE ruijie_offline_security_audit SET outcome=\'DENY\'',
                'DELETE FROM ruijie_offline_security_audit', 'TRUNCATE ruijie_offline_security_audit'):
            with self.assertRaises(Exception):
                with self.engine.begin() as c:c.execute(text(statement))
        self.assertEqual(self.count('REGISTER'), 1)
