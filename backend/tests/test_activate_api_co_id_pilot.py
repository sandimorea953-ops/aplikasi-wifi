import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(ROOT / "deploy/scripts"))
from activate_api_co_id_pilot import update_env, main


class ActivateApiCoIdPilotTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="biconnect-activate-test-")
        self.addCleanup(self.temp_dir.cleanup)
        self.dir = Path(self.temp_dir.name)
        self.env_file = self.dir / "biconnect.env"
        self.key_file = self.dir / "api-key"
        self.stop_file = self.dir / "pilot.stop"
        self.backup_dir = self.dir / "backups"

        self.key_file.write_text("test_api_key_1234567890abcdef", encoding="utf-8")
        self.initial_env = (
            'BICONNECT_ENVIRONMENT="production"\n'
            'BICONNECT_API_CO_ID_MODE="MOCK"\n'
            'BICONNECT_API_CO_ID_WEBHOOK_SECRET="test_secret_1234567890"\n'
            'BICONNECT_STOP_SALE_ENABLED="true"\n'
        )
        self.env_file.write_text(self.initial_env, encoding="utf-8")

    def test_update_env_preserves_existing_keys_and_updates_targets(self):
        original = ['FOO="bar"\n', 'BICONNECT_API_CO_ID_MODE="MOCK"\n', 'BAZ="123"\n']
        updates = {"BICONNECT_API_CO_ID_MODE": "PILOT", "NEW_KEY": "val"}
        res = update_env(original, updates)
        joined = "".join(res)
        self.assertIn('FOO="bar"', joined)
        self.assertIn('BAZ="123"', joined)
        self.assertIn('BICONNECT_API_CO_ID_MODE="PILOT"', joined)
        self.assertIn('NEW_KEY="val"', joined)

    def test_dry_run_does_not_modify_env_or_create_backups(self):
        sys_argv = [
            "activate_api_co_id_pilot.py",
            "--approval-ref", "TEST-APPROVAL",
            "--consent-ref", "TEST-CONSENT",
            "--env-file", str(self.env_file),
            "--key-file", str(self.key_file),
            "--stop-file", str(self.stop_file),
            "--backup-dir", str(self.backup_dir),
            "--skip-restart",
            "--dry-run",
        ]
        import sys
        old_argv = sys.argv
        sys.argv = sys_argv
        try:
            rc = main()
            self.assertEqual(rc, 0)
            self.assertEqual(self.env_file.read_text(encoding="utf-8"), self.initial_env)
            self.assertFalse(self.backup_dir.exists())
        finally:
            sys.argv = old_argv

    def test_activation_applies_pilot_and_creates_backup(self):
        self.stop_file.touch()
        sys_argv = [
            "activate_api_co_id_pilot.py",
            "--approval-ref", "M15.3-APPROVAL-20261114",
            "--consent-ref", "TESTER-CONSENT",
            "--duration-minutes", "45",
            "--max-replies", "30",
            "--env-file", str(self.env_file),
            "--key-file", str(self.key_file),
            "--stop-file", str(self.stop_file),
            "--backup-dir", str(self.backup_dir),
            "--skip-restart",
        ]
        import sys
        old_argv = sys.argv
        sys.argv = sys_argv
        try:
            rc = main()
            self.assertEqual(rc, 0)
            content = self.env_file.read_text(encoding="utf-8")
            self.assertIn('BICONNECT_API_CO_ID_MODE="PILOT"', content)
            self.assertIn('BICONNECT_API_CO_ID_NATIVE_ENABLED="true"', content)
            self.assertIn('BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE="PILOT"', content)
            self.assertIn('BICONNECT_API_CO_ID_PILOT_MAX_REPLIES="30"', content)
            self.assertIn('BICONNECT_API_CO_ID_TEST_RECIPIENT="62895618314660"', content)
            self.assertIn('BICONNECT_API_CO_ID_APPROVAL_REFERENCE="M15.3-APPROVAL-20261114"', content)
            self.assertIn('BICONNECT_API_CO_ID_CONSENT_REFERENCE="TESTER-CONSENT"', content)
            self.assertIn('BICONNECT_API_CO_ID_QUEUE_KEY=', content)
            self.assertFalse(self.stop_file.exists())
            backups = list(self.backup_dir.glob("*.bak"))
            self.assertEqual(len(backups), 1)
        finally:
            sys.argv = old_argv

    def test_custom_database_path_applied(self):
        custom_db = self.dir / "custom-pilot.sqlite"
        sys_argv = [
            "activate_api_co_id_pilot.py",
            "--approval-ref", "APP-CUSTOM",
            "--consent-ref", "CONS-CUSTOM",
            "--database-path", str(custom_db),
            "--env-file", str(self.env_file),
            "--key-file", str(self.key_file),
            "--stop-file", str(self.stop_file),
            "--backup-dir", str(self.backup_dir),
            "--skip-restart",
        ]
        import sys
        old_argv = sys.argv
        sys.argv = sys_argv
        try:
            rc = main()
            self.assertEqual(rc, 0)
            content = self.env_file.read_text(encoding="utf-8")
            escaped_db = str(custom_db).replace("\\", "\\\\")
            self.assertIn(f'BICONNECT_API_CO_ID_PILOT_DATABASE_PATH="{escaped_db}"', content)
        finally:
            sys.argv = old_argv

    def test_preserves_existing_queue_key(self):
        existing_key = Fernet.generate_key().decode()
        env_with_key = self.initial_env + f'BICONNECT_API_CO_ID_QUEUE_KEY="{existing_key}"\n'
        self.env_file.write_text(env_with_key, encoding="utf-8")
        sys_argv = [
            "activate_api_co_id_pilot.py",
            "--approval-ref", "APP-1",
            "--consent-ref", "CONS-1",
            "--env-file", str(self.env_file),
            "--key-file", str(self.key_file),
            "--stop-file", str(self.stop_file),
            "--backup-dir", str(self.backup_dir),
            "--skip-restart",
        ]
        import sys
        old_argv = sys.argv
        sys.argv = sys_argv
        try:
            rc = main()
            self.assertEqual(rc, 0)
            content = self.env_file.read_text(encoding="utf-8")
            self.assertIn(f'BICONNECT_API_CO_ID_QUEUE_KEY="{existing_key}"', content)
        finally:
            sys.argv = old_argv

    def test_duration_boundary_rejection(self):
        for bad_dur in [4, 61, 100]:
            sys_argv = [
                "activate_api_co_id_pilot.py",
                "--approval-ref", "APP",
                "--consent-ref", "CONS",
                "--duration-minutes", str(bad_dur),
                "--env-file", str(self.env_file),
                "--key-file", str(self.key_file),
                "--skip-restart",
            ]
            import sys
            old_argv = sys.argv
            sys.argv = sys_argv
            try:
                rc = main()
                self.assertEqual(rc, 1)
            finally:
                sys.argv = old_argv


if __name__ == "__main__":
    unittest.main()
