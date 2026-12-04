"""BiConnect M34.1 — Preflight, QR Activation Failure Preservation, and Scoped Pilot Gate Tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_M30_4_ADAPTER_DB = _ROOT_DIR / ".private" / "whatsapp-direct-adapter" / "adapter.sqlite"
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings, get_settings  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager  # noqa: E402
from app.services.m34_1_preflight import run_m34_1_preflight  # noqa: E402


class TestM341PairingAndPilotGates(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault_path = Path(self.temp_dir.name) / "m34_1_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m34_1_orders.sqlite"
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
            whatsapp_provider="baileys",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
            live_writes_disabled=True,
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

    @unittest.skipUnless(
        _M30_4_ADAPTER_DB.is_file()
        and os.getenv("BICONNECT_ISOLATED_TEST_WORKSPACE") != "true",
        "requires protected historical M30.4 pilot ledger, omitted from isolated test workspaces",
    )
    def test_01_live_workspace_preflight_preserves_m30_4_and_stop_file(self):
        report = run_m34_1_preflight(_ROOT_DIR)
        checks = report["checks"]
        self.assertEqual(checks["1_repository_integrity"]["status"], "PASS")
        self.assertEqual(checks["5_hmac_bearer_and_m30_4_atomic_guards"]["status"], "PASS")
        trial_ids = {t["trial_id"]: t["status"] for t in checks["5_hmac_bearer_and_m30_4_atomic_guards"]["historical_m30_4_preserved"]}
        self.assertEqual(trial_ids.get("TRIAL-M30-4-001"), "EXHAUSTED")
        self.assertEqual(trial_ids.get("TRIAL-M30-4-002"), "EXHAUSTED")
        self.assertEqual(checks["6_emergency_stop_active"]["status"], "ACTIVE")
        self.assertEqual(checks["7_live_outbound_disabled"]["status"], "PASS")
        self.assertEqual(checks["12_catalog_registry_ten_products"]["sku_count"], 10)
        self.assertEqual(checks["12_catalog_registry_ten_products"]["bot_30hari_150gb_1hp_price_idr"], 35000)

    def test_02_catalog_init_failure_preserves_paired_session_safely(self):
        mgr = BaileysCatalogLifecycleManager(
            settings=self._make_settings(baileys_live_outbound_authorized=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )
        with patch.object(mgr, "_load_and_verify_catalog", return_value=(False, "SIMULATED_CATALOG_LOAD_ERROR", {})):
            res = mgr.handle_connection_update(
                connection_status="open",
                authenticated_account=BOT_NUMBER_E164,
                session_valid=True,
                session_id="paired-session-kept",
            )
        self.assertFalse(res["activated"])
        self.assertTrue(res["paired"])
        self.assertFalse(res["catalog_initialized"])
        h = mgr.get_whatsapp_health()
        self.assertTrue(h["states"]["PAIRED"])
        self.assertFalse(h["states"]["CATALOG_INITIALIZED"])
        self.assertFalse(h["inbound_processing_enabled"])
        self.assertFalse(h["outbound_messaging_enabled"])

    def test_03_scoped_pilot_m34_1_gates_commands_expiry_and_auto_lock(self):
        settings = self._make_settings(baileys_live_outbound_authorized=True)
        mgr = BaileysCatalogLifecycleManager(
            settings=settings,
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )
        mgr.handle_connection_update(
            connection_status="open",
            authenticated_account=BOT_NUMBER_E164,
            session_valid=True,
        )

        # Proposal starts PENDING_OPERATOR_APPROVAL
        prop = mgr.propose_pilot_authorization()
        self.assertEqual(prop["pilot_id"], "PILOT-M34-1-CATALOG-001")
        self.assertEqual(prop["max_outbound_replies"], 2)
        self.assertEqual(prop["max_duration_minutes"], 10)
        self.assertEqual(prop["allowed_commands"], ["Halo", "Katalog"])

        # Reject historical M30.4 / M32 approvals
        self.assertFalse(
            mgr.activate_scoped_pilot(
                pilot_id="TRIAL-M30-4-001",
                approval_reference="OLD",
            )["authorized"]
        )
        self.assertFalse(
            mgr.activate_scoped_pilot(
                pilot_id="PILOT-M34-1-CATALOG-001",
                approval_reference="PILOT-M32-STAGE-001",
            )["authorized"]
        )
        # Reject exceeding 10 min or 2 replies
        self.assertFalse(
            mgr.activate_scoped_pilot(
                pilot_id="PILOT-M34-1-CATALOG-001",
                approval_reference="FRESH-OP-M34-1",
                duration_minutes=15,
            )["authorized"]
        )
        self.assertFalse(
            mgr.activate_scoped_pilot(
                pilot_id="PILOT-M34-1-CATALOG-001",
                approval_reference="FRESH-OP-M34-1",
                max_outbound_replies=3,
            )["authorized"]
        )
        # Reject while emergency stop active
        self.assertEqual(
            mgr.activate_scoped_pilot(
                pilot_id="PILOT-M34-1-CATALOG-001",
                approval_reference="FRESH-OP-M34-1",
            )["reason"],
            "EMERGENCY_STOP_ACTIVE",
        )

        # Temporarily unlink test temp stop file -> activate scoped pilot cleanly
        self.stop_file.unlink()
        act = mgr.activate_scoped_pilot(
            pilot_id="PILOT-M34-1-CATALOG-001",
            approval_reference="FRESH-OP-M34-1",
            max_outbound_replies=2,
            duration_minutes=10,
        )
        self.assertTrue(act["authorized"])

        # Halo & Katalog permitted; purchase ("Beli") or unselected command ("Cek Voucher") blocked!
        r_halo = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="p-1", text="Halo")
        self.assertTrue(r_halo["outbound_permitted"])
        r_kat = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="p-2", text="Katalog")
        self.assertTrue(r_kat["outbound_permitted"])
        r_beli = mgr.handle_customer_message(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="p-3", text="Beli")
        self.assertFalse(r_beli["outbound_permitted"])
        self.assertEqual(r_beli["outbound_block_reason"], "PILOT_COMMAND_OUT_OF_SCOPE_NO_PURCHASE")

        # Record 2 replies -> 3rd auto-locks pilot back to blocked state
        self.assertTrue(mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-p-1")["permitted"])
        self.assertTrue(mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-p-2")["permitted"])
        d3 = mgr.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-p-3")
        self.assertFalse(d3["permitted"])
        self.assertEqual(d3["reason"], "OUTBOUND_SEND_BUDGET_EXHAUSTED")
        self.assertFalse(mgr.get_whatsapp_health()["outbound_messaging_enabled"])

        # Expired 10-minute pilot auto-locks even with remaining budget
        mgr2 = BaileysCatalogLifecycleManager(
            settings=settings,
            store=CustomerDataStore(db_path=self.vault_path),
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
        )
        past = datetime.now(timezone.utc) - timedelta(minutes=11)
        mgr2._init_tables()
        with mgr2.store._get_connection() as conn:
            conn.execute(
                "UPDATE m34_outbound_budget SET authorized = 1, max_outbound = 5, sent_count = 0, expires_at = ? WHERE budget_id = 'BAILEYS_LIVE_PILOT'",
                (past.isoformat(),),
            )
            conn.commit()
        exp_check = mgr2.record_outbound_dispatch(APPROVED_TEST_CUSTOMER_E164, "out-exp")
        self.assertFalse(exp_check["permitted"])
        self.assertEqual(exp_check["reason"], "PILOT_EXPIRED")

    def test_04_provider_isolation_baileys_and_health_endpoints(self):
        settings = self._make_settings(whatsapp_provider="baileys")
        self.assertEqual(settings.whatsapp_provider, "baileys")
        app = create_app(settings)
        client = TestClient(app)
        h = client.get("/health/whatsapp").json()
        self.assertEqual(h["provider"], "baileys")
        self.assertTrue(h["stop_sale_enabled"])
        self.assertFalse(h["outbound_messaging_enabled"])


if __name__ == "__main__":
    unittest.main()
