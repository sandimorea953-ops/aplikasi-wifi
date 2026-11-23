"""Non-SNAP Checkout request preparation and signature verification, NO transport.

https://developers.doku.com/accept-payments/doku-checkout/integration-guide/backend-integration
https://developers.doku.com/get-started-with-doku-api/notification/best-practice
"""
import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import re
from datetime import datetime

from pydantic import SecretStr

SANDBOX_URL = "https://api-sandbox.doku.com"
PAYMENT_PATH = "/checkout/v1/payment"


class DokuNotReady(Exception):
    pass


def checkout_signature(client_id: str, request_id: str, timestamp: str,
                       request_target: str, body: bytes, secret: SecretStr) -> str:
    parts = (client_id, request_id, timestamp, request_target)
    if any(not value or '\n' in value or '\r' in value for value in parts):
        raise ValueError("Invalid signature component")
    digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
    canonical = (f"Client-Id:{client_id}\nRequest-Id:{request_id}\n"
                 f"Request-Timestamp:{timestamp}\nRequest-Target:{request_target}\nDigest:{digest}")
    signature = base64.b64encode(hmac.new(secret.get_secret_value().encode(), canonical.encode(), hashlib.sha256).digest()).decode()
    return "HMACSHA256=" + signature


def checkout_get_signature(client_id: str, request_id: str, timestamp: str,
                           request_target: str, secret: SecretStr) -> str:
    parts = (client_id, request_id, timestamp, request_target)
    if any(not value or '\n' in value or '\r' in value for value in parts):
        raise ValueError("Invalid signature component")
    canonical = (f"Client-Id:{client_id}\nRequest-Id:{request_id}\n"
                 f"Request-Timestamp:{timestamp}\nRequest-Target:{request_target}")
    signature = base64.b64encode(hmac.new(secret.get_secret_value().encode(), canonical.encode(), hashlib.sha256).digest()).decode()
    return "HMACSHA256=" + signature


def verify_checkout_notification(body: bytes, headers: dict[str, str], target: str,
                                 expected_client_id: SecretStr, secret: SecretStr) -> bool:
    """Crypto primitive only. Does not imply status/merchant/replay verification."""
    headers = {key.lower(): value for key, value in headers.items()}
    try:
        client = headers["client-id"]
        if not hmac.compare_digest(client.encode(), expected_client_id.get_secret_value().encode()):
            return False
        sig_header = headers["signature"].strip()
        expected = checkout_signature(client, headers["request-id"], headers["request-timestamp"], target, body, secret)
        if hmac.compare_digest(expected.encode(), sig_header.encode()):
            return True
        expected_raw = expected.split("=", 1)[1] if "=" in expected else expected
        header_raw = sig_header.split("=", 1)[1] if "=" in sig_header else sig_header
        return hmac.compare_digest(expected_raw.encode(), header_raw.encode())
    except (KeyError, ValueError):
        return False


@dataclass(frozen=True)
class PreparedCheckout:
    url: str
    body: bytes = field(repr=False)
    headers: dict[str, SecretStr] = field(repr=False)


class CheckoutSandboxClient:
    def __init__(self, settings):
        self.settings = settings

    def prepare_payment(self, invoice: str, amount_idr: int, request_id: str, timestamp: str,
                        override_notification_url: str | None = None) -> PreparedCheckout:
        config = self.settings
        if not (config.doku_checkout_access_confirmed and config.doku_checkout_client_id
                and config.doku_checkout_secret_key and config.doku_mode == "sandbox"):
            raise DokuNotReady("Checkout access and credentials must be confirmed")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,30}", invoice) or type(amount_idr) is not int or not 0 < amount_idr < 10**12:
            raise ValueError("Invalid Checkout invoice or IDR amount")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id):
            raise ValueError("Invalid Checkout request ID")
        datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ")
        payload = {
            "order": {"amount": amount_idr, "invoice_number": invoice},
            "payment": {"payment_due_date": 60},
        }
        if override_notification_url:
            payload["additional_info"] = {
                "override_notification_url": override_notification_url
            }
        body = json.dumps(payload, separators=(",", ":")).encode()
        client = config.doku_checkout_client_id.get_secret_value()
        signature = checkout_signature(client, request_id, timestamp, PAYMENT_PATH, body, config.doku_checkout_secret_key)
        return PreparedCheckout(SANDBOX_URL + PAYMENT_PATH, body, {
            "Client-Id": config.doku_checkout_client_id, "Request-Id": SecretStr(request_id),
            "Request-Timestamp": SecretStr(timestamp), "Signature": SecretStr(signature)})

    def create_intent(self, *args, **kwargs):
        raise DokuNotReady("Checkout network transport intentionally unavailable in this milestone")
