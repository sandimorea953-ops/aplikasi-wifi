from contextlib import contextmanager
from datetime import timedelta
import multiprocessing
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.integrations.ruijie_open_api.client import RuijieTokenManager, RuijieOpenApiClient, RuijieApiError
from app.integrations.ruijie_open_api.offline_gate import GateDenied, execute_offline_gate
from app.integrations.ruijie_open_api.operational_offline import FencedMockRefresh, grant_test_executor, verify_audit_integrity
from app.integrations.ruijie_open_api.read_only_client import NetworkFixtureTransport
from app.integrations.ruijie_open_api.shared_offline import SharedOfflineCoordinator
import test_ruijie_production_boundary as boundary


def process_worker(url, schema, permit, pipe, command):
    """Spawn child owns its connection; no credentials in CLI args/log output."""
    engine = None
    try:
        engine = create_engine(url, hide_parameters=True, connect_args={'options': '-csearch_path=' + schema})
        config = Settings.model_construct(environment='test', ruijie_open_api_transport_mode='MOCK')
        store = SharedOfflineCoordinator(config, engine)
        if command == 'consume':
            store.consume(permit, permit.plan, uuid4())
            pipe.send('ALLOW')
        else:
            owner = uuid4()
            fence = FencedMockRefresh(store).acquire(permit, owner, ttl_seconds=1)
            pipe.send((str(owner), fence))
            # Simulate process death after committed lease, without cleanup/release.
            os._exit(0)
    except Exception:
        pipe.send('DENY')
    finally:
        if engine is not None:engine.dispose()
        pipe.close()


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'PostgreSQL test URL not configured')
class PostgreSQLOperationalTests(unittest.TestCase):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')
    def make_client(self):return None
    def setUp(self):
        boundary.PostgreSQLBoundaryTests.setUp(self)

    def consume(self):
        self.store.consume(self.permit, self.plan, uuid4())

    def test_hash_chain_and_integrity_verification(self):
        self.consume()
        self.store.attempt(self.permit, self.plan, uuid4())
        self.assertEqual(verify_audit_integrity(self.engine), {'verified_events': 3, 'legacy_unverified_events': 0})

    def test_privileged_tampering_detected_without_claiming_owner_resistance(self):
        with self.engine.begin() as c:
            c.execute(text('ALTER TABLE ruijie_offline_security_audit DISABLE TRIGGER ruijie_offline_audit_immutable'))
            c.execute(text("UPDATE ruijie_offline_security_audit SET entry_hash=repeat('a',64)"))
            c.execute(text('ALTER TABLE ruijie_offline_security_audit ENABLE TRIGGER ruijie_offline_audit_immutable'))
        with self.assertRaises(GateDenied):verify_audit_integrity(self.engine)
        with patch.object(RuijieTokenManager, 'get') as token:
            with self.assertRaises(GateDenied):
                execute_offline_gate(self.config, self.authority, self.permit, self.plan, shared=self.store)
            token.assert_not_called()

    def test_executor_role_is_not_owner_and_cannot_mutate_audit(self):
        with self.engine.connect() as c:
            tx = c.begin()
            try:
                schema = c.scalar(text('SELECT current_schema()'))
                role = 'test_ruijie_' + uuid4().hex
                c.exec_driver_sql(f'CREATE ROLE "{role}" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT')
                grant_test_executor(c, self.config, schema, role)
                c.exec_driver_sql(f'SET LOCAL ROLE "{role}"')
                self.assertEqual(c.scalar(text('SELECT count(*) FROM ruijie_offline_security_audit')), 1)
                for sql in ("UPDATE ruijie_offline_security_audit SET outcome='DENY'",
                        'DELETE FROM ruijie_offline_security_audit', 'TRUNCATE ruijie_offline_security_audit',
                        'ALTER TABLE ruijie_offline_security_audit DISABLE TRIGGER ALL',
                        "UPDATE ruijie_offline_permits SET approver='fixture-admin'",
                        'UPDATE ruijie_offline_permits SET revoked=false'):
                    with self.assertRaises(Exception):
                        with c.begin_nested():c.exec_driver_sql(sql)
                # Column-restricted append succeeds and trigger generates the hash.
                self.store._audit(c, self.permit.permit_id, 'ATTEMPT')
                self.assertEqual(c.scalar(text('SELECT count(*) FROM ruijie_offline_security_audit')), 2)
            finally:
                # Role and privileges were created in this transaction: no cluster role survives.
                tx.rollback()

    def test_refresh_contention_one_owner_and_stale_fence_denied(self):
        from concurrent.futures import ThreadPoolExecutor
        self.consume()
        owners = [uuid4() for _ in range(4)]
        def run(owner):
            try:return (owner, FencedMockRefresh(self.store).acquire(self.permit, owner))
            except GateDenied:return None
        with ThreadPoolExecutor(max_workers=4) as pool:
            won = [r for r in pool.map(run, owners) if r]
        self.assertEqual(len(won), 1)
        owner, fence = won[0]
        with self.assertRaises(GateDenied):FencedMockRefresh(self.store).complete(self.permit, uuid4(), fence)
        self.assertEqual(FencedMockRefresh(self.store).complete(self.permit, owner, fence), 1)
        with self.assertRaises(GateDenied):FencedMockRefresh(self.store).complete(self.permit, owner, fence)
        with self.assertRaises(GateDenied):FencedMockRefresh(self.store).acquire(self.permit, uuid4())

    def _child(self, command):
        with self.engine.connect() as c:schema = c.scalar(text('SELECT current_schema()'))
        context = multiprocessing.get_context('spawn')
        parent, child = context.Pipe(duplex=False)
        proc = context.Process(target=process_worker,
            args=(self.engine.url.render_as_string(hide_password=False), schema, self.permit, child, command))
        proc.start()
        child.close()
        self.addCleanup(lambda: proc.kill() if proc.is_alive() else None)
        return proc, parent

    def test_separate_process_consumption_and_restart_replay(self):
        children = [self._child('consume') for _ in range(2)]
        outcomes = []
        for proc, pipe in children:
            self.assertTrue(pipe.poll(20), 'Child did not complete')
            outcomes.append(pipe.recv());pipe.close();proc.join(10)
            self.assertFalse(proc.is_alive())
        self.assertEqual(sorted(outcomes), ['ALLOW', 'DENY'])
        # New coordinator instance simulates restart; consumed state cannot be replayed.
        with self.assertRaises(GateDenied):SharedOfflineCoordinator(self.config, self.engine).consume(self.permit, self.plan, uuid4())

    def test_process_death_lease_expiration_and_recovery(self):
        from uuid import UUID
        self.consume()
        proc, pipe = self._child('lease_crash')
        self.assertTrue(pipe.poll(20))
        old_owner, old_fence = pipe.recv();pipe.close();proc.join(10)
        self.assertEqual(proc.exitcode, 0)
        time.sleep(1.1)  # Actual DB lease expires; no manual clock/row rewrite.
        new_owner = uuid4()
        fence = FencedMockRefresh(self.store).acquire(self.permit, new_owner)
        self.assertGreater(fence, old_fence)
        with self.assertRaises(GateDenied):FencedMockRefresh(self.store).complete(self.permit, UUID(old_owner), old_fence)
        self.assertEqual(FencedMockRefresh(self.store).complete(self.permit, new_owner, fence), 1)

    def test_connection_lost_inside_transaction_rolls_back(self):
        original = self.store._audit
        def disconnect(c, *args, **kwargs):
            original(c, *args, **kwargs)
            c.exec_driver_sql('SELECT pg_terminate_backend(pg_backend_pid())')
        with patch.object(self.store, '_audit', side_effect=disconnect):
            with self.assertRaises(GateDenied):self.consume()
        with self.engine.connect() as c:
            self.assertFalse(c.scalar(text('SELECT consumed FROM ruijie_offline_permits')))
            self.assertEqual(c.scalar(text('SELECT reserved FROM ruijie_offline_scope_budget')), 0)

    def test_ambiguous_commit_denies_without_automatic_replay(self):
        original = self.engine.begin
        @contextmanager
        def lost_ack():
            with original() as c:yield c
            raise ConnectionError('commit acknowledgment unavailable')
        with patch.object(self.engine, 'begin', side_effect=lost_ack), patch.object(RuijieTokenManager, 'get') as token:
            with self.assertRaises(GateDenied):
                execute_offline_gate(self.config, self.authority, self.permit, self.plan, shared=self.store)
            token.assert_not_called()
        with self.engine.connect() as c:self.assertTrue(c.scalar(text('SELECT consumed FROM ruijie_offline_permits')))
        with self.assertRaises(GateDenied):self.consume()

    def test_vendor_429_persists_shared_cooldown(self):
        fixture = NetworkFixtureTransport()
        def handle(request):
            if request.url.path.endswith('/maint/devices'):
                return httpx.Response(429, headers={'Retry-After': '60'})
            return fixture.handle(request)
        result = execute_offline_gate(self.config, self.authority, self.permit, self.plan,
            shared=self.store, wire=httpx.MockTransport(handle))
        self.assertEqual(result.status, 'BLOCKED')
        with self.engine.connect() as c:
            self.assertTrue(c.scalar(text('SELECT cooldown_until>clock_timestamp() FROM ruijie_offline_scope_budget')))
        with self.assertRaises(GateDenied):self.store.attempt(self.permit, self.plan, uuid4())

    def test_refresh_audit_failure_rolls_back_lease(self):
        self.consume()
        with patch.object(self.store, '_audit', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(GateDenied):FencedMockRefresh(self.store).acquire(self.permit, uuid4())
        with self.engine.connect() as c:self.assertEqual(c.scalar(text('SELECT count(*) FROM ruijie_offline_refresh_lease')), 0)

    def test_uncertain_token_post_is_not_retried(self):
        for status in ('timeout', 'server-error'):
            calls = []
            def handle(request):
                calls.append(request.url.path)
                if status == 'timeout':raise httpx.ReadTimeout('outcome unknown')
                return httpx.Response(500)
            # Each rehearsal uses a fresh local fake permit; no production token exists.
            from app.integrations.ruijie_open_api.preflight import run_mock_preflight
            result = run_mock_preflight(wire=httpx.MockTransport(handle))
            self.assertEqual(result.status, 'BLOCKED')
            self.assertEqual(len(calls), 1)
            calls.clear()
            legacy = RuijieOpenApiClient(httpx.MockTransport(handle))
            manager = RuijieTokenManager(legacy, *(SecretStr('fixture-only-' + x) for x in ('app', 'secret', 'marker')))
            with self.assertRaises(RuijieApiError):manager.get()
            self.assertEqual(len(calls), 1)
