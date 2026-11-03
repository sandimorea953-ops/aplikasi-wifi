"""LOCAL SIMULATOR ONLY. Authentication here is NOT a DOKU signature."""
import hashlib
import hmac
import re
import time
import uuid

from pydantic import SecretStr


def mock_signature(body: bytes, timestamp: str, secret: SecretStr) -> str:
    message = f"biconnect-doku-mock-v1\n{timestamp}\n{hashlib.sha256(body).hexdigest()}"
    return hmac.new(secret.get_secret_value().encode(), message.encode(), hashlib.sha256).hexdigest()


def verify_mock(body: bytes, timestamp: str, signature: str, secret: SecretStr) -> bool:
    if not re.fullmatch(r"[0-9]{10}", timestamp) or not re.fullmatch(r"[a-f0-9]{64}", signature):
        return False
    if abs(time.time() - int(timestamp)) > 300:
        return False
    return hmac.compare_digest(mock_signature(body, timestamp, secret), signature)


class DokuMockGateway:
    provider = "doku_mock"

    def reference(self, order_id: uuid.UUID) -> str:
        return "sim-doku-" + order_id.hex

    def transaction_id(self, order_id: uuid.UUID) -> str:
        return "sim-tx-" + order_id.hex


class MockRuijieProvisioner:
    """Pure deterministic result, no network, accounts, passwords or vouchers."""

    def provision(self, request_id: uuid.UUID) -> str:
        return "NOT-A-REAL-VOUCHER-" + request_id.hex


class MockProvisioningUnavailable(Exception):
    pass
