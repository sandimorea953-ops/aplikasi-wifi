"""Comprehensive Unit & Preflight Test Suite for Ruijie Single Voucher Write Pilot (M20)."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.services.ruijie_write_pilot import (
    RuijieSingleVoucherWritePilot,
    RuijieWritePreflight,
    SecureVoucherStaging,
    PreflightResult,
    _LOCK_FILE,
)
from app.core.voucher_crypto import decrypt_voucher_code


class RuijieWritePilotTestSuite(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.tmp = Path(self.temp_dir.name)

        # Setup mock db
        self.db_path = self.tmp / "test_vault.sqlite"
        self._init_mock_db()

        # Setup mock settings
        self.settings = Settings(
            environment="test",
            database_url=None,
            ruijie_open_api_app_id=SecretStr("mock_app_id"),
            ruijie_open_api_secret=SecretStr("mock_secret"),
            ruijie_open_api_bootstrap_marker=SecretStr("mock_bootstrap_token"),
            ruijie_open_api_group_id=8141116,
            stop_sale_enabled=True,
        )

        self.staging_file = self.tmp / "staged.json"
        self.staging = SecureVoucherStaging(self.staging_file)

        # Clean lock file if leftover
        if _LOCK_FILE.exists():
            try:
                _LOCK_FILE.unlink()
            except Exception:
                pass

    def tearDown(self):
        if _LOCK_FILE.exists():
            try:
                _LOCK_FILE.unlink()
            except Exception:
                pass

    def _init_mock_db(self, inv_status="AVAILABLE"):
        conn = sqlite3.connect(str(self.db_path))
        c = conn.cursor()
        c.execute(
            """
            CREATE TABLE real_voucher_inventory (
                inventory_id TEXT PRIMARY KEY,
                package_code TEXT,
                status TEXT,
                batch_id TEXT
            )
            """
        )
        c.execute(
            "INSERT INTO real_voucher_inventory VALUES (?, ?, ?, ?)",
            ("INV-2883BB16AFAB", "BOT_7HARI_30GB", inv_status, "PILOT-M16.7-20261120-B01"),
        )
        conn.commit()
        conn.close()

    def test_01_preflight_fails_when_cloud_voucher_still_present(self):
        """Phase 0: Preflight must block write if deleted voucher is still present on Ruijie Cloud."""
        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        # Mock token acquisition and cloud voucher list containing target UUID
        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            with patch.object(preflight, "check_cloud_voucher_absence", return_value=(False, "2")):
                res = preflight.run_preflight()
                self.assertFalse(res.passed)
                self.assertEqual(res.status_code, "M20_BLOCKED_CLOUD_VOUCHER_STILL_PRESENT")
                self.assertTrue(res.cloud_voucher_present)
                self.assertEqual(res.cloud_voucher_status, "2")
                self.assertIn("NOT deleted from Ruijie Cloud", res.message)

    def test_02_preflight_fails_when_local_inventory_remains_available(self):
        """Phase 0: Preflight must block write if local/production inventory remains AVAILABLE."""
        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            with patch.object(preflight, "check_cloud_voucher_absence", return_value=(True, None)):
                # db has INV-2883BB16AFAB as 'AVAILABLE'
                res = preflight.run_preflight()
                self.assertFalse(res.passed)
                self.assertEqual(res.status_code, "M20_BLOCKED_LOCAL_RECORD_REMAINS_AVAILABLE")
                self.assertEqual(res.local_voucher_status, "AVAILABLE")
                self.assertIn("Must be QUARANTINED", res.message)

    def test_03_preflight_passes_when_cloud_absent_and_local_quarantined(self):
        """Phase 0: Preflight passes cleanly once cloud confirms absence and local record is quarantined."""
        # Update db record to QUARANTINED
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE real_voucher_inventory SET status='QUARANTINED' WHERE inventory_id='INV-2883BB16AFAB'")
        conn.commit()
        conn.close()

        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            with patch.object(preflight, "check_cloud_voucher_absence", return_value=(True, None)):
                with patch.object(preflight, "check_user_group_and_profile", return_value=(True, True, {"id": 741675})):
                    res = preflight.run_preflight()
                    self.assertTrue(res.passed)
                    self.assertEqual(res.status_code, "PREFLIGHT_ALL_PASSED")
                    self.assertEqual(res.local_voucher_status, "QUARANTINED")

    def test_04_pilot_strictly_rejects_quantity_greater_than_one(self):
        """Phase 3: The write pilot must strictly reject any quantity other than 1."""
        pilot = RuijieSingleVoucherWritePilot(self.settings, staging=self.staging)
        res = pilot.execute_pilot(quantity=5)
        self.assertFalse(res.success)
        self.assertEqual(res.verdict, "M20_BLOCKED_INVALID_QUANTITY")
        self.assertFalse(res.post_attempted)

    def test_05_pilot_concurrency_lock_prevents_simultaneous_runs(self):
        """Phase 3: Concurrency lock file blocks simultaneous write operations."""
        _LOCK_FILE.write_text("MOCK-ACTIVE-RUN", encoding="utf-8")
        pilot = RuijieSingleVoucherWritePilot(self.settings, staging=self.staging)
        res = pilot.execute_pilot(quantity=1)
        self.assertFalse(res.success)
        self.assertEqual(res.verdict, "M20_BLOCKED_CONCURRENT_LOCK")
        self.assertFalse(res.post_attempted)

    def test_06_ambiguous_timeout_prohibits_automatic_retries(self):
        """Phase 3: Network timeouts during POST must never be retried automatically."""
        # Setup clean preflight
        preflight = MagicMock()
        preflight.run_preflight.return_value = PreflightResult(
            passed=True,
            status_code="PREFLIGHT_ALL_PASSED",
            message="OK",
            cloud_voucher_present=False,
            cloud_voucher_status=None,
            local_voucher_status="QUARANTINED",
            user_group_verified=True,
            auth_profile_verified=True,
        )
        preflight._get_access_token.return_value = "mock_tok"

        mock_http_client = MagicMock()
        mock_http_client.post.side_effect = httpx.TimeoutException("Read timed out")

        pilot = RuijieSingleVoucherWritePilot(
            self.settings,
            preflight=preflight,
            staging=self.staging,
            http_client=mock_http_client,
        )

        res = pilot.execute_pilot(quantity=1)
        self.assertFalse(res.success)
        self.assertEqual(res.verdict, "M20_BLOCKED — AMBIGUOUS_TIMEOUT_RECONCILIATION_REQUIRED")
        self.assertTrue(res.post_attempted)
        # Exactly 1 call attempted, zero retries
        self.assertEqual(mock_http_client.post.call_count, 1)

    def test_07_successful_pilot_execution_and_secure_staging(self):
        """Phases 4-6: Successful creation validates response and stages in isolated AES-256-GCM vault."""
        preflight = MagicMock()
        preflight.run_preflight.return_value = PreflightResult(
            passed=True,
            status_code="PREFLIGHT_ALL_PASSED",
            message="OK",
            cloud_voucher_present=False,
            cloud_voucher_status=None,
            local_voucher_status="QUARANTINED",
            user_group_verified=True,
            auth_profile_verified=True,
        )
        preflight._get_access_token.return_value = "mock_tok"

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "code": 0,
            "msg": "OK.",
            "data": {
                "list": [
                    {
                        "uuid": "mock-uuid-987654321",
                        "codeNo": "RJ-9988-7766",
                        "status": "1",
                        "packagePrice": 10.0,
                    }
                ]
            },
        }

        mock_http_client = MagicMock()
        mock_http_client.post.return_value = mock_resp

        pilot = RuijieSingleVoucherWritePilot(
            self.settings,
            preflight=preflight,
            staging=self.staging,
            http_client=mock_http_client,
        )

        res = pilot.execute_pilot(quantity=1)
        self.assertTrue(res.success)
        self.assertEqual(res.verdict, "M20_SINGLE_VOUCHER_CREATION_VERIFIED — PRODUCTION_IMPORT_PENDING")
        self.assertTrue(res.post_attempted)
        self.assertEqual(res.provider_uuid, "mock-uuid-987654321")
        self.assertEqual(res.masked_code, "RJ-***-7766")
        self.assertTrue(res.staging_recorded)

        # Verify staged isolated holding area
        staged_items = self.staging.list_staged_vouchers()
        self.assertEqual(len(staged_items), 1)
        stg = staged_items[0]
        self.assertEqual(stg["provider_uuid"], "mock-uuid-987654321")
        self.assertFalse(stg["is_sellable"])
        self.assertIsNone(stg["customer_id"])

        # Verify AES-256-GCM ciphertext decrypts back cleanly
        decrypted = decrypt_voucher_code(stg["encrypted_code"])
        self.assertEqual(decrypted, "RJ-9988-7766")


if __name__ == "__main__":
    unittest.main()
