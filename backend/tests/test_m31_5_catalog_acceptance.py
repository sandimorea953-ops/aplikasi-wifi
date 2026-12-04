"""Milestone M31.5 - Cross-Layer Canonical Catalog, Checkout, Snapshot & Fulfillment Acceptance Tests."""
from __future__ import annotations

import base64
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings, get_settings
from app.db.models import Base
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import (
    FulfillmentMismatchError,
    OrderSnapshot,
    VoucherSnapshot,
    validate_order_voucher_match,
    validate_payment_amount,
)
from app.domain.packages import (
    ALL_PACKAGES,
    BLOCKED_PACKAGES,
    BOT_PACKAGE_BY_CODE,
    BOT_PACKAGES,
    CANONICAL_CATALOG_REGISTRY,
    PACKAGES,
    find_user_group_conflicts,
    project_admin_catalog,
    project_bot_catalog,
    project_ruijie_mappings,
    project_website_catalog,
)
from app.main import create_app
from app.services.customer_router import CustomerSessionRouter
from app.services.ruijie_replenishment import OFFICIAL_REPLENISHMENT_POLICIES
from app.services.voucher_fulfillment import VoucherFulfillmentService


class TestM315CatalogAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.vault_path = Path(self.temp_dir.name) / "m31_5_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m31_5_main.sqlite"
        self._prev_env = {
            k: os.environ.get(k)
            for k in (
                "BICONNECT_ENVIRONMENT",
                "BICONNECT_VAULT_DB_PATH",
                "BICONNECT_STOP_SALE_ENABLED",
                "BICONNECT_CATALOG_MODE",
            )
        }
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ.pop("BICONNECT_STOP_SALE_ENABLED", None)
        get_settings.cache_clear()

    def tearDown(self):
        for k, v in self._prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def test_01_registry_classifications_and_website_catalog_json_parity(self):
        self.assertEqual(len(CANONICAL_CATALOG_REGISTRY), len(ALL_PACKAGES))
        catalog_json_path = _ROOT_DIR / "public-web" / "src" / "features" / "packages" / "catalog.json"
        web_json = json.loads(catalog_json_path.read_text(encoding="utf-8"))
        web_projected = project_website_catalog()
        self.assertEqual(web_json, web_projected)

        for item in web_projected:
            self.assertNotIn("user_group_id", item)
            self.assertNotIn("auth_profile_id", item)

        for legacy_pkg in PACKAGES:
            rec = CANONICAL_CATALOG_REGISTRY[legacy_pkg.code]
            self.assertEqual(rec.channel, "LEGACY_WEB")
            self.assertFalse(rec.purchasable_in_production)
            self.assertFalse(rec.purchasable_in_sandbox)
            if legacy_pkg.mock_only:
                self.assertEqual(rec.classification, "MOCK_ONLY")
                self.assertEqual(rec.lifecycle_status, "MOCK_ONLY")
            else:
                self.assertEqual(rec.lifecycle_status, "DEPRECATED")

        for bot_pkg in BOT_PACKAGES:
            rec = CANONICAL_CATALOG_REGISTRY[bot_pkg.code]
            self.assertEqual(rec.channel, "BOT_PRIMARY")
            self.assertEqual(rec.classification, "APPROVED_AND_MAPPED")
            self.assertTrue(rec.purchasable_in_production)
            self.assertTrue(rec.purchasable_in_sandbox)

    def test_02_bot_router_and_admin_ruijie_projections_stay_synchronized(self):
        os.environ["BICONNECT_CATALOG_MODE"] = "BOT"
        store = CustomerDataStore(self.vault_path)
        router = CustomerSessionRouter(
            recipient="6281234567890",
            store=store,
            settings=Settings(_env_file=None, environment="test", vault_db_path=str(self.vault_path)),
        )
        bot_projected = project_bot_catalog()
        self.assertEqual([p.code for p in router.packages], [row["code"] for row in bot_projected])
        self.assertEqual({p.code: p.price_idr for p in router.packages}, {row["code"]: row["price_idr"] for row in bot_projected})

        ruijie_map = project_ruijie_mappings()
        self.assertEqual(set(find_user_group_conflicts().keys()), {430305, 430316, 430317})
        for code, policy in OFFICIAL_REPLENISHMENT_POLICIES.items():
            pkg = BOT_PACKAGE_BY_CODE[code]
            self.assertEqual(policy.user_group_id, ruijie_map[code]["user_group_id"])
            self.assertEqual(policy.auth_profile_id, ruijie_map[code]["auth_profile_id"])
            self.assertEqual(len(pkg.auth_profile_id or ""), 32)
            self.assertTrue(ruijie_map[code]["purchasable_in_production"])

        admin_pw = "Admin-Pass-M31-5!"
        app = create_app(
            Settings(
                _env_file=None,
                environment="test",
                vault_db_path=str(self.vault_path),
                admin_enabled=True,
                admin_username="ops_m315",
                admin_password_hash=SecretStr(hash_admin_password(admin_pw)),
            )
        )
        headers = {"Authorization": "Basic " + base64.b64encode(f"ops_m315:{admin_pw}".encode()).decode()}
        client = TestClient(app)
        for cat in ("LEGACY", "BOT", "ALL"):
            resp = client.get(f"/admin/packages?catalog={cat}", headers=headers)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json(), project_admin_catalog(cat))

    def test_03_production_checkout_apis_block_all_unapproved_and_allow_10_bot_skus(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        order_api_key = "m315-production-order-api-key-0123456789"
        settings = Settings(
            _env_file=None,
            environment="production",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=False,
            order_api_key=SecretStr(order_api_key),
            voucher_encryption_key=SecretStr("m315-strong-production-voucher-key-32ch"),
            admin_jwt_secret=SecretStr("m315-strong-production-admin-jwt-key-32"),
            doku_checkout_client_id=SecretStr("PRD_CLIENT_M315"),
            doku_checkout_secret_key=SecretStr("PRD_SECRET_M315_AT_LEAST_32_CHARS"),
            api_key=SecretStr("m315-legacy-bot-api-key-1234567890"),
            webhook_secret=SecretStr("m315-legacy-webhook-secret-123456789"),
        )
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)

        try:
            for legacy_pkg in PACKAGES:
                resp_cust = client.post(
                    "/api/customer/orders",
                    json={"phone": "081234567890", "package_code": legacy_pkg.code},
                )
                self.assertEqual(resp_cust.status_code, 400, f"Customer checkout must block {legacy_pkg.code}")

                resp_orders = client.post(
                    "/orders",
                    headers={"X-API-Key": order_api_key, "Idempotency-Key": f"block-{legacy_pkg.code}"},
                    json={"whatsapp_number": "6281234567890", "package_code": legacy_pkg.code},
                )
                self.assertEqual(resp_orders.status_code, 400, f"/orders must block {legacy_pkg.code}")

            for blocked_code in BLOCKED_PACKAGES:
                resp_cust = client.post(
                    "/api/customer/orders",
                    json={"phone": "081234567890", "package_code": blocked_code},
                )
                self.assertEqual(resp_cust.status_code, 400)
                resp_orders = client.post(
                    "/orders",
                    headers={"X-API-Key": order_api_key, "Idempotency-Key": f"blocked-{blocked_code}"},
                    json={"whatsapp_number": "6281234567890", "package_code": blocked_code},
                )
                self.assertEqual(resp_orders.status_code, 422)

            for idx, bot_pkg in enumerate(BOT_PACKAGES):
                resp_cust = client.post(
                    "/api/customer/orders",
                    json={"phone": "081234567890", "package_code": bot_pkg.code},
                )
                self.assertEqual(resp_cust.status_code, 201, f"{bot_pkg.code}: {resp_cust.text}")
                data_cust = resp_cust.json()
                self.assertEqual(data_cust["total_amount"], bot_pkg.price_idr)
                self.assertEqual(data_cust["package"]["code"], bot_pkg.code)

                resp_orders = client.post(
                    "/orders",
                    headers={"X-API-Key": order_api_key, "Idempotency-Key": f"ok-{idx}-{bot_pkg.code}"},
                    json={"whatsapp_number": "6281234567890", "package_code": bot_pkg.code},
                )
                self.assertEqual(resp_orders.status_code, 201, f"{bot_pkg.code}: {resp_orders.text}")
                data_ord = resp_orders.json()
                self.assertEqual(data_ord["price_idr"], bot_pkg.price_idr)
                self.assertEqual(data_ord["quota_mb"], bot_pkg.quota_mb)
                self.assertEqual(data_ord["duration_minutes"], bot_pkg.duration_minutes)
        finally:
            engine.dispose()

    def test_04_payment_snapshot_and_fulfillment_enforce_canonical_catalog_invariants(self):
        pkg = BOT_PACKAGE_BY_CODE["BOT_7HARI_30GB"]
        snap = OrderSnapshot.from_package(pkg=pkg, customer_phone="6281234567890", order_id="ORD-SBX-M315-01")
        self.assertEqual(snap.price_idr, 30000)
        self.assertEqual(snap.quota_mb, 30720)
        self.assertEqual(snap.duration_minutes, 10080)
        self.assertEqual(snap.max_devices, 1)

        store = CustomerDataStore(self.vault_path)
        svc = VoucherFulfillmentService(
            settings=Settings(_env_file=None, environment="test", vault_db_path=str(self.vault_path)),
            store=store,
        )

        tampered_price = replace(snap, price_idr=1000)
        with self.assertRaises(FulfillmentMismatchError):
            svc.fulfill_order(tampered_price)

        tampered_quota = replace(snap, quota_mb=99999)
        with self.assertRaises(FulfillmentMismatchError):
            svc.fulfill_order(tampered_quota)

        blocked_order = replace(snap, package_code="BOT_24JAM_6GB")
        with self.assertRaises(FulfillmentMismatchError):
            svc.fulfill_order(blocked_order)

        bad_voucher = replace(VoucherSnapshot.from_order(snap, "VC-M315-TEST", "abc123"), quota_bytes=1024 * 1024)
        with self.assertRaises(FulfillmentMismatchError):
            validate_order_voucher_match(snap, bad_voucher)

        bad_devices_voucher = replace(VoucherSnapshot.from_order(snap, "VC-M315-DEV", "abc123"), max_devices=3)
        with self.assertRaises(FulfillmentMismatchError):
            validate_order_voucher_match(snap, bad_devices_voucher)

        with self.assertRaises(FulfillmentMismatchError):
            validate_payment_amount(snap, snap.price_idr - 1)


if __name__ == "__main__":
    unittest.main()
