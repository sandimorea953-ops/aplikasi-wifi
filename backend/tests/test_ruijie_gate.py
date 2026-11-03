from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx

from app.core.config import Settings
from app.integrations.ruijie_open_api.client import RuijieApiError
from app.integrations.ruijie_open_api.offline_gate import (
    AppendOnlyAudit, AuditEvent, AuditUnavailable, GateDenied, OfflineAuthority,
    execute_offline_gate, smoke_plan,
)
from app.integrations.ruijie_open_api.read_only_client import NetworkFixtureTransport, RuijieReadOnlyHttpClient


class RuijieGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'audit.log'
        self.config = Settings.model_construct(environment='test', ruijie_open_api_transport_mode='MOCK')
        self.now = datetime.now(timezone.utc)
        self.audit = AppendOnlyAudit(self.path)
        self.authority = OfflineAuthority(self.config, self.audit, clock=lambda: self.now)
        self.plan = smoke_plan()
        self.permit = self.authority.issue_fixture(self.plan)

    def execute(self, **extra):
        return execute_offline_gate(self.config, self.authority, extra.pop('permit', self.permit),
            extra.pop('plan', self.plan), **extra)

    def assert_denied_without_token(self, **extra):
        wire = httpx.MockTransport(lambda r: self.fail('No fake data or auth request allowed'))
        with (patch('app.integrations.ruijie_open_api.client.RuijieTokenManager.get') as token,
                patch('httpx.HTTPTransport') as live):
            with self.assertRaises(RuijieApiError):
                self.execute(wire=wire, **extra)
            token.assert_not_called()
            live.assert_not_called()

    def test_full_plan_denied_before_any_token(self):
        bad = replace(self.plan, operations=self.plan.operations[:-1])
        self.assert_denied_without_token(plan=bad)

    def test_expired_permit(self):
        self.now += timedelta(minutes=11)
        self.assert_denied_without_token()

    def test_revoked_permit(self):
        self.authority.revoke(self.permit)
        self.assert_denied_without_token()
        self.assertEqual(self.audit.read()[-2]['event']['action'], 'REVOKE')

    def test_wrong_tenant_network_host_and_budget(self):
        for fields in ({'tenant': 'other'}, {'network': 1}, {'host': 'evil.invalid'},
                {'max_requests': 0}, {'max_requests': 13}, {'deadline_seconds': 121}):
            with self.subTest(fields=fields):
                bad = replace(self.plan, **fields)
                permit = self.authority.issue_fixture(bad)
                self.assert_denied_without_token(plan=bad, permit=permit)

    def test_wrong_path_and_post_in_last_step_deny_entire_plan(self):
        for fields in ({'path': '/service/api/open/auth/account/getList/8141116'},
                {'path': '/logbizagent/logbiz/api/sta/sta_users', 'method': 'POST'},
                {'method': 'POST'}):
            bad = replace(self.plan, operations=(*self.plan.operations[:-1], replace(self.plan.operations[-1], **fields)))
            permit = self.authority.issue_fixture(bad)
            self.assert_denied_without_token(plan=bad, permit=permit)

    def test_default_deny_missing_or_forged_permit(self):
        self.assert_denied_without_token(permit=None)
        self.assert_denied_without_token(permit=replace(self.permit, token_allowed=False))

    def test_fixture_identity_registry_rejects_unvalidated_approver(self):
        with self.assertRaises(GateDenied):
            self.authority.issue_fixture(approver='claimed-admin')
        with self.assertRaises(GateDenied):
            self.authority.issue_fixture(actor='claimed-operator')

    def test_production_runtime_rejects_fixture_authority_and_permit(self):
        for mode in ('development', 'production'):
            config = self.config.model_copy(update={'environment': mode})
            with self.assertRaises(GateDenied):
                OfflineAuthority(config, self.audit)
            with self.assertRaises(GateDenied):
                execute_offline_gate(config, self.authority, self.permit, self.plan)
        live_config = self.config.model_copy(update={'ruijie_open_api_transport_mode': 'LIVE',
            'ruijie_open_api_readonly_enabled': True})
        with patch('httpx.HTTPTransport') as live:
            with self.assertRaises(RuijieApiError):
                RuijieReadOnlyHttpClient(live_config, self.permit)
            live.assert_not_called()

    def test_audit_failure_denies_before_token(self):
        with patch.object(self.audit, 'append', side_effect=OSError('private credential-like detail')):
            self.assert_denied_without_token()

    def test_audit_tampering_denies_before_token(self):
        self.path.write_text('not a valid ledger\n')
        self.assert_denied_without_token()

    def test_audit_persists_and_only_appends_allowlisted_fields(self):
        before = self.path.read_bytes()
        result = self.execute()
        self.assertEqual(result.status, 'PASS')
        self.assertTrue(self.path.read_bytes().startswith(before))
        rows = AppendOnlyAudit(self.path).read()
        actions = [r['event']['action'] for r in rows]
        self.assertEqual(actions[1:3], ['PLAN', 'TOKEN'])
        self.assertEqual(actions[-1], 'FINISH')
        correlation = {r['event']['correlation_id'] for r in rows[1:]}
        self.assertEqual(len(correlation), 1)
        for row in rows:
            AuditEvent.model_validate(row['event'])
        raw = self.path.read_text()
        for secret in ('access_token', 'password', 'fixture-token', 'localIp', 'userName'):
            self.assertNotIn(secret, raw)

    def test_no_socket_and_unknown_null_preserved(self):
        with (patch('socket.socket.connect', side_effect=AssertionError('No socket')),
                patch('httpx.HTTPTransport', side_effect=AssertionError('No LIVE'))):
            result = self.execute()
        self.assertEqual(result.fake_http_attempts, 7)
        self.assertEqual(result.network_requests, 0)
        self.assertFalse(result.live_authorized or result.live_verified)
        for step in result.steps:
            self.assertIsNone(step.observed_at)
            self.assertEqual(step.device_online_status, 'UNKNOWN')
            self.assertEqual(step.association_status, 'ASSOCIATION_UNVERIFIED')

    def test_bad_response_stops_and_is_audited_without_raw_content(self):
        fixture = NetworkFixtureTransport()
        def handle(request):
            if request.url.path.endswith('/maint/devices'):
                return httpx.Response(200, json={'code': 0, 'deviceList': 'private-invalid-payload'})
            return fixture.handle(request)
        result = self.execute(wire=httpx.MockTransport(handle))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertEqual(self.audit.read()[-1]['event']['outcome'], 'BLOCKED')
        self.assertNotIn('private-invalid-payload', self.path.read_text())

    def test_revocation_after_token_blocks_all_data(self):
        calls = []
        fixture = NetworkFixtureTransport()
        def handle(request):
            calls.append(request.url.path)
            response = fixture.handle(request)
            self.authority.revoke(self.permit)
            return response
        result = self.execute(wire=httpx.MockTransport(handle))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].endswith('/access_token'))

    def test_deadline_stops_before_token(self):
        ticks = iter([0, 121, 121, 121])
        calls = []
        result = self.execute(wire=httpx.MockTransport(lambda r: calls.append(r)), monotonic=lambda: next(ticks, 121))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertEqual(calls, [])

    def test_expiry_after_token_blocks_data(self):
        fixture = NetworkFixtureTransport()
        calls = []
        def handle(request):
            calls.append(request.url.path)
            response = fixture.handle(request)
            self.now += timedelta(minutes=11)
            return response
        result = self.execute(wire=httpx.MockTransport(handle))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertEqual(len(calls), 1)

    def test_retry_budget_caps_all_fake_auth_and_data_attempts(self):
        fixture = NetworkFixtureTransport()
        calls = []
        counts = {}
        def handle(request):
            if request.method == 'POST':
                calls.append((request.url.path, None))
                return fixture.handle(request)
            key = (request.url.path, request.url.params.get('common_type'))
            calls.append(key)
            counts[key] = counts.get(key, 0) + 1
            if counts[key] == 1:
                return httpx.Response(500)
            return fixture.handle(request)
        result = self.execute(wire=httpx.MockTransport(handle))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertLessEqual(len(calls), self.plan.max_requests)
        self.assertEqual(len(calls), 12)

    def test_single_use_permit_under_concurrency(self):
        def run(_):
            try:
                return self.execute().status
            except GateDenied:
                return 'DENY'
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, range(2)))
        self.assertEqual(sorted(results), ['DENY', 'PASS'])

    def test_audit_fsync_failure_denies_before_token(self):
        with patch('os.fsync', side_effect=OSError('disk failure')):
            self.assert_denied_without_token()
