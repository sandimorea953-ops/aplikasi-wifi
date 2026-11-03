"""Atomic local simulation. Never imports or calls a real payment/Ruijie client."""
import hashlib

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import DokuMockEvent, MockProvisioningRequest, OrderStatus, Payment, now
from app.integrations.doku.mock import DokuMockGateway
from app.services.payments import PaymentProblem, locked_order
from app.services.provider_selection import has_other_provider

PROVIDER = "doku_mock"


def mock_payment(session, order_id):
    return session.scalar(select(Payment).where(Payment.order_id == order_id, Payment.provider == PROVIDER)
                          .execution_options(populate_existing=True))


def create_mock_intent(session, order_id, scope):
    order = locked_order(session, order_id, scope)
    if has_other_provider(session, order.id, PROVIDER):
        raise PaymentProblem(409, "Order already has a different payment provider")
    payment = mock_payment(session, order.id)
    if payment is not None:
        # Replay the same intent even after settlement. Never create another one.
        session.commit()
        return payment
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise PaymentProblem(409, "Order is not pending payment")
    gateway = DokuMockGateway()
    payment = Payment(order_id=order.id, provider=PROVIDER, amount_idr=order.price_idr,
                      merchant_order_id=gateway.reference(order.id),
                      external_transaction_id=gateway.transaction_id(order.id), status="PENDING")
    session.add(payment)
    session.commit()
    return payment


def process_mock_notification(session, notification):
    fingerprint = hashlib.sha256(notification.model_dump_json().encode()).hexdigest()
    order = locked_order(session, notification.order_id)
    payment = mock_payment(session, order.id)
    if payment is None:
        raise PaymentProblem(404, "Simulator payment not found")
    if (notification.reference != payment.merchant_order_id
            or notification.amount_idr != order.price_idr
            or notification.amount_idr != payment.amount_idr):
        raise PaymentProblem(409, "Simulator reference or amount mismatch")
    event = session.scalar(select(DokuMockEvent).where(DokuMockEvent.event_id == notification.event_id))
    if event is not None:
        if event.fingerprint != fingerprint or event.payment_id != payment.id:
            raise PaymentProblem(409, "Simulator event ID conflicts with existing notification")
        session.commit()
        return True
    target = {"PENDING": OrderStatus.PENDING_PAYMENT, "SUCCESS": OrderStatus.PAID,
              "EXPIRED": OrderStatus.EXPIRED, "FAILED": OrderStatus.FAILED, "CANCELLED": OrderStatus.CANCELLED}[notification.status]
    if payment.status != "PENDING" and notification.status != payment.status:
        raise PaymentProblem(409, "Conflicting terminal simulator status")
    if order.status not in (OrderStatus.PENDING_PAYMENT, target):
        raise PaymentProblem(409, "Simulator order requires reconciliation")
    if payment.status == "PENDING":
        payment.status = notification.status
        order.status = target
        if target == OrderStatus.PAID:
            payment.paid_at = now()
            session.add(MockProvisioningRequest(order_id=order.id, payment_id=payment.id))
    session.add(DokuMockEvent(event_id=notification.event_id, payment_id=payment.id,
                              fingerprint=fingerprint, status=notification.status))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        # SQLite cannot take the PostgreSQL order row lock. After a unique-key
        # race, distinguish an identical committed replay from a conflicting ID.
        existing=session.scalar(select(DokuMockEvent).where(DokuMockEvent.event_id == notification.event_id))
        if existing is not None:
            if existing.fingerprint==fingerprint and existing.payment_id==payment.id:
                return True
            raise PaymentProblem(409, "Simulator event ID conflicts") from None
        raise
    return False


def run_mock_provisioning(session, order_id, scope, provisioner):
    order = locked_order(session, order_id, scope)
    payment = mock_payment(session, order.id)
    if order.status != OrderStatus.PAID or payment is None or payment.status != "SUCCESS":
        raise PaymentProblem(409, "A verified simulator payment is required")
    job = session.scalar(select(MockProvisioningRequest).where(MockProvisioningRequest.order_id == order.id))
    if job is None:
        raise PaymentProblem(409, "Mock provisioning request is unavailable")
    if job.status != "MOCK_COMPLETED":
        # Deterministic mock has no external effects; crash/retry uses the same job ID.
        job.result_reference = provisioner.provision(job.id)
        job.status = "MOCK_COMPLETED"
        job.attempts += 1
        session.commit()
    return job
