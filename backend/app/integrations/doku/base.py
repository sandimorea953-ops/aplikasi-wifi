"""Base interfaces and domain types for DOKU payment integration.

Defines payment methods, execution results, status inquiries, and abstract adapter.
Strictly enforces:
- Exact IDR nominal validation
- Channel-specific minimum amounts (e.g. VA min Rp10.000 vs package Rp6.000)
- Immutable order snapshot compliance
- Timing-safe cryptographic signature checks
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from app.domain.order_snapshot import OrderSnapshot, PaymentStatus


class PaymentMethod(str, Enum):
    QRIS = "QRIS"
    CHECKOUT = "CHECKOUT"
    BRI_VA = "BRI_VA"
    BJB_VA = "BJB_VA"
    PAYCHAT = "PAYCHAT"
    MOCK = "MOCK"
    MAYAR = "MAYAR"


@dataclass(frozen=True)
class PaymentResult:
    success: bool
    payment_method: PaymentMethod
    order_id: str
    payment_reference: str
    amount_idr: int
    payment_url: str | None = None
    va_number: str | None = None
    va_bank: str | None = None
    va_name: str | None = None
    expired_at_iso: str | None = None
    instructions: list[str] = field(default_factory=list)
    raw_response: dict[str, Any] = field(default_factory=dict, repr=False)
    error_message: str | None = None


@dataclass(frozen=True)
class PaymentStatusResult:
    order_id: str
    payment_reference: str
    status: PaymentStatus
    is_paid: bool
    amount_idr: int
    paid_at: datetime | None = None
    channel: str | None = None
    raw_data: dict[str, Any] = field(default_factory=dict, repr=False)


class BasePaymentAdapter(ABC):
    """Abstract interface for all BiConnect DOKU payment adapters."""

    method: PaymentMethod
    name: str
    min_amount: int = 1

    def is_eligible(self, order: OrderSnapshot) -> bool:
        """Dynamic method eligibility: validates minimum amount without altering package price."""
        if not self.is_enabled():
            return False
        return order.price_idr >= self.min_amount

    @abstractmethod
    def is_enabled(self) -> bool:
        """Returns True if this adapter is enabled by configuration."""
        ...

    @abstractmethod
    def create_payment(self, order: OrderSnapshot, customer_phone: str) -> PaymentResult:
        """Creates or prepares payment for the given order snapshot."""
        ...

    @abstractmethod
    def check_status(self, order: OrderSnapshot, payment_reference: str) -> PaymentStatusResult:
        """Checks the payment status from gateway / cache."""
        ...

    @abstractmethod
    def verify_notification(self, raw_body: bytes, headers: dict[str, str], target_path: str) -> bool:
        """Validates incoming notification signature using timing-safe comparison."""
        ...
