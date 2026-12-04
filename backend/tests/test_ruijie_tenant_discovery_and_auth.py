"""Comprehensive Test Suite for Ruijie Tenant Discovery, Auth Contract, and Security Guards.

Verifies:
1. Expected tenant empty fails closed in standard mode (TENANT_NOT_APPROVED).
2. Tenant discovery mode allows tenant_identity and network_identity operations only.
3. Tenant discovery mode blocks voucher metadata operations (TENANT_APPROVAL_REQUIRED).
4. Tenant valid (pinned) permits authorized operations when matched.
5. Tenant mismatch raises TENANT_SCOPE_MISMATCH.
6. OAuth invalid credentials returns API rejection (e.g. code 5) without retry storm.
7. Bootstrap token mismatch fails closed (AUTH_PARAMETER_MISMATCH).
8. Group mismatch raises NETWORK_SCOPE_MISMATCH.
9. Zero-write enforcement: Mutating HTTP methods strictly denied.
10. Secret redaction: App ID, Secret, marker, and token never leak into logs or errors.
"""
import io
import json
import logging
from pathlib import Path
import sys
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.ruijie_open_api.client import RuijieApiError, RuijieLiveDisabled
from app.integrations.ruijie_open_api.http_transport import (
    ReadOnlyHttpTransport,
    AuthenticationHttpTransport,
    SecretRedactor,
)
from app.integrations.ruijie_open_api.read_only_client import (
    RuijieReadOnlyHttpClient,
    NetworkFixtureTransport,
)
from app.integrations.ruijie_open_api.read_only_policy import (
    AUTH_PATH,
    HOST,
    LiveReadOnlyAuthorization,
    require_authorization,
)


