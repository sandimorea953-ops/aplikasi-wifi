"""Mayar Payment Gateway Adapter for BiConnect.

Supports:
- Hosted invoice creation with QRIS and multi-channel payment
- Canonical token verification
- Dynamic mock mode for development, testing, and sandbox
- Full compliance with BasePaymentAdapter interface
- Idempotent payment URL reuse
"""
from __future__ import annotations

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
        endpoints = [
            f"{base_url}/hl/v2/invoice/create",
            f"{base_url}/hl/v2/invoices/create",
        ]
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
                    "name": desc,
                    "quantity": 1,
                    "rate": order.price_idr,
                    "price": order.price_idr,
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
                res = None
                for ep in endpoints:
                    res = client.post(ep, json=payload, headers=headers)
                    if res.status_code != 404:
                        break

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
        endpoint = f"{base_url}/hl/v2/invoice/{payment_reference}"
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
