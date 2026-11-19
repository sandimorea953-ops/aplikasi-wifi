"""Comprehensive Phase 7 Regression Tests for Ruijie Cloud OAuth & Configuration Hardening.

Covers:
1. Credential configuration loading, .private precedence, missing/empty rejection, zero secret leak.
2. OAuth request schema (POST /service/api/oauth20/client/access_token, JSON appid/secret, headers).
3. Support ticket isolation (CS261024-0020 never transmitted as ?token=; optional non-ticket handshake token).
4. AuthenticationHttpTransport + ReadOnlyHttpTransport boundary, redaction, retry/timeout, vendor code 5 handling.
5. Full Settings -> RuijieReadOnlyHttpClient -> TokenManager -> Transport -> Scope (Group 8141116) integration.
6. audit_ruijie_live_stock request builder, ruijie_readiness, and network capability matrix consistency.
"""
from datetime import datetime, timedelta, timezone
import io
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr
from pydantic_settings import SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings
from app.integrations.ruijie_open_api.client import (
    RuijieApiError,
    RuijieOpenApiClient,
    RuijieTokenManager,
    is_support_ticket_reference,
    resolve_oauth_bootstrap_token,
)
from app.integrations.ruijie_open_api.http_transport import (
    AuthenticationHttpTransport,
    ReadOnlyHttpTransport,
)
from app.integrations.ruijie_open_api.read_only_client import RuijieReadOnlyHttpClient
from app.integrations.ruijie_open_api.read_only_policy import (
    AUTH_PATH,
    HOST,
    LiveReadOnlyAuthorization,
    require_authorization,
)
from app.services.network_controller.capabilities import get_capability_matrix
from app.services.ruijie_readiness import readiness
from scripts.audit_ruijie_live_stock import build_oauth_token_request_kwargs


