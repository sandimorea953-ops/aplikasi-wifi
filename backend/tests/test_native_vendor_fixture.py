"""Only dummy data; no provider calls, HTTP listener, DB mutation or LIVE sender."""

import copy
import time
import unittest
from types import SimpleNamespace

from pydantic import SecretStr

from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.api_co_id_native_webhook import (
    envelope_gate,
    ApiCoIdNativeWebhookAdapter,
)
from app.integrations.whatsapp.api_co_id_provider_fixture import SupportReportedFixtureAdapter


CUSTOMER = "6280000000000"
BUSINESS = "6280000000001"
META_FIXTURE_ID = "META_ID_DUMMY_NOT_REAL"


def config(environment="test"):
    return SimpleNamespace(
        environment=environment,
        api_co_id_test_recipient=SecretStr(CUSTOMER),
        api_co_id_sender_e164=SecretStr(BUSINESS),
        api_co_id_meta_phone_number_id=SecretStr(META_FIXTURE_ID),
    )


def payload(kind="list_reply"):
    return {
        "event_type": "message.received",
        "event_id": "evt_dummy",
        "data": {
            "message_id": "cuid_dummy_internal",
            "customer_phone": CUSTOMER,
            "direction": "inbound",
            "message_type": "interactive",
            "content": "Judul Dummy",
            "channel": "whatsapp",
            "raw": {
                "id": "wamid.INBOUND_DUMMY",
                "from": CUSTOMER,
                "timestamp": str(int(time.time())),
                "type": "interactive",
                "context": {"from": BUSINESS, "id": "wamid.OUTBOUND_DUMMY"},
                "interactive": {
                    "type": kind,
                    kind: {"id": "ni.test.menu_packages", "title": "Judul Dummy"},
                },
            },
        },
    }


class NativeVendorFixtureTests(unittest.TestCase):
    def setUp(self):
        self.adapter = SupportReportedFixtureAdapter()

    def test_list_reply_uses_raw_wamid_not_internal_cuid(self):
        p = payload("list_reply")
        actual = self.adapter.normalize(p, config())
        self.assertEqual(actual.event.kind, "LIST_REPLY")
        self.assertEqual(actual.event.id, p["data"]["raw"]["id"])
        self.assertNotEqual(actual.event.id, p["data"]["message_id"])
        self.assertEqual(actual.event.selected_id, "ni.test.menu_packages")
        self.assertEqual(actual.reply_to, "wamid.OUTBOUND_DUMMY")

    def test_button_reply(self):
        actual = self.adapter.normalize(payload("button_reply"), config())
        self.assertEqual(actual.event.kind, "BUTTON_REPLY")
        self.assertEqual(actual.reply_to, "wamid.OUTBOUND_DUMMY")

    def test_legacy_event_key(self):
        p = payload()
        p["event"] = p.pop("event_type")
        self.assertEqual(self.adapter.normalize(p, config()).event.kind, "LIST_REPLY")

    def test_both_matching_event_keys(self):
        p = payload()
        p["event"] = "message.received"
        self.assertEqual(self.adapter.normalize(p, config()).event.kind, "LIST_REPLY")

    def test_conflicting_event_keys_denied(self):
        p = payload()
        p["event"] = "message.sent"
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_wrong_business_denied(self):
        p = payload()
        p["data"]["raw"]["context"]["from"] = "628999999999"
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_wrong_customer_denied(self):
        p = payload()
        p["data"]["raw"]["from"] = "628999999999"
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_missing_context_denied(self):
        p = payload()
        del p["data"]["raw"]["context"]
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_missing_wamid_denied(self):
        p = payload()
        p["data"]["raw"]["id"] = "not-a-wamid"
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_missing_meta_identity_denied(self):
        c = config()
        c.api_co_id_meta_phone_number_id = None
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(payload(), c)

    def test_non_whatsapp_denied(self):
        p = payload()
        p["data"]["channel"] = "instagram"
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_self_referencing_context_denied(self):
        p = payload()
        p["data"]["raw"]["context"]["id"] = p["data"]["raw"]["id"]
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(p, config())

    def test_production_mode_cannot_use_fixture_adapter(self):
        with self.assertRaises(ProviderProblem):
            self.adapter.normalize(payload(), config("production"))

    def test_webhook_pilot_gate_remains_closed_in_development(self):
        with self.assertRaises(ProviderProblem):
            envelope_gate(config("development"), self.adapter)

    def test_api_co_id_native_webhook_adapter_interactive(self):
        native_adapter = ApiCoIdNativeWebhookAdapter()
        p = payload("list_reply")
        actual = native_adapter.normalize(p, config())
        self.assertEqual(actual.event.kind, "LIST_REPLY")
        self.assertEqual(actual.event.id, p["data"]["raw"]["id"])
        self.assertNotEqual(actual.event.id, p["data"]["message_id"])
        self.assertEqual(actual.reply_to, "wamid.OUTBOUND_DUMMY")

    def test_api_co_id_native_webhook_adapter_text(self):
        native_adapter = ApiCoIdNativeWebhookAdapter()
        p = {
            "event_type": "message.received",
            "data": {
                "message_id": "cuid_text_dummy",
                "customer_phone": CUSTOMER,
                "direction": "inbound",
                "message_type": "text",
                "channel": "whatsapp",
                "raw": {
                    "id": "wamid.TEXT_INBOUND",
                    "from": CUSTOMER,
                    "timestamp": str(int(time.time())),
                    "type": "text",
                    "text": {"body": "halo"},
                },
            },
        }
        actual = native_adapter.normalize(p, config())
        self.assertEqual(actual.event.kind, "TEXT")
        self.assertEqual(actual.event.text, "halo")
        self.assertEqual(actual.event.id, "wamid.TEXT_INBOUND")

    def test_api_co_id_native_webhook_adapter_unverified_gate_blocks(self):
        unverified_adapter = ApiCoIdNativeWebhookAdapter(verified=False)
        with self.assertRaises(ProviderProblem):
            envelope_gate(config("development"), unverified_adapter)

    def test_api_co_id_native_webhook_adapter_verified_gate_allows(self):
        verified_adapter = ApiCoIdNativeWebhookAdapter(verified=True)
        # Verified adapter should pass the envelope gate
        envelope_gate(config("development"), verified_adapter)


if __name__ == "__main__":
    unittest.main()
