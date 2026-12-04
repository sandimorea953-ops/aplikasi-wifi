"""DOKU Payment Reconciliation Service.

Authoritatively reconciles order payment status by directly querying DOKU Check Status API
(/orders/v1/status/{invoice}) using canonical HMAC-SHA256 GET signatures.

Enforces:
1. Strict exact IDR nominal validation against order snapshot.
2. Status 'SUCCESS' verification from DOKU response.
3. Idempotent fulfillment: re-running never duplicates vouchers.
4. Mismatch isolation: amounts differing from order snapshot trigger FULFILLMENT_MISMATCH.
5. Zero write calls to Ruijie Cloud; vouchers are issued as isolated MOCK vouchers.
6. Optional automatic delivery of issued voucher to customer via WhatsApp API.CO.ID.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import re
from typing import Any
import uuid

import httpx
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.order_snapshot import (
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    validate_order_voucher_match,
)
from app.integrations.doku.checkout import (
    SANDBOX_URL,
    checkout_get_signature,
)

logger = logging.getLogger("biconnect.doku_reconciliation")


class DokuReconciliationService:
    def __init__(
        self,
        settings: Settings | None = None,
        store: CustomerDataStore | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.settings = settings or get_settings()
        self.store = store or get_customer_store()
        self._http_client = http_client

    def _get_credentials(self) -> tuple[str, SecretStr]:
        cfg = self.settings
        client_id = cfg.doku_checkout_client_id.get_secret_value() if cfg.doku_checkout_client_id else ""
        secret = cfg.doku_checkout_secret_key
        if not client_id or not secret or not secret.get_secret_value():
            raise ValueError("DOKU Checkout credentials (Client ID / Secret Key) are not configured.")
        return client_id, secret

    def query_status_api(self, invoice_number: str) -> dict[str, Any]:
        """Queries DOKU's official GET /orders/v1/status/{invoice_number} endpoint."""
        client_id, secret = self._get_credentials()
        path = f"/orders/v1/status/{invoice_number}"
        req_id = f"REQ-CHK-{uuid.uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        signature = checkout_get_signature(
            client_id=client_id,
            request_id=req_id,
            timestamp=now_iso,
            request_target=path,
            secret=secret,
        )

        headers = {
            "Client-Id": client_id,
            "Request-Id": req_id,
            "Request-Timestamp": now_iso,
            "Signature": signature,
        }

        is_prod_doku = (
            getattr(self.settings, "environment", "development").lower() == "production"
            and bool(getattr(self.settings, "doku_production_enabled", False))
        )
        base_url = (
            getattr(self.settings, "doku_production_base_url", "https://api.doku.com")
            if is_prod_doku
            else getattr(self.settings, "doku_sandbox_base_url", SANDBOX_URL)
        )
        url = f"{base_url}{path}"

        logger.info(f"Querying DOKU Check Status API for invoice {invoice_number} (Request-Id: {req_id})")

        try:
            if self._http_client:
                resp = self._http_client.get(url, headers=headers)
            else:
                with httpx.Client(timeout=15.0, http2=False, follow_redirects=False, trust_env=False) as client:
                    resp = client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning(f"DOKU Check Status API transport error for invoice {invoice_number}: {type(exc).__name__}")
            return {
                "http_status": 0,
                "error": f"NETWORK_ERROR_{type(exc).__name__}",
                "is_success": False,
            }

        if resp.status_code != 200:
            logger.warning(f"DOKU Check Status API returned HTTP {resp.status_code} for invoice {invoice_number}: {resp.text[:200]}")
            return {
                "http_status": resp.status_code,
                "error": resp.text[:500],
                "is_success": False,
            }

        try:
            data = resp.json()
            data["http_status"] = 200
            data["is_success"] = True
            return data
        except Exception as exc:
            logger.error(f"Failed to parse DOKU response JSON: {exc}")
            return {
                "http_status": 200,
                "error": "MALFORMED_JSON_RESPONSE",
                "is_success": False,
            }

    def reconcile_order(
        self,
        order_id: str,
        notify_whatsapp: bool = False,
    ) -> dict[str, Any]:
        """Reconciles an individual order against DOKU Check Status API."""
        order = self.store.get_order(order_id)
        if not order:
            logger.error(f"Cannot reconcile non-existent order: {order_id}")
            return {"success": False, "error": "ORDER_NOT_FOUND", "order_id": order_id}

        # Idempotency check: if order is already paid, do not re-process
        if order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID) and order.order_status == OrderStatus.FULFILLED:
            voucher = self.store.get_voucher_by_order_id(order_id)
            logger.info(f"Order {order_id} is already reconciled and PAID. Idempotent return.")
            return {
                "success": True,
                "reconciled": False,
                "already_paid": True,
                "order_id": order_id,
                "order": order,
                "voucher": voucher,
                "message": "Order was already marked PAID and fulfilled.",
            }

        if order.order_status in (
            OrderStatus.CANCELLED,
            OrderStatus.REFUND_REQUESTED,
            OrderStatus.REFUND_PENDING,
            OrderStatus.REFUND_PROOF_SUBMITTED,
            OrderStatus.REFUND_VERIFIED,
            OrderStatus.REFUNDED,
            OrderStatus.REFUND_FAILED,
            OrderStatus.FULFILLMENT_MISMATCH,
        ) or order.payment_status == PaymentStatus.EXPIRED:
            return {
                "success": False,
                "error": "TERMINAL_ORDER_STATE",
                "order_status": order.order_status.value,
                "order_id": order_id,
            }

        invoice = order.payment_reference or f"INV-{order_id}"
        doku_resp = self.query_status_api(invoice)

        if not doku_resp.get("is_success"):
            return {
                "success": False,
                "error": "GATEWAY_STATUS_CHECK_FAILED",
                "details": doku_resp,
                "order_id": order_id,
            }

        tx = doku_resp.get("transaction", {})
        tx_status = (tx.get("status") or "").upper()
        doku_order = doku_resp.get("order", {})
        doku_amount = int(doku_order.get("amount") or 0)
        doku_inv = doku_order.get("invoice_number") or ""

        # Verify transaction status
        if tx_status != "SUCCESS":
            logger.warning(f"Reconciliation: Order {order_id} transaction status is {tx_status} (not SUCCESS).")
            return {
                "success": False,
                "error": "PAYMENT_NOT_SUCCESS",
                "tx_status": tx_status,
                "order_id": order_id,
            }

        # Verify invoice number
        if doku_inv and doku_inv != invoice:
            logger.critical(f"Reconciliation: Invoice mismatch for {order_id}! Expected {invoice}, got {doku_inv}")
            return {
                "success": False,
                "error": "INVOICE_MISMATCH",
                "expected": invoice,
                "received": doku_inv,
            }

        # Verify exact IDR nominal
        if doku_amount != order.price_idr:
            logger.critical(
                f"SECURITY RECONCILIATION MISMATCH for {order_id}! "
                f"Expected Rp{order.price_idr}, DOKU reported Rp{doku_amount}."
            )
            mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
            self.store.save_order(mismatch_order)
            return {
                "success": False,
                "error": "AMOUNT_MISMATCH",
                "expected": order.price_idr,
                "received": doku_amount,
            }

        # Authoritative transition: Mark PAID & FULFILLED via unified fulfillment service
        from app.services.voucher_fulfillment import VoucherFulfillmentService
        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        voucher, fulfill_res = fulfiller.fulfill_order(order)
        paid_order = self.store.get_order(order.order_id) or order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        voucher_created = fulfill_res.get("is_new", False)

        whatsapp_dispatched = False
        whatsapp_error = None
        outbox_id = fulfill_res.get("outbox_id")
        if notify_whatsapp and voucher:
            # Claim the enqueued outbox notification before direct send so background worker cannot double-send
            claimed = bool(outbox_id and self.store.claim_pending_notification(outbox_id))
            whatsapp_dispatched, whatsapp_error = self._send_whatsapp_fulfillment(paid_order, voucher)
            if outbox_id and claimed:
                if whatsapp_dispatched:
                    self.store.mark_notification_sent(outbox_id)
                else:
                    self.store.schedule_notification_retry(outbox_id, whatsapp_error or "RECONCILE_SEND_FAILED")

        return {
            "success": True,
            "reconciled": True,
            "already_paid": False,
            "order_id": order_id,
            "invoice_number": invoice,
            "amount_idr": paid_order.price_idr,
            "voucher_code": voucher.code if voucher else None,
            "voucher_created": voucher_created,
            "whatsapp_dispatched": whatsapp_dispatched,
            "whatsapp_error": whatsapp_error,
            "doku_raw": doku_resp,
        }

    def _send_whatsapp_fulfillment(
        self,
        order: OrderSnapshot,
        voucher: VoucherSnapshot,
    ) -> tuple[bool, str | None]:
        """Delivers fulfillment message to customer's WhatsApp if credentials and allowlists permit."""
        cfg = self.settings
        mode_upper = (getattr(cfg, "api_co_id_mode", "MOCK") or "MOCK").upper()
        if mode_upper not in ("PILOT", "LIVE"):
            return False, f"OUTBOUND_DISABLED_IN_{mode_upper}_MODE"

        api_key = cfg.api_co_id_api_key.get_secret_value() if cfg.api_co_id_api_key else ""
        sender_e164 = cfg.api_co_id_sender_e164.get_secret_value() if cfg.api_co_id_sender_e164 else ""
        phone_id = cfg.api_co_id_phone_number_id

        if not (api_key and sender_e164 and phone_id):
            return False, "WHATSAPP_CREDENTIALS_MISSING"

        clean_customer = re.sub(r"\D", "", order.customer_phone)
        masked_cust = f"{clean_customer[:3]}***{clean_customer[-4:]}" if len(clean_customer) >= 8 else "***"
        test_rec = cfg.api_co_id_test_recipient.get_secret_value() if cfg.api_co_id_test_recipient else ""
        clean_test = re.sub(r"\D", "", test_rec) if test_rec else ""

        # Enforce pilot allowlist if in PILOT mode
        if mode_upper == "PILOT" and clean_test and clean_customer != clean_test:
            logger.info(f"WhatsApp fulfillment skipped: customer {masked_cust} not in pilot allowlist")
            return False, "RECIPIENT_NOT_IN_PILOT_ALLOWLIST"

        quota_gb = voucher.quota_mb // 1024
        dur_str = f"{voucher.duration_minutes // 1440} Hari" if voucher.duration_minutes >= 1440 else f"{voucher.duration_minutes // 60} Jam"
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")

        is_sandbox = (
            order.order_id.startswith("ORD-SBX")
            or getattr(self.settings, "environment", "") in ("development", "test", "sandbox")
            or getattr(self.settings, "doku_mode", "sandbox").lower() == "sandbox"
            or not getattr(self.settings, "doku_production_enabled", False)
            or getattr(self.settings, "ruijie_mode", "").lower() != "production"
        )
        if is_sandbox:
            header = "✅ *PEMBAYARAN BERHASIL — VOUCHER MOCK (SANDBOX)*"
            note = (
                "\n\n⚠️ *CATATAN SANDBOX*: Transaksi berhasil diverifikasi melalui DOKU Sandbox. "
                "Kode voucher ini diterbitkan dalam mode pengujian (VOUCHER MOCK) dan tidak aktif di hotspot fisik."
            )
        else:
            header = "✅ *PEMBAYARAN DOKU TERVERIFIKASI — VOUCHER RESMI DITERBITKAN*"
            note = ""

        msg = (
            f"{header}\n\n"
            f"Terima kasih! Pembayaran untuk pesanan Anda telah berhasil direkonsiliasi secara sah.\n\n"
            f"• No. Invoice: *`{order.payment_reference}`*\n"
            f"• Kode Voucher: *`{voucher.code}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_str}*\n"
            f"• Nominal: *{price_str}*\n"
            f"• Maks Perangkat: *{voucher.max_devices} HP*{note}\n\n"
            "Silakan hubungkan perangkat Anda ke WiFi 'BiConnect Hotspot' dan masukkan kode voucher di atas."
        )

        body = {
            "phone_number": clean_customer,
            "channel": "whatsapp",
            "message_type": "text",
            "content": msg,
            "whatsapp_phone_number_id": phone_id,
        }

        try:
            with httpx.Client(timeout=8.0, follow_redirects=False, trust_env=False) as client:
                resp = client.post(
                    "https://chat.api.co.id/api/v1/public/messages/send",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=body,
                )
                if resp.status_code == 200:
                    return True, None
                return False, f"HTTP_{resp.status_code}_{resp.text[:100]}"
        except Exception as exc:
            return False, f"SEND_FAILED_{str(exc)}"
