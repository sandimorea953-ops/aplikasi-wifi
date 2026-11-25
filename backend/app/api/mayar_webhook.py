"""Authoritative Mayar Webhook Notification Handlers.

Supports:
1. `POST /api/v1/payments/mayar/notify`
2. `POST /mayar/webhook`

Invariants:
- Timing-safe cryptographic token / signature validation
- Exact IDR amount matching down to the Rupiah
- Strict order snapshot lookup and idempotency
- Automatic voucher allocation upon verified settlement
- Never mark PAID on unverified payloads or invalid signatures
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hmac
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderStatus, PaymentStatus

logger = logging.getLogger("biconnect.mayar.webhook")

router = APIRouter()


def _resolve_settings(request: Request, dep_settings: Settings = Depends(get_settings)) -> Settings:
    if get_settings in request.app.dependency_overrides:
        return dep_settings
    return getattr(request.app.state, "settings", None) or dep_settings


def _resolve_store(request: Request, settings: Settings = Depends(_resolve_settings)) -> CustomerDataStore:
    db_path = getattr(settings, "vault_db_path", None)
    return CustomerDataStore(db_path=db_path)


async def read_bounded_body(request: Request, max_bytes: int = 65536) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise HTTPException(413, "Webhook payload exceeds allowed size limit")
    return bytes(body)


def _parse_exact_idr_amount(raw_amount: Any) -> Decimal | None:
    if raw_amount is None or isinstance(raw_amount, bool):
        return None
    try:
        dec = Decimal(str(raw_amount).strip())
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite() or dec != dec.to_integral_value():
        return None
    return dec


_TERMINAL_NON_PAYABLE_STATES = frozenset(
    {
        OrderStatus.CANCELLED,
        OrderStatus.REFUND_REQUESTED,
        OrderStatus.REFUND_PENDING,
        OrderStatus.REFUND_PROOF_SUBMITTED,
        OrderStatus.REFUND_VERIFIED,
        OrderStatus.REFUNDED,
        OrderStatus.REFUND_FAILED,
        OrderStatus.FULFILLMENT_MISMATCH,
    }
)


def verify_mayar_token(
    token_param: str | None,
    x_mayar_token: str | None,
    auth_header: str | None,
    settings: Settings,
) -> bool:
    expected_token = settings.mayar_webhook_token
    if isinstance(expected_token, SecretStr):
        expected_val = expected_token.get_secret_value()
    else:
        expected_val = str(expected_token or "")

    env = settings.environment
    mock = getattr(settings, "mayar_mode", "sandbox") == "mock"

    if not expected_val:
        if env in ("development", "test") and mock:
            return True
        logger.error("Mayar webhook token not configured")
        return False

    received = token_param or x_mayar_token or ""
    if not received and auth_header:
        if auth_header.startswith("Bearer "):
            received = auth_header[7:].strip()
        else:
            received = auth_header.strip()

    if not received:
        return False

    return hmac.compare_digest(received.strip(), expected_val.strip())


def process_mayar_notification(
    raw_body: bytes,
    headers: dict[str, str],
    token_param: str | None,
    settings: Settings,
    store: CustomerDataStore,
) -> dict[str, Any]:
    # 0. Fail-closed if disabled in production
    if settings.environment == "production" and not getattr(settings, "mayar_enabled", False):
        logger.warning("Rejected webhook: Mayar integration is disabled in production settings")
        raise HTTPException(503, "Mayar payment gateway disabled by configuration")

    # 1. Token Verification
    x_mayar_token = headers.get("x-mayar-token")
    auth_header = headers.get("authorization")
    if not verify_mayar_token(token_param, x_mayar_token, auth_header, settings):
        logger.warning("REJECTED: Invalid Mayar webhook token")
        raise HTTPException(403, "Invalid webhook token")

    # 2. Payload Parsing
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(400, "Malformed JSON payload") from exc

    event = data.get("event", "")
    event_data = data.get("data", {}) if isinstance(data.get("data"), dict) else data

    # 3. Order ID Extraction
    extra_data = event_data.get("extraData", {}) if isinstance(event_data.get("extraData"), dict) else {}
    order_id = extra_data.get("order_id") or event_data.get("order_id") or data.get("order_id") or ""
    if not order_id and "description" in event_data:
        # Fallback extraction from description e.g. "Voucher Internet 8JAM_2GB (ORD-12345)"
        import re
        m = re.search(r"\((ORD-[A-Za-z0-9_-]+)\)", str(event_data.get("description", "")))
        if m:
            order_id = m.group(1)

    if not order_id:
        raise HTTPException(400, "Missing order_id in webhook payload")

    # 4. Order Lookup & Idempotency
    order = store.get_order(order_id)
    if not order:
        logger.error("Order %s not found in customer vault", order_id)
        raise HTTPException(404, f"Order {order_id} not found")

    # Payment Method Isolation: strictly reject cross-gateway settlement
    if order.payment_method and order.payment_method != "MAYAR":
        logger.critical(
            "SECURITY VIOLATION: Mayar webhook received for non-Mayar order %s (method=%s)",
            order_id,
            order.payment_method,
        )
        raise HTTPException(
            409,
            f"Payment method mismatch: Order {order_id} was created with method {order.payment_method}, cannot be settled via Mayar",
        )

    if order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID) or order.order_status == OrderStatus.FULFILLED:
        logger.info("Idempotent: Order %s already marked PAID/FULFILLED. Returning HTTP 200.", order_id)
        return {"status": "SUCCESS", "message": "Already processed", "order_id": order_id}

    if order.order_status in _TERMINAL_NON_PAYABLE_STATES or order.payment_status == PaymentStatus.EXPIRED:
        logger.warning("Rejected webhook for terminal/non-payable order %s (%s)", order_id, order.order_status.value)
        raise HTTPException(409, f"Order {order_id} is in terminal state {order.order_status.value}")

    # 5. Pre-inquiry check: explicit failure or non-settlement callbacks are ignored immediately
    raw_status = event_data.get("status")
    status_str = str(raw_status).upper() if raw_status is not None else ""
    is_explicit_failure = (raw_status is False) or (status_str in ("FAILED", "EXPIRED", "CANCELLED", "FALSE", "UNPAID"))
    if is_explicit_failure:
        logger.warning("Explicit failed/unsettled status received (%s / %s) for order %s. Ignored.", event, status_str, order_id)
        return {"status": "IGNORED", "message": f"Status {status_str} does not finalize order"}

    is_settled_claim = (
        event == "payment.received"
        or (raw_status is True)
        or (status_str in ("PAID", "SETTLED", "SUCCESS", "TRUE"))
    )
    if not is_settled_claim:
        logger.warning("Non-success event/status received (%s / %s) for order %s. Ignored.", event, status_str, order_id)
        return {"status": "IGNORED", "message": f"Status {status_str} does not finalize order"}

    # 6. Extract payment reference
    provider_ref = event_data.get("id") or order.payment_reference or f"INV-MAYAR-{order.order_id}"

    # 7. Independent Outbound Payment Settlement Verification via Server Credentials
    from app.integrations.mayar.adapter import MayarCheckoutAdapter
    adapter = MayarCheckoutAdapter(settings=settings)
    expected_merchant = getattr(settings, "mayar_merchant_id", None)

    verification = adapter.verify_settlement(
        payment_reference=provider_ref,
        expected_amount=order.price_idr,
        expected_currency="IDR",
        expected_merchant_id=expected_merchant,
    )

    if verification.status in ("TIMEOUT", "ERROR"):
        logger.error(
            "Mayar settlement verification unavailable (%s): %s for order %s. Transitioning to SETTLEMENT_VERIFICATION_PENDING.",
            verification.status,
            verification.error_message,
            order_id,
        )
        pending_order = order.with_status(
            OrderStatus.SETTLEMENT_VERIFICATION_PENDING,
            PaymentStatus.SETTLEMENT_VERIFICATION_PENDING,
        )
        store.save_order(pending_order)
        raise HTTPException(
            503,
            f"Settlement verification unavailable ({verification.status}): provider inquiry pending retry",
        )

    if verification.status == "NOT_FOUND":
        logger.error("Mayar settlement verification: payment reference %s not found on Mayar for order %s", provider_ref, order_id)
        raise HTTPException(404, f"Payment reference {provider_ref} not found on Mayar")

    if verification.status == "MISMATCH":
        logger.critical(
            "SECURITY ALERT: Mayar settlement verification mismatch for order %s: %s",
            order_id,
            verification.error_message,
        )
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, f"Settlement verification mismatch: {verification.error_message}")

    if not verification.verified or verification.status != "PAID":
        logger.warning(
            "Mayar settlement verification reported unsettled status (%s) for order %s. Ignored without fulfillment.",
            verification.status,
            order_id,
        )
        return {"status": "IGNORED", "message": f"Settlement status is {verification.status}"}

    # 7. Payload Consistency Verification
    raw_currency = (event_data.get("currency") or data.get("currency") or "").strip().upper()
    if raw_currency and raw_currency != "IDR":
        logger.critical("SECURITY ALERT: Currency mismatch for order %s: %s", order_id, raw_currency)
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, "Payment currency mismatch")

    raw_amount = event_data.get("amount") or data.get("amount")
    parsed_amount = _parse_exact_idr_amount(raw_amount)
    if parsed_amount is not None and parsed_amount != Decimal(order.price_idr):
        logger.critical(
            "SECURITY ALERT: Amount mismatch for order %s! Expected Rp%s, received %s",
            order_id,
            order.price_idr,
            raw_amount,
        )
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, "Payment amount mismatch")

    # 8. Authoritative Fulfillment
    from app.services.voucher_fulfillment import VoucherFulfillmentService
    fulfiller = VoucherFulfillmentService(settings=settings, store=store)
    voucher, fulfill_meta = fulfiller.fulfill_order(order)

    return {
        "status": "SUCCESS",
        "order_id": order_id,
        "amount": order.price_idr,
        "message": "Payment verified and voucher fulfilled",
    }


@router.post("/api/v1/payments/mayar/notify")
async def mayar_webhook_notification(
    request: Request,
    token: str | None = Query(None),
    x_mayar_token: str | None = Header(None, alias="x-mayar-token"),
    authorization: str | None = Header(None, alias="authorization"),
    settings: Settings = Depends(_resolve_settings),
    store: CustomerDataStore = Depends(_resolve_store),
) -> Response:
    raw_body = await read_bounded_body(request)
    headers = {k.lower(): v for k, v in request.headers.items()}
    res = process_mayar_notification(
        raw_body=raw_body,
        headers=headers,
        token_param=token,
        settings=settings,
        store=store,
    )
    return Response(
        content=json.dumps(res),
        status_code=200,
        media_type="application/json",
    )


@router.post("/mayar/webhook")
async def mayar_webhook_alias(
    request: Request,
    token: str | None = Query(None),
    x_mayar_token: str | None = Header(None, alias="x-mayar-token"),
    authorization: str | None = Header(None, alias="authorization"),
    settings: Settings = Depends(_resolve_settings),
    store: CustomerDataStore = Depends(_resolve_store),
) -> Response:
    return await mayar_webhook_notification(
        request=request,
        token=token,
        x_mayar_token=x_mayar_token,
        authorization=authorization,
        settings=settings,
        store=store,
    )
