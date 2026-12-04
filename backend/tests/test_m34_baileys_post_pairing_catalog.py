"""BiConnect M34 Extension — Automatic Post-Pairing Baileys Catalog Activation, Recovery & Health Tests."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
import uuid

from fastapi.testclient import TestClient

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings, get_settings  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES  # noqa: E402
from app.integrations.whatsapp.direct_adapter_client import (  # noqa: E402
    DEFAULT_DEV_ADAPTER_API_KEY,
    DEFAULT_DEV_ADAPTER_HMAC_SECRET,
)
from app.main import create_app  # noqa: E402
from app.services.baileys_catalog_lifecycle import (  # noqa: E402
    REGISTERED_COMMANDS,
    BaileysCatalogLifecycleManager,
)
from app.services.whatsapp_catalog_bot import SandboxCheckoutAuthorization  # noqa: E402


class TestM34BaileysPostPairingCatalog(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault_path = Path(self.temp_dir.name) / "m34_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m34_orders.sqlite"
        self.stop_file = Path(self.temp_dir.name) / "pilot.stop"
        self.stop_file.write_text("M30_4_TRIAL_COMPLETED", encoding="utf-8")
        self._env_backup = dict(os.environ)
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        get_settings.cache_clear()
        self.store = CustomerDataStore(db_path=self.vault_path)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env_backup)
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        params = dict(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
            live_writes_disabled=True,
            use_voucher_inventory=False,
            doku_mode="sandbox",
            doku_production_enabled=False,
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            experimental_baileys_enabled=True,
            baileys_bot_catalog_enabled=True,
            baileys_live_outbound_authorized=False,
            direct_adapter_enabled=True,
            direct_adapter_test_sender=BOT_NUMBER_E164,
            api_co_id_pilot_stop_file=str(self.stop_file),
        )
        params.update(overrides)
        return Settings(**params)

    def _sign_bridge(self, raw_body: bytes) -> dict[str, str]:
        ts = str(int(time.time()))
        nonce = f"nonce-{uuid.uuid4().hex[:12]}"
        canonical = f"{ts}.{nonce}.{raw_body.decode('utf-8')}"
        sig = hmac.new(
            DEFAULT_DEV_ADAPTER_HMAC_SECRET.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return {
            "Content-Type": "application/json",
            "X-Service-Auth": f"Bearer {DEFAULT_DEV_ADAPTER_API_KEY}",
            "X-Timestamp": ts,
            "X-Nonce": nonce,
            "X-Signature": sig,
        }

    def test_01_correct_pairing_wrong_number_rejection_and_ten_package_load(self):
        mgr = BaileysCatalogLifecycleManager(
            settings=self._make_settings(),
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )

        # 1. Wrong bot number paired -> STOPS IMMEDIATELY, no catalog activation
        wrong = mgr.handle_connection_update(
            connection_status="open",
            authenticated_account="6285899221961:1@s.whatsapp.net",
            session_valid=True,
        )
        self.assertFalse(wrong["activated"])
        self.assertEqual(wrong["reason"], "WRONG_BOT_NUMBER_REJECTED")
        self.assertTrue(wrong["disconnect_required"])
        h_wrong = mgr.get_whatsapp_health()
        self.assertEqual(h_wrong["connection_status"], "REJECTED_WRONG_NUMBER")
        self.assertFalse(h_wrong["catalog_initialized"])
        self.assertFalse(h_wrong["inbound_processing_enabled"])
        self.assertFalse(h_wrong["outbound_messaging_enabled"])

        # 2. Correct BOT_NUMBER 6285121114667 -> automatic catalog initialization
        ok = mgr.handle_connection_update(
            connection_status="open",
            authenticated_account=f"{BOT_NUMBER_E164}:14@s.whatsapp.net",
            session_valid=True,
            session_id="session_m34_6285121114667",
        )
        self.assertTrue(ok["activated"])
        self.assertFalse(ok["already_initialized"])
        self.assertEqual(ok["catalog_package_count"], 10)
        self.assertEqual(ok["authenticated_bot_number"], BOT_NUMBER_E164)

        # 3. Duplicate initialization on identical open session is prevented cleanly
        dup = mgr.handle_connection_update(
            connection_status="open",
            authenticated_account=BOT_NUMBER_E164,
            session_valid=True,
            session_id="session_m34_6285121114667",
        )
        self.assertTrue(dup["activated"])
        self.assertTrue(dup["already_initialized"])

        # 4. Catalog health & exact 10-package pricing (BOT_30HARI_150GB_1HP = Rp35000)
        cat_health = mgr.get_whatsapp_catalog_health()
        self.assertEqual(cat_health["provider"], "baileys")
        self.assertTrue(cat_health["catalog_initialized"])
        self.assertEqual(cat_health["catalog_package_count"], 10)
        self.assertEqual(len(cat_health["catalog_items"]), 10)
        self.assertEqual(len({i["sku"] for i in cat_health["catalog_items"]}), 10)
        p150 = next(i for i in cat_health["catalog_items"] if i["sku"] == "BOT_30HARI_150GB_1HP")
        self.assertEqual(p150["price_idr"], 35000)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr, 35000)
        self.assertEqual(tuple(cat_health["commands_registered"]), REGISTERED_COMMANDS)

        # 5. Separated Phase 15 states: PAIRED/CATALOG_INITIALIZED/MOCK_VERIFIED=True, LIVE_*=False
        self.assertTrue(cat_health["states"]["PAIRED"])
        self.assertTrue(cat_health["states"]["CATALOG_INITIALIZED"])
        self.assertTrue(cat_health["states"]["CATALOG_MOCK_VERIFIED"])
        self.assertFalse(cat_health["states"]["LIVE_MESSAGING_AUTHORIZED"])
        self.assertFalse(cat_health["states"]["LIVE_MESSAGING_ACTIVE"])

    def test_02_commands_server_pricing_dedup_emergency_stop_and_mock_checkout(self):
        sandbox_auth = SandboxCheckoutAuthorization(
            authorized=True,
            authorization_ref="STAGE-M34-MOCK-CHECKOUT",
            sandbox_only=True,
            allowlisted_phones=(APPROVED_TEST_CUSTOMER_E164,),
        )
        mgr = BaileysCatalogLifecycleManager(
            settings=self._make_settings(baileys_live_outbound_authorized=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
            sandbox_auth=sandbox_auth,
        )
        # Before pairing: inbound conversation refused cleanly
        pre = mgr.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="pre-1",
            text="Halo",
        )
        self.assertFalse(pre["accepted"])
        self.assertEqual(pre["reason"], "CATALOG_NOT_INITIALIZED")

        mgr.handle_connection_update(
            connection_status="open",
            authenticated_account=BOT_NUMBER_E164,
            session_valid=True,
        )

        # Halo -> Main Menu (reliable numbered text for Baileys)
        r_halo = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-halo", text="Halo")
        self.assertTrue(r_halo["accepted"])
        self.assertEqual(r_halo["baileys_message"]["message_type"], "text")
        self.assertIn("Welcome to BiConnect.", r_halo["baileys_message"]["text"])
        self.assertIn("1. Lihat Paket WiFi", r_halo["baileys_message"]["text"])
        # Emergency stop still blocks live outbound despite catalog initialized
        self.assertFalse(r_halo["outbound_permitted"])
        self.assertEqual(r_halo["outbound_block_reason"], "EMERGENCY_STOP_ACTIVE")

        # Katalog -> displays all 10 packages with numbered text & confirmed Rp35.000 price
        r_kat = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-kat", text="Katalog")
        self.assertIn("BOT_30HARI_150GB_1HP", r_kat["baileys_message"]["text"])
        self.assertIn("Rp35.000", r_kat["baileys_message"]["text"])
        for p in BOT_PACKAGES:
            self.assertIn(p.code, r_kat["baileys_message"]["text"])

        # Inbound message deduplication
        r_kat_dup = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-kat", text="Katalog")
        self.assertTrue(r_kat_dup["duplicate"])

        # Select package #8 (BOT_30HARI_150GB_1HP) then purchase -> server ignores tampered price!
        r_det = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-sel", text="8")
        self.assertEqual(r_det["normalized"]["metadata"]["sku"], "BOT_30HARI_150GB_1HP")
        r_buy = mgr.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m34-buy",
            text="Beli",
            client_supplied_price_idr=100,  # Tampered client price MUST be ignored
        )
        order_id = r_buy["normalized"]["metadata"]["order_id"]
        self.assertEqual(r_buy["normalized"]["metadata"]["price_idr"], 35000)

        # Fulfill sandbox order & verify Cek Pesanan / Cek Voucher / Bantuan
        paid = mgr._bot.process_verified_sandbox_payment(
            order_id=order_id,
            payment_reference="DOKU-M34-001",
            verified_signature=True,
            paid_amount_idr=35000,
        )
        self.assertTrue(paid["ok"])
        r_ord = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-ord", text="Cek Pesanan")
        self.assertIn(order_id, r_ord["baileys_message"]["text"])
        r_vch = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-vch", text="Cek Voucher")
        self.assertIn(paid["voucher_code"], r_vch["baileys_message"]["text"])
        r_hlp = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m34-hlp", text="Bantuan")
        self.assertIn("6285121114667", r_hlp["baileys_message"]["text"])

    def test_03_restart_recovery_reconnection_budget_persistence_and_outbound_gates(self):
        mgr = BaileysCatalogLifecycleManager(
            settings=self._make_settings(baileys_live_outbound_authorized=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )
        mgr.handle_connection_update(
            connection_status="open",
            authenticated_account=BOT_NUMBER_E164,
            session_valid=True,
            session_id="session_m34_persist",
        )
        mgr.set_live_messaging_authorization(authorized=True, max_outbound_budget=2)

        # With emergency stop file present, live outbound blocked cleanly
        self.assertFalse(mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-1")["permitted"])

        # Remove stop file in temp test dir: non-allowlisted phone still blocked, allowlisted phone uses 1 of 2 budget
        self.stop_file.unlink()
        self.assertEqual(mgr.record_outbound_dispatch("628111222333", "out-bad")["reason"], "RECIPIENT_NOT_ALLOWLISTED")
        self.assertEqual(mgr.record_outbound_dispatch(BOT_NUMBER_E164, "out-self")["reason"], "RECIPIENT_NOT_ALLOWLISTED")
        d1 = mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-ok-1")
        self.assertTrue(d1["permitted"])
        self.assertEqual(d1["sent_count"], 1)

        # Simulate close -> restart recovery across fresh manager instance on same SQLite DB
        mgr.handle_connection_update(connection_status="close", session_valid=True)
        restarted_mgr = BaileysCatalogLifecycleManager(
            settings=self._make_settings(baileys_live_outbound_authorized=True),
            store=CustomerDataStore(db_path=self.vault_path),
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )
        rec = restarted_mgr.recover_on_restart()
        self.assertTrue(rec["recovered"])
        self.assertFalse(rec["requires_qr_pairing"])
        # Historical send budget counter MUST be preserved (never reset to 0 on restart!)
        self.assertEqual(rec["health"]["outbound_budget_used"], 1)
        d2 = restarted_mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-ok-2")
        self.assertTrue(d2["permitted"])
        self.assertEqual(d2["sent_count"], 2)
        d3 = restarted_mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-over-budget")
        self.assertFalse(d3["permitted"])
        self.assertEqual(d3["reason"], "OUTBOUND_SEND_BUDGET_EXHAUSTED")

    def test_04_fastapi_health_endpoints_and_signed_connection_webhook(self):
        settings = self._make_settings()
        app = create_app(settings)
        client = TestClient(app)

        # Health before connection open
        h0 = client.get("/health/whatsapp")
        self.assertEqual(h0.status_code, 200)
        b0 = h0.json()
        self.assertEqual(b0["provider"], "baileys")
        self.assertFalse(b0["catalog_initialized"])
        self.assertTrue(b0["stop_sale_enabled"])

        # Unsigned or non-allowlisted webhook calls rejected
        self.assertEqual(
            client.post("/webhooks/direct-adapter/connection-update", json={"connection_status": "open"}).status_code,
            401,
        )

        # Signed loopback connection.update (`open`, verified 6285121114667) -> auto-initializes catalog!
        raw = json.dumps(
            {
                "connection_status": "open",
                "authenticated_account": f"{BOT_NUMBER_E164}:2@s.whatsapp.net",
                "session_valid": True,
                "session_id": "m34-fastapi-session",
            }
        ).encode("utf-8")
        wh = client.post("/webhooks/direct-adapter/connection-update", content=raw, headers=self._sign_bridge(raw))
        self.assertEqual(wh.status_code, 200)
        wh_json = wh.json()
        self.assertTrue(wh_json["activated"])
        self.assertEqual(wh_json["catalog_package_count"], 10)

        # Read-only health endpoints reflect initialized catalog and zero secret leaks
        h1 = client.get("/health/whatsapp").json()
        hc = client.get("/health/whatsapp/catalog").json()
        for key in (
            "provider",
            "connection_status",
            "authenticated_bot_number",
            "catalog_initialized",
            "catalog_package_count",
            "catalog_registry_checksum",
            "last_successful_initialization",
            "inbound_processing_enabled",
            "outbound_messaging_enabled",
            "stop_sale_enabled",
        ):
            self.assertIn(key, h1)
            self.assertIn(key, hc)
        self.assertEqual(h1["provider"], "baileys")
        self.assertEqual(h1["connection_status"], "OPEN")
        self.assertEqual(h1["authenticated_bot_number"], BOT_NUMBER_E164)
        self.assertTrue(h1["catalog_initialized"])
        self.assertEqual(h1["catalog_package_count"], 10)
        self.assertTrue(h1["inbound_processing_enabled"])
        self.assertFalse(h1["outbound_messaging_enabled"])
        self.assertNotIn("session_key", json.dumps(hc))
        self.assertNotIn("direct_adapter_hmac_secret", json.dumps(hc))


if __name__ == "__main__":
    unittest.main()
