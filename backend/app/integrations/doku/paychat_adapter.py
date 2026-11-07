"""DOKU PayChat WhatsApp Payment Adapter.

PayChat sends direct WhatsApp payment links/messages.
Optional feature: Disabled by default (doku_paychat_enabled=False).
"""
import logging

from app.domain.order_snapshot import OrderSnapshot, PaymentStatus
from app.integrations.doku.base import BasePaymentAdapter, PaymentMethod, PaymentResult, PaymentStatusResult

logger = logging.getLogger("biconnect.doku.paychat_adapter")


class PayChatPaymentAdapter(BasePaymentAdapter):
    method = PaymentMethod.PAYCHAT
    name = "DOKU PayChat (WhatsApp)"
    min_amount = 1000

    def __init__(self, settings):
        self.settings = settings

    def is_enabled(self) -> bool:
        # Strictly disabled by default per enterprise specifications
        return getattr(self.settings, "doku_paychat_enabled", False)

    def create_payment(self, order: OrderSnapshot, customer_phone: str) -> PaymentResult:
        if not self.is_enabled():
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.PAYCHAT,
                order_id=order.order_id,
                payment_reference="",
                amount_idr=order.price_idr,
                error_message="DOKU PayChat is disabled by default in BiConnect.",
            )

        paychat_ref = f"PAYCHAT-{order.order_id}"
        return PaymentResult(
            success=True,
            payment_method=PaymentMethod.PAYCHAT,
            order_id=order.order_id,
            payment_reference=paychat_ref,
            amount_idr=order.price_idr,
            instructions=[
                "Tautan pembayaran PayChat akan dikirimkan langsung ke nomor WhatsApp Anda.",
                "Selesaikan pembayaran melalui tautan resmi DOKU PayChat.",
            ],
            raw_response={"status": "INITIATED", "reference": paychat_ref},
        )

    def check_status(self, order: OrderSnapshot, payment_reference: str) -> PaymentStatusResult:
        return PaymentStatusResult(
            order_id=order.order_id,
            payment_reference=payment_reference,
            status=order.payment_status,
            is_paid=(order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID)),
            amount_idr=order.price_idr,
            channel="PAYCHAT",
        )

    def verify_notification(self, raw_body: bytes, headers: dict[str, str], target_path: str) -> bool:
        return False
