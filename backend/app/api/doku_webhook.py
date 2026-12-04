"""Authoritative DOKU Webhook Notification Handlers.

Supports:
1. `POST /api/v1/payments/doku/notify` - Non-SNAP Checkout / QRIS webhook
2. `POST /api/v1/payments/doku/snap-va/notify` - Bank Indonesia SNAP VA notification
3. `POST /checkout/notifications` - Legacy alias with full signature verification

Invariants:
- Timing-safe cryptographic signature validation
- Exact IDR amount matching down to the Rupiah
- Strict order snapshot lookup and idempotency
- Automatic voucher allocation upon verified settlement
- Never mark PAID on unverified payloads or invalid signatures
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import (
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    validate_order_voucher_match,
    validate_payment_amount,
)
from app.integrations.doku.checkout import verify_checkout_notification
from app.integrations.doku.snap_auth import verify_snap_symmetric_signature

logger = logging.getLogger("biconnect.doku.webhook")

router = APIRouter()


def get_customer_store() -> CustomerDataStore:
    return CustomerDataStore()


async def read_bounded_body(request: Request, max_bytes: int = 65536) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise HTTPException(413, "Webhook payload exceeds allowed size limit")
    return bytes(body)


def extract_order_id_from_invoice(invoice: str) -> str:
    """Normalizes invoice string (e.g. 'INV-ORD-20261107-ABC' or 'ORD-20261107-ABC') to order_id."""
    if invoice.startswith("INV-"):
        return invoice[4:]
    return invoice


_TERMINAL_NON_PAYABLE_STATES = {
    OrderStatus.CANCELLED,
    OrderStatus.REFUND_REQUESTED,
    OrderStatus.REFUND_PENDING,
    OrderStatus.REFUND_PROOF_SUBMITTED,
    OrderStatus.REFUND_VERIFIED,
    OrderStatus.REFUNDED,
    OrderStatus.REFUND_FAILED,
    OrderStatus.FULFILLMENT_MISMATCH,
}


def _parse_exact_idr_amount(raw_amount: Any) -> Decimal | None:
    """Parses raw amount strictly without float rounding or silent fractional truncation."""
    if raw_amount is None or isinstance(raw_amount, bool):
        return None
    try:
        dec = Decimal(str(raw_amount).strip())
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite() or dec != dec.to_integral_value():
        return None
    return dec


# =============================================================================
# CORE SYNCHRONOUS PROCESSORS
# =============================================================================

def process_checkout_notification(
    raw_body: bytes,
    headers: dict[str, str],
    target_path: str,
    settings: Settings,
    store: CustomerDataStore,
) -> dict[str, Any]:
    """Pure, synchronous processing of DOKU Checkout / QRIS notification."""
    client_id = settings.doku_checkout_client_id
    secret = settings.doku_checkout_secret_key

    # In Sandbox test mode without explicit credentials, check sandbox bypass safety
    if not (client_id and secret):
        if settings.environment in ("development", "test") and settings.doku_mock_enabled:
            pass  # Allow simulator path
        else:
            logger.error("Checkout credentials not configured for webhook notification")
            raise HTTPException(503, "DOKU Checkout credentials not configured")

    # 1. Cryptographic Signature Verification
    if client_id and secret:
        if not verify_checkout_notification(raw_body, headers, target_path, client_id, secret):
            # Try alternate mounted path if proxy or reverse-proxy changed url
            alt_paths = ["/checkout/notifications", "/api/v1/payments/doku/notify", "/doku/webhook", "/doku/notify"]
            verified = False
            for p in alt_paths:
                if p != target_path and verify_checkout_notification(raw_body, headers, p, client_id, secret):
                    verified = True
                    break
            if not verified:
                logger.warning("REJECTED: Invalid DOKU Checkout HMAC-SHA256 signature")
                raise HTTPException(403, "Invalid webhook signature")

    # 2. Payload Parsing
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(400, "Malformed JSON payload") from exc

    order_data = data.get("order", {})
    transaction_data = data.get("transaction", {})

    invoice_raw = order_data.get("invoice_number") or data.get("invoice_number", "")
    amount_paid = order_data.get("amount") or data.get("amount", 0)
    tx_status = (transaction_data.get("status") or data.get("status") or "").upper()

    order_id = extract_order_id_from_invoice(invoice_raw)
    if not order_id:
        raise HTTPException(400, "Missing order/invoice identifier in payload")

    # 3. Order Lookup & Exact Nominal Matching
    order = store.get_order(order_id)
    if not order:
        logger.error(f"Order not found in customer vault: {order_id}")
        raise HTTPException(404, f"Order {order_id} not found")

    if order.payment_method and order.payment_method == "MAYAR":
        logger.critical(f"SECURITY VIOLATION: DOKU webhook received for Mayar order {order_id}")
        raise HTTPException(409, f"Payment method mismatch: Order {order_id} was created with method {order.payment_method}, cannot be settled via DOKU")

    # Idempotency check: if already PAID or FULFILLED, return HTTP 200 immediately
    if order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
        logger.info(f"Idempotent: Order {order_id} already marked PAID. Returning HTTP 200.")
        return {"status": "SUCCESS", "message": "Already processed", "order_id": order_id}

    if order.order_status in _TERMINAL_NON_PAYABLE_STATES or order.payment_status == PaymentStatus.EXPIRED:
        logger.warning(f"Rejected webhook for terminal/non-payable order {order_id} ({order.order_status.value})")
        raise HTTPException(409, f"Order {order_id} is in terminal state {order.order_status.value}")

    if order.payment_expired_at:
        try:
            expiry = datetime.fromisoformat(order.payment_expired_at.replace("Z", "+00:00"))
            if expiry.tzinfo is None:
                raise ValueError("Timezone is required")
        except (AttributeError, TypeError, ValueError) as exc:
            logger.error("Order %s has an invalid payment expiration timestamp", order_id)
            raise HTTPException(409, "Order payment expiration is invalid") from exc
        if expiry.astimezone(timezone.utc) <= datetime.now(timezone.utc):
            expired_order = order.with_status(OrderStatus.CANCELLED, PaymentStatus.EXPIRED)
            store.save_order(expired_order)
            logger.warning("Rejected DOKU webhook for expired order %s", order_id)
            raise HTTPException(409, "Order payment window has expired")

    # Only SUCCESS marks order PAID
    if tx_status != "SUCCESS":
        logger.warning(f"Non-success status received ({tx_status}) for order {order_id}. Ignored.")
        return {"status": "IGNORED", "message": f"Status {tx_status} does not finalize order"}

    raw_currency = (
        order_data.get("currency")
        or transaction_data.get("currency")
        or data.get("currency")
        or ""
    )
    if raw_currency and str(raw_currency).strip().upper() != "IDR":
        logger.critical(f"SECURITY ALERT: Currency mismatch for order {order_id}: {raw_currency}")
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, "Payment currency mismatch")

    # Exact IDR amount matching (reject decimals or non-matching amounts)
    parsed_amount = _parse_exact_idr_amount(amount_paid)
    if parsed_amount is None or parsed_amount != Decimal(order.price_idr):
        logger.critical(
            f"SECURITY ALERT: Amount mismatch for order {order_id}! "
            f"Expected Rp{order.price_idr}, received {amount_paid}"
        )
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, "Payment amount mismatch")

    # 4. Atomic Transition to PAID & Authoritative Fulfillment
    from app.services.voucher_fulfillment import VoucherFulfillmentService
    fulfiller = VoucherFulfillmentService(settings=settings, store=store)
    voucher, fulfill_meta = fulfiller.fulfill_order(order)

    return {
        "status": "SUCCESS",
        "order_id": order_id,
        "amount": amount_paid,
        "message": "Payment verified and voucher fulfilled",
    }


def process_snap_va_notification(
    raw_body: bytes,
    headers: dict[str, str],
    target_path: str,
    settings: Settings,
    store: CustomerDataStore,
) -> dict[str, Any]:
    """Pure, synchronous processing of Bank Indonesia SNAP Virtual Account notification."""
    secret = settings.doku_snap_client_secret

    if not secret:
        if settings.environment in ("development", "test") and settings.doku_mock_enabled:
            pass
        else:
            logger.error("SNAP secret not configured for VA notification")
            raise HTTPException(503, "DOKU SNAP credentials not configured")

    # 1. SNAP Signature Verification
    if secret:
        headers_lower = {k.lower(): v for k, v in headers.items()}
        signature = headers_lower.get("x-signature", "")
        timestamp = headers_lower.get("x-timestamp", "")

        if not verify_snap_symmetric_signature(
            signature_b64=signature,
            method="POST",
            path=target_path,
            body=raw_body,
            timestamp=timestamp,
            client_secret=secret,
        ):
            logger.warning("REJECTED: Invalid SNAP VA symmetric HMAC-SHA512 signature")
            raise HTTPException(403, "Invalid SNAP signature")

    # 2. Payload Parsing
    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(400, "Malformed SNAP JSON payload") from exc

    trx_id = data.get("trxId") or data.get("orderId") or ""
    paid_amount_data = data.get("paidAmount", {})
    amount_str = paid_amount_data.get("value", "0.00") if isinstance(paid_amount_data, dict) else str(paid_amount_data)
    currency_str = paid_amount_data.get("currency", "IDR") if isinstance(paid_amount_data, dict) else "IDR"
    flag_status = data.get("paymentFlagStatus", "00")

    order_id = extract_order_id_from_invoice(trx_id)
    if not order_id:
        va_no = data.get("virtualAccountNo", "")
        if va_no:
            with store._get_connection() as conn:
                row = conn.execute(
                    "SELECT * FROM customer_orders WHERE va_number = ? ORDER BY created_at DESC LIMIT 1",
                    (va_no,),
                ).fetchone()
                if row:
                    order = store._row_to_order(row)
                    order_id = order.order_id
        if not order_id:
            raise HTTPException(400, "Missing trxId or valid virtualAccountNo")

    order = store.get_order(order_id)
    if not order:
        logger.error(f"SNAP VA order not found: {order_id}")
        raise HTTPException(404, f"Order {order_id} not found")

    if order.payment_method and order.payment_method == "MAYAR":
        logger.critical(f"SECURITY VIOLATION: DOKU SNAP VA webhook received for Mayar order {order_id}")
        raise HTTPException(409, f"Payment method mismatch: Order {order_id} was created with method {order.payment_method}, cannot be settled via DOKU")

    snap_success_response = {
        "responseCode": "2002500",
        "responseMessage": "Successful",
        "virtualAccountData": {
            "partnerServiceId": data.get("partnerServiceId", ""),
            "customerNo": data.get("customerNo", ""),
            "virtualAccountNo": data.get("virtualAccountNo", ""),
            "trxId": trx_id,
        },
    }

    if order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
        logger.info(f"Idempotent: Order {order_id} already PAID via SNAP VA.")
        return snap_success_response

    if order.order_status in _TERMINAL_NON_PAYABLE_STATES or order.payment_status == PaymentStatus.EXPIRED:
        logger.warning(f"Rejected SNAP VA callback for terminal order {order_id} ({order.order_status.value})")
        raise HTTPException(409, f"Order {order_id} is in terminal state {order.order_status.value}")

    if flag_status not in ("00", "SUCCESS"):
        logger.warning(f"SNAP VA paymentFlagStatus '{flag_status}' is not successful for order {order_id}")
        return {
            "responseCode": "4002500",
            "responseMessage": f"Payment flag status {flag_status} not successful",
        }

    if currency_str and str(currency_str).strip().upper() != "IDR":
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, "Payment currency mismatch")

    # Exact nominal IDR matching
    parsed_amount = _parse_exact_idr_amount(amount_str)
    if parsed_amount is None or parsed_amount != Decimal(order.price_idr):
        logger.critical(
            f"SECURITY ALERT: SNAP VA Amount mismatch for order {order_id}! "
            f"Expected Rp{order.price_idr}, received {amount_str}"
        )
        mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
        store.save_order(mismatch_order)
        raise HTTPException(409, "Payment amount mismatch")

    from app.services.voucher_fulfillment import VoucherFulfillmentService
    fulfiller = VoucherFulfillmentService(settings=settings, store=store)
    voucher, fulfill_meta = fulfiller.fulfill_order(order)

    return snap_success_response


# =============================================================================
# FASTAPI ASYNC ENDPOINTS
# =============================================================================

def _resolve_settings(request: Request, dep_settings: Settings = Depends(get_settings)) -> Settings:
    if get_settings in request.app.dependency_overrides:
        return dep_settings
    return getattr(request.app.state, "settings", None) or dep_settings


def _resolve_store(request: Request, settings: Settings = Depends(_resolve_settings)) -> CustomerDataStore:
    db_path = getattr(settings, "vault_db_path", None)
    return CustomerDataStore(db_path=db_path)


@router.post("/api/v1/payments/doku/notify")
@router.post("/checkout/notifications")
@router.post("/doku/webhook")
@router.post("/doku/notify")
async def handle_checkout_notification(
    request: Request,
    settings: Settings = Depends(_resolve_settings),
    store: CustomerDataStore = Depends(_resolve_store),
):
    """Processes verified DOKU Checkout / QRIS payment notification."""
    raw_body = await read_bounded_body(request)
    return process_checkout_notification(
        raw_body=raw_body,
        headers=dict(request.headers),
        target_path=request.url.path,
        settings=settings,
        store=store,
    )


@router.post("/api/v1/payments/doku/snap-va/notify")
@router.post("/doku/va/notifications")
async def handle_snap_va_notification(
    request: Request,
    settings: Settings = Depends(_resolve_settings),
    store: CustomerDataStore = Depends(_resolve_store),
):
    """Processes Bank Indonesia SNAP Virtual Account payment notification."""
    raw_body = await read_bounded_body(request)
    return process_snap_va_notification(
        raw_body=raw_body,
        headers=dict(request.headers),
        target_path=request.url.path,
        settings=settings,
        store=store,
    )
