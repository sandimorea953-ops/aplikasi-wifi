"""No network or gateway SDK. These objects cannot create an active voucher."""
from dataclasses import dataclass, field
import uuid

from pydantic import SecretStr

from app.core.security import generate_hotspot_password


class MockVoucherUnavailable(Exception):
    pass


@dataclass(frozen=True)
class VoucherCandidate:
    username: str
    password: SecretStr = field(repr=False)


class MockVoucherProvisioner:
    def prepare(self, order_id: uuid.UUID) -> VoucherCandidate:
        return VoucherCandidate("mock-" + order_id.hex, SecretStr(generate_hotspot_password()))


class MockCredentialRecipient:
    """Mock delivery only: consumes a SecretStr in memory, sends nothing."""
    def deliver(self, delivery_id: uuid.UUID, username: str, password: SecretStr) -> str:
        return "MOCK-NOT-SENT-" + delivery_id.hex


