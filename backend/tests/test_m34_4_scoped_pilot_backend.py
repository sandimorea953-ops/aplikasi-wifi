"""BiConnect M34.4 — Scoped Pilot Emergency Exception, Catalog Format, Budget Auto-Lock & Webhook Tests."""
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
from app.domain.packages import BOT_PACKAGES  # noqa: E402
from app.integrations.whatsapp.direct_adapter_client import (  # noqa: E402
    DEFAULT_DEV_ADAPTER_API_KEY,
    DEFAULT_DEV_ADAPTER_HMAC_SECRET,
)
from app.main import create_app  # noqa: E402


class TestM344ScopedPilotBackend(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault_path = Path(self.temp_dir.name) / "m34_4_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m34_4_orders.sqlite"
        self.stop_file = Path(self.temp_dir.name) / "pilot.stop"
        self.stop_file.write_text("M30_4_TRIAL_COMPLETED", encoding="utf-8")
        self._env_backup = dict(os.environ)
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        get_settings.cache_clear()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env_backup)
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _sign(self, raw_body: bytes) -> dict[str, str]:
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

    def test_01_scoped_pilot_exception_catalog_format_and_auto_lock(self):
        settings = Settings(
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
        app = create_app(settings)
        with TestClient(app) as client:
            mgr = app.state.baileys_lifecycle
            mgr.handle_connection_update(
                connection_status="open",
                authenticated_account=BOT_NUMBER_E164,
                session_valid=True,
                session_id="session_m34_1_6285121114667",
            )

            # Without explicit exception flag, activation blocked by stop file
            act_default = client.post(
                "/webhooks/direct-adapter/pilot/activate",
                content=json.dumps({
                    "pilot_id": "PILOT-M34-1-CATALOG-001",
                    "approval_reference": "M34-4-DEFAULT",
                    "max_outbound_replies": 2,
                    "duration_minutes": 10,
                    "allow_emergency_stop_pilot_exception": False,
                }).encode("utf-8"),
                headers=self._sign(json.dumps({
                    "pilot_id": "PILOT-M34-1-CATALOG-001",
                    "approval_reference": "M34-4-DEFAULT",
                    "max_outbound_replies": 2,
                    "duration_minutes": 10,
                    "allow_emergency_stop_pilot_exception": False,
                }).encode("utf-8")),
            )
            self.assertEqual(act_default.status_code, 403)

            # Activate with narrowly scoped exception while stop file stays present
            body_act = json.dumps({
                "pilot_id": "PILOT-M34-1-CATALOG-001",
                "approval_reference": "M34-4-OP-2026-12-02",
                "max_outbound_replies": 2,
                "duration_minutes": 10,
                "allow_emergency_stop_pilot_exception": True,
            }).encode("utf-8")
            act_ok = client.post("/webhooks/direct-adapter/pilot/activate", content=body_act, headers=self._sign(body_act))
            self.assertEqual(act_ok.status_code, 200)
            self.assertTrue(act_ok.json()["health"]["emergency_stop_active"])
            self.assertTrue(act_ok.json()["health"]["outbound_messaging_enabled"])

            # Out-of-scope Beli blocked
            b_beli = json.dumps({"message_id": "m-beli", "sender": APPROVED_TEST_CUSTOMER_E164, "text": "Beli"}).encode("utf-8")
            r_beli = client.post("/webhooks/direct-adapter/inbound", content=b_beli, headers=self._sign(b_beli)).json()
            self.assertFalse(r_beli["outbound_permitted"])
            self.assertIsNone(r_beli["reply_text"])

            # Halo -> main menu
            b_halo = json.dumps({"message_id": "m-halo", "sender": APPROVED_TEST_CUSTOMER_E164, "text": "Halo"}).encode("utf-8")
            r_halo = client.post("/webhooks/direct-adapter/inbound", content=b_halo, headers=self._sign(b_halo)).json()
            self.assertTrue(r_halo["outbound_permitted"])
            self.assertIn("Welcome to BiConnect.", r_halo["reply_text"])

            d1 = json.dumps({"recipient": APPROVED_TEST_CUSTOMER_E164, "message_id": "wa-out-1", "permitted": True}).encode("utf-8")
            self.assertEqual(client.post("/webhooks/direct-adapter/pilot/record-dispatch", content=d1, headers=self._sign(d1)).status_code, 200)

            # Katalog -> 10 packages with quotas, validity, device limits & BOT_30HARI_150GB_1HP = Rp35.000
            b_kat = json.dumps({"message_id": "m-kat", "sender": APPROVED_TEST_CUSTOMER_E164, "text": "Katalog"}).encode("utf-8")
            r_kat = client.post("/webhooks/direct-adapter/inbound", content=b_kat, headers=self._sign(b_kat)).json()
            self.assertTrue(r_kat["outbound_permitted"])
            kat_text = r_kat["reply_text"]
            for p in BOT_PACKAGES:
                self.assertIn(p.code, kat_text)
                self.assertIn(f"{p.max_devices} HP", kat_text)
            self.assertIn("Rp35.000", kat_text)

            d2 = json.dumps({"recipient": APPROVED_TEST_CUSTOMER_E164, "message_id": "wa-out-2", "permitted": True}).encode("utf-8")
            rec2 = client.post("/webhooks/direct-adapter/pilot/record-dispatch", content=d2, headers=self._sign(d2)).json()
            # Automatically locks back to blocked after 2nd reply
            self.assertEqual(rec2["sent_count"], 2)
            self.assertFalse(rec2["health"]["outbound_messaging_enabled"])
            self.assertTrue(self.stop_file.is_file())


if __name__ == "__main__":
    unittest.main()
