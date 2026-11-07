"""DOKU Checkout and QRIS Non-SNAP Payment Adapter.

Supports:
- Hosted Checkout & Direct QRIS simulation
- Minimum amount: Rp1 (fully supports 2GB package @ Rp6.000)
- Canonical HMAC-SHA256 signature verification
"""
from datetime import datetime, timezone
import json
import logging
import uuid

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
    name = "QRIS (DOKU Checkout)"
    min_amount = 1

    def __init__(self, settings):
        self.settings = settings

    def is_enabled(self) -> bool:
        # Enabled by default in Sandbox mode for BiConnect
        return bool(self.settings.doku_mode == "sandbox")

    def create_payment(self, order: OrderSnapshot, customer_phone: str) -> PaymentResult:
        cfg = self.settings
        invoice = f"INV-{order.order_id}"
        req_id = f"REQ-{uuid.uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        # Build sandbox simulation checkout URL
        payment_url = f"{SANDBOX_URL}/checkout/v1/payment/simulate?invoice={invoice}&amount={order.price_idr}"

        instructions = [
            "Pindai kode QRIS menggunakan aplikasi e-wallet (GoPay, OVO, Dana, LinkAja, ShopeePay) atau Mobile Banking.",
            "Pastikan nama merchant tertera: *BiConnect Hotspot*.",
            f"Nominal pembayaran harus tepat: *Rp{order.price_idr:,}*.".replace(",", "."),
            "Setelah pembayaran berhasil, voucher akan otomatis diterbitkan ke WhatsApp Anda.",
        ]

        return PaymentResult(
            success=True,
            payment_method=PaymentMethod.QRIS,
            order_id=order.order_id,
            payment_reference=invoice,
            amount_idr=order.price_idr,
            payment_url=payment_url,
            instructions=instructions,
            raw_response={
                "invoice": invoice,
                "request_id": req_id,
                "timestamp": now_iso,
                "mode": "SANDBOX",
            },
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
