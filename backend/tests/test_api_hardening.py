"""Security and regression tests for BiConnect public API boundary hardening."""

from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import hmac
import json
from pathlib import Path
import sys
import unittest

from fastapi.testclient import TestClient
from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.admin_auth import hash_admin_password
from app.core.api_security import OriginBoundaryMiddleware, _with_default_security_headers
from app.core.config import Settings
from app.main import create_app


def _run_coro(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coro).result()


class ApiHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.admin_password = "StrongOpsHardeningPass!2026"
        cls.admin_hash = hash_admin_password(cls.admin_password)
        cls.order_key = "order-api-key-minimum-length-32-chars-ok"
        cls.wa_secret = "api-co-id-hmac-secret-minimum-32-chars-ok"
        cls.meta_secret = "meta-app-secret-minimum-length-32-chars-ok"
        cls.meta_verify = "meta-verify-token-minimum-length-32-chars!"
        cls.doku_client_id = "BRN-TEST-0001"
        cls.doku_secret = "SK-TEST-DOKU-SECRET-000123456789"
        cls.snap_secret = "SNAP-TEST-SECRET-000123456789012"

    def make_prod_settings(self, **overrides) -> Settings:
        base = {
            "_env_file": None,
            "environment": "production",
            "stop_sale_enabled": True,
            "order_api_key": SecretStr(self.order_key),
            "admin_enabled": True,
            "admin_username": "biconnect_ops",
            "admin_password_hash": SecretStr(self.admin_hash),
            "voucher_encryption_key": SecretStr("prod-voucher-key-32-chars-minimum-ok!!"),
            "api_co_id_mode": "MOCK",
            "api_co_id_native_enabled": False,
            "api_co_id_webhook_secret": SecretStr(self.wa_secret),
            "meta_app_secret": SecretStr(self.meta_secret),
            "meta_verify_token": SecretStr(self.meta_verify),
            "doku_checkout_enabled": False,
            "doku_production_enabled": False,
            "doku_checkout_client_id": SecretStr(self.doku_client_id),
            "doku_checkout_secret_key": SecretStr(self.doku_secret),
            "doku_snap_client_secret": SecretStr(self.snap_secret),
            "local_agent_enabled": False,
        }
        base.update(overrides)
        return Settings(**base)

    def make_client(self, base_url: str = "https://api.biconnect.click", **setting_overrides) -> TestClient:
        app = create_app(self.make_prod_settings(**setting_overrides))
        return TestClient(app, base_url=base_url)

    def test_public_health_and_catalog_allowed_on_api_host(self):
        client = self.make_client("https://api.biconnect.click")
        health = client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        self.assertNotIn("vault_sqlite", health.text)

        packages = client.get("/packages")
        self.assertEqual(packages.status_code, 200)
        self.assertEqual(len(packages.json()), 8)

    def test_admin_and_evasion_variants_blocked_on_api_host(self):
        client = self.make_client("https://api.biconnect.click")
        auth = ("biconnect_ops", self.admin_password)
        blocked_paths = [
            "/admin",
            "/admin/",
            "/admin/me",
            "/admin/orders",
            "/admin/ops-health-panel",
            "/admin/customer-vault-summary",
            "/admin/network-ai/state",
            "/admin/unbind-tickets",
            "/api/admin/me",
            "/Admin/me",
            "/ADMIN/settings",
            "//admin/me",
            "/%61dmin/me",
            "/%2561dmin/me",
            "/health/../admin/me",
            "/admin/./me",
            "/admin;foo=1/me",
            "/admin\\me",
        ]
        for path in blocked_paths:
            resp = client.get(path, auth=auth)
            self.assertEqual(resp.status_code, 404, f"Expected 404 for {path}, got {resp.status_code}")
            self.assertEqual(resp.headers.get("cache-control"), "no-store")
            self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")

        post_unbind = client.post("/admin/unbind-tickets/REQ-1/start", auth=auth)
        self.assertEqual(post_unbind.status_code, 404)

    def test_docs_redoc_openapi_disabled_everywhere_in_production(self):
        doc_paths = [
            "/docs",
            "/redoc",
            "/openapi.json",
            "/docs/oauth2-redirect",
            "/payments/docs",
            "/payments/redoc",
            "/payments/openapi.json",
            "/doku/docs",
            "/doku/redoc",
            "/doku/openapi.json",
            "/ruijie/docs",
            "/ruijie/redoc",
            "/ruijie/openapi.json",
            "/admin/docs",
            "/admin/openapi.json",
            "/bot/docs",
            "/bot/openapi.json",
        ]
        for host_url in ("https://api.biconnect.click", "https://localhost", "http://127.0.0.1:8792"):
            client = self.make_client(host_url)
            for path in doc_paths:
                resp = client.get(path)
                self.assertEqual(
                    resp.status_code,
                    404,
                    f"Production docs/schema leaked at {host_url}{path}: {resp.status_code}",
                )

    def test_sensitive_internal_and_simulator_routes_blocked_on_api_host(self):
        client = self.make_client("https://api.biconnect.click")
        sensitive_gets = [
            "/ready",
            "/webhooks/api-co-id/native",
            "/webhooks/api-co-id",
            "/webhook/api-co-id/native",
            "/bot/webhooks/api-co-id/native",
            "/bot/meta/webhook",
            "/bot/readiness",
            "/bot/inventory",
            "/bot/packages",
            "/ruijie/mock/orders/00000000-0000-0000-0000-000000000000/voucher",
            "/doku/mock/orders/00000000-0000-0000-0000-000000000000/intent",
            "/debug",
            "/metrics",
            "/internal",
            "/config",
        ]
        for path in sensitive_gets:
            resp = client.get(path)
            self.assertEqual(resp.status_code, 404, f"Expected 404 for GET {path}, got {resp.status_code}")

        for path in (
            "/bot/sessions",
            "/bot/meta/fake-webhook",
            "/bot/bridge/information",
            "/doku/mock/notifications",
            "/doku/sandbox/checkout/orders/00000000-0000-0000-0000-000000000000/intent",
        ):
            resp = client.post(path, json={})
            self.assertEqual(resp.status_code, 404, f"Expected 404 for POST {path}, got {resp.status_code}")

        # Local agent ingestion stays fail-closed (503 when disabled) on api.biconnect.click
        ingest = client.post("/network-ai/telemetry/report", json={})
        self.assertEqual(ingest.status_code, 503)

    def test_loopback_ready_works_only_without_edge_spoofing(self):
        app = create_app(self.make_prod_settings())
        local_client = TestClient(app, base_url="http://127.0.0.1:8792")
        ready = local_client.get("/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["checks"]["vault_sqlite"], "ok")

        # Spoofing Cloudflare or proxy headers onto loopback host must be rejected fail-closed
        for edge_header in (
            {"CF-Connecting-IP": "203.0.113.10"},
            {"CF-Ray": "8a1b2c3d4e5f-SIN"},
            {"X-Forwarded-For": "203.0.113.10"},
            {"X-Real-IP": "203.0.113.10"},
        ):
            r = local_client.get("/ready", headers=edge_header)
            self.assertEqual(r.status_code, 403, f"Spoofed loopback accepted with {edge_header}")

    def test_host_and_forwarded_header_spoofing_rejected(self):
        client = self.make_client("https://api.biconnect.click")
        spoof_attempts = [
            ("/admin/me", {"X-Forwarded-Host": "admin.biconnect.click"}),
            ("/health", {"X-Forwarded-Host": "localhost"}),
            ("/admin/me", {"Forwarded": "for=203.0.113.10;host=admin.biconnect.click"}),
            ("/health", {"X-Original-URL": "/admin/me"}),
            ("/health", {"X-Rewrite-URL": "/admin/me"}),
            ("/health", {"X-Forwarded-Prefix": "/admin"}),
            ("/health", {"X-Original-Host": "admin.biconnect.click"}),
            ("/health", {"X-Host": "admin.biconnect.click"}),
            ("/health", {"Host": "evil.attacker.invalid"}),
        ]
        for path, headers in spoof_attempts:
            resp = client.get(path, headers=headers)
            self.assertEqual(resp.status_code, 403, f"Expected 403 for {path} headers={headers}, got {resp.status_code}")

    def test_duplicate_and_malformed_host_headers_rejected_at_asgi_layer(self):
        import asyncio

        app = create_app(self.make_prod_settings())
        middleware = OriginBoundaryMiddleware(app, environment="production")

        async def call_raw(headers: list[tuple[bytes, bytes]]) -> int:
            status_holder: list[int] = []

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.start":
                    status_holder.append(message["status"])

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "https",
                "path": "/admin/me",
                "raw_path": b"/admin/me",
                "query_string": b"",
                "headers": headers,
                "client": ("127.0.0.1", 55555),
                "server": ("127.0.0.1", 8792),
            }
            await middleware(scope, receive, send)
            return status_holder[0]

        dup_status = _run_coro(call_raw([(b"host", b"api.biconnect.click"), (b"host", b"admin.biconnect.click")]))
        bad_status = _run_coro(call_raw([(b"host", b"api.biconnect.click@admin.biconnect.click")]))
        tcp_testserver_status = _run_coro(call_raw([(b"host", b"testserver")]))
        self.assertEqual(dup_status, 400)
        self.assertEqual(bad_status, 400)
        self.assertEqual(tcp_testserver_status, 403)

    def test_admin_host_remains_isolated_to_admin_routes_and_basic_auth(self):
        admin_client = self.make_client("https://admin.biconnect.click")
        self.assertEqual(admin_client.get("/admin/me").status_code, 401)
        ok = admin_client.get("/admin/me", auth=("biconnect_ops", self.admin_password))
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["role"], "administrator")

        # Non-admin endpoints do not leak through admin host
        for non_admin in ("/health", "/ready", "/orders", "/webhooks/api-co-id/native", "/docs", "/openapi.json"):
            self.assertEqual(admin_client.get(non_admin).status_code, 404)

    def test_webhooks_require_valid_signatures_and_reject_invalid(self):
        client = self.make_client("https://api.biconnect.click")

        # 1. API.CO.ID native POST: rejects missing/invalid, accepts valid signature (MOCK mode)
        self.assertEqual(client.post("/webhooks/api-co-id/native", json={"event": "message.received"}).status_code, 403)
        self.assertEqual(
            client.post(
                "/webhooks/api-co-id/native",
                content=b'{"event":"message.received"}',
                headers={"X-Webhook-Signature": "a" * 64},
            ).status_code,
            403,
        )
        valid_wa_body = json.dumps({"event": "message.delivered", "data": {}}).encode("utf-8")
        valid_wa_sig = hmac.new(self.wa_secret.encode("utf-8"), valid_wa_body, hashlib.sha256).hexdigest()
        wa_ok = client.post(
            "/webhooks/api-co-id/native",
            content=valid_wa_body,
            headers={"X-Webhook-Signature": valid_wa_sig},
        )
        self.assertEqual(wa_ok.status_code, 200)
        self.assertEqual(wa_ok.json()["status"], "IGNORED")

        # 2. Meta webhook: GET handshake + POST HMAC-SHA256
        self.assertEqual(
            client.get(
                "/webhooks/meta",
                params={"hub.mode": "subscribe", "hub.verify_token": "wrong-token", "hub.challenge": "ch1"},
            ).status_code,
            403,
        )
        meta_get = client.get(
            "/webhooks/meta",
            params={"hub.mode": "subscribe", "hub.verify_token": self.meta_verify, "hub.challenge": "ch-ok"},
        )
        self.assertEqual(meta_get.status_code, 200)
        self.assertEqual(meta_get.text, "ch-ok")

        meta_body = json.dumps({"object": "whatsapp_business_account", "entry": []}).encode("utf-8")
        self.assertEqual(
            client.post("/webhooks/meta", content=meta_body, headers={"X-Hub-Signature-256": "sha256=" + "0" * 64}).status_code,
            403,
        )
        meta_sig = "sha256=" + hmac.new(self.meta_secret.encode("utf-8"), meta_body, hashlib.sha256).hexdigest()
        meta_post = client.post("/webhooks/meta", content=meta_body, headers={"X-Hub-Signature-256": meta_sig})
        self.assertEqual(meta_post.status_code, 200)

        # 3. DOKU Checkout & SNAP VA webhooks reject unsigned/invalid signature
        self.assertEqual(client.post("/api/v1/payments/doku/notify", content=b"{}").status_code, 403)
        self.assertEqual(client.post("/api/v1/payments/doku/snap-va/notify", content=b"{}").status_code, 403)

        # Fails closed 503 when production DOKU secrets are absent
        no_doku_client = self.make_client(
            "https://api.biconnect.click",
            doku_checkout_client_id=None,
            doku_checkout_secret_key=None,
            doku_snap_client_secret=None,
        )
        self.assertEqual(no_doku_client.post("/api/v1/payments/doku/notify", content=b"{}").status_code, 503)
        self.assertEqual(no_doku_client.post("/api/v1/payments/doku/snap-va/notify", content=b"{}").status_code, 503)

    def test_stop_sale_enforced_on_api_host(self):
        client = self.make_client("https://api.biconnect.click", stop_sale_enabled=True)
        resp = client.post(
            "/orders",
            json={"whatsapp_number": "081234567890", "package_code": "1HARI_5GB"},
            headers={"X-API-Key": self.order_key, "Idempotency-Key": "stop-sale-api-test-1"},
        )
        self.assertEqual(resp.status_code, 503)
        self.assertIn("stop-sale", resp.json()["detail"].lower())

    def test_nginx_and_tunnel_configs_fail_closed_and_loopback_only(self):
        api_nx = (REPO_ROOT / "deploy" / "nginx" / "biconnect-api.conf").read_text(encoding="utf-8")
        adm_nx = (REPO_ROOT / "deploy" / "nginx" / "biconnect-admin.conf").read_text(encoding="utf-8")
        cf_tpl = (REPO_ROOT / "deploy" / "cloudflared" / "config.yml.example").read_text(encoding="utf-8")

        self.assertIn("listen 127.0.0.1:8794;", api_nx)
        self.assertNotIn("0.0.0.0", api_nx)
        self.assertIn("proxy_set_header Host api.biconnect.click;", api_nx)
        self.assertIn('proxy_set_header X-Forwarded-Host "";', api_nx)
        self.assertIn("location = /webhooks/api-co-id/native", api_nx)
        self.assertIn("if ($request_method != POST) { return 404; }", api_nx)
        self.assertIn("location / {\n        return 404;", api_nx)

        self.assertIn("listen 127.0.0.1:8793;", adm_nx)
        self.assertIn("proxy_set_header Host admin.biconnect.click;", adm_nx)
        self.assertIn("http://127.0.0.1:8794", cf_tpl)
        self.assertIn("admin.biconnect.click", cf_tpl)

    def test_origin_security_cache_headers_and_meta_body_cap_and_login_rate_limit(self):
        client = self.make_client("https://api.biconnect.click")
        for path in ("/health", "/packages"):
            resp = client.get(path)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("cache-control"), "no-store")
            self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(resp.headers.get("x-frame-options"), "DENY")
            self.assertEqual(resp.headers.get("referrer-policy"), "strict-origin-when-cross-origin")

        too_large = client.post("/webhooks/meta", content=b"x" * 65537)
        self.assertEqual(too_large.status_code, 413)

        admin_client = self.make_client("https://admin.biconnect.click")
        for _ in range(5):
            r = admin_client.get("/admin/me", auth=("biconnect_ops", "wrong-password-test"))
            self.assertEqual(r.status_code, 401)
        locked = admin_client.get("/admin/me", auth=("biconnect_ops", self.admin_password))
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(locked.headers.get("retry-after"), "60")

    def test_security_headers_preserve_existing_downstream_headers(self):
        downstream = [
            (b"Cache-Control", b"private, max-age=60"),
            (b"X-Frame-Options", b"SAMEORIGIN"),
        ]
        merged = dict((k.lower(), v) for k, v in _with_default_security_headers(downstream))
        self.assertEqual(merged[b"cache-control"], b"private, max-age=60")
        self.assertEqual(merged[b"x-frame-options"], b"SAMEORIGIN")
        self.assertEqual(merged[b"x-content-type-options"], b"nosniff")
        self.assertEqual(merged[b"referrer-policy"], b"strict-origin-when-cross-origin")

    def test_meta_webhook_streaming_64kb_boundary_signature_and_early_abort(self):
        client = self.make_client("https://api.biconnect.click")
        base_payload = b'{"object":"whatsapp_business_account","entry":[]}'
        # 1. Exact 65536-byte valid JSON payload with valid signature passes at boundary
        exact_64k = base_payload + b" " * (65536 - len(base_payload))
        self.assertEqual(len(exact_64k), 65536)
        exact_sig = "sha256=" + hmac.new(self.meta_secret.encode("utf-8"), exact_64k, hashlib.sha256).hexdigest()
        ok_boundary = client.post("/webhooks/meta", content=exact_64k, headers={"X-Hub-Signature-256": exact_sig})
        self.assertEqual(ok_boundary.status_code, 200)
        self.assertEqual(ok_boundary.headers.get("cache-control"), "no-store")
        self.assertEqual(ok_boundary.headers.get("x-content-type-options"), "nosniff")

        # 2. Invalid signature below limit still returns 403
        below_invalid = client.post("/webhooks/meta", content=base_payload, headers={"X-Hub-Signature-256": "sha256=" + "f" * 64})
        self.assertEqual(below_invalid.status_code, 403)

        # 3. Direct ASGI chunked stream aborts cleanly on chunk > 65536 without consuming huge trailing chunk
        import asyncio

        app = create_app(self.make_prod_settings())
        chunks = [
            {"type": "http.request", "body": b"a" * 32768, "more_body": True},
            {"type": "http.request", "body": b"b" * 32769, "more_body": True},
            {"type": "http.request", "body": b"c" * 1_000_000, "more_body": False},
        ]
        consumed = 0
        sent_messages: list[dict] = []

        async def fake_receive():
            nonlocal consumed
            msg = chunks[consumed]
            consumed += 1
            return msg

        async def fake_send(message):
            sent_messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "https",
            "path": "/webhooks/meta",
            "raw_path": b"/webhooks/meta",
            "query_string": b"",
            "headers": [(b"host", b"api.biconnect.click"), (b"content-type", b"application/json")],
            "client": ("127.0.0.1", 54321),
            "server": ("api.biconnect.click", 443),
        }

        async def run_asgi():
            await app(scope, fake_receive, fake_send)

        _run_coro(run_asgi())
        self.assertEqual(consumed, 2)  # Aborted immediately before reading the 1MB third chunk
        start_msg = next(m for m in sent_messages if m["type"] == "http.response.start")
        self.assertEqual(start_msg["status"], 413)


if __name__ == "__main__":
    unittest.main()
