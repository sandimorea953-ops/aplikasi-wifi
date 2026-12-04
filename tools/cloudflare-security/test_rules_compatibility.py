"""Deterministic compatibility and zero-false-positive tests for BiConnect Cloudflare Free rules."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

TOOL_DIR = Path(__file__).resolve().parent
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))

from cf_audit_snapshot import _fetch_security_events, _verify_token  # noqa: E402
from cf_validate_and_apply import DEFAULT_CONFIG, validate_manifest  # noqa: E402
from unittest.mock import patch  # noqa: E402

_TOKEN_RE = re.compile(
    r'\s*(?:(starts_with|lower|and|or|eq|in|contains)\b|"([^"]*)"|([A-Za-z_][A-Za-z0-9_.]*)|([(){},]))'
)


def _tokenize(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(expr):
        if expr[pos].isspace():
            pos += 1
            continue
        match = _TOKEN_RE.match(expr, pos)
        if not match:
            raise ValueError(f"Unsupported token near: {expr[pos:pos + 32]!r}")
        kw, string_val, ident, punct = match.groups()
        if kw is not None:
            tokens.append(("KW", kw))
        elif string_val is not None:
            tokens.append(("STR", string_val))
        elif ident is not None:
            tokens.append(("IDENT", ident))
        elif punct is not None:
            tokens.append(("PUNCT", punct))
        pos = match.end()
    return tokens


class _WirefilterEvaluator:
    """Evaluate the subset of Cloudflare Free wirefilter expressions used by BiConnect."""

    def __init__(self, tokens: list[tuple[str, str]], ctx: dict[str, str]) -> None:
        self.tokens = tokens
        self.ctx = ctx
        self.idx = 0

    def _peek(self) -> tuple[str, str] | None:
        return self.tokens[self.idx] if self.idx < len(self.tokens) else None

    def _consume(self, expected: tuple[str, str] | None = None) -> tuple[str, str]:
        tok = self._peek()
        if tok is None:
            raise ValueError("Unexpected end of expression")
        if expected is not None and tok != expected:
            raise ValueError(f"Expected {expected}, got {tok}")
        self.idx += 1
        return tok

    def evaluate(self) -> bool:
        val = self._parse_or()
        if self.idx != len(self.tokens):
            raise ValueError(f"Trailing tokens at index {self.idx}: {self.tokens[self.idx:]}")
        return bool(val)

    def _parse_or(self) -> bool:
        left = self._parse_and()
        while self._peek() == ("KW", "or"):
            self._consume()
            right = self._parse_and()
            left = left or right
        return left

    def _parse_and(self) -> bool:
        left = self._parse_primary()
        while self._peek() == ("KW", "and"):
            self._consume()
            right = self._parse_primary()
            left = left and right
        return left

    def _parse_primary(self) -> bool:
        tok = self._peek()
        if tok == ("PUNCT", "("):
            self._consume(("PUNCT", "("))
            val = self._parse_or()
            self._consume(("PUNCT", ")"))
            return val
        if tok == ("KW", "starts_with"):
            self._consume(("KW", "starts_with"))
            self._consume(("PUNCT", "("))
            haystack = self._parse_value()
            self._consume(("PUNCT", ","))
            needle = self._parse_value()
            self._consume(("PUNCT", ")"))
            return haystack.startswith(needle)

        left = self._parse_value()
        op_kind, op_val = self._consume()
        if op_kind != "KW" or op_val not in {"eq", "contains", "in"}:
            raise ValueError(f"Unsupported operator: {(op_kind, op_val)}")
        if op_val == "in":
            items = self._parse_set()
            return left in items
        right = self._parse_value()
        if op_val == "eq":
            return left == right
        return right in left

    def _parse_set(self) -> set[str]:
        self._consume(("PUNCT", "{"))
        values: set[str] = set()
        while self._peek() != ("PUNCT", "}"):
            values.add(self._parse_value())
        self._consume(("PUNCT", "}"))
        return values

    def _parse_value(self) -> str:
        tok = self._consume()
        if tok == ("KW", "lower"):
            self._consume(("PUNCT", "("))
            inner = self._parse_value()
            self._consume(("PUNCT", ")"))
            return inner.lower()
        if tok[0] == "STR":
            return tok[1]
        if tok[0] == "IDENT":
            if tok[1] not in self.ctx:
                raise ValueError(f"Unknown wirefilter field: {tok[1]}")
            return self.ctx[tok[1]]
        raise ValueError(f"Unexpected value token: {tok}")


def matches_expression(expr: str, host: str, method: str, path: str) -> bool:
    """Return True if request attributes match the Cloudflare rule expression."""
    ctx = {
        "http.host": host,
        "http.request.method": method.upper(),
        "http.request.uri.path": path,
    }
    return _WirefilterEvaluator(_tokenize(expr), ctx).evaluate()


class CloudflareFreeRulesCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
        cls.waf_rules = cls.config.get("waf_custom_rules", [])
        cls.cache_rules = cls.config.get("cache_rules", [])

    def _matched_waf_rules(self, host: str, method: str, path: str) -> list[str]:
        return [
            rule["name"]
            for rule in self.waf_rules
            if rule.get("enabled", True) and matches_expression(rule["expression"], host, method, path)
        ]

    def _matches_cache_bypass(self, host: str, method: str, path: str) -> bool:
        return any(
            rule.get("enabled", True)
            and rule.get("action") == "set_cache_settings"
            and rule.get("action_parameters", {}).get("cache") is False
            and matches_expression(rule["expression"], host, method, path)
            for rule in self.cache_rules
        )

    def test_manifest_passes_free_plan_constraints(self) -> None:
        self.assertEqual(validate_manifest(self.config), [])
        self.assertEqual(self.config.get("recommended_zone_settings", {}).get("always_use_https"), "on")
        self.assertEqual(len(self.waf_rules), 3)
        self.assertEqual(len(self.cache_rules), 1)
        rl_info = self.config.get("rate_limiting_assessment", {})
        self.assertFalse(rl_info.get("cloudflare_free_rule_applied"))

    def test_zero_false_positives_on_legitimate_api_routes(self) -> None:
        legitimate_api_requests = [
            ("GET", "/health"),
            ("GET", "/packages"),
            ("POST", "/orders"),
            ("GET", "/orders/550e8400-e29b-41d4-a716-446655440000"),
            ("POST", "/payments/orders/550e8400-e29b-41d4-a716-446655440000/qris"),
            ("GET", "/payments/orders/550e8400-e29b-41d4-a716-446655440000/qris"),
            ("POST", "/payments/midtrans/webhook"),
            ("POST", "/api/v1/payments/doku/notify"),
            ("POST", "/api/v1/payments/doku/snap-va/notify"),
            ("POST", "/checkout/notifications"),
            ("POST", "/doku/webhook"),
            ("POST", "/doku/notify"),
            ("POST", "/doku/va/notifications"),
            ("POST", "/doku/checkout/notifications"),
            ("POST", "/doku/qris-snap/notifications"),
            ("POST", "/webhooks/api-co-id/native"),
            ("POST", "/webhooks/api-co-id"),
            ("POST", "/webhook/api-co-id/native"),
            ("GET", "/webhooks/meta"),
            ("POST", "/webhooks/meta"),
            ("POST", "/network-ai/telemetry/report"),
        ]
        for method, path in legitimate_api_requests:
            with self.subTest(method=method, path=path):
                self.assertEqual(self._matched_waf_rules("api.biconnect.click", method, path), [])
                self.assertTrue(self._matches_cache_bypass("api.biconnect.click", method, path))

    def test_zero_false_positives_on_admin_spa_and_api_routes(self) -> None:
        admin_requests = [
            ("GET", "/", False),
            ("GET", "/login", False),
            ("GET", "/assets/index-Dxx7vFFX.js", False),
            ("GET", "/api/admin/me", True),
            ("GET", "/api/admin/settings", True),
            ("GET", "/api/admin/overview", True),
            ("GET", "/api/admin/orders", True),
            ("GET", "/api/admin/payments", True),
            ("GET", "/api/admin/vouchers", True),
            ("GET", "/api/admin/vouchers/v-1/devices", True),
            ("GET", "/api/admin/inventory", True),
            ("GET", "/api/admin/voucher-recovery", True),
            ("GET", "/api/admin/provisioning-jobs", True),
            ("GET", "/api/admin/deliveries", True),
            ("GET", "/api/admin/ruijie-readiness", True),
            ("GET", "/api/admin/network-devices", True),
            ("GET", "/api/admin/network-clients", True),
            ("GET", "/api/admin/customer-vault-summary", True),
            ("GET", "/api/admin/ops-health-panel", True),
            ("POST", "/api/admin/unbind-tickets/req-1/verify-and-complete", True),
        ]
        for method, path, expect_no_cache in admin_requests:
            with self.subTest(method=method, path=path):
                self.assertEqual(self._matched_waf_rules("admin.biconnect.click", method, path), [])
                self.assertEqual(self._matches_cache_bypass("admin.biconnect.click", method, path), expect_no_cache)

    def test_main_site_is_not_affected_by_api_waf_or_cache_bypass(self) -> None:
        self.assertEqual(self._matched_waf_rules("biconnect.click", "GET", "/"), [])
        self.assertFalse(self._matches_cache_bypass("biconnect.click", "GET", "/"))
        self.assertFalse(self._matches_cache_bypass("biconnect.click", "GET", "/assets/main.js"))

    def test_sensitive_files_and_unsafe_methods_are_blocked_on_both_hosts(self) -> None:
        for host in ("api.biconnect.click", "admin.biconnect.click"):
            for path in ("/.env", "/.ENV", "/v1/.env", "/.git/config", "/.svn/entries", "/.ssh/id_rsa", "/.aws/credentials", "/wp-config.php"):
                with self.subTest(host=host, path=path):
                    self.assertIn("BiConnect - Block Sensitive Files", self._matched_waf_rules(host, "GET", path))
            for method in ("TRACE", "TRACK", "CONNECT"):
                with self.subTest(host=host, method=method):
                    self.assertIn("BiConnect - Block Unsafe Methods", self._matched_waf_rules(host, method, "/health"))

    def test_restricted_paths_are_blocked_on_api_host_only(self) -> None:
        restricted_paths = (
            "/admin/me",
            "/ADMIN/me",
            "/api/admin/me",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/OPENAPI.JSON",
            "/ready",
            "/bot/sessions",
            "/bot/meta/webhook",
            "/ruijie/mock/orders/1/voucher",
            "/doku/mock/notifications",
            "/debug/vars",
            "/metrics",
            "/internal/state",
            "/config/env",
        )
        for path in restricted_paths:
            with self.subTest(path=path):
                self.assertIn("BiConnect - Block Restricted Paths on API Host", self._matched_waf_rules("api.biconnect.click", "GET", path))

    def test_snapshot_comparator_identifies_drift_without_conflicts(self) -> None:
        from cf_compare_snapshot import compare_snapshot
        sample_snapshot = {
            "generated_at_utc": "2026-11-11T09:01:43Z",
            "cloudflare_api": {
                "available": True,
                "zone": {"name": "biconnect.click", "status": "active", "plan": "Free Website", "paused": False},
                "dns_records": [],
                "settings": {
                    "always_use_https": "off",
                    "min_tls_version": "1.0",
                    "ssl": "full",
                    "tls_1_3": "on",
                    "automatic_https_rewrites": "on",
                    "browser_check": "on",
                    "security_header": {"strict_transport_security": {"enabled": False, "max_age": 0}},
                },
                "rulesets": {
                    "http_request_firewall_custom": {
                        "result": {
                            "rules": [
                                {
                                    "id": "rule-1",
                                    "version": "2",
                                    "description": "BiConnect - Block Sensitive Files",
                                    "enabled": True,
                                    "expression": '(http.host eq "api.biconnect.click" and http.request.uri.path contains "/.env")',
                                }
                            ]
                        }
                    },
                    "http_request_cache_settings": {"http_error": 404},
                    "http_ratelimit": {"http_error": 404},
                },
            },
        }
        diff = compare_snapshot(sample_snapshot, self.config)
        self.assertEqual(diff["existing_waf_conflicts_on_critical_routes"], [])
        self.assertEqual(diff["proposed_waf_conflicts_on_critical_routes"], [])
        by_setting = {item["setting"]: item["status"] for item in diff["setting_diffs"]}
        self.assertEqual(by_setting["always_use_https"], "NEEDS_CHANGE")
        self.assertEqual(by_setting["min_tls_version"], "NEEDS_CHANGE")
        self.assertNotIn("ssl", by_setting)
        self.assertEqual(diff["cache_rules_entrypoint_status"], "absent_404")

    def test_token_verify_and_security_events_helpers(self) -> None:
        from cf_audit_snapshot import _diagnose_token_hygiene

        with patch("cf_audit_snapshot._cf_api_get", return_value={"result": {"status": "active", "expires_on": "2027-01-01T00:00:00Z"}}):
            tv = _verify_token("z1", "tok-hidden")
            self.assertTrue(tv["verified"])
            self.assertEqual(tv["endpoint"], "/user/tokens/verify")

        def fake_account_token(path: str, _token: str) -> dict:
            if path == "/user/tokens/verify":
                return {"http_error": 400, "cf_errors": [{"code": 6003, "message": "Invalid request headers"}]}
            if path == "/accounts/acc-1/tokens/verify":
                return {"result": {"status": "active"}}
            return {"http_error": 404}

        with patch("cf_audit_snapshot._cf_api_get", side_effect=fake_account_token):
            tv_acc = _verify_token("z1", "tok-hidden", account_id="acc-1")
            self.assertTrue(tv_acc["verified"])
            self.assertEqual(tv_acc["endpoint"], "/accounts/acc-1/tokens/verify")

        with patch(
            "cf_audit_snapshot._cf_api_get",
            return_value={"http_error": 400, "cf_errors": [{"code": 6003, "message": "Invalid request headers"}]},
        ):
            tv_fail = _verify_token("z1", "tok-bad")
            self.assertFalse(tv_fail["verified"])
            self.assertEqual(tv_fail["endpoint"], "/user/tokens/verify")
            self.assertEqual(tv_fail["response"]["http_error"], 400)

        self.assertIn("has_bearer_prefix", _diagnose_token_hygiene("Bearer abc123"))
        self.assertIn("has_quotes", _diagnose_token_hygiene('"abc123"'))
        self.assertIn("contains_angle_brackets", _diagnose_token_hygiene("<TOKEN>"))

        gql_ok = {"data": {"viewer": {"zones": [{"firewallEventsAdaptiveGroups": [{"count": 3, "dimensions": {"action": "block"}}]}]}}}
        with patch("cf_audit_snapshot._cf_api_graphql", return_value=gql_ok):
            ev = _fetch_security_events("z1", "tok-hidden")
            self.assertTrue(ev["available"])
            self.assertEqual(len(ev["groups"]), 1)

    def test_rollback_clears_404_absent_phase_to_empty_rules(self) -> None:
        import tempfile
        import cf_validate_and_apply

        snap = {
            "cloudflare_api": {
                "settings": {"always_use_https": "off", "min_tls_version": "1.0"},
                "rulesets": {
                    "http_request_firewall_custom": {"result": {"rules": [{"id": "r1"}]}},
                    "http_request_cache_settings": {"http_error": 404},
                },
            }
        }
        calls: list[tuple[str, str, dict | None]] = []
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(snap, tmp)
            snap_path = tmp.name
        try:
            with patch.object(
                cf_validate_and_apply,
                "_cf_request",
                side_effect=lambda m, p, t, b=None: calls.append((m, p, b)) or {"success": True},
            ), patch.dict(
                "os.environ",
                {"CLOUDFLARE_API_TOKEN": "tok-test", "CLOUDFLARE_ZONE_ID": "zone-test"},
                clear=False,
            ), patch.object(
                sys,
                "argv",
                ["cf_validate_and_apply.py", "--rollback", snap_path, "--confirm-production-mutation"],
            ):
                rc = cf_validate_and_apply.main()
            self.assertEqual(rc, 0)
            self.assertIn(("PUT", "/zones/zone-test/rulesets/phases/http_request_cache_settings/entrypoint", {"rules": []}), calls)
        finally:
            Path(snap_path).unlink(missing_ok=True)

    def test_validate_manifest_rejects_forbidden_ssl_or_hsts(self) -> None:
        bad = json.loads(json.dumps(self.config))
        bad["recommended_zone_settings"]["ssl"] = "strict"
        self.assertTrue(any("forbidden" in msg.lower() for msg in validate_manifest(bad)))
        bad2 = json.loads(json.dumps(self.config))
        bad2["recommended_zone_settings"]["security_header"] = {"strict_transport_security": {"enabled": True}}
        self.assertTrue(any("forbidden" in msg.lower() for msg in validate_manifest(bad2)))

    def test_apply_aborts_on_post_snapshot_non_biconnect_drift_and_preserves_other_rules(self) -> None:
        import cf_validate_and_apply

        snap = {
            "cloudflare_api": {
                "available": True,
                "zone_id": "zone-1",
                "settings": {"always_use_https": "off", "min_tls_version": "1.0"},
                "rulesets": {
                    "http_request_firewall_custom": {
                        "result": {
                            "rules": [
                                {"id": "custom-allow", "description": "External Allow", "expression": "ip.src eq 1.1.1.1", "action": "skip", "enabled": True, "version": "1"},
                                {"id": "1d5b6a4a", "description": "BiConnect - Block Sensitive Files", "expression": '(http.host eq "api.biconnect.click" and http.request.uri.path contains "/.env")', "action": "block", "enabled": True, "version": "2", "last_updated": "2026-11-11T06:11:13Z"},
                            ]
                        }
                    },
                    "http_request_cache_settings": {"http_error": 404},
                },
            }
        }
        drifted_live_waf = [
            {"id": "custom-allow", "description": "External Allow Modified", "expression": "ip.src eq 1.1.1.1", "action": "skip", "enabled": True},
            {"id": "1d5b6a4a", "description": "BiConnect - Block Sensitive Files", "expression": '(http.host eq "api.biconnect.click" and http.request.uri.path contains "/.env")', "action": "block", "enabled": True},
        ]
        with self.assertRaises(cf_validate_and_apply.DriftDetectedError):
            cf_validate_and_apply._check_drift_before_apply(
                "zone-1",
                "tok",
                snap,
                ["A2"],
                live_settings={},
                live_waf=drifted_live_waf,
                live_cache=[],
            )

        # Clean matching live state preserves External Allow, updates 1d5b6a4a id in place, strips last_updated/version
        clean_live_waf = snap["cloudflare_api"]["rulesets"]["http_request_firewall_custom"]["result"]["rules"]
        cf_validate_and_apply._check_drift_before_apply("zone-1", "tok", snap, ["A2"], live_settings={}, live_waf=clean_live_waf, live_cache=[])
        rule_a2 = next(r for r in self.config["waf_custom_rules"] if r["name"] == "BiConnect - Block Sensitive Files")
        desired = cf_validate_and_apply._upsert_single_rule_in_place(clean_live_waf, rule_a2, max_total_rules=5)
        self.assertEqual(len(desired), 2)
        self.assertEqual(desired[0]["description"], "External Allow")
        self.assertEqual(desired[1]["id"], "1d5b6a4a")
        self.assertNotIn("version", desired[1])
        self.assertNotIn("last_updated", desired[1])

    def test_403_readonly_token_returns_exit_4_permission_denied(self) -> None:
        import io
        import tempfile
        import urllib.error
        import cf_validate_and_apply

        snap = {
            "cloudflare_api": {
                "available": True,
                "zone_id": "z1",
                "settings": {"always_use_https": "off"},
                "rulesets": {},
            }
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(snap, tmp)
            snap_path = tmp.name

        def fake_cf(m, p, t, b=None):
            if m == "GET":
                return {"result": [{"id": "always_use_https", "value": "off"}]}
            raise urllib.error.HTTPError(p, 403, "Forbidden", {}, io.BytesIO(b""))

        try:
            with patch.object(cf_validate_and_apply, "_cf_request", side_effect=fake_cf), patch.dict(
                "os.environ", {"CLOUDFLARE_API_TOKEN": "ro-tok", "CLOUDFLARE_ZONE_ID": "z1"}, clear=False
            ), patch.object(
                sys,
                "argv",
                ["cf_validate_and_apply.py", "--stage", "A1a", "--apply", "--confirm-production-mutation", "--snapshot", snap_path],
            ):
                rc = cf_validate_and_apply.main()
            self.assertEqual(rc, 4)
        finally:
            Path(snap_path).unlink(missing_ok=True)

    def test_stage_smoke_a1b_forces_seclevel_zero_on_legacy_tls_probes(self) -> None:
        import ssl
        import cf_stage_smoke

        cipher_calls: list[str] = []

        class FakeCtx:
            def __init__(self, *args, **kwargs):
                self.minimum_version = None
                self.maximum_version = None

            def load_default_certs(self):
                pass

            def set_ciphers(self, value: str):
                cipher_calls.append(value)

            def wrap_socket(self, sock, server_hostname=None):
                raise ssl.SSLError("TLSV1_ALERT_PROTOCOL_VERSION")

        with patch.object(cf_stage_smoke.ssl, "SSLContext", return_value=FakeCtx()), patch.object(
            cf_stage_smoke.http.client.socket, "create_connection", return_value=None
        ):
            res = cf_stage_smoke._check_tls_min_version("api.biconnect.click")
        self.assertEqual(res["rejected_legacy"], ["TLSv1.0", "TLSv1.1"])
        self.assertEqual(cipher_calls, ["ALL:@SECLEVEL=0", "ALL:@SECLEVEL=0"])

    def test_partial_resume_skips_completed_stages_detects_real_drift_and_targeted_rollback_preserves_a1b_a2(self) -> None:
        import tempfile
        import cf_validate_and_apply

        rule_a2_target = next(r for r in self.config["waf_custom_rules"] if r["name"] == "BiConnect - Block Sensitive Files")
        rule_a3_target = next(r for r in self.config["waf_custom_rules"] if r["name"] == "BiConnect - Block Unsafe Methods")
        rule_a4_target = next(r for r in self.config["waf_custom_rules"] if r["name"] == "BiConnect - Block Restricted Paths on API Host")

        pre_a1b_snap = {
            "cloudflare_api": {
                "available": True,
                "zone_id": "z1",
                "settings": {"always_use_https": "on", "min_tls_version": "1.0"},
                "rulesets": {
                    "http_request_firewall_custom": {
                        "result": {
                            "rules": [
                                {
                                    "id": "ext-1",
                                    "description": "External Allow",
                                    "expression": "ip.src eq 1.1.1.1",
                                    "action": "skip",
                                    "enabled": True,
                                },
                                {
                                    "id": "1d5b6a4a",
                                    "description": "BiConnect - Block Sensitive Files",
                                    "expression": '(http.host eq "api.biconnect.click" and http.request.uri.path contains "/.env")',
                                    "action": "block",
                                    "enabled": True,
                                    "version": "2",
                                },
                                {
                                    "id": "b534649a",
                                    "description": "BiConnect - Block Unsafe Methods",
                                    "expression": '(http.host eq "api.biconnect.click" and http.request.method in {"TRACE" "TRACK" "CONNECT"})',
                                    "action": "block",
                                    "enabled": True,
                                    "version": "1",
                                },
                            ]
                        }
                    },
                    "http_request_cache_settings": {"http_error": 404},
                },
            }
        }

        # Live Cloudflare currently has A1a=on, A1b=1.2, A2=target, while A3 still old v1 and A4/A5 absent
        live_state = {
            "settings": {"always_use_https": "on", "min_tls_version": "1.2"},
            "waf": [
                pre_a1b_snap["cloudflare_api"]["rulesets"]["http_request_firewall_custom"]["result"]["rules"][0],
                {
                    "id": "1d5b6a4a",
                    "description": rule_a2_target["name"],
                    "expression": rule_a2_target["expression"],
                    "action": rule_a2_target["action"],
                    "enabled": True,
                    "version": "3",
                },
                pre_a1b_snap["cloudflare_api"]["rulesets"]["http_request_firewall_custom"]["result"]["rules"][2],
            ],
            "cache": [],
        }

        status = cf_validate_and_apply.inspect_stages(
            self.config, live_state["settings"], live_state["waf"], live_state["cache"]
        )
        self.assertEqual(status["applied"], ["A1a", "A1b", "A2"])
        self.assertEqual(status["pending"], ["A3", "A4", "A5"])

        # Real external drift (e.g. unexpected TLS 1.1) must fail closed even with config supplied
        with self.assertRaises(cf_validate_and_apply.DriftDetectedError):
            cf_validate_and_apply._check_drift_before_apply(
                "z1",
                "tok",
                pre_a1b_snap,
                ["all" if False else "A1b"],
                live_settings={"always_use_https": "on", "min_tls_version": "1.1"},
                live_waf=live_state["waf"],
                live_cache=[],
                config=self.config,
            )

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump(pre_a1b_snap, tmp)
            snap_path = tmp.name

        mutations: list[tuple[str, str, dict | None]] = []

        def fake_apply_cf(method: str, path: str, _token: str, body: dict | None = None) -> dict:
            if method == "GET":
                if path.endswith("/settings"):
                    return {"result": [{"id": k, "value": v} for k, v in live_state["settings"].items()]}
                if "http_request_firewall_custom" in path:
                    return {"result": {"rules": live_state["waf"]}}
                if "http_request_cache_settings" in path:
                    return {"result": {"rules": live_state["cache"]}}
            mutations.append((method, path, body))
            if method == "PUT" and "http_request_firewall_custom" in path:
                live_state["waf"] = list((body or {}).get("rules") or [])
                return {"result": {"rules": live_state["waf"]}}
            if method == "PUT" and "http_request_cache_settings" in path:
                live_state["cache"] = list((body or {}).get("rules") or [])
                return {"result": {"rules": live_state["cache"]}}
            return {"success": True}

        try:
            with patch.object(cf_validate_and_apply, "_cf_request", side_effect=fake_apply_cf), patch.dict(
                "os.environ", {"CLOUDFLARE_API_TOKEN": "edit-tok", "CLOUDFLARE_ZONE_ID": "z1"}, clear=False
            ), patch.object(
                sys,
                "argv",
                ["cf_validate_and_apply.py", "--stage", "all", "--apply", "--confirm-production-mutation", "--snapshot", snap_path],
            ):
                rc = cf_validate_and_apply.main()
            self.assertEqual(rc, 0)
            # No PATCH on settings (A1a/A1b skipped), only A3 WAF, A4 WAF, A5 Cache applied
            self.assertFalse(any(m == "PATCH" for m, _, _ in mutations))
            self.assertEqual(len(mutations), 3)
            self.assertEqual([r["description"] for r in live_state["waf"]], [
                "External Allow",
                rule_a2_target["name"],
                rule_a3_target["name"],
                rule_a4_target["name"],
            ])
            self.assertEqual(live_state["waf"][1]["id"], "1d5b6a4a")
            self.assertEqual(live_state["waf"][2]["id"], "b534649a")

            # Targeted subset rollback of A3,A4,A5 must preserve A1b=1.2 and updated A2 rule
            mutations.clear()
            with patch.object(cf_validate_and_apply, "_cf_request", side_effect=fake_apply_cf), patch.dict(
                "os.environ", {"CLOUDFLARE_API_TOKEN": "edit-tok", "CLOUDFLARE_ZONE_ID": "z1"}, clear=False
            ), patch.object(
                sys,
                "argv",
                ["cf_validate_and_apply.py", "--stage", "A3,A4,A5", "--rollback", snap_path, "--confirm-production-mutation"],
            ):
                rc_rb = cf_validate_and_apply.main()
            self.assertEqual(rc_rb, 0)
            self.assertFalse(any(m == "PATCH" for m, _, _ in mutations))
            self.assertEqual([r["description"] for r in live_state["waf"]], [
                "External Allow",
                rule_a2_target["name"],
                "BiConnect - Block Unsafe Methods",
            ])
            self.assertEqual(live_state["waf"][1]["expression"], rule_a2_target["expression"])
            self.assertEqual(live_state["cache"], [])
        finally:
            Path(snap_path).unlink(missing_ok=True)

    def test_stage_smoke_propagation_retry_and_protected_verified_snapshot(self) -> None:
        import tempfile
        import cf_audit_snapshot
        import cf_stage_smoke

        calls = {"count": 0}

        def fake_smoke(stage: str) -> list[dict]:
            calls["count"] += 1
            ok = calls["count"] >= 2
            return [{"stage": stage, "check": "prop", "url": "https://api.biconnect.click/.ENV", "status": 403 if ok else 404, "passed": ok}]

        with patch.object(cf_stage_smoke, "run_stage_smoke", side_effect=fake_smoke), patch.object(cf_stage_smoke.time, "sleep"):
            out = cf_stage_smoke.run_stage_smoke_with_propagation("A2", propagate_wait=12)
        self.assertEqual(calls["count"], 2)
        self.assertTrue(out[0]["passed"])

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
            json.dump({"cloudflare_api": {"available": True, "token_verification": {"verified": True}}}, tmp)
            snap_path = tmp.name
        try:
            with patch.object(sys, "argv", ["cf_audit_snapshot.py", "--out", snap_path, "--protect-verified-snapshot"]):
                rc = cf_audit_snapshot.main()
            self.assertEqual(rc, 3)
        finally:
            Path(snap_path).unlink(missing_ok=True)

    def test_verify_snapshot_state_and_powershell_runner_resume_plus_failure_rollback(self) -> None:
        import os
        import shutil
        import subprocess
        import tempfile
        import cf_validate_and_apply

        pre_a1b_data = {
            "cloudflare_api": {
                "available": True,
                "zone_id": "z1",
                "token_verification": {"verified": True},
                "zone": {"name": "biconnect.click"},
                "settings": {"always_use_https": "on", "min_tls_version": "1.0", "ssl": "full", "security_header": {"strict_transport_security": {"enabled": False}}},
                "rulesets": {},
            }
        }
        full_rules = {
            "http_request_firewall_custom": {
                "result": {
                    "rules": [
                        {
                            "id": "r-a2",
                            "description": r["name"],
                            "expression": r["expression"],
                            "action": r["action"],
                            "enabled": True,
                        }
                        for r in self.config["waf_custom_rules"]
                    ]
                }
            },
            "http_request_cache_settings": {
                "result": {
                    "rules": [
                        {
                            "id": "r-a5",
                            "description": r["name"],
                            "expression": r["expression"],
                            "action": r["action"],
                            "action_parameters": r["action_parameters"],
                            "enabled": True,
                        }
                        for r in self.config["cache_rules"]
                    ]
                }
            },
        }
        post_data = {
            "cloudflare_api": {
                "available": True,
                "zone_id": "z1",
                "token_verification": {"verified": True},
                "zone": {"name": "biconnect.click"},
                "settings": {"always_use_https": "on", "min_tls_version": "1.2", "ssl": "full", "security_header": {"strict_transport_security": {"enabled": False}}},
                "rulesets": full_rules,
            }
        }
        ok_pre, _ = cf_validate_and_apply.verify_snapshot_state(pre_a1b_data, self.config, require_post_batch1=False)
        self.assertTrue(ok_pre)
        ok_post_fail, _ = cf_validate_and_apply.verify_snapshot_state(pre_a1b_data, self.config, require_post_batch1=True)
        self.assertFalse(ok_post_fail)
        ok_post, _ = cf_validate_and_apply.verify_snapshot_state(post_data, self.config, require_post_batch1=True)
        self.assertTrue(ok_post)

        ps_exe = shutil.which("powershell.exe") or shutil.which("powershell")
        if not ps_exe:
            self.skipTest("Windows PowerShell not found in PATH")

        runner_path = TOOL_DIR / "run_batch1_staged.ps1"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pre_path = tmp / "cf_pre_a1b_snapshot.json"
            resume_path = tmp / "cf_pre_resume_snapshot.json"
            post_path = tmp / "cf_post_batch1_snapshot.json"
            log_path = tmp / "calls.jsonl"
            pre_bytes = json.dumps(pre_a1b_data).encode("utf-8")
            pre_path.write_bytes(pre_bytes)

            # Build partial resume snapshot where A1b + A2 already APPLIED and A3..A5 PENDING
            partial_resume_snap = json.loads(json.dumps(post_data))
            partial_resume_snap["cloudflare_api"]["rulesets"]["http_request_firewall_custom"]["result"]["rules"] = [
                r for r in full_rules["http_request_firewall_custom"]["result"]["rules"]
                if r["description"] == "BiConnect - Block Sensitive Files"
            ]
            partial_resume_snap["cloudflare_api"]["rulesets"]["http_request_cache_settings"] = {"http_error": 404}

            audit_stub = tmp / "audit_stub.py"
            audit_stub.write_text(
                "import argparse, json, pathlib\n"
                "p = argparse.ArgumentParser(); p.add_argument('--out'); p.add_argument('--protect-verified-snapshot', action='store_true')\n"
                "a = p.parse_args()\n"
                f"data = {json.dumps(partial_resume_snap)!r} if 'resume' in a.out else {json.dumps(post_data)!r}\n"
                "pathlib.Path(a.out).write_text(data, encoding='utf-8')\n"
                f"with open({str(log_path)!r}, 'a', encoding='utf-8') as f: f.write(json.dumps(['audit', a.out]) + '\\n')\n",
                encoding="utf-8",
            )
            compare_stub = tmp / "compare_stub.py"
            compare_stub.write_text(
                "import sys\n"
                f"with open({str(log_path)!r}, 'a', encoding='utf-8') as f: f.write('[\"compare\"]\\n')\n",
                encoding="utf-8",
            )
            apply_stub = tmp / "apply_stub.py"
            apply_stub.write_text(
                "import json, subprocess, sys\n"
                f"with open({str(log_path)!r}, 'a', encoding='utf-8') as f: f.write(json.dumps(['apply'] + sys.argv[1:]) + '\\n')\n"
                "real_flags = ('--is-snapshot-verified', '--verify-snapshot', '--verify-post-batch1', '--inspect')\n"
                "if any(fl in sys.argv for fl in real_flags) or sys.argv[1:] == ['--stage', 'all']:\n"
                f"    sys.exit(subprocess.call([sys.executable, {str(TOOL_DIR / 'cf_validate_and_apply.py')!r}] + sys.argv[1:]))\n"
                "sys.exit(0)\n",
                encoding="utf-8",
            )
            smoke_stub = tmp / "smoke_stub.py"
            smoke_stub.write_text(
                "import os, json, sys\n"
                f"with open({str(log_path)!r}, 'a', encoding='utf-8') as f: f.write(json.dumps(['smoke'] + sys.argv[1:]) + '\\n')\n"
                "if os.getenv('SIMULATE_FAIL_STAGE') and os.getenv('SIMULATE_FAIL_STAGE') in sys.argv:\n"
                "    sys.stderr.write('SIMULATED SMOKE FAILURE\\n')\n"
                "    sys.exit(1)\n",
                encoding="utf-8",
            )

            env = {
                **os.environ,
                "CLOUDFLARE_API_TOKEN": "valid-raw-test-token",
                "CLOUDFLARE_ZONE_ID": "z1",
                "SIMULATE_FAIL_STAGE": "",
            }
            base_args = [
                ps_exe,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(runner_path),
                "-ConfirmBatch1Approval",
                "-PreSnapshotPath",
                str(pre_path),
                "-ResumeSnapshotPath",
                str(resume_path),
                "-PostSnapshotPath",
                str(post_path),
                "-PropagateWaitSeconds",
                "4",
                "-PythonExe",
                sys.executable,
                "-AuditScript",
                str(audit_stub),
                "-CompareScript",
                str(compare_stub),
                "-ApplyScript",
                str(apply_stub),
                "-SmokeScript",
                str(smoke_stub),
            ]
            # Scenario 0: Fail-closed pre-flight guards (missing approval, empty token, malformed token)
            no_approval = subprocess.run([ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(runner_path)], capture_output=True, text=True, timeout=20)
            self.assertNotEqual(no_approval.returncode, 0)
            self.assertIn("ConfirmBatch1Approval", no_approval.stderr)

            empty_tok = subprocess.run(base_args, env={**env, "CLOUDFLARE_API_TOKEN": ""}, capture_output=True, text=True, timeout=20)
            self.assertNotEqual(empty_tok.returncode, 0)
            self.assertIn("CLOUDFLARE_API_TOKEN", empty_tok.stderr)

            bad_tok = subprocess.run(base_args, env={**env, "CLOUDFLARE_API_TOKEN": "Bearer badtok"}, capture_output=True, text=True, timeout=20)
            self.assertNotEqual(bad_tok.returncode, 0)
            self.assertIn("malformed", bad_tok.stderr)

            # Scenario 1: Safe resume skips A1b & A2, applies A3..A5 cleanly, preserves pre_path bytes
            res_ok = subprocess.run(base_args, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(res_ok.returncode, 0, msg=res_ok.stdout + "\n" + res_ok.stderr)
            self.assertEqual(pre_path.read_bytes(), pre_bytes)
            calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
            apply_muts = [c[2] for c in calls if c[0] == "apply" and "--apply" in c]
            self.assertEqual(apply_muts, ["A3", "A4", "A5"], msg=f"calls={calls}\nstdout={res_ok.stdout}\nstderr={res_ok.stderr}")
            self.assertTrue(any(c == ["smoke", "--stage", "A3", "--propagate-wait", "4"] for c in calls))

            # Scenario 2: Simulated smoke failure on A4 stops before A5 & runs targeted A4 rollback only
            log_path.unlink()
            env_fail = {**env, "SIMULATE_FAIL_STAGE": "A4"}
            res_fail = subprocess.run(base_args, env=env_fail, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(res_fail.returncode, 0)
            calls_fail = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
            apply_muts_fail = [c[2] for c in calls_fail if c[0] == "apply" and "--apply" in c]
            rollbacks = [c[2] for c in calls_fail if c[0] == "apply" and "--rollback" in c]
            self.assertEqual(apply_muts_fail, ["A3", "A4"])
            self.assertEqual(rollbacks, ["A4"])
            self.assertEqual(pre_path.read_bytes(), pre_bytes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
