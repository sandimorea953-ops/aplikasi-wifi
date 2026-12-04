"""Milestone M32 — Complete End-to-End Customer Journey, Outbox Bridge, Pilot Console & Safety Regression Tests."""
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
for p in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.api.admin import build_pilot_console_snapshot  # noqa: E402
from app.api.direct_adapter_webhook import clear_direct_adapter_bridge_caches  # noqa: E402
from app.core.admin_auth import hash_admin_password  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.domain.order_snapshot import (  # noqa: E402
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
)
from app.domain.packages import BOT_PACKAGE_BY_CODE, PACKAGES  # noqa: E402
from app.integrations.doku.checkout import checkout_signature  # noqa: E402
from app.integrations.whatsapp.direct_adapter_client import (  # noqa: E402
    DEFAULT_DEV_ADAPTER_API_KEY,
    DEFAULT_DEV_ADAPTER_HMAC_SECRET,
    DirectAdapterClient,
)
from app.main import create_app  # noqa: E402
from app.services.customer_router import CustomerSessionRouter  # noqa: E402
from app.services.outbox_worker import BiConnectOutboxWorker  # noqa: E402
from app.services.voucher_fulfillment import VoucherFulfillmentService  # noqa: E402


class TestM32CompleteE2EAndPilot(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.vault_path = Path(self.temp_dir.name) / "m32_vault.sqlite"
        self.sql_path = Path(self.temp_dir.name) / "m32_orders.sqlite"
        self._prev_env = {
            k: os.environ.get(k)
            for k in ("BICONNECT_ENVIRONMENT", "BICONNECT_VAULT_DB_PATH", "BICONNECT_CATALOG_MODE", "BICONNECT_STOP_SALE_ENABLED")
        }
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ["BICONNECT_CATALOG_MODE"] = "BOT"
        os.environ.pop("BICONNECT_STOP_SALE_ENABLED", None)
        get_settings.cache_clear()
        clear_direct_adapter_bridge_caches()

        self.client_id = "SANDBOX_DOKU_M32"
        self.doku_secret = "doku-sandbox-m32-secret-0123456789abcdef01"
        self.admin_pw = "Admin-Pass-M32-Strong!"
        self.admin_headers = {
            "Authorization": "Basic " + base64.b64encode(f"ops_m32:{self.admin_pw}".encode()).decode()
        }

    def tearDown(self):
        clear_direct_adapter_bridge_caches()
        for k, prev in self._prev_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        base = dict(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            database_url=f"sqlite:///{self.sql_path.as_posix()}",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=False,
            use_voucher_inventory=False,
            doku_mode="sandbox",
            doku_checkout_enabled=False,
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=SecretStr(self.doku_secret),
            doku_mock_enabled=True,
            doku_mock_webhook_secret=SecretStr(self.doku_secret),
            ruijie_mode="mock",
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr(DEFAULT_DEV_ADAPTER_API_KEY),
            direct_adapter_hmac_secret=SecretStr(DEFAULT_DEV_ADAPTER_HMAC_SECRET),
            admin_enabled=True,
            admin_username="ops_m32",
            admin_password_hash=SecretStr(hash_admin_password(self.admin_pw)),
        )
        base.update(overrides)
        return Settings(**base)

    def _sign_doku(self, raw_body: bytes) -> dict[str, str]:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        req_id = f"req-{uuid.uuid4().hex[:10]}"
        sig = checkout_signature(
            self.client_id,
            req_id,
            ts,
            "/api/v1/payments/doku/notify",
            raw_body,
            SecretStr(self.doku_secret),
        )
        digest = base64.b64encode(hashlib.sha256(raw_body).digest()).decode()
        return {
            "Client-Id": self.client_id,
            "Request-Id": req_id,
            "Request-Timestamp": ts,
            "Signature": sig,
            "Digest": digest,
            "Content-Type": "application/json",
        }

    def _sign_adapter_inbound(self, body_dict: dict) -> tuple[bytes, dict[str, str]]:
        raw = json.dumps(body_dict).encode("utf-8")
        ts = str(int(datetime.now(timezone.utc).timestamp()))
        nonce = uuid.uuid4().hex
        canonical = f"{ts}.{nonce}.{raw.decode('utf-8')}"
        sig = hmac.new(DEFAULT_DEV_ADAPTER_HMAC_SECRET.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
        return raw, {
            "Content-Type": "application/json",
            "X-Service-Auth": f"Bearer {DEFAULT_DEV_ADAPTER_API_KEY}",
            "X-Timestamp": ts,
            "X-Nonce": nonce,
            "X-Signature": sig,
        }

    def test_01_whatsapp_bot_all_intents_ten_menu_selection_and_restart_recovery(self):
        store = CustomerDataStore(self.vault_path)
        settings = self._make_settings()
        phone = "6281234567890"
        router = CustomerSessionRouter(recipient=phone, store=store, settings=settings, allow_simulated_payment=False)

        # MENU -> CEK PESANAN (no orders yet), CEK VOUCHER, BANTUAN
        r_ord, ph_ord, _ = router.process(text="Cek Pesanan")
        self.assertEqual(ph_ord, "ORDER_STATUS_REPLY")
        self.assertIn("Belum ada pesanan", r_ord)

        router.process(text="Menu")
        _, ph_vc, _ = router.process(text="Cek Voucher")
        self.assertEqual(ph_vc, "VOUCHER_LIST_REPLY")

        router.process(text="Menu")
        _, ph_help, _ = router.process(text="Bantuan")
        self.assertEqual(ph_help, "SUPPORT_REPLY")

        # PAKET (verifies all 10 BOT packages + numeric selection #10)
        router.process(text="Menu")
        reply_pkt, phase_pkt, state_pkt = router.process(text="Paket")
        self.assertEqual(phase_pkt, "PACKAGES_REPLY")
        self.assertEqual(state_pkt, "CATALOG")
        self.assertIn("BOT_3AKUN_200GB", reply_pkt)

        # Numeric selection #10 must pick 3AKUN 200GB (previously broken >8 bug!)
        reply_10, phase_10, state_10 = router.process(text="10")
        self.assertEqual(phase_10, "DETAIL_REPLY")
        self.assertIn("BOT_3AKUN_200GB", reply_10)
        self.assertIn("3 HP", reply_10)

        # Restart recovery via /webhooks/direct-adapter/inbound
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)
        try:
            b1, h1 = self._sign_adapter_inbound({"message_id": "m32-rec-1", "sender": phone, "text": "Paket"})
            self.assertEqual(client.post("/webhooks/direct-adapter/inbound", content=b1, headers=h1).json()["state"], "CATALOG")

            # Duplicate message ID replays the original backend response.
            b1_dup, h1_dup = self._sign_adapter_inbound({"message_id": "m32-rec-1", "sender": phone, "text": "Paket"})
            replay = client.post("/webhooks/direct-adapter/inbound", content=b1_dup, headers=h1_dup)
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(replay.headers.get("X-Direct-Adapter-Replay"), "true")
            self.assertEqual(replay.json()["reply_phase"], "PACKAGES_REPLY")

            # Clear in-memory caches to simulate full backend process restart
            clear_direct_adapter_bridge_caches()
            b2, h2 = self._sign_adapter_inbound({"message_id": "m32-rec-2", "sender": phone, "text": "BOT_1HARI_5GB"})
            res2 = client.post("/webhooks/direct-adapter/inbound", content=b2, headers=h2).json()
            self.assertEqual(res2["reply_phase"], "DETAIL_REPLY")
            self.assertEqual(res2["state"], "PACKAGE_DETAIL")
            self.assertIsNotNone(res2["order_id"])
        finally:
            engine.dispose()

    def test_02_full_mock_pilot_rehearsal_inbound_to_doku_to_fulfill_to_outbox_to_adapter_and_status(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = self._make_settings()
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)
        phone = "6281234567890"

        try:
            # Step 1-4: WhatsApp customer conversation via loopback direct-adapter webhook
            for mid, text, expected_phase in [
                ("m32-flow-1", "Halo", "MENU_REPLY"),
                ("m32-flow-2", "Paket", "PACKAGES_REPLY"),
                ("m32-flow-3", "BOT_1HARI_5GB", "DETAIL_REPLY"),
                ("m32-flow-4", "Beli", "BUY_SIMULATION_REPLY"),
            ]:
                raw, hdrs = self._sign_adapter_inbound({"message_id": mid, "sender": phone, "text": text})
                r = client.post("/webhooks/direct-adapter/inbound", content=raw, headers=hdrs)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(r.json()["reply_phase"], expected_phase)

            order = store.get_latest_order_for_customer(phone)
            self.assertIsNotNone(order)
            self.assertEqual(order.package_code, "BOT_1HARI_5GB")
            self.assertEqual(order.price_idr, 10000)

            # Customer claiming "sudah bayar" must NOT mark order PAID or allocate voucher
            raw_claim, hdrs_claim = self._sign_adapter_inbound({"message_id": "m32-flow-5", "sender": phone, "text": "konfirmasi"})
            self.assertEqual(client.post("/webhooks/direct-adapter/inbound", content=raw_claim, headers=hdrs_claim).status_code, 200)
            self.assertIsNone(store.get_voucher_by_order_id(order.order_id))

            # Customer text STATUS while unpaid -> still shows waiting payment / non-PAID
            self.assertNotEqual(store.get_order(order.order_id).payment_status, PaymentStatus.PAID)

            # Step 5: Authenticated DOKU sandbox callback settles order -> fulfills 1 mock voucher -> enqueues outbox
            paid_body = json.dumps({
                "order": {"invoice_number": f"INV-{order.order_id}", "amount": 10000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            wh = client.post("/api/v1/payments/doku/notify", content=paid_body, headers=self._sign_doku(paid_body))
            self.assertEqual(wh.status_code, 200, wh.text)

            voucher = store.get_voucher_by_order_id(order.order_id)
            self.assertIsNotNone(voucher)
            self.assertEqual(voucher.quota_mb, 5120)
            self.assertEqual(voucher.duration_minutes, 1440)
            self.assertEqual(voucher.max_devices, 1)

            # Step 6: Outbox Worker atomically claims notification & dispatches via DirectAdapterClient (MockTransport)
            dispatched: list[dict] = []

            def adapter_mock_handler(request: httpx.Request) -> httpx.Response:
                dispatched.append(json.loads(request.content.decode("utf-8")))
                return httpx.Response(200, json={
                    "status": "DISPATCHED",
                    "idempotency_key": dispatched[-1]["idempotency_key"],
                    "delivery_status": "SENT",
                    "provider_message_id": "mock-m32-outbox-001",
                    "is_duplicate": False,
                })

            adapter_client = DirectAdapterClient(settings=settings, transport=httpx.MockTransport(adapter_mock_handler))
            worker = BiConnectOutboxWorker(settings=settings, store=store, direct_adapter_client=adapter_client)
            stats1 = worker.process_once()
            stats2 = worker.process_once()  # Second tick must not double-send!
            self.assertEqual(stats1["sent"], 1)
            self.assertEqual(stats2["scanned"], 0)
            self.assertEqual(len(dispatched), 1)
            self.assertEqual(dispatched[0]["idempotency_key"], order.order_id)

            # Step 7: Customer queries STATUS / CEK PESANAN / CEK VOUCHER -> receives voucher details
            clear_direct_adapter_bridge_caches()
            for mid, text, exp in [
                ("m32-flow-6", "Menu", "MENU_REPLY"),
                ("m32-flow-7", "Status", "ORDER_STATUS_REPLY"),
            ]:
                raw_q, hdrs_q = self._sign_adapter_inbound({"message_id": mid, "sender": phone, "text": text})
                rq = client.post("/webhooks/direct-adapter/inbound", content=raw_q, headers=hdrs_q).json()
                self.assertEqual(rq["reply_phase"], exp)
                if exp == "ORDER_STATUS_REPLY":
                    self.assertIn(voucher.code, rq["reply_text"])
                    self.assertIn("PAID", rq["reply_text"])

            # Step 8: Admin /ops-health-panel and /pilot-console match and leak zero secrets
            pilot_res = client.get("/admin/pilot-console", headers=self.admin_headers)
            self.assertEqual(pilot_res.status_code, 200)
            pilot_json = pilot_res.json()
            self.assertEqual(pilot_json["latest_order"]["order_id"], order.order_id)
            self.assertEqual(pilot_json["trial_authorization"]["historical_m30_4"]["status"], "EXHAUSTED")
            self.assertNotIn(self.doku_secret, pilot_res.text)
            self.assertNotIn(DEFAULT_DEV_ADAPTER_API_KEY, pilot_res.text)
        finally:
            engine.dispose()

    def test_03_negative_guards_overpayment_expired_outbox_retry_timeout_and_auth(self):
        engine = create_engine(f"sqlite:///{self.sql_path.as_posix()}", future=True)
        Base.metadata.create_all(engine)
        settings = self._make_settings()
        app = create_app(settings)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        client = TestClient(app)
        store = CustomerDataStore(self.vault_path)

        try:
            # 1. Unauthorized inbound webhook request rejected (401 / 403)
            self.assertEqual(client.post("/webhooks/direct-adapter/inbound", json={"message_id": "x", "sender": "6281234567890"}).status_code, 401)
            self.assertEqual(client.get("/admin/pilot-console").status_code, 401)

            # 2. Overpayment rejected (409) & zero voucher allocated
            pkg = BOT_PACKAGE_BY_CODE["BOT_8JAM_2GB"]
            o_over = OrderSnapshot.from_package(pkg, "6281234567890", "ORD-SBX-M32-OVER")
            store.save_order(o_over)
            over_body = json.dumps({
                "order": {"invoice_number": f"INV-{o_over.order_id}", "amount": 99000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=over_body, headers=self._sign_doku(over_body)).status_code, 409)
            self.assertIsNone(store.get_voucher_by_order_id(o_over.order_id))

            # 3. Expired order webhook blocked (409)
            o_exp = OrderSnapshot.from_package(pkg, "6281234567890", "ORD-SBX-M32-EXP").with_status(OrderStatus.CANCELLED, PaymentStatus.EXPIRED)
            store.save_order(o_exp)
            exp_body = json.dumps({
                "order": {"invoice_number": f"INV-{o_exp.order_id}", "amount": 5000, "currency": "IDR"},
                "transaction": {"status": "SUCCESS"},
            }).encode("utf-8")
            self.assertEqual(client.post("/api/v1/payments/doku/notify", content=exp_body, headers=self._sign_doku(exp_body)).status_code, 409)

            # 4. Adapter timeout inside outbox schedules retry cleanly without marking SENT
            o_paid = OrderSnapshot.from_package(pkg, "6281234567890", "ORD-SBX-M32-TO").with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.PAID)
            store.save_order(o_paid)
            VoucherFulfillmentService(settings=settings, store=store).fulfill_order(o_paid)

            def timeout_handler(_request: httpx.Request) -> httpx.Response:
                raise httpx.ReadTimeout("Simulated adapter timeout")

            timeout_client = DirectAdapterClient(settings=settings, transport=httpx.MockTransport(timeout_handler))
            w_to = BiConnectOutboxWorker(settings=settings, store=store, direct_adapter_client=timeout_client, max_retries=2)
            res_to = w_to.process_once()
            self.assertEqual(res_to["retried"], 1)
            self.assertEqual(res_to["sent"], 0)
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
