"""Milestone M31.2 - Checkout Hardening & Non-Development Secrets Fail-Closed Regression Suite."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.integrations.whatsapp.direct_adapter_client import (
    DEFAULT_DEV_ADAPTER_API_KEY,
    DEFAULT_DEV_ADAPTER_HMAC_SECRET,
    DirectAdapterClient,
    DirectAdapterError,
)
from app.main import create_app


class TestM312CheckoutAndSecretsHardening(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "m31_2_test_vault.sqlite"
        self._prev_env = {
            k: os.environ.get(k)
            for k in (
                "BICONNECT_ENVIRONMENT",
                "BICONNECT_VAULT_DB_PATH",
                "BICONNECT_VOUCHER_ENCRYPTION_KEY",
                "BICONNECT_VAULT_SECRET",
            )
        }
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        get_settings.cache_clear()

    def tearDown(self):
        for k, v in self._prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def test_01_checkout_rejects_client_supplied_pricing_and_entitlement_fields(self):
        settings = Settings(
            _env_file=None,
            environment="test",
            vault_db_path=str(self.db_path),
            stop_sale_enabled=False,
        )
        client = TestClient(create_app(settings))

        for extra_payload in (
            {"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP", "price_idr": 1},
            {"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP", "amount": 100},
            {"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP", "quota_mb": 9999999},
            {"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP", "duration_minutes": 999999},
            {"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP", "max_devices": 99},
        ):
            resp = client.post("/api/customer/orders", json=extra_payload)
            self.assertEqual(resp.status_code, 422, f"Expected 422 for tampered payload {extra_payload}")

    def test_02_checkout_blocks_mock_only_packages_and_simulation_in_production(self):
        settings = Settings(
            _env_file=None,
            environment="production",
            vault_db_path=str(self.db_path),
            stop_sale_enabled=False,
            doku_mode="sandbox",
            doku_mock_enabled=True,  # Even if accidentally set, production simulation must stay blocked
            voucher_encryption_key=SecretStr("prod-strong-voucher-key-at-least-32-chars!!"),
        )
        os.environ["BICONNECT_ENVIRONMENT"] = "production"
        os.environ["BICONNECT_VOUCHER_ENCRYPTION_KEY"] = "prod-strong-voucher-key-at-least-32-chars!!"
        client = TestClient(create_app(settings))

        mock_resp = client.post(
            "/api/customer/orders",
            json={"phone": "081234567890", "package_code": "30HARI_140GB_2HP"},
        )
        self.assertEqual(mock_resp.status_code, 400)
        self.assertIn("MOCK", mock_resp.json()["detail"])

        real_resp = client.post(
            "/api/customer/orders",
            json={"phone": "081234567890", "package_code": "BOT_1HARI_5GB"},
        )
        self.assertEqual(real_resp.status_code, 201)
        order_id = real_resp.json()["order_id"]
        self.assertEqual(real_resp.json()["amount"], 10000)

        sim_resp = client.post(f"/api/customer/orders/{order_id}/simulate-payment")
        self.assertEqual(sim_resp.status_code, 403)

    def test_03_customer_store_fails_closed_on_missing_or_default_secret_in_production(self):
        os.environ["BICONNECT_ENVIRONMENT"] = "production"
        os.environ.pop("BICONNECT_VOUCHER_ENCRYPTION_KEY", None)
        os.environ.pop("BICONNECT_VAULT_SECRET", None)

        with self.assertRaises(RuntimeError):
            CustomerDataStore(db_path=self.db_path)

        os.environ["BICONNECT_VOUCHER_ENCRYPTION_KEY"] = "biconnect_vault_salt_2026"
        with self.assertRaises(RuntimeError):
            CustomerDataStore(db_path=self.db_path)

        os.environ["BICONNECT_VOUCHER_ENCRYPTION_KEY"] = "prod-strong-vault-secret-0123456789abcdef"
        store = CustomerDataStore(db_path=self.db_path)
        self.assertIsNotNone(store)

    def test_04_direct_adapter_client_fails_closed_on_missing_or_default_credentials_in_production(self):
        missing_settings = Settings(
            _env_file=None,
            environment="production",
            direct_adapter_enabled=True,
        )
        with self.assertRaises(DirectAdapterError):
            DirectAdapterClient(settings=missing_settings)

        default_settings = Settings(
            _env_file=None,
            environment="production",
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr(DEFAULT_DEV_ADAPTER_API_KEY),
            direct_adapter_hmac_secret=SecretStr(DEFAULT_DEV_ADAPTER_HMAC_SECRET),
        )
        with self.assertRaises(DirectAdapterError):
            DirectAdapterClient(settings=default_settings)

        strong_settings = Settings(
            _env_file=None,
            environment="production",
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr("prod-strong-adapter-key-0123456789abcdef"),
            direct_adapter_hmac_secret=SecretStr("a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"),
        )
        client = DirectAdapterClient(settings=strong_settings)
        self.assertEqual(client.api_key, "prod-strong-adapter-key-0123456789abcdef")

    def test_05_validate_production_readiness_rejects_default_adapter_and_vault_secrets(self):
        bad_prod = Settings(
            _env_file=None,
            environment="production",
            admin_enabled=True,
            admin_username="ops_admin",
            admin_password_hash=SecretStr(hash_admin_password("StrongPass123!")),
            voucher_encryption_key=SecretStr("biconnect_vault_salt_2026"),
            doku_checkout_enabled=True,
            doku_checkout_client_id=SecretStr("BRN-1234"),
            doku_checkout_secret_key=SecretStr("SK-1234"),
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr(DEFAULT_DEV_ADAPTER_API_KEY),
            direct_adapter_hmac_secret=SecretStr(DEFAULT_DEV_ADAPTER_HMAC_SECRET),
        )
        ok, issues = bad_prod.validate_production_readiness()
        self.assertFalse(ok)
        self.assertTrue(any("voucher encryption key" in i.lower() for i in issues))
        self.assertTrue(any("direct adapter api key" in i.lower() for i in issues))
        self.assertTrue(any("direct adapter hmac secret" in i.lower() for i in issues))


if __name__ == "__main__":
    unittest.main()
