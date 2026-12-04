"""BiConnect M34.3 — JID Normalization, Idempotent Webhook Sync, and Linked-Device Creds Detection Tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_M34_CREDS_FILE = (
    _ROOT_DIR
    / ".private"
    / "whatsapp-direct-adapter"
    / "session_m34_1_6285121114667"
    / "creds.json"
)
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.config import BOT_NUMBER_E164, Settings, get_settings  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager, _digits  # noqa: E402
from app.services.m34_1_preflight import run_m34_1_preflight  # noqa: E402


class TestM343JidAndPreflight(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault_path = Path(self.temp_dir.name) / "m34_3_vault.sqlite"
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

    def test_01_jid_device_suffix_normalizes_and_idempotent_reconcile_succeeds(self):
        self.assertEqual(_digits("6285121114667:1@s.whatsapp.net"), BOT_NUMBER_E164)
        self.assertEqual(_digits("085121114667"), BOT_NUMBER_E164)

        settings = Settings(
            _env_file=None,
            environment="test",
            whatsapp_provider="baileys",
            catalog_mode="BOT",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
            live_writes_disabled=True,
            doku_mode="sandbox",
            ruijie_mode="mock",
            experimental_baileys_enabled=True,
            baileys_bot_catalog_enabled=True,
            baileys_live_outbound_authorized=False,
            direct_adapter_enabled=True,
            direct_adapter_test_sender=BOT_NUMBER_E164,
            api_co_id_pilot_stop_file=str(self.stop_file),
        )
        mgr = BaileysCatalogLifecycleManager(
            settings=settings,
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )

        # First webhook open with full Baileys v7 JID device suffix
        res1 = mgr.handle_connection_update(
            connection_status="open",
            authenticated_account="6285121114667:1@s.whatsapp.net",
            session_valid=True,
            session_id="session_m34_1_6285121114667",
        )
        self.assertTrue(res1["activated"])
        self.assertEqual(res1["catalog_package_count"], 10)

        # Idempotent reconciliation repeat must preserve single-row state without duplicating init
        res2 = mgr.handle_connection_update(
            connection_status="open",
            authenticated_account="6285121114667:1@s.whatsapp.net",
            session_valid=True,
            session_id="session_m34_1_6285121114667",
        )
        self.assertTrue(res2["activated"])
        self.assertEqual(res2.get("already_initialized"), True)

        health = mgr.get_whatsapp_health()
        self.assertEqual(health["authenticated_bot_number"], BOT_NUMBER_E164)
        self.assertTrue(health["catalog_initialized"])
        self.assertEqual(health["catalog_package_count"], 10)
        self.assertFalse(health["outbound_messaging_enabled"])
        self.assertTrue(health["emergency_stop_active"])

    @unittest.skipUnless(
        _M34_CREDS_FILE.is_file()
        and os.getenv("BICONNECT_ISOLATED_TEST_WORKSPACE") != "true",
        "requires protected linked-device credentials, omitted from isolated test workspaces",
    )
    def test_02_preflight_detects_baileys_v7_linked_creds_even_with_registered_false(self):
        report = run_m34_1_preflight(_ROOT_DIR)
        c2 = report["checks"]["2_existing_baileys_auth_state"]
        # Live workspace session_m34_1_6285121114667 exists and has me.id=6285121114667:1@s.whatsapp.net
        self.assertEqual(c2["status"], "PAIRED_SESSION_PRESENT")
        self.assertTrue(c2["bot_number_paired"])
        self.assertTrue(c2["creds_file_present"])
        self.assertTrue(c2["paired_account_matches_bot"])
        self.assertIn("creds_registered_flag", c2)


if __name__ == "__main__":
    unittest.main()
