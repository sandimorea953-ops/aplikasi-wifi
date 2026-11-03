from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr
from sqlalchemy import select

from app.core.encryption import encrypt_password
from app.core.security import is_valid_hotspot_password
from app.db.models import MockCredentialDelivery, MockHotspotVoucher, MockProvisioningRequest, OrderStatus
from app.domain.packages import PACKAGES
from app.integrations.ruijie_mock import MockVoucherUnavailable
from app.services.doku import mock_payment
from app.services.payments import PaymentProblem, locked_order


def eligible_job(session, order):
    payment = mock_payment(session, order.id)
    if order.status != OrderStatus.PAID or payment is None or payment.status != "SUCCESS" or payment.amount_idr != order.price_idr:
        raise PaymentProblem(409, "A verified DOKU simulator payment is required")
    job = session.scalar(select(MockProvisioningRequest).where(
        MockProvisioningRequest.order_id == order.id, MockProvisioningRequest.payment_id == payment.id))
    if job is None:
        raise PaymentProblem(409, "Verified mock provisioning job is missing")
    if job.status not in ("MOCK_QUEUED", "MOCK_COMPLETED"):
        raise PaymentProblem(409, "Mock provisioning job is not eligible")
    return job


def validate_profile(order):
    package = next((item for item in PACKAGES if item.code == order.package_code), None)
    if package is None or (
        order.user_group_id, order.quota_mb, order.duration_minutes, order.speed_mbps, order.max_devices
    ) != (package.user_group_id, package.quota_mb, package.duration_minutes, 5, package.max_devices):
        raise PaymentProblem(409, "Order snapshot has an unapproved hotspot profile")


def provision_mock_voucher(session, order_id, scope, encryption_key: SecretStr, adapter, *, requested_username=None):
    order = locked_order(session, order_id, scope)
    job = eligible_job(session, order)
    voucher = session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id == order.id))
    if voucher is not None:
        if voucher.job_id != job.id:
            raise PaymentProblem(409, "Mock voucher job mismatch")
        return voucher
    validate_profile(order)
    candidate = adapter.prepare(order.id)
    if candidate.username != "mock-" + order.id.hex or not is_valid_hotspot_password(candidate.password.get_secret_value()):
        raise MockVoucherUnavailable("Invalid mock adapter output")
    if requested_username is not None:
        import re
        if not re.fullmatch(r'[a-z][a-z0-9_]{3,19}',requested_username):
            raise MockVoucherUnavailable("Invalid requested mock username")
    ciphertext = encrypt_password(candidate.password.get_secret_value(), encryption_key.get_secret_value())
    voucher = MockHotspotVoucher(order_id=order.id, job_id=job.id, username=requested_username or candidate.username,
        password_ciphertext=ciphertext, package_code=order.package_code, user_group_id=order.user_group_id,
        quota_mb=order.quota_mb, duration_minutes=order.duration_minutes, speed_mbps=order.speed_mbps,
        max_devices=order.max_devices)
    session.add(voucher)
    session.flush()
    session.add(MockCredentialDelivery(voucher_id=voucher.id))
    job.status = "MOCK_COMPLETED"
    job.result_reference = job.result_reference or "NOT-A-REAL-VOUCHER-" + job.id.hex
    job.attempts += 1
    session.commit()
    return voucher


def deliver_mock_credentials(session, order_id, scope, encryption_key: SecretStr, recipient):
    order = locked_order(session, order_id, scope)
    eligible_job(session, order)
    voucher = session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id == order.id))
    if voucher is None:
        raise PaymentProblem(404, "Mock voucher is not prepared")
    delivery = session.scalar(select(MockCredentialDelivery).where(MockCredentialDelivery.voucher_id == voucher.id))
    if delivery is None:
        raise PaymentProblem(409, "Credential delivery request is missing")
    if delivery.status != "MOCK_DELIVERED":
        try:
            password = SecretStr(Fernet(encryption_key.get_secret_value().encode()).decrypt(voucher.password_ciphertext.encode()).decode())
        except (InvalidToken, ValueError, UnicodeError):
            raise MockVoucherUnavailable("Mock credential decryption unavailable") from None
        if not is_valid_hotspot_password(password.get_secret_value()):
            raise MockVoucherUnavailable("Invalid stored mock credential")
        receipt = recipient.deliver(delivery.id, voucher.username, password)
        if receipt != "MOCK-NOT-SENT-" + delivery.id.hex:
            raise MockVoucherUnavailable("Invalid mock delivery receipt")
        delivery.receipt = receipt
        delivery.status = "MOCK_DELIVERED"
        session.commit()
    return delivery
