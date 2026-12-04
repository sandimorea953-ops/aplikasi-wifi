import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "webhook_secret_receiver", ROOT / "deploy/scripts/receive_api_co_id_webhook_secret.py"
)
receiver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(receiver)


class WebhookSecretReceiverTests(unittest.TestCase):
    def test_adds_secret_without_changing_mock_safety_flags(self):
        original = (
            b"BICONNECT_STOP_SALE_ENABLED=true\n"
            b"BICONNECT_API_CO_ID_MODE=MOCK\n"
            b"BICONNECT_RUIJIE_MODE=mock\n"
        )
        result = receiver.render_env(original, "synthetic-secret-for-test")
        self.assertIn(b'BICONNECT_API_CO_ID_WEBHOOK_SECRET="synthetic-secret-for-test"', result)
        for flag in (b"BICONNECT_STOP_SALE_ENABLED=true", b"BICONNECT_API_CO_ID_MODE=MOCK", b"BICONNECT_RUIJIE_MODE=mock"):
            self.assertIn(flag, result)

    def test_replaces_only_an_empty_placeholder_and_preserves_crlf(self):
        original = b"BICONNECT_API_CO_ID_WEBHOOK_SECRET=\r\nBICONNECT_STOP_SALE_ENABLED=true\r\n"
        result = receiver.render_env(original, "synthetic-secret-for-test")
        self.assertTrue(result.startswith(b'BICONNECT_API_CO_ID_WEBHOOK_SECRET="synthetic-secret-for-test"\r\n'))
        self.assertIn(b"BICONNECT_STOP_SALE_ENABLED=true\r\n", result)

    def test_quotes_shell_significant_secret_characters(self):
        result = receiver.render_env(b"", 'synthetic-quote-\\-#-test')
        self.assertIn(b'BICONNECT_API_CO_ID_WEBHOOK_SECRET="synthetic-quote-\\\\-#-test"', result)

    def test_refuses_existing_or_duplicate_secret_settings(self):
        with self.assertRaises(FileExistsError):
            receiver.render_env(b"BICONNECT_API_CO_ID_WEBHOOK_SECRET=already-set\n", "synthetic-secret-for-test")
        with self.assertRaises(ValueError):
            receiver.render_env(b"BICONNECT_API_CO_ID_WEBHOOK_SECRET=\nBICONNECT_API_CO_ID_WEBHOOK_SECRET=\n", "synthetic-secret-for-test")

    def test_rejects_short_long_or_control_character_secret(self):
        for raw in (b"short", b"x" * 4097, b"valid-secret-with\nnewline"):
            with self.assertRaises((ValueError, UnicodeError)):
                receiver.validate_secret(raw)


if __name__ == "__main__":
    unittest.main()
