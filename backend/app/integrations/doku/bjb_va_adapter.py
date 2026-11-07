"""Bank BJB Virtual Account SNAP Payment Adapter.

Enforces:
- Minimum transaction: Rp10.000 (channel constraint)
- Automatic eligibility filtering for packages below Rp10.000 (e.g. 2GB @ Rp6.000)
- Immutable package pricing
- Bank Indonesia SNAP VA Transfer standard
"""
from datetime import datetime, timedelta, timezone
import json
import logging

from app.domain.order_snapshot import OrderSnapshot, PaymentStatus
from app.integrations.doku.base import BasePaymentAdapter, PaymentMethod, PaymentResult, PaymentStatusResult
from app.integrations.doku.snap_auth import (
    SnapB2BTokenClient,
    snap_symmetric_signature,
    verify_snap_symmetric_signature,
)

logger = logging.getLogger("biconnect.doku.bjb_va_adapter")

BJB_CHANNEL_ID = "BJB"
BJB_PARTNER_SERVICE_ID = "888"  # Default Sandbox BJB Partner Service prefix


class BjbVirtualAccountAdapter(BasePaymentAdapter):
    method = PaymentMethod.BJB_VA
    name = "BJB Virtual Account"
    min_amount = 10000  # Minimum Rp10.000

    def __init__(self, settings, token_client: SnapB2BTokenClient | None = None):
        self.settings = settings
        self.token_client = token_client or SnapB2BTokenClient(settings)

    def is_enabled(self) -> bool:
        return getattr(self.settings, "doku_bjb_va_enabled", True)

    def create_payment(self, order: OrderSnapshot, customer_phone: str) -> PaymentResult:
        if not self.is_eligible(order):
            return PaymentResult(
                success=False,
                payment_method=PaymentMethod.BJB_VA,
                order_id=order.order_id,
                payment_reference="",
                amount_idr=order.price_idr,
                error_message=(
                    f"Metode pembayaran BJB Virtual Account memerlukan transaksi minimal "
                    f"Rp{self.min_amount:,}. Silakan gunakan metode QRIS.".replace(",", ".")
                ),
            )

        clean_phone = "".join(filter(str.isdigit, customer_phone))
        cust_digits = clean_phone[-10:].zfill(10)
        va_number = f"{BJB_PARTNER_SERVICE_ID}{cust_digits}"
        exp_dt = datetime.now(timezone.utc) + timedelta(hours=24)
        exp_iso = exp_dt.strftime("%Y-%m-%dT%H:%M:%S+07:00")
        exp_display = exp_dt.strftime("%d-%m-%Y %H:%M WIB")

        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        instructions = [
            f"1. Salin nomor Virtual Account BJB: *`{va_number}`*.",
            "2. Buka aplikasi *bjb DIGI* atau ATM Bank BJB.",
            "3. Pilih menu *Bayar/Beli* -> *Virtual Account*.",
            f"4. Masukkan nomor VA *`{va_number}`*.",
            f"5. Pastikan nama penerima *BiConnect Hotspot* dan nominal pas *{price_str}*.",
            "6. Masukkan PIN dan selesaikan pembayaran.",
            "7. Tekan tombol *Cek Status Bayar* setelah transaksi berhasil.",
        ]

        raw_snap_request = {
            "partnerServiceId": BJB_PARTNER_SERVICE_ID,
            "customerNo": cust_digits,
            "virtualAccountNo": va_number,
            "virtualAccountName": "BiConnect Hotspot",
            "trxId": order.order_id,
            "totalAmount": {
                "value": f"{order.price_idr}.00",
                "currency": "IDR",
            },
            "expiredDate": exp_iso,
            "additionalInfo": {
                "channel": BJB_CHANNEL_ID,
            },
        }

        return PaymentResult(
            success=True,
            payment_method=PaymentMethod.BJB_VA,
            order_id=order.order_id,
            payment_reference=f"VA-BJB-{order.order_id}",
            amount_idr=order.price_idr,
            va_number=va_number,
            va_bank="Bank BJB (bjb VA)",
            va_name="BiConnect Hotspot",
            expired_at_iso=exp_display,
            instructions=instructions,
            raw_response=raw_snap_request,
        )

    def check_status(self, order: OrderSnapshot, payment_reference: str) -> PaymentStatusResult:
        return PaymentStatusResult(
            order_id=order.order_id,
            payment_reference=payment_reference,
            status=order.payment_status,
            is_paid=(order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID)),
            amount_idr=order.price_idr,
            channel=BJB_CHANNEL_ID,
        )

    def verify_notification(self, raw_body: bytes, headers: dict[str, str], target_path: str) -> bool:
        cfg = self.settings
        secret = cfg.doku_snap_client_secret
        if not secret:
            logger.warning("SNAP client secret not configured for BJB VA notification verification")
            return False

        headers_lower = {k.lower(): v for k, v in headers.items()}
        signature = headers_lower.get("x-signature", "")
        timestamp = headers_lower.get("x-timestamp", "")
        if not signature or not timestamp:
            return False

        return verify_snap_symmetric_signature(
            signature_b64=signature,
            method="POST",
            path=target_path,
            body=raw_body,
            timestamp=timestamp,
            client_secret=secret,
        )
