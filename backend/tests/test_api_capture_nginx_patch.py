"""Tests the temporary, exact-match diagnostic Nginx patcher offline."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "scripts" / "install_api_capture_nginx.py"
SPEC = importlib.util.spec_from_file_location("install_api_capture_nginx", SCRIPT)
PATCHER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PATCHER)


class ApiCaptureNginxPatchTests(unittest.TestCase):
    def test_apply_and_remove_preserve_surrounding_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "biconnect-api.conf"
            original = b"server {\n    # 5. Meta Cloud API webhook (signed)\n    location / { return 404; }\n}\n"
            target.write_bytes(original)
            backups = root / "backups"
            def local_atomic_write(path, data, mode, uid, gid):
                path.write_bytes(data)
                path.chmod(mode)
            with patch.object(PATCHER, "TARGET", target), \
                 patch.object(PATCHER, "BACKUP_DIR", backups), \
                 patch.object(PATCHER.os, "geteuid", return_value=0, create=True), \
                 patch.object(PATCHER.os, "chown", create=True), \
                 patch.object(PATCHER, "atomic_write", side_effect=local_atomic_write), \
                 patch.object(PATCHER.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
                self.assertEqual(PATCHER.main_with_action("apply"), 0)
                applied = target.read_text(encoding="utf-8")
                self.assertIn("127.0.0.1:8795", applied)
                self.assertIn("if ($request_method != POST)", applied)
                self.assertEqual(PATCHER.main_with_action("remove"), 0)
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(len(list(backups.glob("*.bak"))), 2)


if __name__ == "__main__":
    unittest.main()
