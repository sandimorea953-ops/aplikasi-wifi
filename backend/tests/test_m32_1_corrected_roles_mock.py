"""Milestone M32.1 — Corrected Official WhatsApp Role Verification & MockTransport E2E Tests.

Authoritative M32.1 roles:
- BOT_NUMBER = 6285121114667 (official Meta WABA / API.CO.ID bot only; never Baileys)
- TEST_CUSTOMER_NUMBER = 6285899221961 (customer handset; never acts as BiConnect bot)

These tests run strictly offline using FastAPI TestClient, httpx.MockTransport,
DOKU sandbox signatures, and Ruijie mock mode while verifying live production safety flags.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr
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
from app.api.api_co_id_webhook import reset_webhook_state  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.domain.order_snapshot import PaymentStatus  # noqa: E402
from app.integrations.doku.checkout import checkout_signature  # noqa: E402
from app.main import create_app  # noqa: E402


BOT_NUMBER = "6285121114667"
TEST_CUSTOMER_NUMBER = "6285899221961"


class TestM321CorrectedRolesMock(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.vault_path = Path(self.temp_dir.name) / "m32_1_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m32_1_orders.sqlite"
        self._prev_env = {
            k: os.environ.get(k)
            for k in (
                "BICONNECT_ENVIRONMENT",
                "BICONNECT_VAULT_DB_PATH",
                "BICONNECT_CATALOG_MODE",
                "BICONNECT_STOP_SALE_ENABLED",
            )
        }
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ["BICONNECT_CATALOG_MODE"] = "BOT"
        os.environ.pop("BICONNECT_STOP_SALE_ENABLED", None)
        get_settings.cache_clear()
        meta_webhook._active_sessions.clear()
        meta_webhook._processed_wamids.clear()
        reset_webhook_state()

        self.meta_secret = "m32-1-meta-app-secret-32-chars-minimum"
        self.meta_verify_token = "biconnect-m32-1-verify-token-32-chars"
        self.api_co_id_secret = "m32-1-api-co-id-webhook-secret-99887766554433"
        self.doku_client_id = "SANDBOX_DOKU_M32_1"
        self.doku_secret = "doku-sandbox-m32-1-secret-0123456789abcdef01"

    def tearDown(self):
        meta_webhook._active_sessions.clear()
        meta_webhook._processed_wamids.clear()
        reset_webhook_state()
        for k, prev in self._prev_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        base = dict(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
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
            meta_provider_mode="PILOT",
            meta_app_secret=SecretStr(self.meta_secret),
            meta_verify_token=SecretStr(self.meta_verify_token),
            meta_phone_number_id="632034683334775",
            meta_access_token=SecretStr("MOCK_TEST_TOKEN_DO_NOT_USE_LIVE"),
            meta_test_sender_e164=BOT_NUMBER,
            meta_test_recipient_allowlist=[TEST_CUSTOMER_NUMBER],
            meta_interactive_enabled=False,
            api_co_id_webhook_secret=SecretStr(self.api_co_id_secret),
            api_co_id_mode="MOCK",
            api_co_id_sender_e164=SecretStr(BOT_NUMBER),
            api_co_id_test_recipient=SecretStr(TEST_CUSTOMER_NUMBER),
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
        )
        base.update(overrides)
        return Settings(**base)

    def _post_meta_inbound(
        self,
        client: TestClient,
        *,
        customer_phone: str,
        bot_phone_id: str,
        text: str,
    ):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {
                                    "display_phone_number": BOT_NUMBER,
                                    "phone_number_id": bot_phone_id,
                                },
                                "messages": [
                                    {
                                        "from": customer_phone,
                                        "id": f"wamid.M321_{uuid.uuid4().hex[:10]}",
                                        "timestamp": "1733100000",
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
        raw = json.dumps(payload).encode("utf-8")
        sig = "sha256=" + hmac.new(self.meta_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        return client.post("/webhooks/meta", content=raw, headers={"X-Hub-Signature-256": sig})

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

    def test_01_meta_mocktransport_stop_sale_enforced_with_corrected_roles(self):
        dispatched: list[dict] = []

        def capture_meta(request: httpx.Request) -> httpx.Response:
            dispatched.append({"url": str(request.url), "body": json.loads(request.content.decode("utf-8"))})
            return httpx.Response(200, json={"messages": [{"id": f"wamid.OUT_SAFE_{len(dispatched)}"}]})

        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = self._make_settings(stop_sale_enabled=True)
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        app.state.whatsapp_transport = httpx.MockTransport(capture_meta)
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)

        try:
            for msg in ("Halo", "Paket", "BOT_1HARI_5GB", "Beli"):
                resp = self._post_meta_inbound(
                    client,
                    customer_phone=TEST_CUSTOMER_NUMBER,
                    bot_phone_id="632034683334775",
                    text=msg,
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                self.assertEqual(resp.json()["replies_dispatched"], 1)

            self.assertEqual(len(dispatched), 4)
            for req in dispatched:
                self.assertIn("/632034683334775/messages", req["url"])
                self.assertEqual(req["body"]["to"], TEST_CUSTOMER_NUMBER)
            # STOP_SALE=True must prevent order and voucher creation on "Beli"
            self.assertIsNone(store.get_latest_order_for_customer(TEST_CUSTOMER_NUMBER))
            self.assertIn("stop-sale", dispatched[-1]["body"]["text"]["body"].lower())
        finally:
            engine.dispose()

    def test_02_official_channels_mocktransport_e2e_customer_to_bot_to_sandbox_voucher(self):
        dispatched: list[dict] = []

        def capture_meta(request: httpx.Request) -> httpx.Response:
            dispatched.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"messages": [{"id": f"wamid.OUT_MOCK_{len(dispatched)}"}]})

        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = self._make_settings(stop_sale_enabled=False, ruijie_mode="mock")
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        app.state.whatsapp_transport = httpx.MockTransport(capture_meta)
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)

        try:
            # 1. API.CO.ID native webhook mock check: Customer 6285899221961 -> Bot 6285121114667
            api_payload = {
                "event": "message.received",
                "timestamp": "2026-12-02T00:00:00Z",
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": TEST_CUSTOMER_NUMBER,
                    "message_id": "m321_api_mock_001",
                    "message_type": "text",
                    "raw": {
                        "id": f"wamid.API_{uuid.uuid4().hex[:8]}",
                        "from": TEST_CUSTOMER_NUMBER,
                        "timestamp": "1733100001",
                        "type": "text",
                        "text": {"body": "Halo"},
                    },
                },
            }
            api_raw = json.dumps(api_payload).encode("utf-8")
            api_sig = hmac.new(self.api_co_id_secret.encode("utf-8"), api_raw, hashlib.sha256).hexdigest()
            api_resp = client.post("/webhooks/api-co-id/native", content=api_raw, headers={"X-Webhook-Signature": api_sig})
            self.assertEqual(api_resp.status_code, 200, api_resp.text)
            self.assertEqual(api_resp.json()["outbound_status"], "MOCK_DISPATCHED")
            self.assertEqual(api_resp.json()["reply_phase"], "MENU_REPLY")

            # 2. Meta official webhook MockTransport flow: Paket -> BOT_1HARI_5GB -> Beli
            for msg in ("Paket", "BOT_1HARI_5GB", "Beli"):
                meta_resp = self._post_meta_inbound(
                    client,
                    customer_phone=TEST_CUSTOMER_NUMBER,
                    bot_phone_id="632034683334775",
                    text=msg,
                )
                self.assertEqual(meta_resp.status_code, 200, meta_resp.text)
                self.assertEqual(meta_resp.json()["replies_dispatched"], 1)

            self.assertTrue(all(d["to"] == TEST_CUSTOMER_NUMBER for d in dispatched))
            order = store.get_latest_order_for_customer(TEST_CUSTOMER_NUMBER)
            self.assertIsNotNone(order)
            self.assertEqual(order.package_code, "BOT_1HARI_5GB")
            self.assertEqual(order.price_idr, 10000)

            # 3. Authenticated DOKU sandbox payment settles -> fulfills 1 synthetic voucher for TEST_CUSTOMER_NUMBER
            paid_body = json.dumps(
                {
                    "order": {"invoice_number": f"INV-{order.order_id}", "amount": 10000, "currency": "IDR"},
                    "transaction": {"status": "SUCCESS"},
                }
            ).encode("utf-8")
            wh = client.post("/api/v1/payments/doku/notify", content=paid_body, headers=self._sign_doku(paid_body))
            self.assertEqual(wh.status_code, 200, wh.text)

            settled = store.get_order(order.order_id)
            self.assertEqual(settled.payment_status, PaymentStatus.PAID)
            voucher = store.get_voucher_by_order_id(order.order_id)
            self.assertIsNotNone(voucher)
            self.assertEqual(voucher.package_code, "BOT_1HARI_5GB")
            self.assertEqual(voucher.quota_mb, 5120)
            self.assertEqual(voucher.duration_minutes, 1440)
        finally:
            engine.dispose()

    @unittest.skipUnless(
        (_BACKEND_DIR / ".env").is_file()
        and (_ROOT_DIR / ".private" / "whatsapp-direct-adapter" / "adapter.sqlite").is_file()
        and os.getenv("BICONNECT_ISOLATED_TEST_WORKSPACE") != "true",
        # Never inspect live credentials or pilot records from the isolated test runner.
        "requires protected staging configuration and historical pilot ledger, omitted from isolated test workspaces",
    )
    def test_03_historical_m30_4_forensics_untouched_and_staging_env_safe(self):
        # Verify production safety defaults from backend/.env remain non-production & offline-mock
        staging_settings = Settings(_env_file=_BACKEND_DIR / ".env")
        self.assertEqual(staging_settings.doku_mode, "sandbox")
        self.assertFalse(staging_settings.doku_production_enabled)
        self.assertEqual(staging_settings.ruijie_mode, "mock")
        self.assertFalse(staging_settings.ruijie_production_enabled)
        self.assertEqual(staging_settings.ruijie_open_api_transport_mode, "MOCK")
        self.assertEqual(staging_settings.meta_provider_mode, "MOCK")
        self.assertEqual(staging_settings.api_co_id_sender_e164.get_secret_value(), BOT_NUMBER)
        self.assertNotIn(TEST_CUSTOMER_NUMBER, staging_settings.meta_test_recipient_allowlist or [])

        # Verify historical emergency stop marker remains active
        stop_file = _ROOT_DIR / ".private" / "api-co-id-pilot.stop"
        if stop_file.exists():
            self.assertIn("M30_4_TRIAL_COMPLETED", stop_file.read_text(encoding="utf-8"))

        # Verify historical M30.4 SQLite trial ledger remains intact and EXHAUSTED
        adapter_db = _ROOT_DIR / ".private" / "whatsapp-direct-adapter" / "adapter.sqlite"
        if adapter_db.exists():
            conn = sqlite3.connect(f"file:{adapter_db}?mode=ro", uri=True)
            try:
                rows = conn.execute(
                    "SELECT trial_id, max_submissions, consumed_count, status, provider_message_id "
                    "FROM trial_budget ORDER BY trial_id"
                ).fetchall()
                by_id = {r[0]: r for r in rows}
                self.assertIn("TRIAL-M30-4-001", by_id)
                self.assertIn("TRIAL-M30-4-002", by_id)
                self.assertEqual(by_id["TRIAL-M30-4-001"][3], "EXHAUSTED")
                self.assertEqual(by_id["TRIAL-M30-4-001"][4], "3EB0DBB3F91AB0108E1FAD")
                self.assertEqual(by_id["TRIAL-M30-4-002"][3], "EXHAUSTED")
                self.assertEqual(by_id["TRIAL-M30-4-002"][4], "3EB01916664B42E3AA36C8")
            finally:
                conn.close()

    def test_04_allowlist_blocks_unlisted_customer_in_staging_pilot_mode(self):
        dispatched: list[dict] = []

        def fail_if_called(request: httpx.Request) -> httpx.Response:
            dispatched.append({"url": str(request.url)})
            return httpx.Response(200, json={"messages": [{"id": "should-not-send"}]})

        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        try:
            # Non-test environment ("development") with current env allowlist (does not contain TEST_CUSTOMER_NUMBER)
            settings = self._make_settings(
                environment="development",
                meta_provider_mode="PILOT",
                meta_test_recipient_allowlist=["62895618314660", "15556360251", BOT_NUMBER],
                api_co_id_mode="PILOT",
                api_co_id_test_recipient=SecretStr("62895618314660"),
            )
            app = create_app(settings)
            app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
            app.state.whatsapp_transport = httpx.MockTransport(fail_if_called)
            client = TestClient(app)

            meta_resp = self._post_meta_inbound(
                client,
                customer_phone=TEST_CUSTOMER_NUMBER,
                bot_phone_id="632034683334775",
                text="Halo",
            )
            self.assertEqual(meta_resp.status_code, 200, meta_resp.text)
            self.assertEqual(meta_resp.json()["replies_dispatched"], 0)
            self.assertEqual(dispatched, [])

            api_payload = {
                "event": "message.received",
                "timestamp": "2026-12-02T00:05:00Z",
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": TEST_CUSTOMER_NUMBER,
                    "message_id": "m321_api_block_001",
                    "message_type": "text",
                    "raw": {
                        "id": f"wamid.APIBLK_{uuid.uuid4().hex[:8]}",
                        "from": TEST_CUSTOMER_NUMBER,
                        "timestamp": "1733100005",
                        "type": "text",
                        "text": {"body": "Halo"},
                    },
                },
            }
            api_raw = json.dumps(api_payload).encode("utf-8")
            api_sig = hmac.new(self.api_co_id_secret.encode("utf-8"), api_raw, hashlib.sha256).hexdigest()
            api_resp = client.post("/webhooks/api-co-id/native", content=api_raw, headers={"X-Webhook-Signature": api_sig})
            self.assertEqual(api_resp.status_code, 200, api_resp.text)
            self.assertEqual(api_resp.json()["outbound"], "blocked_allowlist")
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
