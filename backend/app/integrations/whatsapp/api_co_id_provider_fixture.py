"""Offline-only adapter for the *support-reported* API.CO.ID interactive envelope.

Important: provider examples are synthetic and do not prove a signed live payload,
a Meta business phone ID, or an outbound receipt -> wamid association.
This adapter is deliberately *not* registered with the production webhook launcher.
It explicitly rejects any environment other than 'test'.
"""

import hmac

from .api_co_id import ProviderProblem
from .api_co_id_native_webhook import parse_meta_message, public_received


class SupportReportedFixtureAdapter:
    fixture_only = True
    verified = False

    def normalize(self, payload, config):
        if getattr(config, "environment", None) != "test":
            raise ProviderProblem("SUPPORT_REPORTED_FIXTURE_NOT_FOR_LIVE")
        try:
            if not public_received(payload, config):
                raise ValueError("not an allowed inbound message")
            data = payload["data"]
            raw = data["raw"]
            if not isinstance(data, dict) or not isinstance(raw, dict):
                raise ValueError("invalid data/raw")
            if data["message_type"] != "interactive" or raw["type"] != "interactive":
                raise ValueError("not interactive")
            if data["customer_phone"] != raw["from"]:
                raise ValueError("outer and inner customer differ")
            context = raw["context"]
            if not isinstance(context, dict):
                raise ValueError("context missing")
            sender = config.api_co_id_sender_e164.get_secret_value()
            if not isinstance(context["from"], str) or not hmac.compare_digest(context["from"], sender):
                raise ValueError("wrong business number")
            # Provider confirms these are different ID namespaces. Never route
            # or deduplicate by data.message_id or context.id.
            internal_id = data["message_id"]
            inbound_wamid = raw["id"]
            if not isinstance(internal_id, str) or not internal_id:
                raise ValueError("missing provider message ID")
            if not isinstance(inbound_wamid, str) or not inbound_wamid.startswith("wamid."):
                raise ValueError("missing inbound wamid")
            if internal_id == inbound_wamid:
                raise ValueError("confused ID namespaces")
            meta = config.api_co_id_meta_phone_number_id
            if meta is None or not meta.get_secret_value():
                raise ValueError("fixture Meta ID absent")
            meta_id = meta.get_secret_value()
            return parse_meta_message(
                raw,
                business_meta_id=meta_id,
                expected_business_meta_id=meta_id,
                expected_customer=config.api_co_id_test_recipient.get_secret_value(),
            )
        except (KeyError, ValueError, TypeError, AttributeError):
            raise ProviderProblem("SUPPORT_REPORTED_FIXTURE_SCHEMA_INVALID") from None
