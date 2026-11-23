"""Unit tests for the official API.CO.ID webhook endpoint in BiConnect."""
import hashlib
import hmac
import json
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from app.core.config import Settings
from app.api.api_co_id_webhook import reset_webhook_state


class ApiCoIdWebhookEndpointTests(unittest.TestCase):
    def setUp(self):
        reset_webhook_state()
        self.secret = "test_webhook_signing_secret_998877665544332211"
        self.settings = Settings(
            environment="test",
            database_url=None,
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_mode="MOCK",
            api_co_id_sender_e164=SecretStr("6285121114667"),
            api_co_id_test_recipient=SecretStr("62895618314660"),
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)

    def tearDown(self):
        reset_webhook_state()

    def _sign(self, body_bytes: bytes, secret: str | None = None) -> str:
        s = secret or self.secret
        return hmac.new(s.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()

    def test_health_probe(self):
        resp = self.client.get("/webhooks/api-co-id/native")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["phone_number_id"], "cmvua5domzxbljk9gl7u598tx")

    def test_missing_signature_rejected_403(self):
        body = json.dumps({"event": "message.received"}).encode("utf-8")
        resp = self.client.post("/webhooks/api-co-id/native", content=body)
        self.assertEqual(resp.status_code, 403)
        self.assertIn("Invalid webhook signature", resp.json()["detail"])

    def test_invalid_signature_rejected_403(self):
        body = json.dumps({"event": "message.received"}).encode("utf-8")
        resp = self.client.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": "0000000000000000000000000000000000000000000000000000000000000000"},
        )
        self.assertEqual(resp.status_code, 403)
        self.assertIn("Invalid webhook signature", resp.json()["detail"])

    def test_status_receipt_ignored_200(self):
        payload = {
            "event": "message.delivered",
            "timestamp": "2026-11-03T12:00:00Z",
            "data": {
                "message_id": "msg_delivered_123",
                "customer_phone": "62895618314660",
                "channel": "whatsapp",
                "direction": "outbound",
            },
        }
        body = json.dumps(payload).encode("utf-8")
        resp = self.client.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "IGNORED")
        self.assertEqual(resp.json()["reason"], "status_receipt")

    def test_inbound_halo_triggers_menu_reply(self):
        payload = {
            "event": "message.received",
            "timestamp": "2026-11-03T12:01:00Z",
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": "62895618314660",
                "message_id": "api_msg_001",
                "message_type": "text",
                "raw": {
                    "id": "wamid.TEST_HALO_001",
                    "from": "62895618314660",
                    "timestamp": "1730623260",
                    "type": "text",
                    "text": {"body": "Halo"},
                },
            },
        }
        body = json.dumps(payload).encode("utf-8")
        resp = self.client.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["reply_phase"], "MENU_REPLY")
        self.assertEqual(data["outbound_status"], "MOCK_DISPATCHED")

    def test_inbound_paket_triggers_catalog_reply(self):
        payload = {
            "event": "message.received",
            "timestamp": "2026-11-03T12:02:00Z",
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": "62895618314660",
                "message_id": "api_msg_002",
                "message_type": "text",
                "raw": {
                    "id": "wamid.TEST_PAKET_002",
                    "from": "62895618314660",
                    "timestamp": "1730623320",
                    "type": "text",
                    "text": {"body": "1"},
                },
            },
        }
        body = json.dumps(payload).encode("utf-8")
        resp = self.client.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["reply_phase"], "PACKAGES_REPLY")

    def test_duplicate_wamid_skipped(self):
        payload = {
            "event": "message.received",
            "timestamp": "2026-11-03T12:03:00Z",
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": "62895618314660",
                "message_id": "api_msg_003",
                "message_type": "text",
                "raw": {
                    "id": "wamid.DUPLICATE_TEST_003",
                    "from": "62895618314660",
                    "timestamp": "1730623380",
                    "type": "text",
                    "text": {"body": "Halo"},
                },
            },
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {"X-Webhook-Signature": self._sign(body)}

        # First request
        resp1 = self.client.post("/webhooks/api-co-id/native", content=body, headers=headers)
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1.json()["status"], "ok")

        # Second request (duplicate)
        resp2 = self.client.post("/webhooks/api-co-id/native", content=body, headers=headers)
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()["status"], "duplicate")


if __name__ == "__main__":
    unittest.main()
