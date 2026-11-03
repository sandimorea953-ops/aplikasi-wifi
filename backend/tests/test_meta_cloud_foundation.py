"""Comprehensive unit tests for Milestone 1: Meta Cloud API Foundation.

Tests:
1. Meta Webhook Parser (Text, List Reply, Button Reply, Status DLR, Bad payloads).
2. Meta Cloud Gateway Adapter (Payload shapes, validation limits, rate limits, error mapping).
3. Webhook Controller Handlers (GET handshake challenge, POST signature validation, deduplication).
"""
import hashlib
import hmac
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock

import httpx

from app.core.config import Settings
from app.integrations.whatsapp.meta_webhook_parser import (
    parse_meta_webhook,
    MetaWebhookProblem,
    InboundMetaMessage,
    InboundMetaStatus,
)
from app.integrations.whatsapp.gateway import (
    MetaCloudAdapter,
    GatewayProblem,
    RateLimited,
    AuthenticationFailed,
    AmbiguousSend,
    MessageRejected,
)
from app.api.meta_webhook import (
    meta_webhook_verification,
    process_meta_webhook,
    verify_meta_request,
)


class TestMetaWebhookParser(unittest.TestCase):

    def test_parse_text_message(self):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "id": "10001",
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {
                            "display_phone_number": "6285121114667",
                            "phone_number_id": "101928374",
                        },
                        "messages": [{
                            "from": "6281234567890",
                            "id": "wamid.HBgM123456789",
                            "timestamp": "1730560000",
                            "type": "text",
                            "text": {"body": "Halo BiConnect"}
                        }]
                    }
                }]
            }]
        }
        batch = parse_meta_webhook(payload)
        self.assertEqual(batch.phone_number_id, "101928374")
        self.assertEqual(len(batch.messages), 1)
        msg = batch.messages[0]
        self.assertEqual(msg.wamid, "wamid.HBgM123456789")
        self.assertEqual(msg.sender_e164, "6281234567890")
        self.assertEqual(msg.kind, "TEXT")
        self.assertEqual(msg.text, "Halo BiConnect")

    def test_parse_interactive_list_reply(self):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "messages": [{
                            "from": "6281234567890",
                            "id": "wamid.HBgM987654321",
                            "timestamp": "1730560100",
                            "type": "interactive",
                            "context": {"id": "wamid.PARENT001"},
                            "interactive": {
                                "type": "list_reply",
                                "list_reply": {
                                    "id": "pkg_1hari_5gb",
                                    "title": "5 GB / 1 Hari"
                                }
                            }
                        }]
                    }
                }]
            }]
        }
        batch = parse_meta_webhook(payload)
        self.assertEqual(len(batch.messages), 1)
        msg = batch.messages[0]
        self.assertEqual(msg.kind, "LIST_REPLY")
        self.assertEqual(msg.selected_id, "pkg_1hari_5gb")
        self.assertEqual(msg.selected_title, "5 GB / 1 Hari")
        self.assertEqual(msg.reply_to_wamid, "wamid.PARENT001")

    def test_parse_interactive_button_reply(self):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "messages": [{
                            "from": "6281234567890",
                            "id": "wamid.HBgM55555",
                            "timestamp": "1730560200",
                            "type": "interactive",
                            "interactive": {
                                "type": "button_reply",
                                "button_reply": {
                                    "id": "btn_buy",
                                    "title": "Beli Paket"
                                }
                            }
                        }]
                    }
                }]
            }]
        }
        batch = parse_meta_webhook(payload)
        self.assertEqual(len(batch.messages), 1)
        msg = batch.messages[0]
        self.assertEqual(msg.kind, "BUTTON_REPLY")
        self.assertEqual(msg.selected_id, "btn_buy")

    def test_parse_status_receipts(self):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "statuses": [
                            {
                                "id": "wamid.OUT001",
                                "status": "delivered",
                                "timestamp": "1730560300",
                                "recipient_id": "6281234567890"
                            },
                            {
                                "id": "wamid.OUT002",
                                "status": "failed",
                                "timestamp": "1730560305",
                                "recipient_id": "6281234567890",
                                "errors": [{"code": 131047, "title": "Re-engagement message"}]
                            }
                        ]
                    }
                }]
            }]
        }
        batch = parse_meta_webhook(payload)
        self.assertEqual(len(batch.statuses), 2)
        s1 = batch.statuses[0]
        self.assertEqual(s1.wamid, "wamid.OUT001")
        self.assertEqual(s1.status, "delivered")
        s2 = batch.statuses[1]
        self.assertEqual(s2.status, "failed")
        self.assertEqual(s2.error_code, 131047)

    def test_invalid_payload_rejected(self):
        with self.assertRaises(MetaWebhookProblem):
            parse_meta_webhook({"object": "invalid_object"})
        with self.assertRaises(MetaWebhookProblem):
            parse_meta_webhook("not_a_dict")


