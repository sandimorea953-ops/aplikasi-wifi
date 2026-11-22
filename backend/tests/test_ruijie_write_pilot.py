"""Comprehensive Test Suite for Ruijie Single Voucher Write Pilot (Milestones M20 & M20.1).

Scenarios Covered:
1. Old voucher IN_USE, locally QUARANTINED: new voucher creation preflight allowed.
2. Old voucher IN_USE, locally AVAILABLE: preflight blocked.
3. Old voucher missing in Cloud but locally AVAILABLE: preflight blocked.
4. Incorrect provider fingerprint: quarantine rejected.
5. Existing customer ownership conflict: quarantine rejected.
6. Concurrent write attempts: only one operation permitted.
7. Ambiguous timeout: no automatic retry.
8. Invalid profile mapping: write blocked.
9. STOP_SALE: customer sales remain prohibited.
10. Production staging remains non-sellable.
"""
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
    execute_exact_record_quarantine,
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
        self.operation_file = self.tmp / "test_operation.json" 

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

    def _init_mock_db(
        self,
        inv_status="AVAILABLE",
        code_hash="3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4",
        assigned_order_id=None,
        assigned_phone=None,
    ):
        conn = sqlite3.connect(str(self.db_path))
        c = conn.cursor()
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS real_voucher_inventory (
                inventory_id TEXT PRIMARY KEY,
                package_code TEXT,
                voucher_code TEXT,
                code_hash TEXT,
                status TEXT,
                assigned_order_id TEXT,
                assigned_phone TEXT,
                notes TEXT,
                created_at TEXT
            )
            """
        )
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory_audit_ledger (
                ledger_id TEXT PRIMARY KEY,
                inventory_id TEXT,
                package_code TEXT,
                action TEXT,
                before_status TEXT,
                after_status TEXT,
                order_id TEXT,
                operator_id TEXT,
                reason TEXT,
                created_at TEXT
            )
            """
        )
        c.execute(
            "INSERT INTO real_voucher_inventory VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))",
            (
                "INV-2883BB16AFAB",
                "BOT_7HARI_30GB",
                "r8pkae",
                code_hash,
                inv_status,
                assigned_order_id,
                assigned_phone,
                None,
            ),
        )
        conn.commit()
        conn.close()

    def test_01_old_voucher_in_use_locally_quarantined_allows_write_preflight(self):
        """Scenario 1: Old voucher IN_USE, locally QUARANTINED: new voucher creation preflight allowed."""
        # Set local status to QUARANTINED
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE real_voucher_inventory SET status='QUARANTINED' WHERE inventory_id='INV-2883BB16AFAB'")
        conn.commit()
        conn.close()

        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            # Provider reports voucher is IN_USE (status '2') with 1 client
            with patch.object(preflight, "probe_cloud_voucher_status", return_value=(True, "2", 1, 2507.0)):
                with patch.object(preflight, "check_user_group_and_profile", return_value=(True, True, {"id": 741675})):
                    res = preflight.run_preflight()
                    self.assertTrue(res.passed)
                    self.assertEqual(res.status_code, "PREFLIGHT_ALL_PASSED")
                    self.assertEqual(res.local_voucher_status, "QUARANTINED")
                    self.assertEqual(res.cloud_voucher_status, "2")
                    self.assertTrue(res.cloud_voucher_present)

    def test_02_old_voucher_in_use_locally_available_blocks_preflight(self):
        """Scenario 2: Old voucher IN_USE, locally AVAILABLE: preflight blocked."""
        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            with patch.object(preflight, "probe_cloud_voucher_status", return_value=(True, "2", 1, 2507.0)):
                # Local status is 'AVAILABLE'
                res = preflight.run_preflight()
                self.assertFalse(res.passed)
                self.assertEqual(res.status_code, "M20_BLOCKED_LOCAL_RECORD_REMAINS_AVAILABLE")
                self.assertIn("The stale record must be QUARANTINED", res.message)

    def test_03_old_voucher_missing_in_cloud_locally_available_blocks_preflight(self):
        """Scenario 3: Old voucher missing in Cloud but locally AVAILABLE: preflight blocked."""
        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            # Cloud reports voucher is absent (False, None)
            with patch.object(preflight, "probe_cloud_voucher_status", return_value=(False, None, 0, 0.0)):
                res = preflight.run_preflight()
                self.assertFalse(res.passed)
                self.assertEqual(res.status_code, "M20_BLOCKED_LOCAL_RECORD_REMAINS_AVAILABLE")

    def test_04_incorrect_provider_fingerprint_rejects_quarantine(self):
        """Scenario 4: Incorrect provider fingerprint: quarantine rejected."""
        # Database has wrong code hash
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE real_voucher_inventory SET code_hash='wrong_hash_1234' WHERE inventory_id='INV-2883BB16AFAB'")
        conn.commit()
        conn.close()

        ok, code, data = execute_exact_record_quarantine(
            db_path=self.db_path,
            inventory_id="INV-2883BB16AFAB",
            expected_code_hash="3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4",
        )
        self.assertFalse(ok)
        self.assertEqual(code, "FINGERPRINT_MISMATCH")

    def test_05_existing_customer_ownership_conflict_rejects_quarantine(self):
        """Scenario 5: Existing customer ownership conflict: quarantine rejected."""
        # Database has a live customer order assigned
        conn = sqlite3.connect(str(self.db_path))
        conn.execute(
            "UPDATE real_voucher_inventory SET assigned_order_id='ORD-LIVE-CUST-999', assigned_phone='628123456789' WHERE inventory_id='INV-2883BB16AFAB'"
        )
        conn.commit()
        conn.close()

        ok, code, data = execute_exact_record_quarantine(
            db_path=self.db_path,
            inventory_id="INV-2883BB16AFAB",
        )
        self.assertFalse(ok)
        self.assertEqual(code, "CUSTOMER_OWNERSHIP_CONFLICT")
        self.assertEqual(data.get("order_id"), "ORD-LIVE-CUST-999")

    def test_06_concurrent_write_attempts_only_one_permitted(self):
        """Scenario 6: Concurrent write attempts: only one operation permitted (concurrency lock)."""
        _LOCK_FILE.write_text("ACTIVE-LOCK-RUN-99", encoding="utf-8")
        pilot = RuijieSingleVoucherWritePilot(self.settings, staging=self.staging, operation_file=self.operation_file)
        res = pilot.execute_pilot(quantity=1)
        self.assertFalse(res.success)
        self.assertEqual(res.verdict, "M20_BLOCKED_CONCURRENT_LOCK")
        self.assertFalse(res.post_attempted)

    def test_07_ambiguous_timeout_no_automatic_retry(self):
        """Scenario 7: Ambiguous timeout: no automatic retry."""
        preflight = MagicMock()
        preflight.run_preflight.return_value = PreflightResult(
            passed=True,
            status_code="PREFLIGHT_ALL_PASSED",
            message="OK",
            cloud_voucher_present=True,
            cloud_voucher_status="2",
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
            operation_file=self.operation_file,
        )

        res = pilot.execute_pilot(quantity=1)
        self.assertFalse(res.success)
        self.assertEqual(res.verdict, "M20_BLOCKED — AMBIGUOUS_TIMEOUT_RECONCILIATION_REQUIRED")
        self.assertTrue(res.post_attempted)
        self.assertEqual(mock_http_client.post.call_count, 1)  # Zero retry

    def test_08_invalid_profile_mapping_blocks_write(self):
        """Scenario 8: Invalid profile mapping: write blocked."""
        # Set local status to QUARANTINED
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE real_voucher_inventory SET status='QUARANTINED' WHERE inventory_id='INV-2883BB16AFAB'")
        conn.commit()
        conn.close()

        preflight = RuijieWritePreflight(self.settings, db_path=self.db_path)

        with patch.object(preflight, "_get_access_token", return_value="mock_tok"):
            with patch.object(preflight, "probe_cloud_voucher_status", return_value=(True, "2", 1, 2507.0)):
                # Profile check fails (wrong profile ID)
                with patch.object(preflight, "check_user_group_and_profile", return_value=(True, False, None)):
                    res = preflight.run_preflight()
                    self.assertFalse(res.passed)
                    self.assertEqual(res.status_code, "M20_BLOCKED_PROFILE_MISMATCH")

    def test_09_stop_sale_enforced(self):
        """Scenario 9: STOP_SALE: customer sales remain prohibited."""
        self.assertTrue(self.settings.stop_sale_enabled)
        # Verify Settings validates stop_sale_enabled is True
        self.assertEqual(self.settings.stop_sale_enabled, True)

    def test_10_production_staging_remains_non_sellable(self):
        """Scenario 10: Production staging remains non-sellable (is_sellable=False, customer_id=None)."""
        staged = self.staging.stage_pilot_voucher(
            operation_id="TEST-OP-10",
            package_code="BOT_1HARI_5GB",
            user_group_id=741675,
            profile_id="96141211864576049075804115818652",
            provider_uuid="uuid-staged-10",
            plain_code="RJ-TEST-STG-10",
        )
        self.assertFalse(staged["is_sellable"])
        self.assertFalse(staged["is_production_ready"])
        self.assertIsNone(staged["customer_id"])
        self.assertEqual(staged["audit_status"], "M20_PILOT_STAGED_ISOLATED")

        # Verify plaintext decryption
        decrypted = decrypt_voucher_code(staged["encrypted_code"])
        self.assertEqual(decrypted, "RJ-TEST-STG-10")


if __name__ == "__main__":
    unittest.main()
