"""Unit tests for DOKU Sandbox Preflight CLI and audit functions."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.doku_sandbox_preflight import (
    execute_checkout_invoice_test,
    generate_merchant_rsa_keypair,
    mask_client_id,
    mask_secret,
    run_audit,
)


class DokuPreflightTests(unittest.TestCase):
    def test_mask_secret_protection(self):
        # Empty or None
        self.assertEqual(mask_secret(None), "[NOT_CONFIGURED]")
        self.assertEqual(mask_secret(""), "[NOT_CONFIGURED]")

        # Short secret
        self.assertEqual(mask_secret("123"), "[CONFIGURED len=3 (***)]")

        # Standard long secret
        masked = mask_secret("SK-abcdef1234567890xyz")
        self.assertIn("SK-", masked)
        self.assertIn("xyz", masked)
        self.assertNotIn("1234567890", masked)
        self.assertTrue(masked.startswith("[CONFIGURED len=22"))

    def test_mask_client_id_protection(self):
        self.assertEqual(mask_client_id(None), "[NOT_CONFIGURED]")
        self.assertEqual(mask_client_id("MCH123"), "***23")
        masked = mask_client_id("MCH-0001-1234567890")
        self.assertTrue(masked.startswith("MCH-"))
        self.assertTrue(masked.endswith("(len=19)"))
        self.assertNotIn("123456", masked)

    def test_generate_merchant_rsa_keypair(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            priv_p = Path(tmp_dir) / "priv.pem"
            pub_p = Path(tmp_dir) / "pub.pem"

            priv_pem, pub_pem = generate_merchant_rsa_keypair(priv_p, pub_p)
            self.assertTrue(priv_p.is_file())
            self.assertTrue(pub_p.is_file())
            self.assertIn("BEGIN PRIVATE KEY", priv_pem)
            self.assertIn("BEGIN PUBLIC KEY", pub_pem)

    def test_run_audit_structure_and_safety_invariants(self):
        from app.core.config import Settings
        with tempfile.TemporaryDirectory() as directory, \
             patch('scripts.doku_sandbox_preflight.WORKSPACE_ROOT', Path(directory)), \
             patch('scripts.doku_sandbox_preflight.get_settings', return_value=Settings(_env_file=None)):
            audit = run_audit(generate_keys_if_missing=False, run_live_test=False)
        self.assertEqual(audit["git_baseline"], "0831375")
        self.assertEqual(audit["doku_mode"], "sandbox")
        self.assertIn("credentials", audit)
        self.assertIn("crypto_engine", audit)
        self.assertIn("products", audit)
        self.assertIn("safety_invariants", audit)
        self.assertIn("operator_action_items", audit)

        # Verify safety invariants
        inv = audit["safety_invariants"]
        self.assertTrue(inv["database_customer_vault_unmodified"])
        self.assertEqual(inv["ruijie_mode"], "mock")
        self.assertTrue(inv["whatsapp_api_co_id_untouched"])

        # Virtual Account must remain standby until SNAP verified
        snap_va = audit["products"]["doku_snap_va"]
        self.assertEqual(snap_va["status"], "UNVERIFIED_PENDING_ENTITLEMENT")
        self.assertEqual(snap_va["bri_va_channel"], "STANDBY_UNVERIFIED")

    @patch("httpx.Client")
    def test_execute_checkout_invoice_mock_success(self, mock_client_cls):
        mock_resp = MagicMock()
        mock_resp.is_success = True
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "order": {"invoice_number": "INV-PREFLIGHT-1", "amount": 6000},
            "payment": {"url": "https://sandbox.doku.com/checkout/link/abc"},
        }
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.post.return_value = mock_resp
        mock_client_cls.return_value = mock_client

        res = execute_checkout_invoice_test(
            client_id="TEST_CLIENT",
            secret_key="TEST_SECRET_KEY",
            amount_idr=6000,
            invoice_number="INV-PREFLIGHT-1",
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["status_code"], 200)
        self.assertEqual(res["invoice_number"], "INV-PREFLIGHT-1")
        self.assertIn("payment", res["response"])


if __name__ == "__main__":
    unittest.main()
