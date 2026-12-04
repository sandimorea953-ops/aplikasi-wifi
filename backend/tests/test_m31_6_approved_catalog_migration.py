"""Milestone M31.6 - Approved Commercial Catalog Migration & Comprehensive Negative/Positive Acceptance Tests."""
from __future__ import annotations

import base64
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

from fastapi.testclient import TestClient
import httpx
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
from app.domain.conversation_intents import normalize as normalize_intent
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import (
    FulfillmentMismatchError,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    validate_order_voucher_match,
)
from app.domain.packages import (
    ALL_PACKAGES,
    BLOCKED_PACKAGES,
    BOT_PACKAGE_BY_CODE,
    BOT_PACKAGES,
    CANONICAL_CATALOG_REGISTRY,
    CATALOG_APPROVAL_VERSION,
    PACKAGES,
    find_user_group_conflicts,
    project_website_catalog,
    validate_package_for_commercial_checkout,
)
from app.integrations.doku.checkout import checkout_signature
from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    UnverifiedPaymentBypassError,
)
from app.integrations.whatsapp.native_information import Inbound, PACKAGE_IDS, compose as compose_native
from app.main import create_app
from app.services.customer_router import CustomerSessionRouter
from app.services.voucher_fulfillment import VoucherFulfillmentService


class TestM316ApprovedCatalogMigration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.vault_path = Path(self.temp_dir.name) / "m31_6_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m31_6_orders.sqlite"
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

        self.client_id = "SANDBOX_DOKU_M31_6"
        self.doku_secret = "doku-sandbox-m31-6-secret-0123456789abcdef"
        self.adapter_key = "m316-adapter-key-0123456789abcdef"
        self.adapter_hmac = "e" * 64
        self.admin_pw = "Admin-Pass-M31-6!"
        self.admin_hash = hash_admin_password(self.admin_pw)
        self.admin_headers = {
            "Authorization": "Basic " + base64.b64encode(f"ops_m316:{self.admin_pw}".encode()).decode()
        }

    def tearDown(self):
        for k, v in self._prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _sign_doku(self, body_bytes: bytes, path: str = "/api/v1/payments/doku/notify") -> dict[str, str]:
        req_id = str(uuid.uuid4())
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sig = checkout_signature(self.client_id, req_id, ts, path, body_bytes, SecretStr(self.doku_secret))
        digest = base64.b64encode(hashlib.sha256(body_bytes).digest()).decode()
        return {
            "Content-Type": "application/json",
            "Client-Id": self.client_id,
            "Request-Id": req_id,
            "Request-Timestamp": ts,
            "Signature": sig,
            "Digest": digest,
        }

    def test_01_m31_6_approved_lifecycle_and_ruijie_mapping_contracts(self):
        self.assertEqual(len(CANONICAL_CATALOG_REGISTRY), 18)
        self.assertEqual(CATALOG_APPROVAL_VERSION, "M31.6-OPERATIONAL-APPROVED-2026-12-02")

        # Decision A + B + C + D: All 10 BOT packages ACTIVE & VERIFIED with M19.4 profiles
        active_recs = [r for r in CANONICAL_CATALOG_REGISTRY.values() if r.lifecycle_status == "ACTIVE"]
        self.assertEqual(len(active_recs), 10)
        for rec in active_recs:
            self.assertEqual(rec.ruijie_verification_status, "VERIFIED")
            self.assertTrue(rec.purchasable_in_production)
            self.assertTrue(rec.purchasable_in_sandbox)
            self.assertEqual(len(rec.package.auth_profile_id or ""), 32)

        # Decision B & A explicit checks
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_7HARI_30GB"].user_group_id, 741679)
        self.assertNotEqual(BOT_PACKAGE_BY_CODE["BOT_7HARI_30GB"].user_group_id, 430317)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_7HARI_30GB"].price_idr, 30000)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_30HARI_100GB"].user_group_id, 430317)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_30HARI_80GB"].price_idr, 80000)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_14HARI_50GB"].price_idr, 50000)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_3HARI_15GB"].quota_mb, 15 * 1024)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_3HARI_15GB"].price_idr, 20000)

        # Decision C & A/B/D legacy deprecation & mock preservation
        for code in ("30HARI_80GB", "14HARI_50GB", "7HARI_25GB"):
            rec = CANONICAL_CATALOG_REGISTRY[code]
            self.assertEqual(rec.lifecycle_status, "DEPRECATED")
            self.assertEqual(rec.ruijie_verification_status, "CONFLICTED")
            self.assertFalse(rec.purchasable_in_production)
            self.assertFalse(rec.purchasable_in_sandbox)
        self.assertEqual(CANONICAL_CATALOG_REGISTRY["7HARI_25GB"].replaced_by_code, "BOT_7HARI_30GB")
        self.assertEqual(CANONICAL_CATALOG_REGISTRY["7HARI_25GB"].legacy_group_preserved, 430317)

        for code, ug, repl in (
            ("8JAM_2GB", 430324, "BOT_8JAM_2GB"),
            ("1HARI_5GB", 436676, "BOT_1HARI_5GB"),
            ("3HARI_12GB", 484370, "BOT_3HARI_15GB"),
        ):
            rec = CANONICAL_CATALOG_REGISTRY[code]
            self.assertEqual(rec.lifecycle_status, "DEPRECATED")
            self.assertEqual(rec.ruijie_verification_status, "RUIJIE_PROFILE_VERIFICATION_PENDING")
            self.assertEqual(rec.legacy_group_preserved, ug)
            self.assertEqual(rec.replaced_by_code, repl)

        for mock_code in ("30HARI_140GB_2HP", "30HARI_190GB_3HP"):
            rec = CANONICAL_CATALOG_REGISTRY[mock_code]
            self.assertEqual(rec.lifecycle_status, "MOCK_ONLY")
            self.assertEqual(rec.ruijie_verification_status, "UNMAPPED")
            self.assertFalse(rec.purchasable_in_production)
            self.assertFalse(rec.purchasable_in_sandbox)

        # Decision D: Public website catalog projection equals updated catalog.json (10 BOT SKUs, no leaks)
        web_json = json.loads((_ROOT_DIR / "public-web/src/features/packages/catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(len(web_json), 10)
        self.assertEqual(web_json, project_website_catalog())
        self.assertEqual(set(find_user_group_conflicts().keys()), {430305, 430316, 430317})

    def test_02_whatsapp_bot_ten_package_alignment_and_deprecated_rejection(self):
        os.environ["BICONNECT_CATALOG_MODE"] = "BOT"
        store = CustomerDataStore(self.vault_path)
        router = CustomerSessionRouter(
            recipient="6281234567890",
            store=store,
            settings=Settings(_env_file=None, environment="test", catalog_mode="BOT", vault_db_path=str(self.vault_path)),
        )
        self.assertEqual(len(router.packages), 10)
        self.assertEqual({p.code for p in router.packages}, {p.code for p in BOT_PACKAGES})

        menu = router.get_menu_interactive()
        self.assertIn("10 paket", menu["action"]["sections"][0]["rows"][0]["description"])

        # Digit-boundary disambiguation prevents "15gb" matching 5 GB or "150gb" matching 50 GB
        self.assertEqual(router._match_pkg("beli 15gb", "").code, "BOT_3HARI_15GB")
        self.assertEqual(router._match_pkg("beli 30gb", "").code, "BOT_7HARI_30GB")
        self.assertEqual(router._match_pkg("paket 150gb", "").code, "BOT_30HARI_150GB_1HP")
        self.assertEqual(router._match_pkg("paket 150gb 2hp", "").code, "BOT_2AKUN_150GB")
        self.assertEqual(router._match_pkg("paket 200gb 3hp", "").code, "BOT_3AKUN_200GB")

        # Deprecated & blocked SKUs must not match into BOT router
        self.assertIsNone(router._match_pkg("7HARI_25GB", ""))
        self.assertIsNone(router._match_pkg("", "pkg_30hari_140gb_2hp"))
        self.assertIsNone(router._match_pkg("BOT_24JAM_6GB", ""))

        # Intent normalization with BOT_PACKAGES
        self.assertEqual(normalize_intent("saya mau beli yang 15gb", packages=BOT_PACKAGES), "bot_3hari_15gb")
        self.assertEqual(normalize_intent("paket 30gb", packages=BOT_PACKAGES), "bot_7hari_30gb")

        # Native information interactive rejects deprecated legacy selection in BOT mode
        at = datetime.now(timezone.utc)
        wire, state = compose_native(Inbound(id="1", at=at, kind="TEXT", text="paket"), None, at=at)
        self.assertEqual(len(wire["action"]["sections"][0]["rows"]), 10)
        self.assertEqual(state["catalog"], "BOT")
        legacy_action = "ni." + state["context"] + "." + PACKAGE_IDS["7HARI_25GB"]
        with self.assertRaises(ProviderProblem):
            compose_native(Inbound(id="2", at=at, kind="LIST_REPLY", selected_id=legacy_action), {**state, "actions": [PACKAGE_IDS["7HARI_25GB"]]}, at=at)

    def test_03_sandbox_e2e_approved_bot_lifecycle_and_historical_legacy_preservation(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = Settings(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=False,
            admin_enabled=True,
            admin_username="ops_m316",
            admin_password_hash=SecretStr(self.admin_hash),
            doku_mode="sandbox",
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=SecretStr(self.doku_secret),
            doku_mock_enabled=True,
            doku_mock_webhook_secret=SecretStr(self.doku_secret),
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            direct_adapter_enabled=True,
            direct_adapter_url="http://127.0.0.1:8799",
            direct_adapter_api_key=SecretStr(self.adapter_key),
            direct_adapter_hmac_secret=SecretStr(self.adapter_hmac),
        )
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)

        try:
            # 1. Seed a historical pre-deprecation legacy order + voucher to prove non-destructive preservation
            legacy_pkg = next(p for p in PACKAGES if p.code == "7HARI_25GB")
            legacy_order = OrderSnapshot.from_package(
                legacy_pkg, "6281111222233", "ORD-HIST-LEGACY-7H25"
            ).with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
            legacy_voucher = VoucherSnapshot.from_order(legacy_order, "VC-HIST-7H25", "legpw1")
            store.save_order(legacy_order)
            store.save_voucher(legacy_voucher, legacy_order.customer_phone, legacy_order.order_id)
            hist_token, _ = store.create_order_retrieval_token(legacy_order.order_id, ttl_seconds=86400)

            hist_status = client.get(f"/api/customer/orders/{legacy_order.order_id}/status", params={"token": hist_token})
            self.assertEqual(hist_status.status_code, 200)
            hist_body = hist_status.json()
            self.assertEqual(hist_body["package_code"], "7HARI_25GB")
            self.assertEqual(hist_body["amount"], 40000)
            self.assertTrue(hist_body["voucher"]["authorized"])
            self.assertEqual(hist_body["voucher"]["voucher_code"], "VC-HIST-7H25")

            # 2. New customer selects approved weekly replacement BOT_7HARI_30GB (Rp30,000, ug=741679)
            create_resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": "BOT_7HARI_30GB"},
            )
            self.assertEqual(create_resp.status_code, 201, create_resp.text)
            ord_json = create_resp.json()
            order_id = ord_json["order_id"]
            token = ord_json["retrieval_token"]
            self.assertEqual(ord_json["total_amount"], 30000)

            # 3. Authenticated DOKU webhook settles payment, allocates mock voucher, enqueues outbox
            paid_body = json.dumps({
                "order": {"invoice_number": f"INV-{order_id}", "amount": 30000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            wh = client.post("/api/v1/payments/doku/notify", content=paid_body, headers=self._sign_doku(paid_body))
            self.assertEqual(wh.status_code, 200, wh.text)
            voucher = store.get_voucher_by_order_id(order_id)
            self.assertIsNotNone(voucher)

            # 4. MockTransport processes WhatsApp notification
            dispatched: list[dict] = []

            def handler(request: httpx.Request) -> httpx.Response:
                dispatched.append(json.loads(request.content.decode("utf-8")))
                return httpx.Response(200, json={
                    "status": "DISPATCHED",
                    "idempotency_key": dispatched[-1]["idempotency_key"],
                    "delivery_status": "SENT",
                    "provider_message_id": "mock-m316-1",
                    "is_duplicate": False,
                })

            adapter_client = DirectAdapterClient(settings=settings, transport=httpx.MockTransport(handler))
            paid_order = store.get_order(order_id)
            res = adapter_client.deliver_voucher_notification(paid_order, voucher, store=store)
            self.assertEqual(res["status"], "DISPATCHED")
            self.assertEqual(len(dispatched), 1)

            # 5. Customer retrieves authorized voucher + Admin dashboard confirms order/package
            cust_ok = client.get(f"/api/customer/orders/{order_id}/status", params={"token": token}).json()
            self.assertEqual(cust_ok["visual_state"], "COMPLETED")
            self.assertEqual(cust_ok["voucher"]["voucher_code"], voucher.code)

            adm_pkgs = client.get("/admin/packages?catalog=BOT", headers=self.admin_headers)
            self.assertEqual(adm_pkgs.status_code, 200)
            self.assertEqual(len(adm_pkgs.json()), 10)
        finally:
            engine.dispose()

    def test_04_all_14_negative_checkout_payment_fulfillment_and_safety_scenarios(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        order_api_key = "m316-order-api-key-0123456789abcdef"
        settings = Settings(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=False,
            use_voucher_inventory=False,
            order_api_key=SecretStr(order_api_key),
            doku_mode="sandbox",
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=SecretStr(self.doku_secret),
            doku_mock_enabled=True,
            doku_mock_webhook_secret=SecretStr(self.doku_secret),
            ruijie_mode="mock",
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr(self.adapter_key),
            direct_adapter_hmac_secret=SecretStr(self.adapter_hmac),
        )
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)

        try:
            # 1 & 6 & 7: Deprecated legacy SKUs, MOCK_ONLY, and BLOCKED/unknown SKUs rejected (400/422)
            for idx, legacy_pkg in enumerate(PACKAGES):
                r_cust = client.post("/api/customer/orders", json={"phone": "081234567890", "package_code": legacy_pkg.code})
                self.assertEqual(r_cust.status_code, 400, f"{legacy_pkg.code} should reject on customer checkout")
                r_ord = client.post(
                    "/orders",
                    headers={"X-API-Key": order_api_key, "Idempotency-Key": f"neg-leg-{idx}"},
                    json={"whatsapp_number": "081234567890", "package_code": legacy_pkg.code},
                )
                self.assertEqual(r_ord.status_code, 400, f"{legacy_pkg.code} should reject in BOT mode")

            for blocked in (*BLOCKED_PACKAGES.keys(), "NONEXISTENT_SKU"):
                self.assertEqual(
                    client.post("/api/customer/orders", json={"phone": "081234567890", "package_code": blocked}).status_code,
                    400,
                )

            # 2: Conflicting Ruijie group check rejects legacy 7HARI_25GB
            ok_7h25, _ = validate_package_for_commercial_checkout(next(p for p in PACKAGES if p.code == "7HARI_25GB"))
            self.assertFalse(ok_7h25)

            # 3: Client tampered price rejected (422)
            tamper_resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": "BOT_30HARI_80GB", "price_idr": 1000},
            )
            self.assertEqual(tamper_resp.status_code, 422)

            # Create valid BOT order for payment & fulfillment negative scenarios
            order_resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": "BOT_30HARI_80GB"},
            )
            self.assertEqual(order_resp.status_code, 201)
            order_id = order_resp.json()["order_id"]

            # 8 & 9: Invalid payment HMAC signature (403) and underpayment (409)
            bad_body = json.dumps({
                "order": {"invoice_number": f"INV-{order_id}", "amount": 80000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            bad_headers = self._sign_doku(bad_body)
            bad_headers["Signature"] = "HMACSHA256=" + ("0" * 64)
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=bad_body, headers=bad_headers).status_code, 403)

            # Test underpayment on a dedicated order because mismatch transitions to FULFILLMENT_MISMATCH
            under_id = client.post("/api/customer/orders", json={"phone": "081234567890", "package_code": "BOT_30HARI_80GB"}).json()["order_id"]
            under_body = json.dumps({
                "order": {"invoice_number": f"INV-{under_id}", "amount": 50000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=under_body, headers=self._sign_doku(under_body)).status_code, 409)
            self.assertIsNone(store.get_voucher_by_order_id(under_id))

            # 10 & 11: Duplicate payment callback & duplicate fulfillment idempotency
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=bad_body, headers=self._sign_doku(bad_body)).status_code, 200)
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=bad_body, headers=self._sign_doku(bad_body)).status_code, 200)
            svc = VoucherFulfillmentService(settings=settings, store=store)
            paid_snap = store.get_order(order_id)
            v1, meta1 = svc.fulfill_order(paid_snap)
            v2, meta2 = svc.fulfill_order(paid_snap)
            self.assertEqual(meta1["status"], "ALREADY_FULFILLED")
            self.assertEqual(v1.code, v2.code)

            # 4 & 5: Invalid order snapshot (price/duration) & incorrect voucher device limit
            with self.assertRaises(FulfillmentMismatchError):
                svc.fulfill_order(replace(paid_snap, order_id="ORD-M316-TAMPER-PRC", price_idr=5000))
            with self.assertRaises(FulfillmentMismatchError):
                svc.fulfill_order(replace(paid_snap, order_id="ORD-M316-TAMPER-DUR", duration_minutes=60))
            with self.assertRaises(FulfillmentMismatchError):
                validate_order_voucher_match(paid_snap, replace(v1, max_devices=3))

            # 12: Missing inventory blocks fulfillment cleanly into PAID_AWAITING_STOCK (never invents voucher)
            inv_snap = OrderSnapshot.from_package(BOT_PACKAGE_BY_CODE["BOT_1HARI_5GB"], "6281234567890", "ORD-PRD-NOSTOCK-01")
            store.save_order(inv_snap)
            inv_svc = VoucherFulfillmentService(
                settings=Settings(_env_file=None, environment="production", vault_db_path=str(self.vault_path), voucher_encryption_key=SecretStr("prod-key-at-least-32-chars-long!!")),
                store=store,
            )
            inv_v, inv_meta = inv_svc.fulfill_order(inv_snap, force_inventory=True)
            self.assertIsNone(inv_v)
            self.assertEqual(inv_meta["status"], "PAID_AWAITING_STOCK")

            # 13: Unverified payment cannot dispatch WhatsApp
            unpaid_snap = store.get_order(under_id)
            adapter_client = DirectAdapterClient(settings=settings)
            with self.assertRaises(UnverifiedPaymentBypassError):
                adapter_client.deliver_voucher_notification(unpaid_snap, None, store=store)  # type: ignore[arg-type]

            # 14: STOP_SALE enabled blocks checkout (503)
            stop_client = TestClient(create_app(Settings(_env_file=None, environment="test", stop_sale_enabled=True, vault_db_path=str(self.vault_path))))
            self.assertEqual(
                stop_client.post("/api/customer/orders", json={"phone": "081234567890", "package_code": "BOT_1HARI_5GB"}).status_code,
                503,
            )
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
