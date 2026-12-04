"""Immutable Order Snapshot and Cross-Validation Domain Model.

Enforces:
- Single Source of Truth: Selected Package -> Order Snapshot -> Payment -> Voucher -> WhatsApp Response.
- Strict Cross-Validation: Blocks voucher delivery if package_code, quota, duration, price, or devices mismatch.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import secrets
import string
import uuid

from app.domain.packages import InternetPackage, get_package_by_code


def generate_secure_hotspot_password(length: int = 6) -> str:
    """Generate 6-character lowercase a-z and digits 0-9 using cryptographically secure RNG."""
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


class OrderStatus(str, Enum):
    DRAFT = "DRAFT"
    CONFIRMED = "CONFIRMED"
    WAITING_PAYMENT = "WAITING_PAYMENT"
    PAID = "PAID"
    FULFILLED = "FULFILLED"
    PAID_AWAITING_STOCK = "PAID_AWAITING_STOCK"
    REFUND_REQUESTED = "REFUND_REQUESTED"
    REFUND_PENDING = "REFUND_PENDING"
    REFUND_PROOF_SUBMITTED = "REFUND_PROOF_SUBMITTED"
    REFUND_VERIFIED = "REFUND_VERIFIED"
    REFUNDED = "REFUNDED"
    REFUND_FAILED = "REFUND_FAILED"
    CANCELLED = "CANCELLED"
    FULFILLMENT_MISMATCH = "FULFILLMENT_MISMATCH"
    SETTLEMENT_VERIFICATION_PENDING = "SETTLEMENT_VERIFICATION_PENDING"


class PaymentStatus(str, Enum):
    UNPAID = "UNPAID"
    WAITING_CONFIRMATION = "WAITING_CONFIRMATION"
    SIMULATED_PAID = "SIMULATED_PAID"
    PAID = "PAID"
    REFUND_REQUESTED = "REFUND_REQUESTED"
    REFUND_PENDING = "REFUND_PENDING"
    REFUND_PROOF_SUBMITTED = "REFUND_PROOF_SUBMITTED"
    REFUND_VERIFIED = "REFUND_VERIFIED"
    REFUNDED = "REFUNDED"
    REFUND_FAILED = "REFUND_FAILED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    SETTLEMENT_VERIFICATION_PENDING = "SETTLEMENT_VERIFICATION_PENDING"


@dataclass(frozen=True)
class OrderSnapshot:
    order_id: str
    customer_phone: str
    package_code: str
    package_name: str
    quota_mb: int
    quota_bytes: int
    duration_minutes: int
    duration_seconds: int
    price_idr: int
    max_devices: int
    speed_mbps: int = 5
    ruijie_profile_id: str | None = None
    payment_status: PaymentStatus = PaymentStatus.UNPAID
    order_status: OrderStatus = OrderStatus.DRAFT
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    payment_method: str | None = None
    va_number: str | None = None
    payment_reference: str | None = None
    payment_expired_at: str | None = None
    payment_url: str | None = None

    @classmethod
    def from_package(cls, pkg: InternetPackage, customer_phone: str, order_id: str | None = None) -> "OrderSnapshot":
        oid = order_id or f"ORD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        clean_phone = "".join(filter(str.isdigit, customer_phone))
        name = pkg.display_name or f"{pkg.quota_mb // 1024} GB ({pkg.max_devices} HP)"
        return cls(
            order_id=oid,
            customer_phone=clean_phone,
            package_code=pkg.code,
            package_name=name,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_mb * 1024 * 1024,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_minutes * 60,
            price_idr=pkg.price_idr,
            max_devices=pkg.max_devices,
            speed_mbps=pkg.speed_mbps,
            ruijie_profile_id=pkg.auth_profile_id or str(pkg.user_group_id or ""),
            payment_status=PaymentStatus.UNPAID,
            order_status=OrderStatus.DRAFT,
        )

    def with_status(self, order_status: OrderStatus, payment_status: PaymentStatus | None = None) -> "OrderSnapshot":
        return OrderSnapshot(
            order_id=self.order_id,
            customer_phone=self.customer_phone,
            package_code=self.package_code,
            package_name=self.package_name,
            quota_mb=self.quota_mb,
            quota_bytes=self.quota_bytes,
            duration_minutes=self.duration_minutes,
            duration_seconds=self.duration_seconds,
            price_idr=self.price_idr,
            max_devices=self.max_devices,
            speed_mbps=self.speed_mbps,
            ruijie_profile_id=self.ruijie_profile_id,
            payment_status=payment_status or self.payment_status,
            order_status=order_status,
            created_at=self.created_at,
            payment_method=self.payment_method,
            va_number=self.va_number,
            payment_reference=self.payment_reference,
            payment_expired_at=self.payment_expired_at,
            payment_url=self.payment_url,
        )

    def with_payment(
        self,
        payment_method: str,
        va_number: str | None = None,
        payment_reference: str | None = None,
        payment_expired_at: str | None = None,
        payment_url: str | None = None,
    ) -> "OrderSnapshot":
        return OrderSnapshot(
            order_id=self.order_id,
            customer_phone=self.customer_phone,
            package_code=self.package_code,
            package_name=self.package_name,
            quota_mb=self.quota_mb,
            quota_bytes=self.quota_bytes,
            duration_minutes=self.duration_minutes,
            duration_seconds=self.duration_seconds,
            price_idr=self.price_idr,
            max_devices=self.max_devices,
            speed_mbps=self.speed_mbps,
            ruijie_profile_id=self.ruijie_profile_id,
            payment_status=self.payment_status,
            order_status=self.order_status,
            created_at=self.created_at,
            payment_method=payment_method,
            va_number=va_number or self.va_number,
            payment_reference=payment_reference or self.payment_reference,
            payment_expired_at=payment_expired_at or self.payment_expired_at,
            payment_url=payment_url or self.payment_url,
        )


@dataclass
class VoucherSnapshot:
    code: str
    package_code: str
    quota_mb: int
    quota_bytes: int
    duration_minutes: int
    duration_seconds: int
    max_devices: int
    expires_at_iso: str
    quota_remaining_mb: int
    bound_devices: list[str] = field(default_factory=list)
    status: str = "ACTIVE"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    hotspot_password: str = ""
    order_id: str | None = None

    @classmethod
    def from_order(
        cls,
        order: OrderSnapshot,
        voucher_code: str | None = None,
        hotspot_password: str | None = None,
        bound_devices: list[str] | None = None,
        quota_remaining_mb: int | None = None,
    ) -> "VoucherSnapshot":
        quota_gb = order.quota_mb // 1024
        vcode = voucher_code or f"VC-{quota_gb}GB-{uuid.uuid4().hex[:4].upper()}"
        pw = hotspot_password or generate_secure_hotspot_password(6)
        from datetime import timedelta
        # WIB is UTC+7
        wib_tz = timezone(timedelta(hours=7))
        exp_dt = datetime.now(wib_tz) + timedelta(minutes=order.duration_minutes)
        exp_str = exp_dt.strftime("%d-%m-%Y %H:%M WIB")
        rem_mb = quota_remaining_mb if quota_remaining_mb is not None else order.quota_mb
        devices = list(bound_devices) if bound_devices is not None else []
        return cls(
            code=vcode,
            package_code=order.package_code,
            quota_mb=order.quota_mb,
            quota_bytes=order.quota_bytes,
            duration_minutes=order.duration_minutes,
            duration_seconds=order.duration_seconds,
            max_devices=order.max_devices,
            expires_at_iso=exp_str,
            quota_remaining_mb=rem_mb,
            bound_devices=devices,
            status="ACTIVE",
            hotspot_password=pw,
            order_id=order.order_id,
        )

    def __getitem__(self, item: str):
        try:
            return getattr(self, item)
        except AttributeError:
            raise KeyError(item)

    def get(self, item: str, default=None):
        return getattr(self, item, default)


class FulfillmentMismatchError(Exception):
    def __init__(self, reason: str, order: OrderSnapshot, voucher: VoucherSnapshot | None = None):
        super().__init__(f"Fulfillment mismatch: {reason}")
        self.reason = reason
        self.order = order
        self.voucher = voucher


def validate_order_voucher_match(order: OrderSnapshot, voucher: VoucherSnapshot) -> bool:
    """Strict cross-validation before issuing voucher:
    1. order.package_code == voucher.package_code
    2. order.quota_bytes == voucher.quota_bytes
    3. order.duration_seconds == voucher.duration_seconds
    4. order.max_devices == voucher.max_devices
    5. order.price_idr == catalog.price_idr
    """
    catalog_pkg = get_package_by_code(order.package_code)
    if not catalog_pkg:
        raise FulfillmentMismatchError(f"Package code '{order.package_code}' not found in catalog", order, voucher)

    if order.price_idr != catalog_pkg.price_idr:
        raise FulfillmentMismatchError(
            f"Price mismatch: order has Rp{order.price_idr:,}, catalog has Rp{catalog_pkg.price_idr:,}",
            order,
            voucher,
        )

    if order.package_code != voucher.package_code:
        raise FulfillmentMismatchError(
            f"Package code mismatch: order has '{order.package_code}', voucher has '{voucher.package_code}'",
            order,
            voucher,
        )

    if order.quota_bytes != voucher.quota_bytes:
        raise FulfillmentMismatchError(
            f"Quota bytes mismatch: order has {order.quota_bytes}, voucher has {voucher.quota_bytes}",
            order,
            voucher,
        )

    if order.duration_seconds != voucher.duration_seconds:
        raise FulfillmentMismatchError(
            f"Duration seconds mismatch: order has {order.duration_seconds}, voucher has {voucher.duration_seconds}",
            order,
            voucher,
        )

    if order.max_devices != voucher.max_devices:
        raise FulfillmentMismatchError(
            f"Max devices mismatch: order has {order.max_devices}, voucher has {voucher.max_devices}",
            order,
            voucher,
        )

    return True


validate_order_fulfillment = validate_order_voucher_match


def validate_payment_amount(order: OrderSnapshot, amount_paid: int) -> bool:
    """Ensure payment received strictly matches order and catalog price."""
    if amount_paid != order.price_idr:
        raise FulfillmentMismatchError(
            f"Payment amount mismatch: order requires Rp{order.price_idr:,}, received Rp{amount_paid:,}",
            order,
        )
    return True


