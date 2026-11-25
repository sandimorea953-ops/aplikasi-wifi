"""Mayar Payment Gateway Adapter for BiConnect.

Supports:
- Hosted invoice creation with QRIS and multi-channel payment
- Canonical token verification
- Dynamic mock mode for development, testing, and sandbox
- Full compliance with BasePaymentAdapter interface
- Idempotent payment URL reuse
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hmac
import logging
from typing import Any
import uuid

import httpx
from pydantic import SecretStr

from app.domain.order_snapshot import OrderSnapshot, PaymentStatus
from app.integrations.doku.base import BasePaymentAdapter, PaymentMethod, PaymentResult, PaymentStatusResult

logger = logging.getLogger("biconnect.mayar.adapter")

MAYAR_SANDBOX_BASE_URL = "https://api.mayar.io"
MAYAR_PROD_BASE_URL = "https://api.mayar.id"


@dataclass(frozen=True)
class SettlementVerificationResult:
    verified: bool
    status: str
    amount: int | None = None
    currency: str | None = None
    merchant_id: str | None = None
    error_message: str | None = None
    raw_data: dict[str, Any] = field(default_factory=dict)


class MayarCheckoutAdapter(BasePaymentAdapter):
    method = PaymentMethod.MAYAR
    name = "Mayar"
    min_amount = 1000

    def __init__(self, settings: Any) -> None:
        self.settings = settings

    def is_enabled(self) -> bool:
        return bool(getattr(self.settings, "mayar_enabled", False))

    def _get_api_key(self) -> str:
        key = getattr(self.settings, "mayar_api_key", None)
        if isinstance(key, SecretStr):
            return key.get_secret_value()
        return str(key or "")

    def _get_base_url(self) -> str:
        mode = getattr(self.settings, "mayar_mode", "sandbox")
        if mode == "production":
            return MAYAR_PROD_BASE_URL
        return MAYAR_SANDBOX_BASE_URL

    def create_payment(
        self,
        order: OrderSnapshot,
        customer_phone: str,
        override_redirect_url: str | None = None,
    ) -> PaymentResult:
        if not self.is_enabled():
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.MAYAR,
                order_id=order.order_id,
                payment_reference=f"INV-MAYAR-{order.order_id}",
                amount_idr=order.price_idr,
                error_message="Mayar payment adapter dinonaktifkan oleh konfigurasi.",
            )

        # 1. Idempotency: reuse existing valid payment URL
        existing_url = getattr(order, "payment_url", None)
        if existing_url and isinstance(existing_url, str) and existing_url.startswith("https://"):
            logger.info("Reusing existing Mayar payment URL for order %s: %s", order.order_id, existing_url)
            return PaymentResult(
                success=True,
                payment_method=PaymentMethod.MAYAR,
                order_id=order.order_id,
                payment_reference=getattr(order, "payment_reference", None) or f"INV-MAYAR-{order.order_id}",
                amount_idr=order.price_idr,
                payment_url=existing_url,
                instructions=[
                    "Buka tautan Mayar Checkout untuk menyelesaikan pembayaran.",
                    f"Nominal: Rp{order.price_idr:,}".replace(",", "."),
                    "Setelah pembayaran selesai, voucher akan dikirimkan otomatis.",
                ],
                raw_response={"idempotent_reused": True},
            )

        mode = getattr(self.settings, "mayar_mode", "sandbox")
        env = getattr(self.settings, "environment", "production")
        api_key = self._get_api_key()

        # 2. Mock mode handling
        if mode == "mock" or (not api_key and env in ("development", "test")):
            mock_ref = f"inv_mock_{order.order_id}"
            mock_url = f"https://checkout.mayar.mock/{mock_ref}"
            return PaymentResult(
                success=True,
                payment_method=PaymentMethod.MAYAR,
                order_id=order.order_id,
                payment_reference=mock_ref,
                amount_idr=order.price_idr,
                payment_url=mock_url,
                instructions=[
                    "Buka tautan Mayar Checkout untuk menyelesaikan pembayaran simulasi.",
                    f"Nominal: Rp{order.price_idr:,}".replace(",", "."),
                    "Setelah pembayaran selesai, voucher akan dikirimkan otomatis.",
                ],
                raw_response={"mock": True, "id": mock_ref, "link": mock_url},
            )

        # 3. Real HTTP Request to Mayar API
        if not api_key:
            logger.error("Mayar API Key not configured for order %s", order.order_id)
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.MAYAR,
                order_id=order.order_id,
                payment_reference=f"INV-MAYAR-{order.order_id}",
                amount_idr=order.price_idr,
                error_message="Kredensial Mayar API Key belum dikonfigurasi.",
            )

        base_url = self._get_base_url()
        endpoint = f"{base_url}/hl/v2/invoices/create"
        redirect_url = override_redirect_url or getattr(self.settings, "mayar_redirect_url", None) or "https://wifi.biconnect.id/payment-finish"

        phone_tail = customer_phone[-4:] if len(customer_phone) >= 4 else customer_phone
        desc = order.package_name or order.package_code
        payload = {
            "name": f"Pelanggan {phone_tail}",
            "email": f"{customer_phone}@wifi.biconnect.id",
            "mobile": customer_phone,
            "amount": order.price_idr,
            "description": f"Voucher Internet {order.package_code} ({order.order_id})",
            "redirectUrl": redirect_url,
            "items": [
                {
                    "description": desc,
                    "quantity": 1,
                    "rate": order.price_idr,
                }
            ],
            "extraData": {
                "order_id": order.order_id,
            },
        }

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(endpoint, json=payload, headers=headers)

                if res is None or res.status_code not in (200, 201):
                    status_code = res.status_code if res is not None else 500
                    body_text = res.text if res is not None else "No response"
                    logger.error("Mayar invoice creation failed (HTTP %s): %s", status_code, body_text)
                    return PaymentResult(
                        success=False,
                        payment_method=PaymentMethod.MAYAR,
                        order_id=order.order_id,
                        payment_reference=f"INV-MAYAR-{order.order_id}",
                        amount_idr=order.price_idr,
                        error_message=f"Mayar invoice creation failed with status {status_code}",
                        raw_response={"status_code": status_code, "body": body_text},
                    )

                data = res.json()
                data_obj = data.get("data", {}) if isinstance(data.get("data"), dict) else data
                payment_url = data_obj.get("link") or data_obj.get("url") or data_obj.get("paymentUrl")
                invoice_id = data_obj.get("id") or f"INV-MAYAR-{order.order_id}"

                if not payment_url:
                    logger.error("Mayar returned success but link missing: %s", data)
                    return PaymentResult(
                        success=False,
                        payment_method=PaymentMethod.MAYAR,
                        order_id=order.order_id,
                        payment_reference=invoice_id,
                        amount_idr=order.price_idr,
                        error_message="Mayar tidak mengembalikan tautan pembayaran yang valid",
                        raw_response=data,
                    )

                if payment_url.startswith("//"):
                    payment_url = "https:" + payment_url
                elif not payment_url.startswith("http://") and not payment_url.startswith("https://"):
                    payment_url = "https://" + payment_url

                return PaymentResult(
                    success=True,
                    payment_method=PaymentMethod.MAYAR,
                    order_id=order.order_id,
                    payment_reference=invoice_id,
                    amount_idr=order.price_idr,
                    payment_url=payment_url,
                    instructions=[
                        "Buka tautan Mayar Checkout untuk menyelesaikan pembayaran.",
                        f"Nominal: Rp{order.price_idr:,}".replace(",", "."),
                        "Setelah pembayaran selesai, voucher akan dikirimkan otomatis.",
                    ],
                    raw_response=data,
                )

        except Exception as exc:
            logger.exception("Mayar connection exception for order %s: %s", order.order_id, exc)
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.MAYAR,
                order_id=order.order_id,
                payment_reference=f"INV-MAYAR-{order.order_id}",
                amount_idr=order.price_idr,
                error_message=f"Koneksi ke Mayar gagal: {exc}",
            )

    def check_status(self, order: OrderSnapshot, payment_reference: str) -> PaymentStatusResult:
        mode = getattr(self.settings, "mayar_mode", "sandbox")
        env = getattr(self.settings, "environment", "production")
        api_key = self._get_api_key()

        if mode == "mock" or (not api_key and env in ("development", "test")):
            return PaymentStatusResult(
                order_id=order.order_id,
                payment_reference=payment_reference,
                status=order.payment_status,
                is_paid=order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID),
                amount_idr=order.price_idr,
                channel="MAYAR_MOCK",
                raw_data={"mock": True},
            )

        base_url = self._get_base_url()
        endpoint = f"{base_url}/hl/v2/invoices/{payment_reference}"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.get(endpoint, headers=headers)
                if res.status_code != 200:
                    return PaymentStatusResult(
                        order_id=order.order_id,
                        payment_reference=payment_reference,
                        status=PaymentStatus.UNPAID,
                        is_paid=False,
                        amount_idr=order.price_idr,
                        raw_data={"error": res.text, "status_code": res.status_code},
                    )
                data = res.json().get("data", {})
                status_str = (data.get("status") or "").upper()
                is_paid = status_str in ("PAID", "SETTLED", "SUCCESS")
                return PaymentStatusResult(
                    order_id=order.order_id,
                    payment_reference=payment_reference,
                    status=PaymentStatus.PAID if is_paid else PaymentStatus.UNPAID,
                    is_paid=is_paid,
                    amount_idr=order.price_idr,
                    paid_at=datetime.now(timezone.utc) if is_paid else None,
                    channel="MAYAR",
                    raw_data=data,
                )
        except Exception as exc:
            logger.warning("Error checking Mayar invoice status %s: %s", payment_reference, exc)
            return PaymentStatusResult(
                order_id=order.order_id,
                payment_reference=payment_reference,
                status=PaymentStatus.UNPAID,
                is_paid=False,
                amount_idr=order.price_idr,
                raw_data={"exception": str(exc)},
            )

    def verify_settlement(
        self,
        payment_reference: str,
        expected_amount: int,
        expected_currency: str = "IDR",
        expected_merchant_id: str | None = None,
    ) -> SettlementVerificationResult:
        """Independently verify payment settlement via official Mayar API using server credentials.

        Queries GET /hl/v2/invoices/{id} (or fallback /hl/v2/transactions/{id}) to confirm:
        - Invoice status is strictly 'paid'
        - Amount exactly matches expected_amount
        - Currency exactly matches expected_currency (IDR)
        - Merchant ID matches expected_merchant_id (if configured)

        Fails closed on timeouts, HTTP errors, or non-paid status.
        """
        mode = getattr(self.settings, "mayar_mode", "sandbox")
        env = getattr(self.settings, "environment", "production")
        api_key = self._get_api_key()

        # Handle Mock mode
        if mode == "mock" or (not api_key and env in ("development", "test")):
            if payment_reference.startswith("inv_mock_fail_timeout"):
                return SettlementVerificationResult(
                    verified=False,
                    status="TIMEOUT",
                    error_message="Mock Mayar inquiry timed out",
                    raw_data={"mock": True},
                )
            if payment_reference.startswith("inv_mock_fail_500"):
                return SettlementVerificationResult(
                    verified=False,
                    status="ERROR",
                    error_message="Mock Mayar returned HTTP 500",
                    raw_data={"mock": True, "status_code": 500},
                )
            if payment_reference.startswith("inv_mock_not_found"):
                return SettlementVerificationResult(
                    verified=False,
                    status="NOT_FOUND",
                    error_message="Mock invoice not found",
                    raw_data={"mock": True, "status_code": 404},
                )
            if payment_reference.startswith("inv_mock_unpaid"):
                return SettlementVerificationResult(
                    verified=False,
                    status="UNPAID",
                    amount=expected_amount,
                    currency=expected_currency,
                    raw_data={"mock": True, "status": "unpaid"},
                )
            if payment_reference.startswith("inv_mock_mismatch_amount"):
                return SettlementVerificationResult(
                    verified=False,
                    status="MISMATCH",
                    amount=expected_amount + 5000,
                    error_message=f"Amount mismatch: expected {expected_amount}, got {expected_amount + 5000}",
                    raw_data={"mock": True, "amount": expected_amount + 5000},
                )
            if payment_reference.startswith("inv_mock_mismatch_currency"):
                return SettlementVerificationResult(
                    verified=False,
                    status="MISMATCH",
                    currency="USD",
                    error_message="Currency mismatch: expected IDR, got USD",
                    raw_data={"mock": True, "currency": "USD"},
                )
            if payment_reference.startswith("inv_mock_mismatch_merchant"):
                return SettlementVerificationResult(
                    verified=False,
                    status="MISMATCH",
                    merchant_id="usr_wrong_merchant",
                    error_message=f"Merchant ID mismatch: expected {expected_merchant_id}, got usr_wrong_merchant",
                    raw_data={"mock": True, "merchantId": "usr_wrong_merchant"},
                )
            return SettlementVerificationResult(
                verified=True,
                status="PAID",
                amount=expected_amount,
                currency=expected_currency,
                merchant_id=expected_merchant_id,
                raw_data={"mock": True, "status": "paid"},
            )

        if not api_key:
            logger.error("Cannot verify settlement: Mayar API key is not configured")
            return SettlementVerificationResult(
                verified=False,
                status="ERROR",
                error_message="Mayar API key not configured",
            )

        base_url = self._get_base_url()
        endpoint = f"{base_url}/hl/v2/invoices/{payment_reference}"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                res = client.get(endpoint, headers=headers)
                if res.status_code == 404:
                    # Also try transaction detail endpoint if payment_reference is a transaction ID
                    txn_endpoint = f"{base_url}/hl/v2/transactions/{payment_reference}"
                    res_txn = client.get(txn_endpoint, headers=headers)
                    if res_txn.status_code == 200:
                        res = res_txn
                    elif res_txn.status_code == 404:
                        logger.warning("Mayar invoice/transaction %s not found (HTTP 404)", payment_reference)
                        return SettlementVerificationResult(
                            verified=False,
                            status="NOT_FOUND",
                            error_message=f"Invoice/transaction {payment_reference} not found",
                            raw_data={"status_code": 404},
                        )

                if res.status_code >= 500:
                    logger.error("Mayar server error during settlement inquiry: HTTP %s", res.status_code)
                    return SettlementVerificationResult(
                        verified=False,
                        status="ERROR",
                        error_message=f"Mayar server returned HTTP {res.status_code}",
                        raw_data={"status_code": res.status_code, "body": res.text},
                    )

                if res.status_code != 200:
                    logger.error("Mayar settlement inquiry returned unexpected HTTP %s: %s", res.status_code, res.text)
                    return SettlementVerificationResult(
                        verified=False,
                        status="ERROR",
                        error_message=f"Mayar returned HTTP {res.status_code}",
                        raw_data={"status_code": res.status_code, "body": res.text},
                    )

                body = res.json()
                data = body.get("data", {}) if isinstance(body.get("data"), dict) else body

                # Status validation
                raw_status = data.get("status")
                status_str = str(raw_status).upper() if raw_status is not None else ""
                if status_str not in ("PAID", "SETTLED", "SUCCESS"):
                    logger.warning("Mayar invoice %s is not paid (status=%s)", payment_reference, status_str)
                    return SettlementVerificationResult(
                        verified=False,
                        status=status_str or "UNPAID",
                        raw_data=data,
                    )

                # Amount validation
                raw_amt = data.get("amount")
                if raw_amt is not None:
                    try:
                        parsed_amt = int(raw_amt)
                        if parsed_amt != expected_amount:
                            logger.critical(
                                "SECURITY ALERT: Settlement amount mismatch for %s: expected %s, got %s",
                                payment_reference,
                                expected_amount,
                                parsed_amt,
                            )
                            return SettlementVerificationResult(
                                verified=False,
                                status="MISMATCH",
                                amount=parsed_amt,
                                error_message=f"Amount mismatch: expected {expected_amount}, got {parsed_amt}",
                                raw_data=data,
                            )
                    except (ValueError, TypeError):
                        return SettlementVerificationResult(
                            verified=False,
                            status="MISMATCH",
                            error_message=f"Invalid amount representation from Mayar: {raw_amt}",
                            raw_data=data,
                        )

                # Currency validation
                currency = (data.get("currency") or "IDR").strip().upper()
                if currency != expected_currency.upper():
                    logger.critical(
                        "SECURITY ALERT: Settlement currency mismatch for %s: expected %s, got %s",
                        payment_reference,
                        expected_currency,
                        currency,
                    )
                    return SettlementVerificationResult(
                        verified=False,
                        status="MISMATCH",
                        currency=currency,
                        error_message=f"Currency mismatch: expected {expected_currency}, got {currency}",
                        raw_data=data,
                    )

                # Merchant ID / account validation
                merchant_id = data.get("userId") or data.get("merchantId") or (data.get("user") or {}).get("id")
                if expected_merchant_id and merchant_id:
                    if str(merchant_id).strip() != str(expected_merchant_id).strip():
                        logger.critical(
                            "SECURITY ALERT: Merchant ID mismatch for %s: expected %s, got %s",
                            payment_reference,
                            expected_merchant_id,
                            merchant_id,
                        )
                        return SettlementVerificationResult(
                            verified=False,
                            status="MISMATCH",
                            merchant_id=str(merchant_id),
                            error_message=f"Merchant ID mismatch: expected {expected_merchant_id}, got {merchant_id}",
                            raw_data=data,
                        )

                return SettlementVerificationResult(
                    verified=True,
                    status="PAID",
                    amount=expected_amount,
                    currency=currency,
                    merchant_id=str(merchant_id) if merchant_id else None,
                    raw_data=data,
                )

        except httpx.TimeoutException as exc:
            logger.warning("Mayar settlement inquiry timed out for %s: %s", payment_reference, exc)
            return SettlementVerificationResult(
                verified=False,
                status="TIMEOUT",
                error_message=f"Mayar connection timeout: {exc}",
            )
        except Exception as exc:
            logger.exception("Mayar settlement inquiry error for %s: %s", payment_reference, exc)
            return SettlementVerificationResult(
                verified=False,
                status="ERROR",
                error_message=f"Mayar connection error: {exc}",
            )

    def verify_notification(self, raw_body: bytes, headers: dict[str, str], target_path: str) -> bool:
        expected_token = getattr(self.settings, "mayar_webhook_token", None)
        if isinstance(expected_token, SecretStr):
            expected_val = expected_token.get_secret_value()
        else:
            expected_val = str(expected_token or "")

        env = getattr(self.settings, "environment", "production")
        mock = getattr(self.settings, "mayar_mode", "sandbox") == "mock"
        if not expected_val:
            if env in ("development", "test") and mock:
                return True
            return False

        header_token = headers.get("x-mayar-token") or headers.get("authorization", "").replace("Bearer ", "")
        if not header_token:
            return False

        return hmac.compare_digest(header_token.strip(), expected_val.strip())
