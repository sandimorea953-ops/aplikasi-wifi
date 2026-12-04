"""M15.1 Tests for 24/7 WhatsApp Reliability, Restart Recovery & Provider Health Monitoring."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import tempfile
import unittest
from pathlib import Path
import sys

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.admin_auth import AdminAuthLimiter, hash_admin_password
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.api.api_co_id_webhook import reset_in_memory_webhook_cache, reset_webhook_state
from app.main import create_app
from app.services.outbox_worker import BiConnectOutboxWorker
from app.services.whatsapp_health import (
    DEFAULT_PROD_WEBHOOK_URL,
    WhatsAppReliabilityMonitor,
    reset_provider_probe_cache,
)


class M151WhatsAppReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "m15_1_vault.sqlite"
        self.prev_vault_env = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        self.store = get_customer_store(self.db_path)
        reset_webhook_state()
        reset_provider_probe_cache()

        self.secret = "m15_1_webhook_signing_secret_00112233445566"
        self.api_key = "m15_1_super_secret_api_key_do_not_expose"
        self.phone = "62895618314660"
        self.sender = "6285121114667"
        self.phone_id = "cmvua5domzxbljk9gl7u598tx"

        self.base_settings = Settings(
            environment="test",
            database_url=None,
            stop_sale_enabled=True,
            api_co_id_mode="MOCK",
            api_co_id_native_enabled=True,
            api_co_id_native_webhook_mode="PILOT",
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_api_key=SecretStr(self.api_key),
            api_co_id_sender_e164=SecretStr(self.sender),
            api_co_id_test_recipient=SecretStr(self.phone),
            api_co_id_phone_number_id=self.phone_id,
            admin_enabled=True,
            admin_username="wa_ops_admin",
            admin_password_hash=SecretStr(hash_admin_password("WaOpsStrongPass2026!")),
        )

    def tearDown(self):
        reset_webhook_state()
        reset_provider_probe_cache()
        if self.prev_vault_env is None:
            os.environ.pop("BICONNECT_VAULT_DB_PATH", None)
        else:
            os.environ["BICONNECT_VAULT_DB_PATH"] = self.prev_vault_env
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def _sign(self, body: bytes) -> str:
        return hmac.new(self.secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    def _inbound_payload(
        self,
        wamid: str,
        *,
        phone: str | None = None,
        text_body: str = "Halo",
        selected_id: str | None = None,
    ) -> dict:
        sender_phone = phone or self.phone
        raw_msg: dict = {
            "id": wamid,
            "from": sender_phone,
            "timestamp": "1762860000",
        }
        if selected_id:
            raw_msg["type"] = "interactive"
            raw_msg["interactive"] = {
                "type": "button_reply",
                "button_reply": {"id": selected_id, "title": "Button"},
            }
            msg_type = "interactive"
        else:
            raw_msg["type"] = "text"
            raw_msg["text"] = {"body": text_body}
            msg_type = "text"

        return {
            "event": "message.received",
            "timestamp": "2026-11-11T12:00:00Z",
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": sender_phone,
                "message_id": f"crm-{wamid}",
                "message_type": msg_type,
                "raw": raw_msg,
            },
        }

    def test_01_persistent_wamid_dedup_survives_backend_restart(self):
        app1 = create_app(self.base_settings)
        client1 = TestClient(app1)
        body = json.dumps(self._inbound_payload("wamid.RESTART_DEDUP_001", text_body="Halo")).encode("utf-8")

        resp1 = client1.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1.json()["status"], "ok")
        self.assertEqual(resp1.json()["reply_phase"], "MENU_REPLY")

        # Simulate process restart: wipe all in-memory caches while SQLite persists
        reset_in_memory_webhook_cache()
        app2 = create_app(self.base_settings)
        client2 = TestClient(app2)

        resp2 = client2.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["status"], "duplicate")

    def test_02_persistent_session_fsm_recovers_across_backend_restart(self):
        # Allow PURCHASE step check cleanly under STOP_SALE=False in isolated test DB
        buy_settings = self.base_settings.model_copy(update={"stop_sale_enabled": False})
        client1 = TestClient(create_app(buy_settings))

        for idx, text_val in enumerate(("Halo", "1", "50GB"), start=1):
            payload = self._inbound_payload(f"wamid.SESS_{idx}", text_body=text_val)
            body = json.dumps(payload).encode("utf-8")
            resp = client1.post(
                "/webhooks/api-co-id/native",
                content=body,
                headers={"X-Webhook-Signature": self._sign(body)},
            )
            self.assertEqual(resp.status_code, 200)

        saved = self.store.load_customer_session(self.phone)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["state"], "PACKAGE_DETAIL")
        self.assertEqual(saved["current_package_code"], "14HARI_50GB")

        # Simulate backend process restart -> clear in-memory _active_sessions & boot fresh app
        reset_in_memory_webhook_cache()
        client2 = TestClient(create_app(buy_settings))

        # Tap btn_buy_now immediately after restart without re-navigating from MENU
        payload_buy = self._inbound_payload("wamid.SESS_4", selected_id="btn_buy_now")
        body_buy = json.dumps(payload_buy).encode("utf-8")
        resp_buy = client2.post(
            "/webhooks/api-co-id/native",
            content=body_buy,
            headers={"X-Webhook-Signature": self._sign(body_buy)},
        )
        self.assertEqual(resp_buy.status_code, 200)
        data_buy = resp_buy.json()
        self.assertEqual(data_buy["reply_phase"], "BUY_SIMULATION_REPLY")
        saved_after = self.store.load_customer_session(self.phone)
        self.assertIsNotNone(saved_after)
        self.assertEqual(saved_after["state"], "PURCHASE")

        # Also test STOP_SALE=True across restart leaves zero drafted orders
        reset_in_memory_webhook_cache()
        stop_client = TestClient(create_app(self.base_settings))
        self.store.save_customer_session(
            customer_phone=self.phone,
            state="PACKAGE_DETAIL",
            current_package_code="14HARI_50GB",
        )
        before_orders = len(self.store.get_orders_for_customer(self.phone, limit=20))
        payload_stop = self._inbound_payload("wamid.SESS_STOP_5", selected_id="btn_buy_now")
        body_stop = json.dumps(payload_stop).encode("utf-8")
        resp_stop = stop_client.post(
            "/webhooks/api-co-id/native",
            content=body_stop,
            headers={"X-Webhook-Signature": self._sign(body_stop)},
        )
        self.assertEqual(resp_stop.status_code, 200)
        self.assertEqual(resp_stop.json()["reply_phase"], "STOP_SALE_BLOCKED")
        after_orders = len(self.store.get_orders_for_customer(self.phone, limit=20))
        self.assertEqual(after_orders, before_orders)

    def test_03_pilot_allowlist_fails_closed_when_missing_or_mismatched(self):
        no_allowlist_settings = self.base_settings.model_copy(
            update={"api_co_id_mode": "PILOT", "api_co_id_native_enabled": False,
                    "api_co_id_test_recipient": None}
        )
        client = TestClient(create_app(no_allowlist_settings))
        body = json.dumps(self._inbound_payload("wamid.ALLOW_NONE_1", text_body="Halo")).encode("utf-8")
        resp = client.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json().get("outbound"), "blocked_allowlist_missing")
        with self.store._get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM inbound_wamid_dedup").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM customer_sessions").fetchone()[0], 0)

        mismatched_settings = self.base_settings.model_copy(
            update={"api_co_id_mode": "PILOT", "api_co_id_native_enabled": False}
        )
        mismatched_client = TestClient(create_app(mismatched_settings))
        mismatched_body = json.dumps(
            self._inbound_payload("wamid.ALLOW_MISMATCH_1", phone="6280000000009", text_body="Halo")
        ).encode("utf-8")
        mismatched_resp = mismatched_client.post(
            "/webhooks/api-co-id/native",
            content=mismatched_body,
            headers={"X-Webhook-Signature": self._sign(mismatched_body)},
        )
        self.assertEqual(mismatched_resp.status_code, 200)
        self.assertEqual(mismatched_resp.json().get("outbound"), "blocked_allowlist")
        with self.store._get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM inbound_wamid_dedup").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM customer_sessions").fetchone()[0], 0)

        pilot_settings = self.base_settings.model_copy(update={"api_co_id_mode": "PILOT"})
        worker = BiConnectOutboxWorker(settings=pilot_settings, store=self.store)
        ok, err = worker._send_via_api_co_id("6281111111111", "Unauthorized check")
        self.assertFalse(ok)
        self.assertEqual(err, "BLOCKED_NOT_IN_PILOT_ALLOWLIST")

        ok2, err2 = BiConnectOutboxWorker(settings=no_allowlist_settings, store=self.store)._send_via_api_co_id(
            self.phone, "No allowlist"
        )
        self.assertFalse(ok2)
        self.assertEqual(err2, "BLOCKED_PILOT_ALLOWLIST_MISSING")

    def test_04_outbox_worker_heartbeat_and_transient_retry_recovery(self):
        outbox_id = self.store.enqueue_notification(
            customer_phone=self.phone,
            notification_type="GENERAL",
            payload={"message": "BiConnect recovery probe"},
        )
        attempts = {"count": 0}

        def flaky_sender(_phone: str, _text: str):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return False, "HTTP_503"
            return True, None

        worker = BiConnectOutboxWorker(settings=self.base_settings, store=self.store, sender_fn=flaky_sender)
        stat1 = worker.process_once()
        self.assertEqual(stat1["retried"], 1)
        hb1 = self.store.get_worker_heartbeat("outbox_worker")
        self.assertIsNotNone(hb1)
        self.assertEqual(hb1["consecutive_errors"], 1)
        self.assertEqual(hb1["last_error"], "HTTP_503")

        # Next attempt passes once retry is due
        stat2 = worker.process_once()
        self.assertEqual(stat2["sent"], 1)
        hb2 = self.store.get_worker_heartbeat("outbox_worker")
        self.assertIsNotNone(hb2)
        self.assertEqual(hb2["status"], "OK")
        self.assertEqual(hb2["consecutive_errors"], 0)
        self.assertEqual(self.store.get_outbox_stats().get("SENT"), 1)

    def test_05_provider_health_disconnect_detection_and_admin_endpoint_secret_free(self):
        pilot_settings = self.base_settings.model_copy(update={"api_co_id_mode": "PILOT"})

        # Healthy connected device & active matching webhook
        def ok_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/phone-numbers"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "id": self.phone_id,
                                "display_phone_number": self.sender,
                                "connection_status": "connected",
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "wh_1",
                            "url": DEFAULT_PROD_WEBHOOK_URL,
                            "is_active": True,
                            "status": "active",
                            "failure_count": 0,
                        }
                    ]
                },
            )

        self.store.record_worker_heartbeat("outbox_worker", status="OK", wa_mode="PILOT")
        mon_ok = WhatsAppReliabilityMonitor(
            settings=pilot_settings,
            store=self.store,
            transport=httpx.MockTransport(ok_handler),
        )
        rep_ok = mon_ok.get_readiness_report(probe_provider=True)
        self.assertEqual(rep_ok["overall_status"], "READY")
        self.assertTrue(rep_ok["provider"]["device_connected"])
        self.assertFalse(rep_ok["recovery_capabilities"]["auto_qr_reconnect_supported_by_provider"])
        serialized_ok = json.dumps(rep_ok)
        self.assertNotIn(self.api_key, serialized_ok)
        self.assertNotIn(self.secret, serialized_ok)
        self.assertNotIn(self.sender, serialized_ok)
        self.assertNotIn(self.phone, serialized_ok)

        # Disconnected / QR required + auto-disabled webhook detection
        def down_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/phone-numbers"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "id": self.phone_id,
                                "display_phone_number": self.sender,
                                "connection_status": "disconnected",
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "wh_1",
                            "url": "https://stale.trycloudflare.com/webhooks/api-co-id/native",
                            "is_active": False,
                            "status": "disabled",
                            "failure_count": 10,
                            "disable_reason": "Auto-disabled after 10 consecutive delivery failures",
                        }
                    ]
                },
            )

        mon_down = WhatsAppReliabilityMonitor(
            settings=pilot_settings,
            store=self.store,
            transport=httpx.MockTransport(down_handler),
        )
        rep_down = mon_down.get_readiness_report(probe_provider=True)
        self.assertEqual(rep_down["overall_status"], "CRITICAL")
        codes = {a["code"] for a in rep_down["alerts"]}
        self.assertIn("WA_DEVICE_DISCONNECTED_QR_REQUIRED", codes)
        self.assertIn("WA_WEBHOOK_URL_MISMATCH", codes)
        self.assertIn("WA_WEBHOOK_DISABLED", codes)

        # Verify FastAPI admin endpoint requires auth & returns safe report
        app = create_app(pilot_settings)
        client = TestClient(app, base_url="https://admin.biconnect.click")
        self.assertEqual(client.get("/admin/whatsapp-24-7-health").status_code, 401)
        resp_admin = client.get(
            "/admin/whatsapp-24-7-health",
            auth=("wa_ops_admin", "WaOpsStrongPass2026!"),
        )
        self.assertEqual(resp_admin.status_code, 200)
        body_str = resp_admin.text
        self.assertNotIn(self.api_key, body_str)
        self.assertNotIn(self.secret, body_str)
        self.assertNotIn(self.phone, body_str)

    def test_06_webhook_health_endpoint_reports_degraded_without_secret_in_pilot(self):
        degraded_settings = self.base_settings.model_copy(
            update={"api_co_id_mode": "PILOT", "api_co_id_webhook_secret": None}
        )
        client = TestClient(create_app(degraded_settings))
        resp = client.get("/webhooks/api-co-id/native")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "degraded")

        ready_client = TestClient(create_app(self.base_settings.model_copy(update={"api_co_id_mode": "PILOT"})))
        resp2 = ready_client.get("/webhooks/api-co-id/native")
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["status"], "ready")


if __name__ == "__main__":
    unittest.main()
