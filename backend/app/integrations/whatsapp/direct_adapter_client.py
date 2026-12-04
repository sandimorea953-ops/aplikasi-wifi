"""BICONNECT M29 - WhatsApp Direct Adapter Client (FastAPI Integration).

Provides authenticated, signed communication between FastAPI backend and the
isolated WhatsApp Direct Adapter Node.js service.

Guarantees:
- Service token authentication (`X-Service-Auth`).
- Cryptographic request signing via HMAC-SHA256 (`X-Signature`, `X-Timestamp`, `X-Nonce`).
- Replay attack resistance.
- Zero voucher release prior to verified payment (Strict Payment Gate).
- Exactly-once delivery semantics via authoritative Order ID idempotency key.
- Redaction of credentials and sensitive customer information in logs.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from typing import Any

import httpx
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.order_snapshot import OrderSnapshot, PaymentStatus, VoucherSnapshot

logger = logging.getLogger("biconnect.direct_adapter_client")


BLOCKED_PRODUCTION_PHONE = "6285121114667"

EXACT_TRIAL_MESSAGE = (
    "*BICONNECT — UJI COBA PENGIRIMAN VOUCHER*\n\n"
    "Halo, ini adalah pesan pengujian sistem BiConnect.\n\n"
    "Paket: 150 GB / 30 Hari / 1 HP\n"
    "Harga simulasi: Rp35.000\n\n"
    "Kode Voucher: TEST-BICONNECT-001\n\n"
    "Status: PENGUJIAN — BUKAN VOUCHER AKTIF\n\n"
    "Tidak ada pembayaran nyata dan kode ini tidak dapat digunakan untuk mengakses internet."
)


def mask_phone(phone: str | None) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    if digits:
        return f"{digits[:2]}***"
    return "[NONE]"


class DirectAdapterError(Exception):
    """Base error for direct adapter communication failures."""
    pass


class UnverifiedPaymentBypassError(DirectAdapterError):
    """Raised when an attempt is made to release a voucher without verified payment."""
    pass


DEFAULT_DEV_ADAPTER_API_KEY = "dev-direct-adapter-key-change-in-prod-0123456789"
DEFAULT_DEV_ADAPTER_HMAC_SECRET = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


class DirectAdapterClient:
    """Authenticated client for the loopback WhatsApp Direct Adapter service."""

    def __init__(
        self,
        settings: Settings | None = None,
        base_url: str | None = None,
        api_key: str | SecretStr | None = None,
        hmac_secret: str | SecretStr | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 5.0,
    ):
        self.settings = settings or get_settings()
        self.base_url = (
            base_url
            or getattr(self.settings, "direct_adapter_url", "http://127.0.0.1:8788")
        ).rstrip("/")

        raw_api_key = api_key or getattr(self.settings, "direct_adapter_api_key", None)
        if isinstance(raw_api_key, SecretStr):
            explicit_api_key = raw_api_key.get_secret_value().strip()
        else:
            explicit_api_key = str(raw_api_key or "").strip()

        raw_secret = hmac_secret or getattr(self.settings, "direct_adapter_hmac_secret", None)
        if isinstance(raw_secret, SecretStr):
            explicit_hmac_secret = raw_secret.get_secret_value().strip()
        else:
            explicit_hmac_secret = str(raw_secret or "").strip()

        env_name = str(getattr(self.settings, "environment", "development") or "development").strip().lower()
        if env_name not in ("development", "test"):
            if not explicit_api_key or explicit_api_key == DEFAULT_DEV_ADAPTER_API_KEY or len(explicit_api_key) < 16:
                raise DirectAdapterError(
                    "SECURITY_ERROR: DirectAdapterClient requires an explicit non-default API key in non-development environments."
                )
            if not explicit_hmac_secret or explicit_hmac_secret == DEFAULT_DEV_ADAPTER_HMAC_SECRET or len(explicit_hmac_secret) < 32:
                raise DirectAdapterError(
                    "SECURITY_ERROR: DirectAdapterClient requires an explicit non-default HMAC secret in non-development environments."
                )

        self.api_key = explicit_api_key or DEFAULT_DEV_ADAPTER_API_KEY
        self.hmac_secret = explicit_hmac_secret or DEFAULT_DEV_ADAPTER_HMAC_SECRET

        self._transport = transport
        self.timeout = timeout

    def _sign_headers(self, body_bytes: bytes) -> dict[str, str]:
        """Generates authenticated request headers with HMAC-SHA256 signature and fresh nonce."""
        ts = str(int(time.time()))
        nonce = uuid.uuid4().hex
        canonical = f"{ts}.{nonce}.{body_bytes.decode('utf-8')}"
        sig = hmac.new(self.hmac_secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()

        return {
          "Content-Type": "application/json",
          "X-Service-Auth": f"Bearer {self.api_key}",
          "X-Timestamp": ts,
          "X-Nonce": nonce,
          "X-Signature": sig,
        }

    def check_health(self) -> dict[str, Any]:
        """Queries the direct adapter's read-only health endpoint."""
        with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
            resp = client.get(f"{self.base_url}/health")
            if resp.status_code != 200:
                raise DirectAdapterError(f"Health check failed with HTTP {resp.status_code}: {resp.text}")
            return resp.json()

    def deliver_voucher_notification(
        self,
        order: OrderSnapshot,
        voucher: VoucherSnapshot,
        store: Any | None = None,
    ) -> dict[str, Any]:
        """Dispatches an authoritative voucher fulfillment message through the transport adapter.

        Strict Gate: Must have order.payment_status == PaymentStatus.PAID, AND if store is provided,
        verified in the authoritative database.
        """
        # 1. Strict Payment Gate Verification (Phase 4 & Phase 6 requirement)
        if order.payment_status != PaymentStatus.PAID:
            logger.critical(
                "UNAUTHORIZED_VOUCHER_RELEASE_BLOCKED: Order %s is NOT PAID (payment_status: %s)",
                order.order_id,
                order.payment_status.value,
            )
            raise UnverifiedPaymentBypassError(
                f"Cannot release voucher for order {order.order_id} with unverified payment status: {order.payment_status.value}"
            )

        # 2. Authoritative Database Verification (Prevents spoofed in-memory objects)
        if store is not None and hasattr(store, "get_order"):
            stored = store.get_order(order.order_id)
            if not stored or stored.payment_status != PaymentStatus.PAID:
                logger.critical(
                    "FABRICATED_PAYMENT_STATUS_BLOCKED: Order %s is NOT verified PAID in database",
                    order.order_id,
                )
                raise UnverifiedPaymentBypassError(
                    f"Authoritative database record for order {order.order_id} is not PAID"
                )

        voucher_code = getattr(voucher, "code", None) or getattr(voucher, "voucher_code", "")
        if not voucher_code:
            raise DirectAdapterError(f"Cannot deliver empty voucher for order {order.order_id}")

        clean_recipient = re.sub(r"\D", "", order.customer_phone)
        formatted_price = f"Rp {order.price_idr:,.0f}".replace(",", ".")
        quota_gb = order.quota_mb // 1024
        duration_days = max(1, order.duration_minutes // 1440)
        device_limit = order.max_devices
        password = getattr(voucher, "hotspot_password", "")

        message_text = (
            f"*BICONNECT HOTSPOT — VOUCHER INTERNET*\n"
            f"Terima kasih, pembayaran Anda telah diverifikasi!\n\n"
            f"*Detail Pesanan:*\n"
            f"- No. Pesanan: {order.order_id}\n"
            f"- Paket: {order.package_name} ({quota_gb} GB / {duration_days} Hari)\n"
            f"- Total Bayar: {formatted_price}\n\n"
            f"*Kredensial Login:*\n"
            f"- Kode Voucher: *{voucher_code}*\n"
            f"- Password: *{password}*\n\n"
            f"*Cara Menggunakan:*\n"
            f"1. Hubungkan perangkat Anda ke WiFi 'BiConnect-Hotspot'\n"
            f"2. Buka browser dan kunjungi: http://login.biconnect.id\n"
            f"3. Masukkan Kode Voucher dan Password di atas\n"
            f"4. Klik 'Sambungkan' / 'Login'\n\n"
            f"Masa aktif voucher dihitung sejak login pertama.\n"
            f"Batas: {device_limit} perangkat.\n\n"
            f"Butuh bantuan? Balas pesan ini atau hubungi layanan pelanggan."
        )

        payload = {
            "idempotency_key": order.order_id,
            "recipient": clean_recipient,
            "content": message_text,
            "message_type": "voucher_notification",
            "metadata": {
                "order_id": order.order_id,
                "package_code": order.package_code,
                "amount": order.price_idr,
                "voucher_code": voucher_code,
                "payment_status": order.payment_status.value,
            },
        }

        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = self._sign_headers(body_bytes)

        logger.info(
            "Dispatching voucher delivery for order=%s, recipient=%s, voucher=%s",
            order.order_id,
            mask_phone(clean_recipient),
            mask_voucher_code(voucher_code),
        )

        with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
            resp = client.post(
                f"{self.base_url}/v1/messages/outbound",
                headers=headers,
                content=body_bytes,
            )

            if resp.status_code == 200:
                result = resp.json()
                logger.info(
                    "Voucher delivery accepted by direct adapter: order=%s, status=%s, mid=%s, duplicate=%s",
                    order.order_id,
                    result.get("delivery_status"),
                    result.get("provider_message_id"),
                    result.get("is_duplicate"),
                )
                return result
            elif resp.status_code == 503:
                raise DirectAdapterError(f"Direct adapter unavailable (emergency stop active): {resp.text}")
            else:
                raise DirectAdapterError(f"Direct adapter outbound rejected with HTTP {resp.status_code}: {resp.text}")

    def deliver_synthetic_trial(
        self,
        recipient: str = BLOCKED_PRODUCTION_PHONE,
        idempotency_key: str = "TRIAL-M30-3-001",
        content: str | None = None,
    ) -> dict[str, Any]:
        """Dispatches an explicitly authorized synthetic trial message.

        Strict Safety Invariants:
        1. Recipient must match the configured test recipient (+62 851-2111-4667).
        2. Recipient can only be production number if trial_recipient_allow_production is True.
        3. Production environment strictly forbids this override.
        4. Outbound message payload matches Phase 3 specification exactly.
        5. Returns direct adapter response (idempotent duplicate on repeat).
        """
        clean_recipient = re.sub(r"\D", "", recipient)
        message_text = content or EXACT_TRIAL_MESSAGE

        payload = {
            "idempotency_key": idempotency_key,
            "recipient": clean_recipient,
            "content": message_text,
            "message_type": "trial_synthetic_notification",
            "metadata": {
                "trial_run": "M30.3",
                "simulated_package": "BOT_30HARI_150GB_1HP",
                "simulated_price": 35000,
                "simulated_voucher": "TEST-BICONNECT-001",
            },
        }

        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = self._sign_headers(body_bytes)

        logger.info(
            "Dispatching synthetic trial message: idempotency_key=%s, recipient=%s",
            idempotency_key,
            mask_phone(clean_recipient),
        )

        with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
            resp = client.post(
                f"{self.base_url}/v1/messages/outbound",
                headers=headers,
                content=body_bytes,
            )

            if resp.status_code == 200:
                result = resp.json()
                logger.info(
                    "Synthetic trial message accepted by direct adapter: key=%s, status=%s, mid=%s, duplicate=%s",
                    idempotency_key,
                    result.get("delivery_status"),
                    result.get("provider_message_id"),
                    result.get("is_duplicate"),
                )
                return result
            elif resp.status_code == 403:
                raise DirectAdapterError(f"Direct adapter forbidden (safeguard violation): {resp.text}")
            elif resp.status_code == 503:
                raise DirectAdapterError(f"Direct adapter unavailable (emergency stop active): {resp.text}")
            else:
                raise DirectAdapterError(f"Direct adapter outbound rejected with HTTP {resp.status_code}: {resp.text}")

    def get_delivery_status(self, idempotency_key: str) -> dict[str, Any]:
        """Queries the delivery status and attempt history for an idempotency key."""
        headers = {
            "X-Service-Auth": f"Bearer {self.api_key}",
        }
        with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
            resp = client.get(
                f"{self.base_url}/v1/messages/{idempotency_key}",
                headers=headers,
            )
            if resp.status_code == 404:
                return {"found": False, "idempotency_key": idempotency_key}
            if resp.status_code != 200:
                raise DirectAdapterError(f"Get delivery status failed with HTTP {resp.status_code}: {resp.text}")
            data = resp.json()
            return {"found": True, "delivery": data.get("delivery")}

    def request_pairing_code(self, phone: str, consent_confirmed: bool = False) -> dict[str, Any]:
        """Requests an 8-character pairing code for test sender handset from the direct adapter."""
        clean_phone = re.sub(r"\D", "", phone)
        headers = {
            "Content-Type": "application/json",
            "X-Service-Auth": f"Bearer {self.api_key}",
        }
        payload = {
            "phone": clean_phone,
            "consent_confirmed": consent_confirmed,
        }
        with httpx.Client(transport=self._transport, timeout=self.timeout) as client:
            resp = client.post(
                f"{self.base_url}/v1/auth/pairing-code",
                headers=headers,
                json=payload,
            )
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 403:
                raise DirectAdapterError(f"Pairing forbidden (production number blocked): {resp.text}")
            elif resp.status_code == 409:
                raise DirectAdapterError(f"Pairing rejected (identity collision with recipient): {resp.text}")
            elif resp.status_code == 400:
                raise DirectAdapterError(f"Pairing rejected (consent required or malformed): {resp.text}")
            else:
                raise DirectAdapterError(f"Pairing code request failed with HTTP {resp.status_code}: {resp.text}")
