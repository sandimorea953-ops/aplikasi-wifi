import json
import os
import unittest
from unittest.mock import patch

import httpx

from app.integrations.ruijie_open_api.client import RuijieApiError
from app.integrations.ruijie_open_api.preflight import run_mock_preflight
from app.integrations.ruijie_open_api.read_only_client import NetworkFixtureTransport


class RuijiePreflightTests(unittest.TestCase):
    def test_order_and_scope_with_no_socket_or_live_construction(self):
        fixture = NetworkFixtureTransport()
        calls = []
        def handler(request):
            calls.append((request.method, request.url.path, dict(request.url.params)))
            return fixture.handle(request)
        with patch('socket.socket.connect', side_effect=AssertionError('No outbound')),\
                patch('httpx.HTTPTransport', side_effect=AssertionError('No LIVE')):
            result = run_mock_preflight(wire=httpx.MockTransport(handler))
        self.assertEqual(result.status, 'PASS')
        self.assertEqual([s.step for s in result.steps], ['IDENTITY', 'GATEWAY', 'AP', 'SWITCH', 'CURRENT_CLIENTS'])
        self.assertEqual(result.fake_http_attempts, 7)
        self.assertTrue(calls[0][1].endswith('/access_token'))
        self.assertTrue(calls[1][1].endswith('/account/info'))
        self.assertTrue(calls[2][1].endswith('/single/tree'))
        for call in calls[3:6]:
            self.assertEqual(call[0], 'GET')
            self.assertEqual(call[2]['group_id'], '8141116')
            self.assertEqual(call[2]['per_page'], '5')
        self.assertFalse(any('/account/getList/' in p or '/sta_users' in p for _, p, _ in calls))
        self.assertFalse(result.live_authorized or result.live_verified)
        self.assertEqual(result.network_requests, 0)

    def test_environment_cannot_enable_live_or_supply_real_credentials(self):
        with patch.dict(os.environ, {'BICONNECT_RUIJIE_OPEN_API_TRANSPORT_MODE': 'LIVE',
                'BICONNECT_RUIJIE_OPEN_API_SECRET': 'sentinel-environment-secret'}),\
                patch('httpx.HTTPTransport', side_effect=AssertionError('No LIVE')):
            result = run_mock_preflight()
        self.assertEqual(result.source, 'MOCK')
        self.assertNotIn('sentinel-environment-secret', result.model_dump_json())

    def test_reject_non_mock_wire(self):
        with self.assertRaises(RuijieApiError):
            run_mock_preflight(wire=object())

    def test_wrong_identity_stops_before_inventory(self):
        for scenario in ('wrong_tenant', 'wrong_network'):
            fixture = NetworkFixtureTransport(scenario)
            result = run_mock_preflight(wire=httpx.MockTransport(fixture.handle))
            self.assertEqual(result.status, 'BLOCKED')
            self.assertEqual(len(result.steps), 1)
            self.assertFalse(any('/maint/devices' in p or '/current-user' in p for _, p in fixture.calls))

    def test_unknown_null_partial_and_association_preserved(self):
        fixture = NetworkFixtureTransport()
        def handler(request):
            if request.url.path.endswith('/current-user'):
                return httpx.Response(200, json={'code': 0, 'list': [], 'totalCount': 17})
            if request.url.path.endswith('/maint/devices'):
                return httpx.Response(200, json={'code': 0, 'deviceList': []})
            return fixture.handle(request)
        result = run_mock_preflight(wire=httpx.MockTransport(handler))
        self.assertEqual(result.status, 'PASS')
        self.assertIsNone(result.steps[1].pagination.total_count)
        self.assertEqual(result.steps[1].pagination.completeness, 'UNKNOWN')
        self.assertEqual(result.steps[-1].pagination.completeness, 'PARTIAL')
        self.assertIsNone(result.steps[0].fetched_at)
        self.assertIsNotNone(result.steps[-1].fetched_at.tzinfo)
        for step in result.steps:
            self.assertIsNone(step.observed_at)
            self.assertEqual(step.device_online_status, 'UNKNOWN')
            self.assertEqual(step.association_status, 'ASSOCIATION_UNVERIFIED')

    def test_failure_error_bodies_and_raw_payload_not_audited(self):
        fixture = NetworkFixtureTransport()
        def handler(request):
            if request.url.path.endswith('/maint/devices'):
                return httpx.Response(403, json={'password': 'sentinel-raw-provider-secret'})
            return fixture.handle(request)
        result = run_mock_preflight(wire=httpx.MockTransport(handler))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertEqual(len(result.steps), 2)
        self.assertNotIn('sentinel-raw-provider-secret', result.model_dump_json())
        self.assertEqual(result.audit[-1].outcome, 'BLOCKED')

    def test_audit_is_allowlisted_timestamped_and_run_scoped(self):
        result = run_mock_preflight()
        self.assertEqual(len(result.audit), 10)
        self.assertEqual(len({e.event_id for e in result.audit}), 10)
        for event in result.audit:
            self.assertIsNotNone(event.at.tzinfo)
            self.assertEqual(set(json.loads(event.model_dump_json())), {'event_id', 'at', 'step', 'outcome', 'reason'})
        text = result.model_dump_json()
        for forbidden in ('access_token', 'fixture-token', 'password', 'voucherCode', 'localIp', 'userName'):
            self.assertNotIn(forbidden, text)

    def test_malformed_response_aborts_without_following_steps(self):
        result = run_mock_preflight(wire=httpx.MockTransport(lambda r: httpx.Response(200, json={'unexpected': True})))
        self.assertEqual(result.status, 'BLOCKED')
        self.assertEqual(result.fake_http_attempts, 1)
        self.assertEqual(len(result.steps), 1)