class RuijieTenantDiscoveryAndAuthTests(unittest.TestCase):
    def make_config(self, **overrides):
        defaults = dict(
            ruijie_open_api_transport_mode="LIVE",
            ruijie_open_api_readonly_enabled=True,
            ruijie_open_api_approval_reference="CS261024-0020",
            ruijie_open_api_expected_tenant_id="pinned-tenant-123",
            ruijie_open_api_app_id=SecretStr("mock-appid-16ch"),
            ruijie_open_api_secret=SecretStr("mock-secret-32characters-length!!"),
            ruijie_open_api_bootstrap_marker=SecretStr("CS261024-0020"),
            ruijie_open_api_group_id=8141116,
            ruijie_open_api_group_name="BiConnect",
            ruijie_open_api_region="Asia/Jakarta",
        )
        defaults.update(overrides)
        return Settings.model_construct(**defaults)

    def make_auth(self, **overrides):
        defaults = dict(
            reference="CS261024-0020",
            tenant_id="pinned-tenant-123",
            network_id=8141116,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            tenant_semantics_confirmed=True,
            allow_token_acquisition=True,
            operations=frozenset({"tenant_identity", "network_identity", "voucher_metadata"}),
            host=HOST,
        )
        defaults.update(overrides)
        return LiveReadOnlyAuthorization(**defaults)

    def test_01_expected_tenant_empty_fails_closed_in_standard_mode(self):
        """When expected_tenant_id is empty and not in DISCOVERY mode, raises TENANT_NOT_APPROVED."""
        config = self.make_config(ruijie_open_api_expected_tenant_id=None)
        auth = self.make_auth(tenant_id="fixture-tenant")

        with self.assertRaisesRegex(RuijieApiError, "TENANT_NOT_APPROVED"):
            require_authorization(config, auth)

    def test_02_tenant_discovery_mode_limited_to_identity(self):
        """In DISCOVERY mode, operations beyond identity operations are forbidden at policy level."""
        config = self.make_config(ruijie_open_api_expected_tenant_id=None)
        # Attempting voucher_metadata in DISCOVERY authorization fails closed
        auth_invalid = self.make_auth(
            tenant_id="DISCOVERY",
            operations=frozenset({"tenant_identity", "network_identity", "voucher_metadata"}),
        )
        with self.assertRaisesRegex(RuijieApiError, "DISCOVERY_LIMITED_TO_IDENTITY"):
            require_authorization(config, auth_invalid)

        # Restricted to identity operations succeeds policy check
        auth_valid = self.make_auth(
            tenant_id="DISCOVERY",
            operations=frozenset({"tenant_identity", "network_identity"}),
        )
        # Should not raise
        require_authorization(config, auth_valid)

    def test_03_tenant_discovery_blocks_voucher_read(self):
        """Discovery client allows account info and group tree, but blocks voucher reading."""
        config = self.make_config(ruijie_open_api_expected_tenant_id=None)
        auth = self.make_auth(
            tenant_id="DISCOVERY",
            operations=frozenset({"tenant_identity", "network_identity"}),
        )

        def wire_dispatch(r: httpx.Request):
            if r.url.path == AUTH_PATH:
                return httpx.Response(200, json={"code": 0, "accessToken": "discovery-tok"})
            if r.url.path == "/service/api/org/account/info":
                return httpx.Response(200, json={"code": 0, "defaultTenant": "discovered-org-99"})
            if r.url.path == "/service/api/group/single/tree":
                return httpx.Response(200, json={"code": 0, "groups": [{
                    "groupId": 8141116, "name": "BiConnect", "timezone": "Asia/Jakarta"
                }]})
            if "/voucher/getList" in r.url.path:
                return httpx.Response(200, json={"code": 0, "totalCount": 0, "list": []})
            return httpx.Response(404)

        client = RuijieReadOnlyHttpClient(
            config,
            authorization=auth,
            wire=httpx.MockTransport(wire_dispatch),
            sleeper=lambda _: None,
        )
        try:
            # Identity reading works
            info = client.get("/service/api/org/account/info")
            self.assertEqual(info.get("defaultTenant"), "discovered-org-99")

            # Voucher reading is blocked
            with self.assertRaisesRegex(RuijieApiError, "TENANT_APPROVAL_REQUIRED"):
                client.get(f"/service/api/open/auth/voucher/getList/8141116")
        finally:
            client.close()

    def test_04_tenant_valid_pinned_allows_voucher_operations(self):
        """Pinned mode with matching tenant permits voucher metadata reading."""
        config = self.make_config(ruijie_open_api_expected_tenant_id="pinned-tenant-123")
        auth = self.make_auth(
            tenant_id="pinned-tenant-123",
            operations=frozenset({"tenant_identity", "network_identity", "voucher_metadata"}),
        )

        def wire_dispatch(r: httpx.Request):
            if r.url.path == AUTH_PATH:
                return httpx.Response(200, json={"code": 0, "accessToken": "valid-tok"})
            if r.url.path == "/service/api/org/account/info":
                return httpx.Response(200, json={"code": 0, "defaultTenant": "pinned-tenant-123"})
            if r.url.path == "/service/api/group/single/tree":
                return httpx.Response(200, json={"code": 0, "groups": [{
                    "groupId": 8141116, "name": "BiConnect", "timezone": "Asia/Jakarta"
                }]})
            if "/voucher/getList/8141116" in r.url.path:
                return httpx.Response(200, json={"code": 0, "totalCount": 1, "list": [{
                    "uuid": "v-1", "userGroupId": 101, "status": "UNUSED", "tenantId": "pinned-tenant-123", "groupId": 8141116
                }]})
            return httpx.Response(404)

        client = RuijieReadOnlyHttpClient(
            config,
            authorization=auth,
            wire=httpx.MockTransport(wire_dispatch),
            sleeper=lambda _: None,
        )
        try:
            data = client.get(f"/service/api/open/auth/voucher/getList/8141116")
            self.assertEqual(data["totalCount"], 1)
        finally:
            client.close()

    def test_05_tenant_mismatch_raises_scope_mismatch(self):
        """If remote returns a tenant different from expected_tenant_id, raises TENANT_SCOPE_MISMATCH."""
        config = self.make_config(ruijie_open_api_expected_tenant_id="expected-tenant-A")
        auth = self.make_auth(tenant_id="expected-tenant-A")

        def wire_dispatch(r: httpx.Request):
            if r.url.path == AUTH_PATH:
                return httpx.Response(200, json={"code": 0, "accessToken": "tok"})
            if r.url.path == "/service/api/org/account/info":
                return httpx.Response(200, json={"code": 0, "defaultTenant": "unauthorized-tenant-B"})
            return httpx.Response(404)

        client = RuijieReadOnlyHttpClient(
            config,
            authorization=auth,
            wire=httpx.MockTransport(wire_dispatch),
            sleeper=lambda _: None,
        )
        try:
            with self.assertRaisesRegex(RuijieApiError, "TENANT_SCOPE_MISMATCH"):
                client.get("/service/api/open/auth/voucher/getList/8141116")
        finally:
            client.close()

    def test_06_oauth_invalid_credentials_rejected_without_retry_storm(self):
        """When OAuth returns vendor error code (e.g. code 5), client fails immediately without looping."""
        config = self.make_config()
        auth = self.make_auth()

        calls = []
        def wire_dispatch(r: httpx.Request):
            if r.url.path == AUTH_PATH:
                calls.append(r)
                return httpx.Response(200, json={"code": 5, "msg": "You do not have permission to perform this operation."})
            return httpx.Response(404)

        client = RuijieReadOnlyHttpClient(
            config,
            authorization=auth,
            wire=httpx.MockTransport(wire_dispatch),
            sleeper=lambda _: None,
        )
        try:
            with self.assertRaises(RuijieApiError):
                client.tokens.get()
            # Must NOT spam the vendor endpoint with retries when credentials are rejected
            self.assertEqual(len(calls), 1)
        finally:
            client.close()

    def test_07_bootstrap_token_mismatch_fails_closed(self):
        """When token query param doesn't match bootstrap marker in LIVE mode, raises AUTH_PARAMETER_MISMATCH."""
        config = self.make_config()
        auth = self.make_auth()

        t = AuthenticationHttpTransport(config, auth, wire=httpx.MockTransport(lambda r: httpx.Response(200, json={"code": 0, "accessToken": "t"})))
        req = httpx.Request(
            "POST",
            f"https://{HOST}{AUTH_PATH}?token=WRONG-MARKER",
            content=json.dumps({"appid": "mock-appid-16ch", "secret": "mock-secret-32characters-length!!"}).encode("utf-8"),
        )
        with self.assertRaisesRegex(RuijieApiError, "AUTH_PARAMETER_MISMATCH"):
            t.send(req)
        t.close()

    def test_08_group_mismatch_raises_network_scope_mismatch(self):
        """If group ID tree does not contain 8141116 or name differs, raises NETWORK_SCOPE_MISMATCH."""
        config = self.make_config(ruijie_open_api_group_name="BiConnect")
        auth = self.make_auth()

        def wire_dispatch(r: httpx.Request):
            if r.url.path == AUTH_PATH:
                return httpx.Response(200, json={"code": 0, "accessToken": "tok"})
            if r.url.path == "/service/api/org/account/info":
                return httpx.Response(200, json={"code": 0, "defaultTenant": "pinned-tenant-123"})
            if r.url.path == "/service/api/group/single/tree":
                # Returning wrong group ID
                return httpx.Response(200, json={"code": 0, "groups": [{
                    "groupId": 9999999, "name": "ForeignNetwork", "timezone": "Asia/Jakarta"
                }]})
            return httpx.Response(404)

        client = RuijieReadOnlyHttpClient(
            config,
            authorization=auth,
            wire=httpx.MockTransport(wire_dispatch),
            sleeper=lambda _: None,
        )
        try:
            with self.assertRaisesRegex(RuijieApiError, "NETWORK_SCOPE_MISMATCH"):
                client.get("/service/api/open/auth/voucher/getList/8141116")
        finally:
            client.close()

    def test_09_zero_write_enforcement_mutating_methods_denied(self):
        """POST, PUT, DELETE, PATCH to data endpoints are unconditionally rejected."""
        config = self.make_config()
        auth = self.make_auth()

        t = ReadOnlyHttpTransport(config, auth, wire=httpx.MockTransport(lambda r: httpx.Response(200, json={"code": 0})))
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            req = httpx.Request(method, f"https://{HOST}/service/api/open/auth/voucher/getList/8141116", params={"access_token": "valid-tok"})
            with self.assertRaisesRegex(RuijieApiError, "READ_ONLY_METHOD_DENIED"):
                t.send(req)
        t.close()

    def test_10_secret_redaction_prevents_credential_leak(self):
        """App ID, Secret, Marker, and Access Token are redacted from logging."""
        config = self.make_config()
        auth = self.make_auth()

        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("httpcore.http11")
        logger.setLevel(logging.DEBUG)
        logger.addHandler(handler)

        secret_str = "mock-secret-32characters-length!!"
        token_str = "sensitive-access-token-999"

        def wire_dispatch(r: httpx.Request):
            logger.debug("Handling request for %s", r.url)
            return httpx.Response(403, json={"code": 403, "msg": f"Denied for token {token_str}"})

        t = ReadOnlyHttpTransport(config, auth, wire=httpx.MockTransport(wire_dispatch))
        try:
            req = httpx.Request("GET", f"https://{HOST}/service/api/org/account/info", params={"access_token": token_str})
            with self.assertRaises(RuijieApiError):
                t.send(req)

            log_output = stream.getvalue()
            self.assertNotIn(token_str, log_output)
            self.assertNotIn(secret_str, log_output)
        finally:
            t.close()
            logger.removeHandler(handler)


if __name__ == "__main__":
    unittest.main()