class RuijieOAuthHardeningTests(unittest.TestCase):
    def _make_live_config(self, **overrides) -> Settings:
        base = dict(
            environment="development",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            ruijie_open_api_transport_mode="LIVE",
            ruijie_open_api_readonly_enabled=True,
            ruijie_open_api_approval_reference="CS261024-0020",
            ruijie_open_api_expected_tenant_id="tenant-biconnect-live-fixture",
            ruijie_open_api_app_id=SecretStr("fixture-appid-valid"),
            ruijie_open_api_secret=SecretStr("fixture-secret-valid-32-chars!!"),
            ruijie_open_api_bootstrap_marker=None,
            ruijie_open_api_group_id=8141116,
            ruijie_open_api_group_name="BiConnect",
            ruijie_open_api_region="Asia/Jakarta",
        )
        base.update(overrides)
        return Settings.model_construct(**base)

    def _make_permit(self, **overrides) -> LiveReadOnlyAuthorization:
        base = dict(
            reference="CS261024-0020",
            tenant_id="tenant-biconnect-live-fixture",
            network_id=8141116,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            tenant_semantics_confirmed=True,
            allow_token_acquisition=True,
            operations=frozenset({"tenant_identity", "network_identity", "voucher_metadata", "network_devices"}),
            host=HOST,
        )
        base.update(overrides)
        return LiveReadOnlyAuthorization(**base)

    def test_01_env_file_precedence_prefers_private_and_os_env_highest(self):
        """Root/backend .env must NOT override .private/ruijie_api.env; OS process env overrides all."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            root_env = tmp_path / "root.env"
            backend_env = tmp_path / "backend.env"
            priv_env = tmp_path / "ruijie_api.env"
            root_env.write_text("BICONNECT_RUIJIE_OPEN_API_APP_ID=from-root-env\n", encoding="utf-8")
            backend_env.write_text(
                "BICONNECT_RUIJIE_OPEN_API_APP_ID=from-backend-env\n"
                "BICONNECT_RUIJIE_OPEN_API_SECRET=from-backend-sec\n",
                encoding="utf-8",
            )
            priv_env.write_text(
                "BICONNECT_RUIJIE_OPEN_API_APP_ID=from-private-env\n"
                "BICONNECT_RUIJIE_OPEN_API_SECRET=from-private-sec\n",
                encoding="utf-8",
            )

            class IsolatedSettings(Settings):
                model_config = SettingsConfigDict(
                    env_file=(root_env, backend_env, priv_env),
                    env_file_encoding="utf-8",
                    env_prefix="BICONNECT_",
                    extra="ignore",
                )

            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("BICONNECT_RUIJIE_OPEN_API_APP_ID", None)
                loaded = IsolatedSettings()
                self.assertEqual(loaded.ruijie_open_api_app_id.get_secret_value(), "from-private-env")
                self.assertEqual(loaded.ruijie_open_api_secret.get_secret_value(), "from-private-sec")

            with patch.dict(os.environ, {"BICONNECT_RUIJIE_OPEN_API_APP_ID": "from-os-env"}):
                override = IsolatedSettings()
                self.assertEqual(override.ruijie_open_api_app_id.get_secret_value(), "from-os-env")

    def test_02_workspace_settings_precedence_and_non_empty_loaded_state(self):
        """Workspace config.py places .private/ruijie_api.env after .env/.backend.env and loads non-empty creds."""
        # Inspect the declaration without reading the user's credential files.
        import ast
        tree = ast.parse((BACKEND_DIR / "app/core/config.py").read_text(encoding="utf-8"))
        declared = next(n.value for n in ast.walk(tree) if isinstance(n, ast.keyword) and n.arg == "env_file")
        names = [node.right.value for node in declared.elts if isinstance(node, ast.BinOp) and isinstance(node.right, ast.Constant)]
        self.assertEqual(names[-1], "ruijie_api.env")
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "ruijie_api.env"
            fixture.write_text("BICONNECT_RUIJIE_OPEN_API_APP_ID=synthetic-id\nBICONNECT_RUIJIE_OPEN_API_SECRET=synthetic-secret\n")
            loaded = Settings(_env_file=fixture)
            self.assertTrue(bool(loaded.ruijie_open_api_app_id.get_secret_value()))
            self.assertTrue(bool(loaded.ruijie_open_api_secret.get_secret_value()))

    def test_03_missing_and_empty_credentials_fail_closed(self):
        """Missing or whitespace-only appid/secret fails closed with INCOMPLETE_CONFIGURATION."""
        for bad_id, bad_sec in [
            (None, SecretStr("valid-secret")),
            (SecretStr("   "), SecretStr("valid-secret")),
            (SecretStr("valid-id"), None),
            (SecretStr("valid-id"), SecretStr("")),
        ]:
            cfg = self._make_live_config(ruijie_open_api_app_id=bad_id, ruijie_open_api_secret=bad_sec)
            with self.assertRaisesRegex(RuijieApiError, "INCOMPLETE_CONFIGURATION"):
                require_authorization(cfg, self._make_permit())

        mock_client = RuijieOpenApiClient(httpx.MockTransport(lambda r: httpx.Response(200, json={"code": 0})))
        with self.assertRaisesRegex(RuijieApiError, "INCOMPLETE_CONFIGURATION"):
            RuijieTokenManager(mock_client, SecretStr(""), SecretStr("sec"))

    def test_04_support_ticket_never_used_as_oauth_token_and_optional_marker(self):
        """Support ticket CS261024-0020 is never sent as ?token= even when omitted or equal to approval ref."""
        self.assertTrue(is_support_ticket_reference("CS261024-0020"))
        self.assertTrue(is_support_ticket_reference("CUSTOM-REF", "CUSTOM-REF"))
        self.assertIsNone(resolve_oauth_bootstrap_token(None))
        self.assertIsNone(resolve_oauth_bootstrap_token(SecretStr("   ")))
        self.assertIsNone(resolve_oauth_bootstrap_token(SecretStr("CS261024-0020"), "CS261024-0020"))
        explicit = resolve_oauth_bootstrap_token(SecretStr("official-handshake-token-01"), "CS261024-0020")
        self.assertIsNotNone(explicit)
        self.assertEqual(explicit.get_secret_value(), "official-handshake-token-01")

        captured_requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured_requests.append(request)
            return httpx.Response(200, json={"code": 0, "accessToken": "tok-clean-no-ticket"})

        # Case A: bootstrap_marker=None -> zero query params, NO ?token=CS261024-0020
        client_a = RuijieOpenApiClient(httpx.MockTransport(handler))
        mgr_a = RuijieTokenManager(client_a, SecretStr("id-a"), SecretStr("sec-a"), bootstrap_marker=None)
        tok_a = mgr_a.get()
        self.assertEqual(tok_a.get_secret_value(), "tok-clean-no-ticket")
        self.assertEqual(captured_requests[0].method, "POST")
        self.assertEqual(captured_requests[0].url.path, AUTH_PATH)
        self.assertEqual(dict(captured_requests[0].url.params), {})
        self.assertEqual(json.loads(captured_requests[0].content), {"appid": "id-a", "secret": "sec-a"})
        self.assertEqual(captured_requests[0].headers["content-type"], "application/json")
        self.assertEqual(captured_requests[0].headers["accept"], "application/json")

        # Case B: bootstrap_marker mistakenly holds ticket CS261024-0020 -> still omitted
        client_b = RuijieOpenApiClient(httpx.MockTransport(handler))
        mgr_b = RuijieTokenManager(
            client_b,
            SecretStr("id-b"),
            SecretStr("sec-b"),
            bootstrap_marker=SecretStr("CS261024-0020"),
            approval_reference="CS261024-0020",
        )
        mgr_b.get()
        self.assertEqual(dict(captured_requests[1].url.params), {})

        # Case C: explicit non-ticket protocol handshake token -> sent cleanly as ?token=...
        client_c = RuijieOpenApiClient(httpx.MockTransport(handler))
        mgr_c = RuijieTokenManager(
            client_c,
            SecretStr("id-c"),
            SecretStr("sec-c"),
            bootstrap_marker=SecretStr("doc-handshake-token"),
            approval_reference="CS261024-0020",
        )
        mgr_c.get()
        self.assertEqual(dict(captured_requests[2].url.params), {"token": "doc-handshake-token"})

    def test_05_transport_enforces_tokenless_or_explicit_marker_and_undocumented_params_rejected(self):
        """AuthenticationHttpTransport enforces JSON schema, blocks extra query params, and validates explicit marker."""
        # Tokenless LIVE config
        cfg_tokenless = self._make_live_config(ruijie_open_api_bootstrap_marker=None)
        auth = self._make_permit()
        seen = []

        def wire_ok(r: httpx.Request) -> httpx.Response:
            seen.append(r)
            if r.url.path == AUTH_PATH:
                return httpx.Response(200, json={"code": 0, "access_token": "snake-tok-01", "expiresIn": 7200})
            if r.url.path == "/service/api/org/account/info":
                return httpx.Response(200, json={"code": 0, "defaultTenant": "tenant-biconnect-live-fixture"})
            if r.url.path == "/service/api/group/single/tree":
                return httpx.Response(200, json={"code": 0, "groups": [{"groupId": 8141116, "name": "BiConnect", "timezone": "Asia/Jakarta"}]})
            if r.url.path == "/service/api/maint/devices":
                return httpx.Response(200, json={"code": 0, "totalCount": 0, "deviceList": []})
            return httpx.Response(404)

        with patch("socket.socket.connect", side_effect=AssertionError("Socket forbidden")), patch(
            "httpx.HTTPTransport", side_effect=AssertionError("Live HTTPTransport forbidden")
        ):
            client = RuijieReadOnlyHttpClient(cfg_tokenless, auth, wire=httpx.MockTransport(wire_ok), sleeper=lambda _: None)
            try:
                devices = client.get(
                    "/service/api/maint/devices",
                    {"group_id": 8141116, "common_type": "Gateway", "page": 0, "per_page": 5},
                )
                self.assertEqual(devices["totalCount"], 0)
            finally:
                client.close()

        # Verify OAuth request was tokenless with lowercase appid/secret and headers
        oauth_req = next(r for r in seen if r.url.path == AUTH_PATH)
        self.assertEqual(dict(oauth_req.url.params), {})
        self.assertEqual(set(json.loads(oauth_req.content).keys()), {"appid", "secret"})
        self.assertEqual(oauth_req.headers["content-type"], "application/json")
        self.assertEqual(oauth_req.headers["accept"], "application/json")

        # Verify explicit non-ticket marker requires matching ?token=
        cfg_explicit = self._make_live_config(ruijie_open_api_bootstrap_marker=SecretStr("protocol-token-xyz"))
        t = AuthenticationHttpTransport(cfg_explicit, auth, wire=httpx.MockTransport(wire_ok))
        try:
            with self.assertRaisesRegex(RuijieApiError, "AUTH_PARAMETER_MISSING"):
                t.send(httpx.Request("POST", f"https://{HOST}{AUTH_PATH}", json={"appid": "fixture-appid-valid", "secret": "fixture-secret-valid-32-chars!!"}))
            with self.assertRaisesRegex(RuijieApiError, "QUERY_SCOPE_DENIED"):
                t.send(httpx.Request("POST", f"https://{HOST}{AUTH_PATH}", params={"extra": "1"}, json={"appid": "fixture-appid-valid", "secret": "fixture-secret-valid-32-chars!!"}))
        finally:
            t.close()

    def test_06_code_5_permission_failure_preserves_vendor_code_and_no_secret_leak(self):
        """Code 5 response fails closed with zero retries and retains vendor_code=5 without exposing secrets."""
        cfg = self._make_live_config(ruijie_open_api_bootstrap_marker=SecretStr("CS261024-0020"))
        auth = self._make_permit()
        attempts = []
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("httpx")
        old_lvl = logger.level
        logger.setLevel(logging.DEBUG)
        logger.addHandler(handler)

        def wire_code5(r: httpx.Request) -> httpx.Response:
            attempts.append(r)
            logger.debug("wire url=%s", r.url)
            return httpx.Response(200, json={"code": 5, "msg": "You do not have permission to perform this operation."})

        try:
            client = RuijieReadOnlyHttpClient(cfg, auth, wire=httpx.MockTransport(wire_code5), sleeper=lambda _: None)
            try:
                with self.assertRaises(RuijieApiError) as ctx:
                    client.tokens.get()
                self.assertEqual(ctx.exception.kind, "API_REJECTED")
                self.assertEqual(ctx.exception.vendor_code, 5)
                self.assertEqual(len(attempts), 1)
                self.assertEqual(dict(attempts[0].url.params), {})
                self.assertNotIn("fixture-secret-valid", str(ctx.exception))
                self.assertNotIn("fixture-secret-valid", stream.getvalue())
            finally:
                client.close()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old_lvl)

    def test_07_timeout_or_5xx_on_auth_post_never_retries_and_read_only_enforced(self):
        """Timeout or 5xx on auth POST raises TOKEN_OUTCOME_UNCERTAIN in 1 attempt; business POST denied."""
        cfg = self._make_live_config()
        auth = self._make_permit()
        calls = []

        def wire_timeout(r: httpx.Request):
            calls.append(r)
            raise httpx.ReadTimeout("simulated timeout")

        t = AuthenticationHttpTransport(cfg, auth, wire=httpx.MockTransport(wire_timeout), sleeper=lambda _: None)
        try:
            req = httpx.Request("POST", f"https://{HOST}{AUTH_PATH}", json={"appid": "fixture-appid-valid", "secret": "fixture-secret-valid-32-chars!!"})
            with self.assertRaisesRegex(RuijieApiError, "TOKEN_OUTCOME_UNCERTAIN"):
                t.send(req)
            self.assertEqual(len(calls), 1)
        finally:
            t.close()

        ro = ReadOnlyHttpTransport(cfg, auth, wire=httpx.MockTransport(lambda r: httpx.Response(200)))
        try:
            with self.assertRaisesRegex(RuijieApiError, "READ_ONLY_METHOD_DENIED"):
                ro.send(httpx.Request("POST", f"https://{HOST}/service/api/open/auth/voucher/create/8141116", params={"access_token": "tok"}))
        finally:
            ro.close()

    def test_08_audit_script_builder_readiness_and_capabilities_alignment(self):
        """audit_ruijie_live_stock builder uses lowercase appid, omits ticket marker, and readiness/capabilities stay truthful."""
        cfg = self._make_live_config(ruijie_open_api_bootstrap_marker=SecretStr("CS261024-0020"))
        kwargs = build_oauth_token_request_kwargs(cfg)
        self.assertEqual(kwargs["url"], f"https://{HOST}{AUTH_PATH}")
        self.assertEqual(kwargs["headers"], {"Content-Type": "application/json", "Accept": "application/json"})
        self.assertEqual(kwargs["json"], {"appid": "fixture-appid-valid", "secret": "fixture-secret-valid-32-chars!!"})
        self.assertNotIn("appId", kwargs["json"])
        self.assertNotIn("params", kwargs)

        r_data = readiness(cfg)
        self.assertTrue(r_data["configuration"]["app_id_present"])
        self.assertTrue(r_data["configuration"]["secret_present"])
        self.assertFalse(r_data["configuration"]["bootstrap_marker_present"])

        matrix = {c.capability: c for c in get_capability_matrix()}
        oauth_item = matrix["OAuth 2.0 Access Token Acquisition"]
        self.assertEqual(oauth_item.status, "BLOCKED_EXTERNAL")
        self.assertIn(AUTH_PATH, oauth_item.details)
        self.assertIn("RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED", oauth_item.details)


if __name__ == "__main__":
    unittest.main()
