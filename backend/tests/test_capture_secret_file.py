"""Stdlib-only Linux-capable test for diagnostic credential file safety."""
import tempfile
import unittest
from pathlib import Path

from scripts.capture_secret_file import read_capture_secret_file


class CaptureSecretFileTests(unittest.TestCase):
    def test_reads_regular_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "secret"
            path.write_text("synthetic-only-test-secret", encoding="utf-8")
            self.assertEqual(read_capture_secret_file(str(path)), "synthetic-only-test-secret")

    def test_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target"
            target.write_text("synthetic-only-test-secret", encoding="utf-8")
            link = Path(directory) / "credential"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable")
            with self.assertRaises(OSError):
                read_capture_secret_file(str(link))


if __name__ == "__main__":
    unittest.main()
