import json
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.orders import caller_scope
from app.db.session import get_session
from app.integrations.doku.checkout import verify_checkout_notification
from app.integrations.doku.mock import MockProvisioningUnavailable, MockRuijieProvisioner, verify_mock
from app.services.doku import create_mock_intent, mock_payment, process_mock_notification, run_mock_provisioning
from app.services.payments import PaymentProblem, locked_order

router = APIRouter()


def require_mock(request: Request):
    config = request.app.state.settings
    secret = config.doku_mock_webhook_secret
    if (not config.doku_mock_enabled or config.environment not in ("development", "test")
            or secret is None or len(secret.get_secret_value()) < 32
            or any(key and key.get_secret_value() == secret.get_secret_value() for key in (
                config.order_api_key, config.doku_checkout_secret_key, config.doku_snap_client_secret))):
        raise HTTPException(503, "Local DOKU simulator is not configured")
    return config


class MockIntentResponse(BaseModel):
    simulation: Literal[True] = True
    provider: Literal["doku_mock"] = "doku_mock"
    warning: str = "SIMULASI LOKAL: bukan QRIS nyata, bukan transaksi DOKU."
    payment_id: uuid.UUID
    order_id: uuid.UUID
    reference: str
    amount_idr: int
    status: str
    payment_url: None = None


def intent_response(payment):
    return MockIntentResponse(payment_id=payment.id, order_id=payment.order_id,
        reference=payment.merchant_order_id, amount_idr=payment.amount_idr, status=payment.status)


def domain_error(error):
    return HTTPException(error.status_code, error.detail)


@router.post("/mock/orders/{order_id}/intent", response_model=MockIntentResponse,
             dependencies=[Depends(require_mock)])
def start_intent(order_id: uuid.UUID, scope=Depends(caller_scope), session=Depends(get_session)):
    try:
        return intent_response(create_mock_intent(session, order_id, scope))
    except PaymentProblem as error:
        session.rollback()
        raise domain_error(error) from None


@router.get("/mock/orders/{order_id}/intent", response_model=MockIntentResponse,
            dependencies=[Depends(require_mock)])
def read_intent(order_id: uuid.UUID, scope=Depends(caller_scope), session=Depends(get_session)):
    try:
        locked_order(session, order_id, scope)
        payment = mock_payment(session, order_id)
        if payment is None:
            raise PaymentProblem(404, "Simulator payment not found")
        return intent_response(payment)
    except PaymentProblem as error:
        raise domain_error(error) from None


class MockNotification(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    simulation: Literal[True]
    event_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    order_id: uuid.UUID
    reference: str = Field(pattern=r"^sim-doku-[a-f0-9]{32}$")
    amount_idr: int = Field(gt=0)
    currency: Literal["IDR"]
    status: Literal["PENDING", "SUCCESS", "EXPIRED", "FAILED", "CANCELLED"]


async def bounded_body(request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 16384:
            raise HTTPException(413, "Notification too large")
    return bytes(body)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


@router.post("/mock/notifications")
async def mock_notification(request: Request, config=Depends(require_mock), session=Depends(get_session)):
    body = await bounded_body(request)
    if not verify_mock(body, request.headers.get("X-BiConnect-Mock-Timestamp", ""),
                       request.headers.get("X-BiConnect-Mock-Signature", ""), config.doku_mock_webhook_secret):
        raise HTTPException(403, "Invalid simulator authentication")
    try:
        json.loads(body, object_pairs_hook=unique_keys)
        notification = MockNotification.model_validate_json(body)
    except (ValueError, TypeError, ValidationError, RecursionError):
        raise HTTPException(400, "Invalid simulator notification") from None
    try:
        duplicate = await run_in_threadpool(process_mock_notification, session, notification)
        if duplicate and config.bot_encryption_key:
            # New observed replay evidence only; never invent historical counts.
            from app.db.models import VoucherPurchase,BotConversation
            from app.services.voucher_operations import record
            from sqlalchemy import select
            purchase=session.scalar(select(VoucherPurchase).where(VoucherPurchase.order_id==notification.order_id))
            if purchase:
                actor=session.get(BotConversation,purchase.conversation_id)
                record(session,config,actor,'PAYMENT_REPLAY',notification.order_id,'VERIFIED_DOKU_MOCK_WEBHOOK','DUPLICATE')
                session.commit()
        return {"simulation": True, "status": "ok", "duplicate": duplicate}
    except PaymentProblem as error:
        session.rollback()
        raise domain_error(error) from None


def get_mock_provisioner():
    return MockRuijieProvisioner()


@router.post("/mock/orders/{order_id}/provision", dependencies=[Depends(require_mock)])
def mock_provision(order_id: uuid.UUID, scope=Depends(caller_scope), session=Depends(get_session),
                   provisioner=Depends(get_mock_provisioner)):
    try:
        job = run_mock_provisioning(session, order_id, scope, provisioner)
        return {"simulation": True, "request_id": job.id, "status": job.status,
                "result_reference": job.result_reference, "warning": "No real Ruijie voucher was created."}
    except PaymentProblem as error:
        session.rollback()
        raise domain_error(error) from None
    except MockProvisioningUnavailable:
        session.rollback()
        raise HTTPException(503, "Mock provisioning unavailable; retry the same request") from None


@router.post("/sandbox/{product}/orders/{order_id}/intent")
def real_intent(product: Literal["checkout", "qris-snap"], order_id: uuid.UUID,
                scope=Depends(caller_scope)):
    # No transport can be enabled through environment flags in this milestone.
    raise HTTPException(503, "DOKU Sandbox product transport is not activated")


@router.post("/checkout/notifications")
async def checkout_notification(request: Request):
    config = request.app.state.settings
    if not (config.doku_checkout_access_confirmed and config.doku_checkout_client_id and config.doku_checkout_secret_key):
        raise HTTPException(503, "DOKU Checkout is not configured or approved")
    body = await bounded_body(request)
    if not verify_checkout_notification(body, dict(request.headers), "/doku/checkout/notifications",
                                         config.doku_checkout_client_id, config.doku_checkout_secret_key):
        raise HTTPException(403, "Invalid Checkout signature")
    raise HTTPException(503, "Checkout reconciliation and processing are not activated")


@router.post("/qris-snap/notifications")
def snap_notification():
    # Never apply Checkout or mock signatures to SNAP QRIS notifications.
    raise HTTPException(503, "SNAP QRIS notification contract and access are not activated")
