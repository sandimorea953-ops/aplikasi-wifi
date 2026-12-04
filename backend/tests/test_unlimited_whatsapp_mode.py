"""Comprehensive QA Suite for BiConnect UNLIMITED WhatsApp Mode & Enterprise Guardrails.

Test Scenarios:
1. 100 sequential replies in UNLIMITED mode without BUDGET_EXHAUSTED.
2. Per-customer sliding window rate limiting (max per minute).
3. Per-customer burst rate limiting (max burst in 5s).
4. Global throughput rate limiting (max messages per second).
5. Webhook deduplication & idempotency with WAMID tracker (no double replies).
6. Anti-loop & self-message echo drop (sender matching bot number).
7. LIMITED_PILOT fallback mode strictly enforcing pilot budget limit.
8. HTTP retry with exponential backoff on transient 5xx server errors.
9. Cost monitoring & threshold alert trigger.
10. WhatsApp Native Interactive message payloads preserved in UNLIMITED mode.
"""
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

from app.main import create_app
from app.core.config import Settings
from app.api.api_co_id_webhook import (
    reset_webhook_state,
    _rate_limiter,
    _wamid_tracker,
    get_pilot_budget_status,
)


class UnlimitedWhatsAppModeTestSuite(unittest.TestCase):
    def setUp(self):
        reset_webhook_state()
        self.secret = "test_signing_secret_unlimited_mode_889900"
        self.bot_sender = "6285121114667"
        self.tester_customer = "62895618314660"
        self.phone_id = "cmvua5domzxbljk9gl7u598tx"
        self.api_key = "test_api_co_id_key_val_123"

        self.settings_unlimited = Settings(
            environment="test",
            stop_sale_enabled=False,
            database_url=None,
            api_co_id_mode="PILOT",
            api_co_id_native_enabled=False,
            api_co_id_outbound_limit_mode="UNLIMITED",
            api_co_id_pilot_max_replies=3,
            api_co_id_customer_rate_limit_per_minute=200,  # High for 100-msg test
            api_co_id_customer_burst_limit=150,
            api_co_id_global_rate_limit_per_second=50.0,
            api_co_id_cost_alert_threshold=100,
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_api_key=SecretStr(self.api_key),
            api_co_id_sender_e164=SecretStr(self.bot_sender),
            api_co_id_test_recipient=SecretStr(self.tester_customer),
            api_co_id_phone_number_id=self.phone_id,
        )
        self.app = create_app(self.settings_unlimited)
        self.client = TestClient(self.app)

    def tearDown(self):
        reset_webhook_state()

    def _sign(self, body_bytes: bytes) -> str:
        return hmac.new(self.secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()

    def _mock_httpx_post(self, interceptor_fn):
        original_post = httpx.Client.post

        def wrapper(client_self, url, *args, **kwargs):
            if "api.co.id" in str(url):
                return interceptor_fn(client_self, url, *args, **kwargs)
            return original_post(client_self, url, *args, **kwargs)

        return patch.object(httpx.Client, "post", new=wrapper)

    def _make_inbound_envelope(
        self,
        wamid: str,
        msg_type: str = "text",
        text: str = "",
        interactive_data: dict | None = None,
        from_phone: str | None = None,
    ) -> dict:
        sender = from_phone or self.tester_customer
        env = {
            "event": "message.received",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "message_id": wamid,
                "customer_phone": sender,
                "message_type": msg_type,
                "content": text,
                "raw": {
                    "id": wamid,
                    "from": sender,
                    "type": msg_type,
                },
            },
        }
        if interactive_data:
            env["data"]["raw"]["interactive"] = interactive_data
            env["data"]["interactive"] = interactive_data
        elif text:
            env["data"]["raw"]["text"] = {"body": text}
        return env

    def test_01_unlimited_mode_100_sequential_replies(self):
        """Test sending 100 sequential messages in UNLIMITED mode without BUDGET_EXHAUSTED."""
        mock_success_resp = MagicMock()
        mock_success_resp.status_code = 200
        mock_success_resp.json.return_value = {
            "success": True,
            "data": {"message_id": "outbound_msg_100_seq"},
        }

        call_records = []

        def capture_post(client_self, url, *args, **kwargs):
            call_records.append(kwargs.get("json", {}))
            return mock_success_resp

        with self._mock_httpx_post(capture_post):
            for i in range(1, 101):
                wamid = f"SEQ_TEST_MSG_{i:04d}"
                text = "Halo" if i % 2 == 1 else "Menu"
                env = self._make_inbound_envelope(wamid, "text", text)
                body = json.dumps(env).encode("utf-8")
                sig = self._sign(body)

                resp = self.client.post(
                    "/webhooks/api-co-id/native",
                    content=body,
                    headers={"X-Webhook-Signature": sig},
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertEqual(data["status"], "ok")
                self.assertNotEqual(data["outbound_status"], "BUDGET_EXHAUSTED")
                self.assertIn(data["outbound_status"], ("SENT_INTERACTIVE", "SENT_TEXT"))

            self.assertEqual(len(call_records), 100)

            # Probe budget status endpoint
            health_resp = self.client.get("/webhooks/api-co-id/native")
            self.assertEqual(health_resp.status_code, 200)
            hb = health_resp.json()["pilot_budget"]
            self.assertEqual(hb["sent"], 100)
            self.assertEqual(hb["limit_mode"], "UNLIMITED")
            self.assertEqual(hb["exhausted"], False)

    def test_02_customer_rate_limit_per_minute(self):
        """Test that per-customer limit blocks messages when threshold per minute is exceeded."""
        custom_settings = self.settings_unlimited.model_copy(
            update={
                "api_co_id_customer_rate_limit_per_minute": 5,
                "api_co_id_customer_burst_limit": 10,
            }
        )
        app = create_app(custom_settings)
        client = TestClient(app)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_mid"}}

        with self._mock_httpx_post(lambda *args, **kwargs: mock_resp):
            # Send 5 allowed messages
            for i in range(5):
                env = self._make_inbound_envelope(f"RATE_LIMIT_TEST_{i}", "text", "Halo")
                body = json.dumps(env).encode("utf-8")
                resp = client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": self._sign(body)})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json()["outbound_status"], "SENT_INTERACTIVE")

            # 6th message should be throttled by per-minute limiter
            env_6 = self._make_inbound_envelope("RATE_LIMIT_TEST_6", "text", "Halo")
            body_6 = json.dumps(env_6).encode("utf-8")
            resp_6 = client.post("/webhooks/api-co-id/native", content=body_6, headers={"X-Webhook-Signature": self._sign(body_6)})
            self.assertEqual(resp_6.status_code, 200)
            data_6 = resp_6.json()
            self.assertEqual(data_6["outbound_status"], "RATE_LIMITED")
            self.assertEqual(data_6["reason"], "CUSTOMER_MINUTE_RATE_LIMIT_EXCEEDED")

    def test_03_customer_burst_limit(self):
        """Test that burst limit blocks rapid bursts in 5 seconds."""
        custom_settings = self.settings_unlimited.model_copy(
            update={
                "api_co_id_customer_rate_limit_per_minute": 50,
                "api_co_id_customer_burst_limit": 3,
            }
        )
        app = create_app(custom_settings)
        client = TestClient(app)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_mid"}}

        with self._mock_httpx_post(lambda *args, **kwargs: mock_resp):
            # 3 rapid messages allowed
            for i in range(3):
                env = self._make_inbound_envelope(f"BURST_TEST_{i}", "text", "Halo")
                body = json.dumps(env).encode("utf-8")
                resp = client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": self._sign(body)})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json()["outbound_status"], "SENT_INTERACTIVE")

            # 4th message exceeds burst limit
            env_4 = self._make_inbound_envelope("BURST_TEST_4", "text", "Halo")
            body_4 = json.dumps(env_4).encode("utf-8")
            resp_4 = client.post("/webhooks/api-co-id/native", content=body_4, headers={"X-Webhook-Signature": self._sign(body_4)})
            self.assertEqual(resp_4.status_code, 200)
            data_4 = resp_4.json()
            self.assertEqual(data_4["outbound_status"], "RATE_LIMITED")
            self.assertEqual(data_4["reason"], "CUSTOMER_BURST_LIMIT_EXCEEDED")

    def test_04_global_throughput_limit(self):
        """Test global messages-per-second throughput limiter."""
        allowed, reason = _rate_limiter.check_and_record("cust1", global_per_second=2.0)
        self.assertTrue(allowed)
        allowed, reason = _rate_limiter.check_and_record("cust2", global_per_second=2.0)
        self.assertTrue(allowed)
        allowed, reason = _rate_limiter.check_and_record("cust3", global_per_second=2.0)
        self.assertFalse(allowed)
        self.assertEqual(reason, "GLOBAL_RATE_LIMIT_EXCEEDED")

    def test_05_wamid_deduplication_idempotency(self):
        """Test that duplicate webhook deliveries with same WAMID are skipped cleanly."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_wamid"}}

        call_count = 0

        def count_post(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            return mock_resp

        with self._mock_httpx_post(count_post):
            env = self._make_inbound_envelope("WAMID_EXACT_REPEAT_001", "text", "Halo")
            body = json.dumps(env).encode("utf-8")
            sig = self._sign(body)

            # First delivery
            resp1 = self.client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": sig})
            self.assertEqual(resp1.status_code, 200)
            self.assertEqual(resp1.json()["status"], "ok")
            self.assertEqual(resp1.json()["outbound_status"], "SENT_INTERACTIVE")
            self.assertEqual(call_count, 1)

            # Duplicate delivery
            resp2 = self.client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": sig})
            self.assertEqual(resp2.status_code, 200)
            data2 = resp2.json()
            self.assertEqual(data2["status"], "duplicate")
            # Ensure no second outbound call was made
            self.assertEqual(call_count, 1)

    def test_06_anti_loop_self_message_drop(self):
        """Test that incoming message from bot's own number is dropped to prevent loop/echo."""
        env = self._make_inbound_envelope(
            wamid="ECHO_LOOP_MSG_001",
            text="Halo",
            from_phone=self.bot_sender,
        )
        body = json.dumps(env).encode("utf-8")
        sig = self._sign(body)

        resp = self.client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": sig})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "IGNORED")
        self.assertEqual(data["reason"], "self_message_loop_prevention")

    def test_07_limited_pilot_mode_rollback_guarantee(self):
        """Test that when LIMITED_PILOT mode is configured, budget limit is strictly enforced."""
        pilot_settings = self.settings_unlimited.model_copy(
            update={
                "api_co_id_outbound_limit_mode": "LIMITED_PILOT",
                "api_co_id_pilot_max_replies": 2,
            }
        )
        app = create_app(pilot_settings)
        client = TestClient(app)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_pilot"}}

        with self._mock_httpx_post(lambda *args, **kwargs: mock_resp):
            # Send message 1 -> OK
            env1 = self._make_inbound_envelope("PILOT_TEST_1", "text", "Halo")
            b1 = json.dumps(env1).encode("utf-8")
            resp1 = client.post("/webhooks/api-co-id/native", content=b1, headers={"X-Webhook-Signature": self._sign(b1)})
            self.assertEqual(resp1.json()["outbound_status"], "SENT_INTERACTIVE")

            # Send message 2 -> OK
            env2 = self._make_inbound_envelope("PILOT_TEST_2", "text", "Menu")
            b2 = json.dumps(env2).encode("utf-8")
            resp2 = client.post("/webhooks/api-co-id/native", content=b2, headers={"X-Webhook-Signature": self._sign(b2)})
            self.assertEqual(resp2.json()["outbound_status"], "SENT_INTERACTIVE")

            # Send message 3 -> BUDGET_EXHAUSTED
            env3 = self._make_inbound_envelope("PILOT_TEST_3", "text", "Halo")
            b3 = json.dumps(env3).encode("utf-8")
            resp3 = client.post("/webhooks/api-co-id/native", content=b3, headers={"X-Webhook-Signature": self._sign(b3)})
            self.assertEqual(resp3.json()["outbound_status"], "BUDGET_EXHAUSTED")

    def test_08_http_retry_on_transient_500_error(self):
        """Test exponential backoff retry on transient HTTP 500 error."""
        attempt_count = 0

        def flaky_api_call(*args, **kwargs):
            nonlocal attempt_count
            attempt_count += 1
            if attempt_count == 1:
                err_resp = MagicMock()
                err_resp.status_code = 500
                err_resp.text = "Internal Server Error"
                return err_resp
            succ_resp = MagicMock()
            succ_resp.status_code = 200
            succ_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_retried"}}
            return succ_resp

        # Patch time.sleep to avoid waiting 0.5s in test
        with patch("time.sleep", return_value=None):
            with self._mock_httpx_post(flaky_api_call):
                env = self._make_inbound_envelope("RETRY_TEST_001", "text", "Halo")
                body = json.dumps(env).encode("utf-8")
                resp = self.client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": self._sign(body)})
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertEqual(data["outbound_status"], "SENT_INTERACTIVE")
                self.assertEqual(attempt_count, 2)  # Proves retry occurred

    def test_09_cost_monitoring_alert_threshold(self):
        """Test that reaching cost alert threshold sets cost_alert_triggered."""
        custom_settings = self.settings_unlimited.model_copy(
            update={
                "api_co_id_cost_alert_threshold": 3,
                "api_co_id_customer_rate_limit_per_minute": 50,
                "api_co_id_customer_burst_limit": 50,
            }
        )
        app = create_app(custom_settings)
        client = TestClient(app)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_cost"}}

        with self._mock_httpx_post(lambda *args, **kwargs: mock_resp):
            for i in range(3):
                env = self._make_inbound_envelope(f"COST_TEST_{i}", "text", "Halo")
                b = json.dumps(env).encode("utf-8")
                client.post("/webhooks/api-co-id/native", content=b, headers={"X-Webhook-Signature": self._sign(b)})

            status = get_pilot_budget_status(custom_settings)
            self.assertEqual(status["sent"], 3)
            self.assertTrue(status["cost_alert_triggered"])

    def test_10_interactive_lists_and_reply_buttons_in_unlimited_mode(self):
        """Test that native interactive list and reply buttons remain functional in UNLIMITED mode."""
        sent_payloads = []
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_interactive"}}

        def capture_post(client_self, url, *args, **kwargs):
            sent_payloads.append(kwargs.get("json", {}))
            return mock_resp

        with self._mock_httpx_post(capture_post):
            # Step 1: Inbound "Halo" -> Outbound Native List (Lihat Menu)
            env1 = self._make_inbound_envelope("CONV_01", "text", "Halo")
            b1 = json.dumps(env1).encode("utf-8")
            self.client.post("/webhooks/api-co-id/native", content=b1, headers={"X-Webhook-Signature": self._sign(b1)})
            self.assertEqual(len(sent_payloads), 1)
            p1 = sent_payloads[0]["interactive"]
            self.assertEqual(p1["type"], "list")
            self.assertEqual(p1["action"]["button"], "Lihat Menu")

            # Step 2: Click "menu_buy" -> Outbound Native List (Pilih Paket)
            env2 = self._make_inbound_envelope("CONV_02", "interactive", interactive_data={
                "type": "list_reply",
                "list_reply": {"id": "menu_buy", "title": "Beli Voucher WiFi"},
            })
            b2 = json.dumps(env2).encode("utf-8")
            self.client.post("/webhooks/api-co-id/native", content=b2, headers={"X-Webhook-Signature": self._sign(b2)})
            self.assertEqual(len(sent_payloads), 2)
            p2 = sent_payloads[1]["interactive"]
            self.assertEqual(p2["type"], "list")
            self.assertEqual(p2["action"]["button"], "Pilih Paket")

            # Step 3: Select Package "pkg_8jam_2gb" -> Outbound Native Reply Buttons (3 buttons)
            env3 = self._make_inbound_envelope("CONV_03", "interactive", interactive_data={
                "type": "list_reply",
                "list_reply": {"id": "pkg_8jam_2gb", "title": "2 GB / 8 Jam"},
            })
            b3 = json.dumps(env3).encode("utf-8")
            self.client.post("/webhooks/api-co-id/native", content=b3, headers={"X-Webhook-Signature": self._sign(b3)})
            self.assertEqual(len(sent_payloads), 3)
            p3 = sent_payloads[2]["interactive"]
            self.assertEqual(p3["type"], "button")
            btn_ids = [btn["reply"]["id"] for btn in p3["action"]["buttons"]]
            self.assertEqual(btn_ids, ["btn_buy_now", "btn_other_pkg", "btn_main_menu"])

            # Step 4: Click "btn_buy_now" -> Outbound Native Confirmation Buttons
            env4 = self._make_inbound_envelope("CONV_04", "interactive", interactive_data={
                "type": "button_reply",
                "button_reply": {"id": "btn_buy_now", "title": "Beli Sekarang"},
            })
            b4 = json.dumps(env4).encode("utf-8")
            self.client.post("/webhooks/api-co-id/native", content=b4, headers={"X-Webhook-Signature": self._sign(b4)})
            self.assertEqual(len(sent_payloads), 4)
            p4 = sent_payloads[3]["interactive"]
            self.assertEqual(p4["type"], "button")
            btn4_ids = [btn["reply"]["id"] for btn in p4["action"]["buttons"]]
            self.assertEqual(btn4_ids, ["btn_confirm_pay", "btn_change_pkg", "btn_cancel"])


if __name__ == "__main__":
    unittest.main()
