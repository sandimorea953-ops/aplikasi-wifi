import hashlib
import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Order, OrderStatus, Payment, PaymentEvent, now
from app.integrations.midtrans import MidtransGateway, MidtransNotFound, Transaction, safe_qr_url
from app.services.provider_selection import has_other_provider

PROVIDER = "midtrans_sandbox"


class PaymentProblem(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail


def locked_order(session: Session, order_id: uuid.UUID, scope: str | None = None) -> Order:
    query = select(Order).where(Order.id == order_id)
    if scope is not None:
        query = query.where(Order.scope == scope)
    order = session.scalar(query.with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise PaymentProblem(404, "Order not found")
    return order


def payment_for(session: Session, order_id: uuid.UUID) -> Payment | None:
    return session.scalar(select(Payment).where(Payment.order_id == order_id, Payment.provider == PROVIDER)
                          .execution_options(populate_existing=True))


def validate_transaction(order: Order, payment: Payment, transaction: Transaction):
    if (transaction.merchant_order_id != payment.merchant_order_id
            or transaction.amount_idr != order.price_idr
            or payment.amount_idr != order.price_idr
            or (payment.external_transaction_id is not None
                and payment.external_transaction_id != transaction.transaction_id)):
        raise PaymentProblem(409, "Payment identity or amount mismatch")
    if transaction.status == "capture":
        # Capture is a card status, never evidence of a QRIS settlement.
        raise PaymentProblem(409, "Capture is not a supported QRIS status")
    if transaction.status in ("pending", "settlement") and transaction.fraud_status not in (None, "accept"):
        raise PaymentProblem(409, "Payment requires fraud review")
    if transaction.status == "settlement" and transaction.status_code != "200":
        raise PaymentProblem(409, "Settlement is not verified")


def apply_verified(session: Session, order: Order, payment: Payment, transaction: Transaction) -> bool:
    validate_transaction(order, payment, transaction)
    mapping = {
        "pending": ("PENDING", OrderStatus.PENDING_PAYMENT),
        "settlement": ("SETTLEMENT", OrderStatus.PAID),
        "expire": ("EXPIRED", OrderStatus.EXPIRED),
        "cancel": ("CANCELLED", OrderStatus.CANCELLED),
        "deny": ("DENIED", OrderStatus.FAILED),
        "failure": ("FAILED", OrderStatus.FAILED),
    }
    if transaction.status not in mapping:
        raise PaymentProblem(409, "Unsupported payment status")
    fingerprint = hashlib.sha256(json.dumps([
        transaction.transaction_id, transaction.status, transaction.status_code,
        transaction.amount_idr, transaction.fraud_status,
    ], separators=(",", ":")).encode()).hexdigest()
    existing = session.scalar(select(PaymentEvent.id).where(
        PaymentEvent.payment_id == payment.id, PaymentEvent.fingerprint == fingerprint))
    if existing is not None:
        return True
    status, target = mapping[transaction.status]
    if order.status == OrderStatus.PENDING_PAYMENT:
        if payment.status not in ("CREATED", "PENDING"):
            raise PaymentProblem(409, "Payment requires reconciliation")
        payment.status = status
        order.status = target
        if target == OrderStatus.PAID:
            payment.paid_at = now()
    elif order.status in (OrderStatus.PAID, OrderStatus.PROVISIONING, OrderStatus.COMPLETED):
        # A stale pending snapshot cannot regress a paid order. A verified
        # terminal contradiction needs reconciliation, never a silent success.
        if payment.status != "SETTLEMENT":
            raise PaymentProblem(409, "Payment requires reconciliation")
        if transaction.status not in ("pending", "settlement"):
            raise PaymentProblem(409, "Paid order requires reconciliation")
    elif target != order.status:
        raise PaymentProblem(409, "Terminal order requires reconciliation")
    payment.external_transaction_id = transaction.transaction_id
    if transaction.qr_code_url:
        payment.qr_code_url = safe_qr_url(transaction.qr_code_url)
    session.add(PaymentEvent(payment_id=payment.id, fingerprint=fingerprint,
                             verified_status=transaction.status))
    return False


def initiate_qris(session: Session, order_id: uuid.UUID, scope: str, gateway: MidtransGateway) -> Payment:
    order = locked_order(session, order_id, scope)
    from app.domain.packages import PACKAGES
    if any(p.code==order.package_code and p.mock_only for p in PACKAGES):
        raise PaymentProblem(409, "Package supports DOKU MOCK only; Ruijie profile unverified")
    if has_other_provider(session, order.id, PROVIDER):
        raise PaymentProblem(409, "Order already has a different payment provider")
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise PaymentProblem(409, "Order is not pending payment")
    payment = payment_for(session, order.id)
    if payment is None:
        payment = Payment(order_id=order.id, provider=PROVIDER, status="CREATED",
                          amount_idr=order.price_idr, merchant_order_id="bc-" + order.id.hex)
        session.add(payment)
    # Durable reservation BEFORE external I/O. A crash or timeout reuses this ID.
    session.commit()
    order = locked_order(session, order_id, scope)
    payment = payment_for(session, order.id)
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise PaymentProblem(409, "Order is not pending payment")
    if payment.status == "PENDING" and payment.qr_code_url:
        session.commit()
        return payment
    try:
        transaction = gateway.status(payment.merchant_order_id)
    except MidtransNotFound:
        transaction = gateway.charge(payment.merchant_order_id, order.price_idr)
        validate_transaction(order, payment, transaction)
        if transaction.status != "pending":
            transaction = gateway.status(payment.merchant_order_id)
    apply_verified(session, order, payment, transaction)
    session.commit()
    return payment


def process_notification(session: Session, notification, gateway: MidtransGateway) -> bool:
    payment = session.scalar(select(Payment).where(
        Payment.provider == PROVIDER, Payment.merchant_order_id == notification.order_id))
    if payment is None:
        raise PaymentProblem(404, "Payment not found")
    order = locked_order(session, payment.order_id)
    payment = payment_for(session, order.id)
    if (notification.amount_idr != order.price_idr or notification.amount_idr != payment.amount_idr
            or (payment.external_transaction_id is not None
                and notification.transaction_id != payment.external_transaction_id)):
        raise PaymentProblem(409, "Notification identity or amount mismatch")
    # Always fetch AFTER the row lock: stale notifications cannot race a settlement.
    transaction = gateway.status(payment.merchant_order_id)
    if notification.transaction_id != transaction.transaction_id:
        raise PaymentProblem(409, "Notification transaction mismatch")
    duplicate = apply_verified(session, order, payment, transaction)
    session.commit()
    return duplicate
