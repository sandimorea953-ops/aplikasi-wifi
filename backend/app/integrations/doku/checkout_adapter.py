"""DOKU Checkout Non-SNAP Payment Adapter.

Supports:
- Hosted Checkout & Direct QRIS
- Minimum amount: Rp1 (fully supports 2GB package @ Rp6.000)
- Canonical HMAC-SHA256 signature verification
- Real HTTP invocation to DOKU Checkout API (/checkout/v1/payment)
- Idempotent payment URL caching and strict non-fabrication guarantee
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import logging
import uuid
import httpx
from pydantic import SecretStr

from app.domain.order_snapshot import OrderSnapshot, PaymentStatus
from app.integrations.doku.base import BasePaymentAdapter, PaymentMethod, PaymentResult, PaymentStatusResult
from app.integrations.doku.checkout import (
    PAYMENT_PATH,
    SANDBOX_URL,
    checkout_signature,
    verify_checkout_notification,
)

logger = logging.getLogger("biconnect.doku.checkout_adapter")


class CheckoutPaymentAdapter(BasePaymentAdapter):
    method = PaymentMethod.QRIS
    name = "DOKU Checkout"
    min_amount = 1

    def __init__(self, settings):
        self.settings = settings

    def is_enabled(self) -> bool:
        return bool(
            getattr(self.settings, "doku_checkout_enabled", True)
            and (
                self.settings.doku_mode == "sandbox"
                or getattr(self.settings, "doku_production_enabled", False)
            )
        )

    def create_payment(
        self,
        order: OrderSnapshot,
        customer_phone: str,
        override_notification_url: str | None = None,
    ) -> PaymentResult:
        cfg = self.settings
        invoice = f"INV-{order.order_id}"
        req_id = f"REQ-{uuid.uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if not self.is_enabled():
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="DOKU Checkout dinonaktifkan oleh konfigurasi.",
            )

        # 1. Idempotency: If this order already has an official payment_url, reuse it!
        existing_url = getattr(order, "payment_url", None)
        if existing_url and isinstance(existing_url, str) and existing_url.startswith("https://"):
            logger.info(f"Reusing existing DOKU checkout URL for {order.order_id}: {existing_url}")
            return PaymentResult(
                success=True,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=getattr(order, "payment_reference", None) or invoice,
                amount_idr=order.price_idr,
                payment_url=existing_url,
                expired_at_iso=getattr(order, "payment_expired_at", None),
                instructions=[
                    "Buka tautan DOKU Checkout untuk menyelesaikan pembayaran.",
                    f"Nominal pembayaran: Rp{order.price_idr:,}".replace(",", "."),
                    "Setelah membayar, tekan 'Cek Status Bayar' untuk menerima voucher.",
                ],
                raw_response={"idempotent_reused": True, "invoice": invoice},
            )

        # 2. Check credentials
        client_id = cfg.doku_checkout_client_id.get_secret_value() if cfg.doku_checkout_client_id else ""
        secret = cfg.doku_checkout_secret_key.get_secret_value() if cfg.doku_checkout_secret_key else ""
        if not client_id or not secret:
            logger.error(f"DOKU Checkout credentials missing for order {order.order_id}")
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="Kredensial DOKU Checkout belum dikonfigurasi",
            )

        is_prod_doku = (
            getattr(cfg, "environment", "development").lower() == "production"
            and bool(getattr(cfg, "doku_production_enabled", False))
        )
        base_url = (
            getattr(cfg, "doku_production_base_url", "https://api.doku.com")
            if is_prod_doku
            else getattr(cfg, "doku_sandbox_base_url", SANDBOX_URL)
        )
        target_path = PAYMENT_PATH

        body_dict = {
            "order": {
                "amount": order.price_idr,
                "invoice_number": invoice,
            },
            "payment": {
                "payment_due_date": 60,
            },
        }

        notif_url = override_notification_url or (
            cfg.doku_notification_url.get_secret_value()
            if hasattr(cfg.doku_notification_url, "get_secret_value")
            else cfg.doku_notification_url
        )
        if notif_url:
            body_dict["additional_info"] = {
                "override_notification_url": notif_url
            }

        body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
        sec_obj = SecretStr(secret)
        signature = checkout_signature(
            client_id=client_id,
            request_id=req_id,
            timestamp=now_iso,
            request_target=target_path,
            body=body_bytes,
            secret=sec_obj,
        )

        headers = {
            "Content-Type": "application/json",
            "Client-Id": client_id,
            "Request-Id": req_id,
            "Request-Timestamp": now_iso,
            "Signature": signature,
        }

        url = f"{base_url}{target_path}"
        logger.info(f"Calling DOKU Checkout API: POST {url} for {invoice} (Rp{order.price_idr})")

        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(url, headers=headers, content=body_bytes)
                if resp.status_code != 200:
                    logger.warning(f"DOKU Checkout HTTP {resp.status_code} for {invoice}: {resp.text[:300]}")
                    return PaymentResult(
                        success=False,
                        payment_method=PaymentMethod.QRIS,
                        order_id=order.order_id,
                        payment_reference=invoice,
                        amount_idr=order.price_idr,
                        error_message=f"DOKU HTTP {resp.status_code}",
                        raw_response={"status_code": resp.status_code, "text": resp.text[:300]},
                    )
                resp_data = resp.json()
        except httpx.TimeoutException:
            logger.warning(f"DOKU Checkout API timeout for {invoice}")
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="Koneksi ke DOKU timeout",
            )
        except Exception as exc:
            logger.warning(f"DOKU Checkout API request error for {invoice}: {exc}")
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message=str(exc),
            )

        # 3. Parse response contract
        response_data = resp_data.get("response", {}) if isinstance(resp_data, dict) else {}
        if not isinstance(response_data, dict):
            response_data = {}
        response_order = response_data.get("order", {})
        if not isinstance(response_order, dict):
            response_order = {}
        response_invoice = response_order.get("invoice_number")
        try:
            raw_response_amount = response_order.get("amount")
            if isinstance(raw_response_amount, bool):
                raise InvalidOperation
            response_amount = Decimal(str(raw_response_amount))
            if not response_amount.is_finite() or response_amount != response_amount.to_integral_value():
                raise InvalidOperation
        except (InvalidOperation, TypeError, ValueError):
            response_amount = None
        if response_invoice != invoice or response_amount != Decimal(order.price_idr):
            logger.error("DOKU Checkout response order mismatch for %s", invoice)
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="DOKU response order atau nominal tidak cocok",
                raw_response={"order": response_order},
            )

        payment_info = response_data.get("payment", {})
        if not isinstance(payment_info, dict):
            payment_info = {}
        payment_url = payment_info.get("url")
        expired_datetime = payment_info.get("expired_datetime")

        # 4. Strict check: Never fabricate URL if DOKU did not return valid HTTPS URL
        if not payment_url or not isinstance(payment_url, str) or not payment_url.startswith("https://"):
            logger.error("DOKU response missing valid payment.url for %s", invoice)
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="DOKU response tidak mengandung payment.url resmi",
                raw_response={"order": response_order, "payment": payment_info},
            )

        if not isinstance(expired_datetime, str) or not expired_datetime.strip():
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="DOKU response tidak mengandung waktu kedaluwarsa pembayaran",
                raw_response={"order": response_order, "payment": payment_info},
            )
        try:
            expiry = datetime.fromisoformat(expired_datetime.replace("Z", "+00:00"))
            if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
                raise ValueError("DOKU checkout expiry is invalid or elapsed")
        except ValueError:
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.QRIS,
                order_id=order.order_id,
                payment_reference=invoice,
                amount_idr=order.price_idr,
                error_message="DOKU response memiliki waktu kedaluwarsa yang tidak valid",
                raw_response={"order": response_order, "payment": payment_info},
            )

        instructions = [
            "Buka tautan pembayaran resmi DOKU Checkout.",
            "Pilih metode pembayaran (QRIS, VA Bank, atau E-Wallet).",
            f"Nominal pembayaran: Rp{order.price_idr:,}".replace(",", "."),
            "Setelah membayar, tekan 'Cek Status Bayar' di WhatsApp untuk menerima voucher.",
        ]

        return PaymentResult(
            success=True,
            payment_method=PaymentMethod.QRIS,
            order_id=order.order_id,
            payment_reference=invoice,
            amount_idr=order.price_idr,
            payment_url=payment_url,
            expired_at_iso=expired_datetime,
            instructions=instructions,
            raw_response=resp_data,
        )

    def check_status(self, order: OrderSnapshot, payment_reference: str) -> PaymentStatusResult:
        return PaymentStatusResult(
            order_id=order.order_id,
            payment_reference=payment_reference,
            status=order.payment_status,
            is_paid=(order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID)),
            amount_idr=order.price_idr,
            channel="QRIS",
        )

    def verify_notification(self, raw_body: bytes, headers: dict[str, str], target_path: str) -> bool:
        cfg = self.settings
        client_id = cfg.doku_checkout_client_id
        secret = cfg.doku_checkout_secret_key
        if not client_id or not secret:
            logger.warning("Checkout credentials not configured for notification verification")
            return False
        return verify_checkout_notification(
            body=raw_body,
            headers=headers,
            target=target_path,
            expected_client_id=client_id,
            secret=secret,
        )