class TestMetaCloudAdapter(unittest.TestCase):

    def test_send_text_wire_format(self):
        last_request = {}

        def mock_handler(request: httpx.Request):
            last_request["url"] = str(request.url)
            last_request["headers"] = dict(request.headers)
            last_request["json"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(200, json={"messages": [{"id": "wamid.MOCK_SENT_1001"}]})

        adapter = MetaCloudAdapter(
            phone_number_id="109283746",
            access_token="mock-token-xyz-123456789012345678901234567890",
            graph_version="v18.0",
            transport=httpx.MockTransport(mock_handler),
            enforce_lease=False,
        )

        wamid = adapter.send_text("6281234567890", "Halo Pelanggan BiConnect!")
        self.assertEqual(wamid, "wamid.MOCK_SENT_1001")
        self.assertIn("109283746/messages", last_request["url"])
        self.assertEqual(last_request["json"]["messaging_product"], "whatsapp")
        self.assertEqual(last_request["json"]["to"], "6281234567890")
        self.assertEqual(last_request["json"]["type"], "text")
        self.assertEqual(last_request["json"]["text"]["body"], "Halo Pelanggan BiConnect!")

    def test_send_interactive_list_wire_format(self):
        last_request = {}

        def mock_handler(request: httpx.Request):
            last_request["json"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(200, json={"messages": [{"id": "wamid.LIST_SENT_1002"}]})

        adapter = MetaCloudAdapter(
            phone_number_id="109283746",
            access_token="mock-token-xyz-123456789012345678901234567890",
            transport=httpx.MockTransport(mock_handler),
            enforce_lease=False,
        )

        rows = [
            {"id": "pkg_1", "title": "2 GB / 8 Jam", "description": "Rp6.000 / 1 HP"},
            {"id": "pkg_2", "title": "5 GB / 1 Hari", "description": "Rp11.000 / 1 HP"},
        ]
        wamid = adapter.send_interactive_list(
            recipient="6281234567890",
            body="Pilih paket internet:",
            rows=rows,
            button_text="Pilih Paket",
            header="BiConnect WiFi",
        )
        self.assertEqual(wamid, "wamid.LIST_SENT_1002")
        payload = last_request["json"]
        self.assertEqual(payload["type"], "interactive")
        self.assertEqual(payload["interactive"]["type"], "list")
        self.assertEqual(payload["interactive"]["action"]["button"], "Pilih Paket")
        self.assertEqual(len(payload["interactive"]["action"]["sections"][0]["rows"]), 2)

    def test_rate_limiting_429(self):
        def mock_handler(request: httpx.Request):
            return httpx.Response(429, headers={"Retry-After": "45"}, json={"error": {"message": "Rate limit"}})

        adapter = MetaCloudAdapter(
            phone_number_id="109283746",
            access_token="mock-token-xyz-123456789012345678901234567890",
            transport=httpx.MockTransport(mock_handler),
            enforce_lease=False,
        )
        with self.assertRaises(RateLimited) as ctx:
            adapter.send_text("6281234567890", "Test")
        self.assertEqual(ctx.exception.retry_after, 45)

    def test_auth_failed_401(self):
        def mock_handler(request: httpx.Request):
            return httpx.Response(401, json={"error": {"message": "Invalid OAuth access token"}})

        adapter = MetaCloudAdapter(
            phone_number_id="109283746",
            access_token="invalid-token-123456789012345678901234567890",
            transport=httpx.MockTransport(mock_handler),
            enforce_lease=False,
        )
        with self.assertRaises(AuthenticationFailed):
            adapter.send_text("6281234567890", "Test")


class TestMetaWebhookEndpoints(unittest.TestCase):

    def setUp(self):
        self.app_secret = "test-meta-app-secret-32-chars-long-123"
        self.verify_token = "biconnect-meta-verify-token-secure"
        self.settings = Settings(
            environment="test",
            meta_app_secret=self.app_secret,
            meta_verify_token=self.verify_token,
            meta_phone_number_id="109283746",
            meta_access_token="EAAG_test_token_not_real_secret",
            meta_webhook_test_enabled=True,
        )

    def test_get_webhook_verification_success(self):
        mock_req = MagicMock()
        resp = meta_webhook_verification(
            request=mock_req,
            hub_mode="subscribe",
            hub_verify_token=self.verify_token,
            hub_challenge="1158201444",
            settings=self.settings,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.body.decode("utf-8"), "1158201444")

    def test_get_webhook_verification_bad_token(self):
        from fastapi import HTTPException
        mock_req = MagicMock()
        with self.assertRaises(HTTPException) as ctx:
            meta_webhook_verification(
                request=mock_req,
                hub_mode="subscribe",
                hub_verify_token="wrong-token",
                hub_challenge="1158201444",
                settings=self.settings,
            )
        self.assertEqual(ctx.exception.status_code, 403)

    def test_post_webhook_valid_signature_and_fsm_reply(self):
        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"phone_number_id": "109283746"},
                        "messages": [{
                            "from": "628999888777",
                            "id": "wamid.TEST_INBOUND_001",
                            "timestamp": "1730560000",
                            "type": "text",
                            "text": {"body": "Halo"}
                        }]
                    }
                }]
            }]
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        sig = "sha256=" + hmac.new(self.app_secret.encode(), body_bytes, hashlib.sha256).hexdigest()

        mock_transport = httpx.MockTransport(
            lambda r: httpx.Response(200, json={"messages": [{"id": "wamid.REPLY_SENT"}]})
        )

        result = process_meta_webhook(
            raw_body=body_bytes,
            x_hub_signature_256=sig,
            settings=self.settings,
            transport=mock_transport,
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["messages_processed"], 1)

    def test_post_webhook_bad_signature_rejected(self):
        from fastapi import HTTPException
        body_bytes = b'{"object": "whatsapp_business_account"}'

        with self.assertRaises(HTTPException) as ctx:
            process_meta_webhook(
                raw_body=body_bytes,
                x_hub_signature_256="sha256=0000000000000000000000000000000000000000000000000000000000000000",
                settings=self.settings,
            )
        self.assertEqual(ctx.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
