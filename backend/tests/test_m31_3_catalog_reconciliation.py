"""Milestone M31.3 - Authoritative Product Catalog Reconciliation & Checkout Contract Alignment Tests."""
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
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import Base
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import (
    BOT_PACKAGES,
    PACKAGES,
    InternetPackage,
    find_user_group_conflicts,
    validate_package_for_production_checkout,
)
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    UnverifiedPaymentBypassError,
)
from app.main import create_app


class TestM313CatalogReconciliation(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "m31_3_test_vault.sqlite"
        self.sql_db_path = Path(self.temp_dir.name) / "m31_3_test_orders.sqlite"
        self._prev_env = {
            k: os.environ.get(k)
            for k in (
                "BICONNECT_ENVIRONMENT",
                "BICONNECT_VAULT_DB_PATH",
                "BICONNECT_VOUCHER_ENCRYPTION_KEY",
            )
        }
        os.environ["BICONNECT_ENVIRONMENT"] = "production"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        os.environ["BICONNECT_VOUCHER_ENCRYPTION_KEY"] = "m31-3-test-prod-voucher-key-0123456789abcdef"
        get_settings.cache_clear()

    def tearDown(self):
        for k, v in self._prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _prod_settings(self, *, stop_sale_enabled: bool = False) -> Settings:
        return Settings(
            _env_file=None,
            environment="production",
            database_url=f"sqlite:///{self.sql_db_path.as_posix()}",
            vault_db_path=str(self.db_path),
            stop_sale_enabled=stop_sale_enabled,
            order_api_key=SecretStr("prod-order-api-key-0123456789abcdef"),
            doku_mode="sandbox",
            voucher_encryption_key=SecretStr("m31-3-test-prod-voucher-key-0123456789abcdef"),
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr("prod-adapter-key-0123456789abcdef"),
            direct_adapter_hmac_secret=SecretStr("a" * 64),
        )

    def test_01_duplicate_user_group_conflicts_detected_explicitly(self):
        conflicts = find_user_group_conflicts()
        self.assertEqual(set(conflicts.keys()), {430305, 430316, 430317})

        codes_430317 = {p.code for p in conflicts[430317]}
        self.assertEqual(codes_430317, {"7HARI_25GB", "BOT_30HARI_100GB"})
        p_legacy = next(p for p in conflicts[430317] if p.code == "7HARI_25GB")
        p_bot = next(p for p in conflicts[430317] if p.code == "BOT_30HARI_100GB")
        self.assertNotEqual(p_legacy.quota_mb, p_bot.quota_mb)
        self.assertNotEqual(p_legacy.duration_minutes, p_bot.duration_minutes)
        self.assertNotEqual(p_legacy.price_idr, p_bot.price_idr)

        self.assertEqual({p.code for p in conflicts[430316]}, {"14HARI_50GB", "BOT_14HARI_50GB"})
        self.assertEqual({p.code for p in conflicts[430305]}, {"30HARI_80GB", "BOT_30HARI_80GB"})

    def test_02_conflicted_and_unverified_legacy_skus_fail_closed_in_production_checkout(self):
        client = TestClient(create_app(self._prod_settings(stop_sale_enabled=False)))

        for legacy_pkg in PACKAGES:
            resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": legacy_pkg.code},
            )
            self.assertEqual(
                resp.status_code,
                400,
                f"Expected legacy SKU {legacy_pkg.code} to fail closed in production, got {resp.status_code}: {resp.text}",
            )

        for blocked_code in ("BOT_24JAM_6GB", "24JAM_6GB", "UNKNOWN_PACKAGE_999"):
            resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": blocked_code},
            )
            self.assertEqual(resp.status_code, 400)

        for bot_pkg in BOT_PACKAGES:
            resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": bot_pkg.code},
            )
            self.assertEqual(resp.status_code, 201, f"{bot_pkg.code} should succeed: {resp.text}")
            data = resp.json()
            self.assertEqual(data["package"]["code"], bot_pkg.code)
            self.assertEqual(data["amount"], bot_pkg.price_idr)
            self.assertEqual(data["total_amount"], bot_pkg.price_idr)
            self.assertEqual(data["package"]["max_devices"], bot_pkg.max_devices)
            self.assertEqual(data["package"]["quota_gb"], bot_pkg.quota_mb // 1024)

    def test_03_rest_orders_endpoint_blocks_mock_only_and_conflicted_skus_in_production(self):
        engine = create_engine(f"sqlite:///{self.sql_db_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        app = create_app(self._prod_settings(stop_sale_enabled=False))
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)
        api_key = "prod-order-api-key-0123456789abcdef"

        try:
            for idx, blocked_code in enumerate(("30HARI_140GB_2HP", "30HARI_190GB_3HP", "7HARI_25GB", "14HARI_50GB", "30HARI_80GB")):
                resp = client.post(
                    "/orders",
                    headers={"X-API-Key": api_key, "Idempotency-Key": f"m313-blocked-{idx}"},
                    json={"whatsapp_number": "081234567890", "package_code": blocked_code},
                )
                self.assertEqual(resp.status_code, 400, f"Expected 400 for {blocked_code}, got {resp.status_code}: {resp.text}")

            forged = client.post(
                "/orders",
                headers={"X-API-Key": api_key, "Idempotency-Key": "m313-forged-price"},
                json={"whatsapp_number": "081234567890", "package_code": "BOT_30HARI_100GB", "price_idr": 1},
            )
            self.assertEqual(forged.status_code, 422)

            ok_resp = client.post(
                "/orders",
                headers={"X-API-Key": api_key, "Idempotency-Key": "m313-valid-bot-100gb"},
                json={"whatsapp_number": "081234567890", "package_code": "BOT_30HARI_100GB"},
            )
            self.assertEqual(ok_resp.status_code, 201, ok_resp.text)
            body = ok_resp.json()
            self.assertEqual(body["package_code"], "BOT_30HARI_100GB")
            self.assertEqual(body["price_idr"], 100000)
            self.assertEqual(body["quota_mb"], 102400)
            self.assertEqual(body["duration_minutes"], 43200)
        finally:
            engine.dispose()

    def test_04_payment_mandatory_before_fulfillment_and_order_status_accurate(self):
        settings = self._prod_settings(stop_sale_enabled=False)
        client = TestClient(create_app(settings))
        store = CustomerDataStore(self.db_path)

        created = client.post(
            "/api/customer/orders",
            json={"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP"},
        )
        self.assertEqual(created.status_code, 201)
        order_id = created.json()["order_id"]
        token = created.json()["retrieval_token"]

        status_resp = client.get(f"/api/customer/orders/{order_id}/status", params={"token": token})
        self.assertEqual(status_resp.status_code, 200)
        self.assertEqual(status_resp.json()["visual_state"], "WAITING_FOR_PAYMENT")
        self.assertEqual(status_resp.json()["payment_status"], "UNPAID")
        self.assertIsNone(status_resp.json()["voucher"])

        lookup_unpaid = client.post(
            "/api/customer/vouchers/lookup",
            json={"order_id": order_id, "retrieval_token": token},
        )
        self.assertEqual(lookup_unpaid.status_code, 400)

        order = store.get_order(order_id)
        self.assertIsNotNone(order)
        adapter_client = DirectAdapterClient(settings=settings)
        with self.assertRaises(UnverifiedPaymentBypassError):
            adapter_client.deliver_voucher_notification(order, None, store=store)  # type: ignore[arg-type]

        # When stop_sale is active, customer checkout also fails closed
        stop_client = TestClient(create_app(self._prod_settings(stop_sale_enabled=True)))
        stopped = stop_client.post(
            "/api/customer/orders",
            json={"phone": "081234567890", "package_code": "BOT_1HARI_5GB"},
        )
        self.assertEqual(stopped.status_code, 503)

    def test_05_validate_package_for_production_checkout_rejects_invalid_ruijie_mappings(self):
        invalid_cases = [
            InternetPackage(
                code="INVALID_NO_UGID",
                price_idr=10000,
                user_group_id=None,
                auth_profile_id="3" * 32,
                quota_mb=5120,
                duration_minutes=1440,
            ),
            InternetPackage(
                code="INVALID_BAD_PROFILE",
                price_idr=10000,
                user_group_id=741675,
                auth_profile_id="short-profile",
                quota_mb=5120,
                duration_minutes=1440,
            ),
            InternetPackage(
                code="INVALID_UNMAPPED_GROUP",
                price_idr=10000,
                user_group_id=999999,
                auth_profile_id="9" * 32,
                quota_mb=5120,
                duration_minutes=1440,
            ),
        ]
        for bad_pkg in invalid_cases:
            ok, reason = validate_package_for_production_checkout(bad_pkg)
            self.assertFalse(ok, f"Expected failure for {bad_pkg.code}")
            self.assertTrue(bool(reason))


if __name__ == "__main__":
    unittest.main()
