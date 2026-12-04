"""Milestone M31.4 - Authoritative Single-Source-of-Truth Catalog & Full Sandbox E2E Checkout Acceptance Suite."""
from __future__ import annotations

import base64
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

import httpx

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

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings, get_settings
from app.db.models import Base
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import (
    ALL_PACKAGES,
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
from app.integrations.doku.checkout import checkout_signature
from app.integrations.whatsapp.direct_adapter_client import (
    DirectAdapterClient,
    UnverifiedPaymentBypassError,
)
from app.main import create_app
from app.services.ruijie_replenishment import OFFICIAL_REPLENISHMENT_POLICIES


class TestM314SandboxE2EAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.vault_path = Path(self.temp_dir.name) / "m31_4_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m31_4_main.sqlite"
        self._prev_env = {
            k: os.environ.get(k)
            for k in (
                "BICONNECT_ENVIRONMENT",
                "BICONNECT_VAULT_DB_PATH",
                "BICONNECT_STOP_SALE_ENABLED",
            )
        }
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ.pop("BICONNECT_STOP_SALE_ENABLED", None)
        get_settings.cache_clear()

        self.client_id = "SANDBOX_DOKU_CLIENT_M31_4"
        self.doku_secret = "doku-sandbox-webhook-secret-m31-4-0123456789abcdef"
        self.adapter_key = "m314-sandbox-adapter-key-0123456789"
        self.adapter_hmac = "f" * 64
        self.admin_pw = "Admin-Sandbox-Pass-M31-4!"
        self.admin_hash = hash_admin_password(self.admin_pw)
        self.admin_headers = {
            "Authorization": "Basic " + base64.b64encode(f"sandbox_ops:{self.admin_pw}".encode()).decode()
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

    def test_01_single_source_of_truth_projections_and_replenishment_sync(self):
        self.assertEqual(len(CANONICAL_CATALOG_REGISTRY), len(ALL_PACKAGES))
        self.assertEqual(len(project_website_catalog()), len(BOT_PACKAGES))
        self.assertEqual(len(project_bot_catalog()), len(BOT_PACKAGES))
        self.assertEqual(len(project_admin_catalog("BOT")), 10)
        self.assertEqual(len(project_admin_catalog("LEGACY")), 8)
        self.assertEqual(len(project_admin_catalog("ALL")), 18)

        mappings = project_ruijie_mappings()
        self.assertEqual(set(mappings.keys()), {p.code for p in ALL_PACKAGES})
        conflicts = find_user_group_conflicts()
        self.assertEqual(set(conflicts.keys()), {430305, 430316, 430317})

        for code, policy in OFFICIAL_REPLENISHMENT_POLICIES.items():
            pkg = BOT_PACKAGE_BY_CODE[code]
            self.assertEqual(policy.user_group_id, pkg.user_group_id)
            self.assertEqual(policy.auth_profile_id, pkg.auth_profile_id)
            self.assertEqual(policy.display_name, pkg.display_name or pkg.code)

    def test_02_full_sandbox_e2e_checkout_pipeline_to_whatsapp_mock_and_admin_monitoring(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = Settings(
            _env_file=None,
            environment="test",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=False,
            admin_enabled=True,
            admin_username="sandbox_ops",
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
            # 1. Catalog discovery
            cat_resp = client.get("/api/customer/packages")
            self.assertEqual(cat_resp.status_code, 200)
            bot_items = {row["code"]: row for row in cat_resp.json()}
            self.assertEqual(len(bot_items), 10)
            self.assertEqual(bot_items["BOT_30HARI_150GB_1HP"]["price_idr"], 35000)

            # 2. Order creation & QRIS intent (forged client fields rejected)
            bad_create = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP", "price_idr": 1},
            )
            self.assertEqual(bad_create.status_code, 422)

            create_resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP"},
            )
            self.assertEqual(create_resp.status_code, 201)
            order_data = create_resp.json()
            order_id = order_data["order_id"]
            token = order_data["retrieval_token"]
            self.assertTrue(order_id.startswith("ORD-SBX-"))
            self.assertEqual(order_data["total_amount"], 35000)
            self.assertIn("ID.CO.QRIS", order_data["qris_string"])

            # 3. Payment gate: unpaid cannot be delivered or unlocked
            order_before = store.get_order(order_id)
            self.assertIsNotNone(order_before)
            mock_sends: list[dict[str, object]] = []

            def adapter_handler(request: httpx.Request) -> httpx.Response:
                auth_hdr = request.headers.get("X-Service-Auth")
                ts_hdr = request.headers.get("X-Timestamp", "")
                nonce_hdr = request.headers.get("X-Nonce", "")
                sig_hdr = request.headers.get("X-Signature", "")
                body_text = request.content.decode("utf-8")
                expected_sig = hmac.new(
                    self.adapter_hmac.encode("utf-8"),
                    f"{ts_hdr}.{nonce_hdr}.{body_text}".encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
                if auth_hdr != f"Bearer {self.adapter_key}" or sig_hdr != expected_sig:
                    return httpx.Response(401, json={"error": "UNAUTHORIZED"})
                payload = json.loads(body_text)
                mock_sends.append(payload)
                return httpx.Response(
                    200,
                    json={
                        "status": "DISPATCHED",
                        "idempotency_key": payload["idempotency_key"],
                        "delivery_status": "SENT",
                        "provider_message_id": f"mock-wamid-{len(mock_sends)}",
                        "is_duplicate": len(mock_sends) > 1,
                    },
                )

            adapter_client = DirectAdapterClient(
                settings=settings,
                transport=httpx.MockTransport(adapter_handler),
            )
            with self.assertRaises(UnverifiedPaymentBypassError):
                adapter_client.deliver_voucher_notification(order_before, None, store=store)  # type: ignore[arg-type]

            # A too-small callback amount rejects (409) & quarantines FULFILLMENT_MISMATCH
            bad_ord_resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": "BOT_30HARI_150GB_1HP"},
            )
            self.assertEqual(bad_ord_resp.status_code, 201)
            bad_order_id = bad_ord_resp.json()["order_id"]
            underpay_body = json.dumps({
                "order": {"invoice_number": f"INV-{bad_order_id}", "amount": 1, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            underpay_resp = client.post(
                "/api/v1/payments/doku/notify",
                content=underpay_body,
                headers=self._sign_doku(underpay_body),
            )
            self.assertEqual(underpay_resp.status_code, 409)
            self.assertIsNone(store.get_voucher_by_order_id(bad_order_id))

            # 4. Verified payment webhook callback -> voucher fulfillment mock + outbox
            paid_body = json.dumps({
                "order": {"invoice_number": f"INV-{order_id}", "amount": 35000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            wh1 = client.post("/api/v1/payments/doku/notify", content=paid_body, headers=self._sign_doku(paid_body))
            self.assertEqual(wh1.status_code, 200, wh1.text)
            wh2 = client.post("/api/v1/payments/doku/notify", content=paid_body, headers=self._sign_doku(paid_body))
            self.assertEqual(wh2.status_code, 200, wh2.text)

            voucher = store.get_voucher_by_order_id(order_id)
            self.assertIsNotNone(voucher)
            with store._get_connection() as conn:
                v_count = conn.execute("SELECT COUNT(*) FROM customer_vouchers WHERE order_id = ?", (order_id,)).fetchone()[0]
                outbox_rows = conn.execute("SELECT outbox_id, notification_type, status FROM notification_outbox").fetchall()
            self.assertEqual(v_count, 1)
            self.assertTrue(len(outbox_rows) >= 1)

            # 5. Dispatch over MockTransport WhatsApp adapter
            paid_order = store.get_order(order_id)
            self.assertIsNotNone(paid_order)
            delivery_res = adapter_client.deliver_voucher_notification(paid_order, voucher, store=store)
            self.assertEqual(delivery_res["status"], "DISPATCHED")
            self.assertEqual(len(mock_sends), 1)
            self.assertEqual(mock_sends[0]["idempotency_key"], order_id)

            # 6. Scoped customer voucher retrieval vs unauthenticated/masked lookup
            masked_status = client.get(f"/api/customer/orders/{order_id}/status").json()
            self.assertEqual(masked_status["visual_state"], "COMPLETED")
            self.assertFalse(masked_status["voucher"]["authorized"])
            self.assertIsNone(masked_status["voucher"]["hotspot_password"])

            auth_status = client.get(
                f"/api/customer/orders/{order_id}/status",
                params={"token": token},
            ).json()
            self.assertEqual(auth_status["visual_state"], "COMPLETED")
            self.assertTrue(auth_status["voucher"]["authorized"])
            self.assertEqual(auth_status["voucher"]["voucher_code"], voucher.code)
            self.assertTrue(bool(auth_status["voucher"]["hotspot_password"]))

            lookup_phone_only = client.post(
                "/api/customer/vouchers/lookup",
                json={"phone": "081234567890"},
            ).json()
            self.assertFalse(lookup_phone_only["authorized"])
            self.assertIsNone(lookup_phone_only["active_vouchers"][0]["hotspot_password"])

            # 7. Admin monitoring read-only endpoints
            adm_pkgs = client.get("/admin/packages?catalog=BOT", headers=self.admin_headers)
            self.assertEqual(adm_pkgs.status_code, 200)
            self.assertEqual(len(adm_pkgs.json()), 10)
            adm_overview = client.get("/admin/overview", headers=self.admin_headers)
            self.assertEqual(adm_overview.status_code, 200)
        finally:
            engine.dispose()

    def test_03_mock_only_and_unavailable_packages_fail_closed(self):
        client = TestClient(
            create_app(
                Settings(
                    _env_file=None,
                    environment="production",
                    vault_db_path=str(self.vault_path),
                    stop_sale_enabled=False,
                    voucher_encryption_key=SecretStr("prod-strong-key-at-least-32-characters!!"),
                )
            )
        )
        for bad_code in ("30HARI_140GB_2HP", "30HARI_190GB_3HP", "BOT_24JAM_6GB", "7HARI_25GB", "NONEXISTENT"):
            resp = client.post(
                "/api/customer/orders",
                json={"phone": "081234567890", "package_code": bad_code},
            )
            self.assertEqual(resp.status_code, 400, f"Expected 400 for {bad_code}: {resp.text}")


if __name__ == "__main__":
    unittest.main()
