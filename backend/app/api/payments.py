"""Mounted API: /payments/docs documents this module independently."""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.orders import caller_scope
from app.db.session import get_session
from app.integrations.midtrans import (
    MidtransNotFound, MidtransUnavailable, SandboxMidtrans,
    rupiah, safe_qr_url, valid_signature,
)
from app.services.payments import (
    PaymentProblem, initiate_qris, locked_order, payment_for, process_notification,
)

router = APIRouter()


def get_midtrans(request: Request):
    config = request.app.state.settings
    if not config.midtrans_enabled or config.midtrans_server_key is None:
        raise HTTPException(503, "Midtrans Sandbox is not configured")
    try:
        return SandboxMidtrans(config.midtrans_server_key, config.midtrans_timeout_seconds)
    except MidtransUnavailable:
        raise HTTPException(503, "Midtrans Sandbox is not configured") from None


class PaymentResponse(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    amount_idr: int
    status: str
    qr_code_url: str | None


def payment_response(payment):
    # Do not expose provider raw response, signature, credential or auth headers.
    return PaymentResponse(id=payment.id, order_id=payment.order_id,
                           amount_idr=payment.amount_idr, status=payment.status,
                           qr_code_url=safe_qr_url(payment.qr_code_url) if payment.status == "PENDING" else None)


@router.post("/orders/{order_id}/qris", response_model=PaymentResponse, tags=["QRIS Sandbox"])
def start_qris(order_id: uuid.UUID, scope: str = Depends(caller_scope),
               session: Session = Depends(get_session), gateway=Depends(get_midtrans)):
    try:
        return payment_response(initiate_qris(session, order_id, scope, gateway))
    except PaymentProblem as error:
        session.rollback()
        raise HTTPException(error.status_code, error.detail) from None
    except (MidtransUnavailable, MidtransNotFound):
        session.rollback()
        raise HTTPException(503, "Payment provider unavailable; retry the same order") from None


@router.get("/orders/{order_id}/qris", response_model=PaymentResponse, tags=["QRIS Sandbox"])
def read_qris(order_id: uuid.UUID, scope: str = Depends(caller_scope), session: Session = Depends(get_session)):
    try:
        locked_order(session, order_id, scope)
        payment = payment_for(session, order_id)
        if payment is None:
            raise PaymentProblem(404, "Payment not found")
        return payment_response(payment)
    except PaymentProblem as error:
        raise HTTPException(error.status_code, error.detail) from None


class Notification(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    order_id: str = Field(pattern=r"^bc-[a-f0-9]{32}$")
    status_code: str = Field(pattern=r"^[0-9]{3}$")
    gross_amount: str = Field(max_length=32)
    transaction_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    signature_key: str = Field(pattern=r"^[a-f0-9]{128}$", repr=False)
    transaction_status: str = Field(max_length=32)
    payment_type: str
    currency: str

    @property
    def amount_idr(self):
        return rupiah(self.gross_amount)


@router.post("/midtrans/webhook", tags=["Midtrans webhook"])
async def webhook(request: Request, session: Session = Depends(get_session), gateway=Depends(get_midtrans)):
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > 65536:
            raise HTTPException(413, "Notification too large")
    try:
        notification = Notification.model_validate(json.loads(data))
        notification.amount_idr
    except (ValidationError, ValueError, TypeError, UnicodeDecodeError):
        # Never reflect signature or an arbitrary body in a validation response.
        raise HTTPException(400, "Invalid payment notification") from None
    key = request.app.state.settings.midtrans_server_key
    if key is None or not valid_signature(notification.order_id, notification.status_code,
            notification.gross_amount, notification.signature_key, key):
        raise HTTPException(403, "Invalid payment signature")
    if notification.currency != "IDR" or notification.payment_type != "qris":
        raise HTTPException(400, "Unsupported notification payment type or currency")
    try:
        duplicate = await run_in_threadpool(process_notification, session, notification, gateway)
        return {"status": "ok", "duplicate": duplicate}
    except PaymentProblem as error:
        session.rollback()
        raise HTTPException(error.status_code, error.detail) from None
    except (MidtransUnavailable, MidtransNotFound):
        session.rollback()
        raise HTTPException(503, "Payment verification unavailable; retry notification") from None
