"""Milestone M32.2 — Official WhatsApp Channel Recovery, Fail-Closed Hardening & E2E Tests."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
import uuid

from dotenv import dotenv_values
from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.api import meta_webhook  # noqa: E402
from app.api.staging_webhook import get_staging_audit_events, reset_staging_webhook_state  # noqa: E402
from app.core.config import (  # noqa: E402
    APPROVED_TEST_CUSTOMER_E164,
    BOT_NUMBER_E164,
    REVOKED_TEST_CUSTOMERS_E164,
    Settings,
    get_settings,
)
from app.db.models import Base  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.domain.order_snapshot import OrderSnapshot, PaymentStatus  # noqa: E402
from app.domain.packages import BOT_PACKAGES  # noqa: E402
from app.integrations.doku.checkout import checkout_signature  # noqa: E402
from app.integrations.whatsapp.direct_adapter_client import (  # noqa: E402
    DEFAULT_DEV_ADAPTER_API_KEY,
    DEFAULT_DEV_ADAPTER_HMAC_SECRET,
    DirectAdapterClient,
)
from app.main import create_app  # noqa: E402
from app.services.official_channel_readiness import evaluate_official_channel_readiness  # noqa: E402
from app.services.outbox_worker import BiConnectOutboxWorker  # noqa: E402


class TestM322OfficialChannelRecovery(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault_path = Path(self.temp_dir.name) / "m32_2_staging_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m32_2_staging_orders.sqlite"
        self._env_backup = dict(os.environ)
        for key in list(os.environ.keys()):
            if key.startswith("BICONNECT_"):
                os.environ.pop(key, None)
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ["BICONNECT_CATALOG_MODE"] = "BOT"
        get_settings.cache_clear()
        meta_webhook._active_sessions.clear()
        meta_webhook._processed_wamids.clear()
        reset_staging_webhook_state()

        self.meta_secret = "m32-2-meta-app-secret-minimum-32-chars!"
        self.meta_verify_token = "biconnect-m32-2-verify-token-32-chars!"
        self.api_co_id_secret = "m32-2-api-co-id-webhook-secret-99887766"
        self.doku_client_id = "SANDBOX_DOKU_M32_2"
        self.doku_secret = "doku-sandbox-m32-2-secret-0123456789ab"

    def tearDown(self):
        meta_webhook._active_sessions.clear()
        meta_webhook._processed_wamids.clear()
        reset_staging_webhook_state()
        os.environ.clear()
        os.environ.update(self._env_backup)
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        base = dict(
            _env_file=None,
            environment="staging",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
            live_writes_disabled=True,
            doku_mode="sandbox",
            doku_production_enabled=False,
            doku_checkout_enabled=False,
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=SecretStr(self.doku_client_id),
            doku_checkout_secret_key=SecretStr(self.doku_secret),
            doku_mock_enabled=True,
            doku_mock_webhook_secret=SecretStr(self.doku_secret),
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            ruijie_open_api_transport_mode="MOCK",
            experimental_baileys_enabled=False,
            meta_provider_mode="MOCK",
            meta_app_secret=SecretStr(self.meta_secret),
            meta_verify_token=SecretStr(self.meta_verify_token),
            meta_phone_number_id="632034683334775",
            meta_waba_id="938285798175147",
            meta_access_token=SecretStr("MOCK_TEST_TOKEN_NOT_REAL"),
            meta_test_sender_e164=BOT_NUMBER_E164,
            meta_test_recipient_allowlist=[APPROVED_TEST_CUSTOMER_E164],
            meta_interactive_enabled=False,
            api_co_id_webhook_secret=SecretStr(self.api_co_id_secret),
            api_co_id_mode="MOCK",
            api_co_id_sender_e164=SecretStr(BOT_NUMBER_E164),
            api_co_id_test_recipient=SecretStr(APPROVED_TEST_CUSTOMER_E164),
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
            api_co_id_staging_webhook_url="https://staging-wa.biconnect.internal/webhooks/staging/api-co-id",
            meta_staging_webhook_url="https://staging-wa.biconnect.internal/webhooks/staging/meta",
            pilot_customer_allowlist=[APPROVED_TEST_CUSTOMER_E164],
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr(DEFAULT_DEV_ADAPTER_API_KEY),
            direct_adapter_hmac_secret=SecretStr(DEFAULT_DEV_ADAPTER_HMAC_SECRET),
        )
        base.update(overrides)
        return Settings(**base)

    def _sign_meta(self, payload: dict) -> tuple[bytes, str]:
        raw = json.dumps(payload).encode("utf-8")
        sig = "sha256=" + hmac.new(self.meta_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        return raw, sig

    def _meta_payload(self, *, sender: str, text: str, phone_id: str = "632034683334775") -> dict:
        return {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {
                                    "display_phone_number": BOT_NUMBER_E164,
                                    "phone_number_id": phone_id,
                                },
                                "messages": [
                                    {
                                        "from": sender,
                                        "id": f"wamid.M322_{uuid.uuid4().hex[:10]}",
                                        "timestamp": "1733110000",
                                        "type": "text",
                                        "text": {"body": text},
                                    }
                                ],
                            },
                        }
                    ]
                }
            ],
        }

    def _sign_api_co_id(self, payload: dict) -> tuple[bytes, str]:
        raw = json.dumps(payload).encode("utf-8")
        sig = hmac.new(self.api_co_id_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        return raw, sig

    def _sign_doku(self, raw_body: bytes) -> dict[str, str]:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        req_id = f"req-{uuid.uuid4().hex[:10]}"
        sig = checkout_signature(
            self.doku_client_id,
            req_id,
            ts,
            "/api/v1/payments/doku/notify",
            raw_body,
            SecretStr(self.doku_secret),
        )
        digest = base64.b64encode(hashlib.sha256(raw_body).digest()).decode()
        return {
            "Client-Id": self.doku_client_id,
            "Request-Id": req_id,
            "Request-Timestamp": ts,
            "Signature": sig,
            "Digest": digest,
            "Content-Type": "application/json",
        }

    def test_01_fail_closed_defaults_and_missing_safety_flags(self):
        fresh = Settings(_env_file=None, vault_db_path=str(self.vault_path))
        self.assertTrue(fresh.stop_sale_enabled)
        self.assertTrue(fresh.live_writes_disabled)
        self.assertEqual(fresh.doku_mode, "sandbox")
        self.assertFalse(fresh.doku_production_enabled)
        self.assertFalse(fresh.doku_checkout_enabled)
        self.assertEqual(fresh.ruijie_mode, "mock")
        self.assertFalse(fresh.ruijie_production_enabled)
        self.assertEqual(fresh.ruijie_open_api_transport_mode, "MOCK")
        self.assertEqual(fresh.api_co_id_mode, "MOCK")
        self.assertEqual(fresh.meta_provider_mode, "MOCK")
        self.assertFalse(fresh.experimental_baileys_enabled)
        self.assertIsNone(fresh.direct_adapter_test_sender)
        self.assertIsNone(fresh.direct_adapter_test_recipient)

        # Missing required safety variables in staging/production must fail closed
        ok_missing, issues_missing = fresh.validate_safe_staging_posture(env_mapping={}, require_explicit_env=True)
        self.assertFalse(ok_missing)
        self.assertGreaterEqual(len(issues_missing), 5)

        # Baileys is strictly forbidden in staging/production or for BOT_NUMBER
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, environment="staging", experimental_baileys_enabled=True)
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, environment="production", experimental_baileys_enabled=True)
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                environment="test",
                experimental_baileys_enabled=True,
                direct_adapter_test_sender=BOT_NUMBER_E164,
            )

        # A new process with unconfigured STOP_SALE blocks checkout & /orders while /health & /ready stay accessible
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        try:
            default_cfg = Settings(
                _env_file=None,
                environment="development",
                vault_db_path=str(self.vault_path),
                order_api_key=SecretStr("order-api-key-minimum-32-chars-ok"),
            )
            app = create_app(default_cfg)
            app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
            client = TestClient(app)
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 200)
            self.assertEqual(
                client.post(
                    "/orders",
                    json={"whatsapp_number": APPROVED_TEST_CUSTOMER_E164, "package_code": "BOT_1HARI_5GB"},
                    headers={"X-API-Key": "order-api-key-minimum-32-chars-ok", "Idempotency-Key": "fail-closed-1"},
                ).status_code,
                503,
            )
            self.assertEqual(
                client.post(
                    "/api/customer/orders",
                    json={"phone": APPROVED_TEST_CUSTOMER_E164, "package_code": "BOT_1HARI_5GB"},
                ).status_code,
                503,
            )
        finally:
            engine.dispose()

    def test_02_isolated_staging_template_validates_cleanly(self):
        template_path = _ROOT_DIR / "deploy" / "staging.official-whatsapp.env.example"
        self.assertTrue(template_path.is_file())
        raw_vals = {k: str(v or "") for k, v in dotenv_values(template_path).items()}
        os.environ.pop("BICONNECT_ENVIRONMENT", None)
        stg = Settings(_env_file=template_path)
        ok, issues = stg.validate_safe_staging_posture(env_mapping=raw_vals, require_explicit_env=True)
        self.assertTrue(ok, issues)
        self.assertEqual(stg.environment, "staging")
        self.assertTrue(stg.stop_sale_enabled)
        self.assertTrue(stg.live_writes_disabled)
        self.assertEqual(stg.doku_mode, "sandbox")
        self.assertEqual(stg.ruijie_mode, "mock")
        self.assertFalse(stg.experimental_baileys_enabled)
        self.assertEqual(stg.api_co_id_sender_e164.get_secret_value(), BOT_NUMBER_E164)
        self.assertEqual(stg.api_co_id_test_recipient.get_secret_value(), APPROVED_TEST_CUSTOMER_E164)
        self.assertEqual(stg.pilot_customer_allowlist, [APPROVED_TEST_CUSTOMER_E164])
        self.assertNotIn("api.biconnect.click", stg.api_co_id_staging_webhook_url or "")

    def test_03_staging_webhook_security_allowlist_bot_identity_and_replay_guards(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = self._make_settings(stop_sale_enabled=True)
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        dispatched: list[dict] = []
        app.state.whatsapp_transport = httpx.MockTransport(
            lambda req: (
                dispatched.append(json.loads(req.content.decode("utf-8"))),
                httpx.Response(200, json={"messages": [{"id": f"wamid.STG_{len(dispatched)}"}]}),
            )[1]
        )
        client = TestClient(app)
        stg_headers = {"Host": "staging-wa.biconnect.internal", "X-Forwarded-Proto": "https"}

        try:
            self.assertEqual(client.get("/webhooks/staging/health", headers=stg_headers).status_code, 200)

            # Plain HTTP forwarded header rejected in staging
            self.assertEqual(
                client.get(
                    "/webhooks/staging/health",
                    headers={"Host": "staging-wa.biconnect.internal", "X-Forwarded-Proto": "http"},
                ).status_code,
                403,
            )

            # Invalid signature rejected 403
            bad_raw, _ = self._sign_meta(self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text="Halo"))
            self.assertEqual(
                client.post(
                    "/webhooks/staging/meta",
                    content=bad_raw,
                    headers={**stg_headers, "X-Hub-Signature-256": "sha256=" + "0" * 64},
                ).status_code,
                403,
            )

            # Revoked customer (62895618314660), BOT_NUMBER as customer, and unlisted customer rejected 403
            for bad_sender in (*REVOKED_TEST_CUSTOMERS_E164, BOT_NUMBER_E164, "628111222333"):
                p_raw, p_sig = self._sign_meta(self._meta_payload(sender=bad_sender, text="Halo"))
                r = client.post(
                    "/webhooks/staging/meta",
                    content=p_raw,
                    headers={**stg_headers, "X-Hub-Signature-256": p_sig},
                )
                self.assertEqual(r.status_code, 403, bad_sender)

            # Wrong bot phone_number_id rejected 403
            wrong_bot_raw, wrong_bot_sig = self._sign_meta(
                self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text="Halo", phone_id="999999999")
            )
            self.assertEqual(
                client.post(
                    "/webhooks/staging/meta",
                    content=wrong_bot_raw,
                    headers={**stg_headers, "X-Hub-Signature-256": wrong_bot_sig},
                ).status_code,
                403,
            )

            # Replay nonce & duplicate WAMID protection
            ok_payload = self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text="Halo")
            ok_raw, ok_sig = self._sign_meta(ok_payload)
            nonce = "nonce-m322-unique-0001"
            r1 = client.post(
                "/webhooks/staging/meta",
                content=ok_raw,
                headers={**stg_headers, "X-Hub-Signature-256": ok_sig, "X-Webhook-Nonce": nonce},
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            self.assertEqual(r1.json()["reply_phase"], "MENU_REPLY")

            # Same nonce -> 409
            r_replay = client.post(
                "/webhooks/staging/meta",
                content=ok_raw,
                headers={**stg_headers, "X-Hub-Signature-256": ok_sig, "X-Webhook-Nonce": nonce},
            )
            self.assertEqual(r_replay.status_code, 409)

            # Fresh nonce + same WAMID -> duplicate ignored
            r_dup = client.post(
                "/webhooks/staging/meta",
                content=ok_raw,
                headers={**stg_headers, "X-Hub-Signature-256": ok_sig, "X-Webhook-Nonce": "nonce-m322-unique-0002"},
            )
            self.assertEqual(r_dup.status_code, 200)
            self.assertEqual(r_dup.json()["duplicates_ignored"], 1)

            # STOP_SALE=true allows navigation but blocks Beli
            for text, expected_phase in [("Paket", "PACKAGES_REPLY"), ("BOT_1HARI_5GB", "DETAIL_REPLY"), ("Beli", "STOP_SALE_BLOCKED")]:
                m_raw, m_sig = self._sign_meta(self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text=text))
                res = client.post(
                    "/webhooks/staging/meta",
                    content=m_raw,
                    headers={**stg_headers, "X-Hub-Signature-256": m_sig},
                )
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["reply_phase"], expected_phase)
            self.assertIsNone(CustomerDataStore(self.vault_path).get_latest_order_for_customer(APPROVED_TEST_CUSTOMER_E164))

            # Empty meta_test_recipient_allowlist in staging PILOT mode fails closed (0 dispatches)
            prod_host_app = create_app(
                self._make_settings(
                    meta_provider_mode="PILOT",
                    meta_test_recipient_allowlist=[],
                    pilot_customer_allowlist=[],
                )
            )
            prod_host_client = TestClient(prod_host_app)
            p_raw, p_sig = self._sign_meta(self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text="Halo"))
            blk_res = prod_host_client.post(
                "/webhooks/meta",
                content=p_raw,
                headers={"X-Hub-Signature-256": p_sig},
            )
            self.assertEqual(blk_res.status_code, 200)
            self.assertEqual(blk_res.json()["replies_dispatched"], 0)
            if getattr(prod_host_app.state, "db_engine", None) is not None:
                prod_host_app.state.db_engine.dispose()

            # Staging webhook routes MUST NOT exist when environment == 'production'
            prod_only = create_app(self._make_settings(environment="production"))
            self.assertEqual(TestClient(prod_only).get("/webhooks/staging/health").status_code, 404)
            if getattr(prod_only.state, "db_engine", None) is not None:
                prod_only.state.db_engine.dispose()

            events = get_staging_audit_events()
            self.assertTrue(any(e["event"] == "STAGING_REVOKED_CUSTOMER_BLOCKED" for e in events))
        finally:
            engine.dispose()

    def test_04_official_channel_mock_e2e_10_packages_to_sandbox_voucher_and_outbox(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = self._make_settings(
            environment="test",
            stop_sale_enabled=False,
            api_co_id_customer_burst_limit=20,
            api_co_id_global_rate_limit_per_second=50.0,
        )
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        meta_outbound: list[dict] = []
        app.state.whatsapp_transport = httpx.MockTransport(
            lambda req: (
                meta_outbound.append(json.loads(req.content.decode("utf-8"))),
                httpx.Response(200, json={"messages": [{"id": f"wamid.E2E_{len(meta_outbound)}"}]}),
            )[1]
        )
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)

        try:
            # 1. API.CO.ID staging webhook accepts Halo -> Menu
            api_payload = {
                "event": "message.received",
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "whatsapp_phone_number_id": "cmvua5domzxbljk9gl7u598tx",
                    "customer_phone": APPROVED_TEST_CUSTOMER_E164,
                    "message_id": f"m322-e2e-api-{uuid.uuid4().hex[:8]}",
                    "raw": {
                        "id": f"wamid.API_{uuid.uuid4().hex[:8]}",
                        "from": APPROVED_TEST_CUSTOMER_E164,
                        "type": "text",
                        "text": {"body": "Halo"},
                    },
                },
            }
            api_raw, api_sig = self._sign_api_co_id(api_payload)
            r_menu = client.post("/webhooks/staging/api-co-id", content=api_raw, headers={"X-Webhook-Signature": api_sig})
            self.assertEqual(r_menu.status_code, 200)
            self.assertEqual(r_menu.json()["reply_phase"], "MENU_REPLY")
            self.assertEqual(r_menu.json()["outbound_status"], "MOCK_DISPATCHED")

            # 2. Paket -> verify 10 BOT packages & select #10 (BOT_3AKUN_200GB) -> Beli
            for text, expected in [("Paket", "PACKAGES_REPLY"), ("10", "DETAIL_REPLY"), ("Beli", "BUY_SIMULATION_REPLY")]:
                raw, sig = self._sign_meta(self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text=text))
                res = client.post("/webhooks/staging/meta", content=raw, headers={"X-Hub-Signature-256": sig})
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["reply_phase"], expected)

            self.assertEqual(len(BOT_PACKAGES), 10)
            catalog_text = meta_outbound[0]["text"]["body"]
            for pkg in BOT_PACKAGES:
                self.assertIn(pkg.code, catalog_text)

            order = store.get_latest_order_for_customer(APPROVED_TEST_CUSTOMER_E164)
            self.assertIsNotNone(order)
            self.assertEqual(order.package_code, "BOT_3AKUN_200GB")
            self.assertEqual(order.price_idr, 200000)

            # Unpaid confirmation claim MUST NEVER fulfill a voucher
            claim_raw, claim_sig = self._sign_meta(self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text="konfirmasi"))
            client.post("/webhooks/staging/meta", content=claim_raw, headers={"X-Hub-Signature-256": claim_sig})
            self.assertIsNone(store.get_voucher_by_order_id(order.order_id))

            # 3. Overpayment on a separate staged order is rejected (409 -> terminal FULFILLMENT_MISMATCH);
            #    authentic DOKU sandbox webhook on customer's main order fulfills single mock voucher.
            bad_order = OrderSnapshot.from_package(
                BOT_PACKAGES[-1],
                "6285899990009",
                f"ORD-SBX-OVER-{uuid.uuid4().hex[:6].upper()}",
            )
            store.save_order(bad_order)
            over_body = json.dumps({
                "order": {"invoice_number": f"INV-{bad_order.order_id}", "amount": 999000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=over_body, headers=self._sign_doku(over_body)).status_code, 409)
            self.assertIsNone(store.get_voucher_by_order_id(bad_order.order_id))

            paid_body = json.dumps({
                "order": {"invoice_number": f"INV-{order.order_id}", "amount": 200000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            ok_doku = client.post("/api/v1/payments/doku/notify", content=paid_body, headers=self._sign_doku(paid_body))
            self.assertEqual(ok_doku.status_code, 200, ok_doku.text)

            voucher = store.get_voucher_by_order_id(order.order_id)
            self.assertIsNotNone(voucher)
            self.assertEqual(voucher.quota_mb, 204800)
            self.assertEqual(voucher.duration_minutes, 43200)
            self.assertEqual(voucher.max_devices, 3)

            # 4. Outbox dispatches strictly once to APPROVED_TEST_CUSTOMER_E164 via MockTransport
            outbox_sent: list[dict] = []
            adapter_client = DirectAdapterClient(
                settings=settings,
                transport=httpx.MockTransport(
                    lambda req: (
                        outbox_sent.append(json.loads(req.content.decode("utf-8"))),
                        httpx.Response(
                            200,
                            json={
                                "status": "DISPATCHED",
                                "idempotency_key": outbox_sent[-1]["idempotency_key"],
                                "delivery_status": "SENT",
                                "provider_message_id": "mock-m322-outbox-1",
                                "is_duplicate": False,
                            },
                        ),
                    )[1]
                ),
            )
            worker = BiConnectOutboxWorker(settings=settings, store=store, direct_adapter_client=adapter_client)
            self.assertEqual(worker.process_once()["sent"], 1)
            self.assertEqual(worker.process_once()["scanned"], 0)
            self.assertEqual(len(outbox_sent), 1)
            self.assertEqual(outbox_sent[0]["recipient"], APPROVED_TEST_CUSTOMER_E164)

            # 5. Restart recovery: clearing in-memory sessions still retrieves PAID order & voucher
            reset_staging_webhook_state()
            for cmd in ("Menu", "Status"):
                r_raw, r_sig = self._sign_meta(self._meta_payload(sender=APPROVED_TEST_CUSTOMER_E164, text=cmd))
                res = client.post("/webhooks/staging/meta", content=r_raw, headers={"X-Hub-Signature-256": r_sig})
                self.assertEqual(res.status_code, 200)
            self.assertIn(voucher.code, meta_outbound[-1]["text"]["body"])
            self.assertIn("PAID", meta_outbound[-1]["text"]["body"])
            self.assertTrue(all(m["to"] == APPROVED_TEST_CUSTOMER_E164 for m in meta_outbound))
        finally:
            engine.dispose()

    def test_05_read_only_readiness_checker_honest_verdicts(self):
        # Case A: Expired Meta 401 + Expired API.CO.ID license + production webhook only
        stop_file = Path(self.temp_dir.name) / "pilot.stop"
        stop_file.write_text("M30_4_TRIAL_COMPLETED", encoding="utf-8")

        meta_401 = httpx.MockTransport(
            lambda _r: httpx.Response(401, json={"error": {"code": 190, "message": "Session has expired"}})
        )
        api_expired = httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "cmvua5domzxbljk9gl7u598tx",
                            "phone_number_id": "632034683334775",
                            "display_phone_number": "+62 851-2111-4667",
                            "connection_status": "connected",
                            "license": {"status": "EXPIRED", "end_date": "2026-11-28T08:35:37.959Z"},
                        }
                    ]
                    if "phone-numbers" in str(req.url)
                    else [{"id": "w1", "url": "https://api.biconnect.click/webhooks/api-co-id/native", "status": "active"}]
                },
            )
        )
        stg = self._make_settings(environment="staging", api_co_id_api_key=SecretStr("test-key"))
        rep_blocked = evaluate_official_channel_readiness(
            stg,
            stop_file_path=stop_file,
            probe_external=True,
            meta_transport=meta_401,
            api_co_id_transport=api_expired,
        )
        st = rep_blocked["statuses"]
        self.assertEqual(st["META_TOKEN_STATUS"], "EXPIRED_OR_INVALID")
        self.assertEqual(st["META_WABA_STATUS"], "NOT_VERIFIED")
        self.assertEqual(st["API_CO_ID_LICENSE_STATUS"], "BLOCKED_EXPIRED")
        self.assertEqual(st["API_CO_ID_DEVICE_STATUS"], "VERIFIED")
        self.assertEqual(st["WEBHOOK_STAGING_STATUS"], "NOT_VERIFIED_PRODUCTION_ONLY")
        self.assertEqual(st["CUSTOMER_ALLOWLIST_STATUS"], "VERIFIED")
        self.assertEqual(st["OUTBOUND_READINESS"], "NOT_VERIFIED")
        self.assertEqual(st["PAYMENT_SANDBOX_STATUS"], "VERIFIED")
        self.assertEqual(st["MOCK_VOUCHER_STATUS"], "VERIFIED")
        self.assertEqual(st["EMERGENCY_STOP_STATUS"], "ACTIVE_STOPPED")

        # Case B: Live probes healthy + dedicated staging webhook + stop cleared -> INBOUND & OUTBOUND VERIFIED
        stop_file.unlink()
        meta_200 = httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"id": "632034683334775", "display_phone_number": "+62 851-2111-4667", "quality_rating": "GREEN"})
        )
        api_active = httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "cmvua5domzxbljk9gl7u598tx",
                            "phone_number_id": "632034683334775",
                            "display_phone_number": "+62 851-2111-4667",
                            "connection_status": "connected",
                            "license": {"status": "ACTIVE"},
                        }
                    ]
                    if "phone-numbers" in str(req.url)
                    else [{"id": "w2", "url": "https://staging-wa.biconnect.internal/webhooks/staging/api-co-id", "status": "active"}]
                },
            )
        )
        rep_ok = evaluate_official_channel_readiness(
            stg,
            stop_file_path=stop_file,
            probe_external=True,
            meta_transport=meta_200,
            api_co_id_transport=api_active,
        )
        self.assertEqual(rep_ok["statuses"]["META_TOKEN_STATUS"], "VERIFIED")
        self.assertEqual(rep_ok["statuses"]["META_PHONE_STATUS"], "VERIFIED")
        self.assertEqual(rep_ok["statuses"]["API_CO_ID_LICENSE_STATUS"], "VERIFIED")
        self.assertEqual(rep_ok["statuses"]["WEBHOOK_STAGING_STATUS"], "VERIFIED")
        self.assertEqual(rep_ok["statuses"]["INBOUND_READINESS"], "VERIFIED")
        self.assertEqual(rep_ok["statuses"]["OUTBOUND_READINESS"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
