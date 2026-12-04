import hashlib
import hmac
import json
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Customer, Order, OrderStatus
from app.db.session import get_session
from app.domain.packages import (
    PACKAGES,
    get_package_by_code,
    validate_package_for_commercial_checkout,
    validate_package_for_production_checkout,
)

router = APIRouter(prefix="/orders", tags=["orders"])


def caller_scope(request: Request, x_api_key: str = Header(default="")) -> str:
    if getattr(request.app.state.settings, "stop_sale_enabled", True):
        raise HTTPException(503, "Voucher sales temporarily paused by operator stop-sale switch")
    key = request.app.state.settings.order_api_key
    if key is None or len(key.get_secret_value()) < 32:
        raise HTTPException(503, "Order API authentication is not configured")
    if not hmac.compare_digest(x_api_key.encode(), key.get_secret_value().encode()):
        raise HTTPException(401, "Invalid API key")
    return hashlib.sha256(b"POST:/orders:v1:" + x_api_key.encode()).hexdigest()


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    whatsapp_number: str = Field(max_length=16)
    package_code: str = Field(max_length=32)

    @field_validator("whatsapp_number")
    @classmethod
    def normalize_phone(cls, value):
        if value.startswith("+62"):
            value = value[1:]
        elif value.startswith("08"):
            value = "62" + value[1:]
        if not re.fullmatch(r"628[1-9][0-9]{7,10}", value):
            raise ValueError("Use an Indonesian mobile number: 08..., 628..., or +628...")
        return value

    @field_validator("package_code")
    @classmethod
    def known_package(cls, value):
        from app.domain.packages import is_package_blocked
        blocked, reason = is_package_blocked(value)
        if blocked:
            raise ValueError(reason)
        pkg = get_package_by_code(value)
        if pkg is None:
            raise ValueError("Unknown package code")
        return pkg.code


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    package_code: str
    price_idr: int
    quota_mb: int
    duration_minutes: int
    status: OrderStatus
    created_at: datetime


@router.post("", response_model=OrderResponse, status_code=201)
def create_order(payload: OrderCreate, response: Response,
                 scope: str = Depends(caller_scope),
                 idempotency_key: str = Header(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
                 session: Session = Depends(get_session),
                 request: Request = None):
    fingerprint = hashlib.sha256(json.dumps(payload.model_dump(), sort_keys=True).encode()).hexdigest()

    def replay():
        existing = session.scalar(select(Order).where(Order.scope == scope, Order.idempotency_key == idempotency_key))
        if existing:
            if existing.request_hash != fingerprint:
                raise HTTPException(409, "Idempotency key already used for a different payload")
            response.status_code = 200
        return existing

    existing = replay()
    if existing:
        return existing
    package = get_package_by_code(payload.package_code)
    if package is None:
        raise HTTPException(400, "Unknown package code")
    app_settings = getattr(getattr(getattr(request, "app", None), "state", None), "settings", None)
    if app_settings is not None and (
        (getattr(app_settings, "environment", None) or "").lower() == "production"
        or (getattr(app_settings, "catalog_mode", None) or "").upper() == "BOT"
    ):
        prod_ok, prod_reason = validate_package_for_commercial_checkout(package)
        if not prod_ok:
            raise HTTPException(400, prod_reason)
    try:
        customer = session.scalar(select(Customer).where(Customer.whatsapp_number == payload.whatsapp_number))
        if customer is None:
            try:
                with session.begin_nested():
                    customer = Customer(whatsapp_number=payload.whatsapp_number)
                    session.add(customer)
                    session.flush()
            except IntegrityError:
                customer = session.scalar(select(Customer).where(Customer.whatsapp_number == payload.whatsapp_number))
                if customer is None:
                    raise
        order = Order(customer_id=customer.id, scope=scope, idempotency_key=idempotency_key,
                      request_hash=fingerprint, package_code=package.code, price_idr=package.price_idr,
                      quota_mb=package.quota_mb, duration_minutes=package.duration_minutes,
                      user_group_id=package.user_group_id, max_devices=package.max_devices, speed_mbps=package.speed_mbps)
        session.add(order)
        session.commit()
        return order
    except IntegrityError:
        session.rollback()
        existing = replay()
        if existing:
            return existing
        raise


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(order_id: uuid.UUID, scope: str = Depends(caller_scope), session: Session = Depends(get_session)):
    order = session.scalar(select(Order).where(Order.id == order_id, Order.scope == scope))
    if order is None:
        raise HTTPException(404, "Order not found")
    return order
