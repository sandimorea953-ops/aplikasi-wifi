"""Mock-only voucher metadata and delivery. No plaintext credential API."""
import uuid

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.api.orders import caller_scope
from app.db.models import MockHotspotVoucher
from app.db.session import get_session
from app.integrations.ruijie_mock import MockCredentialRecipient, MockVoucherProvisioner, MockVoucherUnavailable
from app.services.payments import PaymentProblem, locked_order
from app.services.ruijie_mock import deliver_mock_credentials, eligible_job, provision_mock_voucher

router = APIRouter()


def require_mock_key(request: Request):
    config = request.app.state.settings
    key = config.ruijie_mock_encryption_key
    if (not config.ruijie_mock_enabled or config.environment not in ("development", "test")
            or config.ruijie_mode != "mock" or config.ruijie_production_enabled or key is None
            or (config.hotspot_encryption_key and key.get_secret_value() == config.hotspot_encryption_key.get_secret_value())):
        raise HTTPException(503, "Ruijie mock is not configured")
    try:
        Fernet(key.get_secret_value().encode())
    except (ValueError, TypeError):
        raise HTTPException(503, "Ruijie mock encryption is not configured") from None
    return key


def get_voucher_adapter():
    return MockVoucherProvisioner()


def get_mock_recipient():
    return MockCredentialRecipient()


class MockVoucherResponse(BaseModel):
    simulation: bool = True
    warning: str = "MOCK ONLY: this voucher cannot access a real hotspot."
    id: uuid.UUID
    order_id: uuid.UUID
    job_id: uuid.UUID
    username: str
    package_code: str
    user_group_id: int | None
    quota_mb: int
    duration_minutes: int
    speed_mbps: int
    max_devices: int


def metadata(voucher):
    return MockVoucherResponse(**{name: getattr(voucher, name) for name in (
        "id", "order_id", "job_id", "username", "package_code", "user_group_id", "quota_mb",
        "duration_minutes", "speed_mbps", "max_devices")})


@router.post("/mock/orders/{order_id}/voucher", response_model=MockVoucherResponse)
def create_voucher(order_id: uuid.UUID, scope=Depends(caller_scope), key=Depends(require_mock_key),
                   session=Depends(get_session), adapter=Depends(get_voucher_adapter)):
    try:
        return metadata(provision_mock_voucher(session, order_id, scope, key, adapter))
    except PaymentProblem as error:
        session.rollback()
        raise HTTPException(error.status_code, error.detail) from None
    except MockVoucherUnavailable:
        session.rollback()
        raise HTTPException(503, "Mock voucher unavailable; retry the same order") from None


@router.get("/mock/orders/{order_id}/voucher", response_model=MockVoucherResponse)
def read_voucher(order_id: uuid.UUID, scope=Depends(caller_scope), key=Depends(require_mock_key), session=Depends(get_session)):
    try:
        order = locked_order(session, order_id, scope)
        eligible_job(session, order)
        voucher = session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id == order_id))
        if voucher is None:
            raise PaymentProblem(404, "Mock voucher not found")
        return metadata(voucher)
    except PaymentProblem as error:
        raise HTTPException(error.status_code, error.detail) from None


@router.post("/mock/orders/{order_id}/delivery")
def deliver(order_id: uuid.UUID, scope=Depends(caller_scope), key=Depends(require_mock_key),
            session=Depends(get_session), recipient=Depends(get_mock_recipient)):
    try:
        delivery = deliver_mock_credentials(session, order_id, scope, key, recipient)
        return {"simulation": True, "delivery_id": delivery.id, "status": delivery.status,
                "receipt": delivery.receipt, "warning": "MOCK ONLY: no credentials sent to WhatsApp or customer."}
    except PaymentProblem as error:
        session.rollback()
        raise HTTPException(error.status_code, error.detail) from None
    except MockVoucherUnavailable:
        session.rollback()
        raise HTTPException(503, "Mock delivery unavailable; retry the same order") from None
