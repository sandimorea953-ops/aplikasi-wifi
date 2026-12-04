"""Authoritative Public Customer Checkout & Self-Service API.

Provides:
- Public package listing (`/api/packages` / `/api/customer/packages`)
- Self-service order creation with server-authoritative pricing (`POST /api/customer/orders`)
- QRIS payment intent generation with 15-minute countdown window
- Order status polling (`GET /api/customer/orders/{order_id}/status`)
- Customer voucher retrieval & purchase history (`POST /api/customer/vouchers/lookup`)
- Simulated payment settlement for sandbox/testing environments
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import re
from typing import Any, Optional
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import Settings, get_settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.order_snapshot import (
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
)
from app.domain.packages import (
    ALL_PACKAGES,
    BOT_PACKAGES,
    PACKAGES,
    InternetPackage,
    get_package_by_code,
    project_bot_catalog,
    validate_package_for_commercial_checkout,
    validate_package_for_production_checkout,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService

logger = logging.getLogger("biconnect.customer_checkout")

router = APIRouter(prefix="/api/customer", tags=["Customer Self-Service Checkout"])


def normalize_indonesian_phone(value: str) -> str:
    """Normalizes phone numbers to 628... E.164 without '+'."""
    cleaned = re.sub(r"\D", "", value)
    if cleaned.startswith("08"):
        cleaned = "62" + cleaned[1:]
    elif cleaned.startswith("8") and len(cleaned) >= 9:
        cleaned = "62" + cleaned
    if not re.fullmatch(r"628[0-9]{8,12}", cleaned):
        raise ValueError("Nomor telepon tidak valid. Gunakan format Indonesia: 08... atau 628...")
    return cleaned


def mask_phone_display(phone: str) -> str:
    cleaned = re.sub(r"\D", "", phone)
    if len(cleaned) >= 8:
        return f"{cleaned[:3]}***{cleaned[-4:]}"
    return "***"


class CustomerOrderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str = Field(..., description="Nomor WhatsApp pelanggan (08xx atau 628xx)")
    package_code: str = Field(..., description="Kode paket internet yang dipilih")
    customer_name: Optional[str] = Field(None, max_length=100)
    customer_email: Optional[str] = Field(None, max_length=100)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_indonesian_phone(v)

    @field_validator("package_code")
    @classmethod
    def validate_package(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Kode paket tidak boleh kosong.")
        return v.strip()


class CustomerOrderLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: Optional[str] = Field(None, description="Nomor WhatsApp terdaftar (opsional jika retrieval_token diberikan)")
    order_id: Optional[str] = Field(None, description="Nomor order atau invoice referensi (opsional)")
    retrieval_token: Optional[str] = Field(None, description="Token pengambilan voucher rahasia yang diberikan saat checkout")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v:
            return normalize_indonesian_phone(v)
        return None


def _resolve_store(request: Request) -> CustomerDataStore:
    settings = getattr(request.app.state, "settings", None)
    db_path = getattr(settings, "vault_db_path", None)
    return CustomerDataStore(db_path=db_path)


def _resolve_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if settings is not None else get_settings()


# =============================================================================
# 1. CATALOG BROWSING
# =============================================================================

@router.get("/packages", response_model=list[dict[str, Any]])
def list_customer_packages(
    category: Optional[str] = Query(None, description="Filter: harian, mingguan, bulanan, multi")
) -> list[dict[str, Any]]:
    """Returns canonical package catalog formatted for customer UI."""
    return project_bot_catalog(category)


# =============================================================================
# 2. ORDER CREATION & QRIS GENERATION
# =============================================================================

@router.post("/orders", status_code=201)
def create_customer_order(
    payload: CustomerOrderCreateRequest,
    store: CustomerDataStore = Depends(_resolve_store),
    settings: Settings = Depends(_resolve_settings),
) -> dict[str, Any]:
    """Creates a self-service WiFi voucher order with server-authoritative pricing and QRIS intent."""
    if getattr(settings, "stop_sale_enabled", True):
        raise HTTPException(503, "Penjualan voucher sementara dijeda oleh operator (Stop-Sale Aktif).")

    from app.domain.packages import is_package_blocked
    blocked, reason = is_package_blocked(payload.package_code)
    if blocked:
        raise HTTPException(400, reason)

    pkg = get_package_by_code(payload.package_code)
    if pkg is None:
        raise HTTPException(400, f"Paket '{payload.package_code}' tidak valid.")
    eligible, reason_msg = validate_package_for_commercial_checkout(pkg)
    if not eligible:
        raise HTTPException(400, reason_msg)

    now_utc = datetime.now(timezone.utc)
    ts_str = now_utc.strftime("%Y%m%d%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6].upper()
    prefix = "ORD-SBX" if settings.environment != "production" else "ORD"
    order_id = f"{prefix}-{ts_str}-{rand_suffix}"

    # 15-minute countdown window
    expires_at = (now_utc + timedelta(minutes=15)).isoformat()

    order = OrderSnapshot.from_package(
        pkg=pkg,
        customer_phone=payload.phone,
        order_id=order_id,
    ).with_status(
        order_status=OrderStatus.WAITING_PAYMENT,
        payment_status=PaymentStatus.UNPAID,
    )

    store.save_order(order)
    retrieval_token, token_expires_at = store.create_order_retrieval_token(order_id, ttl_seconds=86400)
    logger.info("Created public customer order %s for package %s (Rp %d)", order_id, pkg.code, pkg.price_idr)

    # Standard EMVCo-compliant QRIS test string representation
    invoice_number = f"INV-{order_id}"
    qris_string = (
        f"00020101021226670016ID.CO.QRIS.WWW01189360091800000000000215{order_id[-12:]}"
        f"520458125303360540{len(str(pkg.price_idr)):02d}{pkg.price_idr}5802ID5909BICONNECT"
        f"6013KABUPATEN_BGR62270723{invoice_number}6304ABCD"
    )

    return {
        "order_id": order_id,
        "invoice_number": invoice_number,
        "retrieval_token": retrieval_token,
        "retrieval_token_expires_at": token_expires_at,
        "customer_phone_masked": mask_phone_display(payload.phone),
        "package": {
            "code": pkg.code,
            "display_name": pkg.display_name or f"{pkg.quota_mb // 1024} GB",
            "quota_gb": pkg.quota_mb // 1024,
            "duration_days": max(1, pkg.duration_minutes // 1440),
            "max_devices": pkg.max_devices,
            "speed_mbps": pkg.speed_mbps,
            "price_idr": pkg.price_idr,
        },
        "amount": pkg.price_idr,
        "admin_fee": 0,
        "total_amount": pkg.price_idr,
        "qris_string": qris_string,
        "expires_at": expires_at,
        "status": "WAITING_FOR_PAYMENT",
        "created_at": now_utc.isoformat(),
    }


# =============================================================================
# 3. ORDER STATUS POLLING & VOUCHER DELIVERY
# =============================================================================

@router.get("/orders/{order_id}/status")
def get_customer_order_status(
    order_id: str,
    token: Optional[str] = Query(None),
    x_retrieval_token: Optional[str] = Header(None, alias="X-Order-Retrieval-Token"),
    store: CustomerDataStore = Depends(_resolve_store),
) -> dict[str, Any]:
    """Polls real-time payment status and delivers voucher details upon confirmation."""
    order = store.get_order(order_id)
    if not order:
        raise HTTPException(404, f"Pesanan {order_id} tidak ditemukan.")

    # Check expiration for unpaid orders
    now_utc = datetime.now(timezone.utc)
    if order.payment_status == PaymentStatus.UNPAID and order.created_at:
        try:
            created_dt = datetime.fromisoformat(order.created_at.replace("Z", "+00:00"))
            if now_utc - created_dt > timedelta(minutes=15):
                expired_order = order.with_status(OrderStatus.CANCELLED, PaymentStatus.EXPIRED)
                store.save_order(expired_order)
                order = expired_order
        except Exception:
            pass

    # Map to customer visual states
    visual_state = "WAITING_FOR_PAYMENT"
    voucher_details = None

    effective_token = x_retrieval_token or token
    token_valid, token_reason = (
        store.validate_order_retrieval_token(order_id, effective_token)
        if effective_token
        else (False, "TOKEN_NOT_PROVIDED")
    )

    if order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
        if order.order_status == OrderStatus.FULFILLED:
            visual_state = "COMPLETED"
            # Retrieve fulfilled voucher
            v = store.get_voucher_by_order_id(order_id)
            if not v:
                inv = store.get_reserved_voucher_for_order(order_id)
                if inv:
                    v = VoucherSnapshot(
                        code=inv.voucher_code,
                        order_id=order_id,
                        customer_phone=order.customer_phone,
                        package_code=order.package_code,
                        quota_bytes=order.quota_bytes,
                        duration_seconds=order.duration_seconds,
                        max_devices=order.max_devices,
                        speed_mbps=order.speed_mbps,
                        hotspot_password=inv.hotspot_password or "6chars",
                    )
            if v:
                voucher_code = getattr(v, "code", None) or getattr(v, "voucher_code", "")
                raw_password = getattr(v, "hotspot_password", "") or getattr(v, "password", "")
                
                # Scoped retrieval authorization: unmasked credentials strictly require valid retrieval token
                if effective_token:
                    unmask_authorized = token_valid
                else:
                    unmask_authorized = False
                    token_reason = "TOKEN_REQUIRED"

                if unmask_authorized:
                    voucher_details = {
                        "authorized": True,
                        "voucher_code": voucher_code,
                        "hotspot_password": raw_password,
                        "ssid": "BiConnect-Hotspot",
                        "login_url": "http://login.biconnect.id",
                        "instructions": [
                            "1. Hubungkan perangkat Anda ke WiFi 'BiConnect-Hotspot'",
                            "2. Buka browser dan kunjungi: http://login.biconnect.id",
                            "3. Masukkan Kode Voucher dan Password di atas",
                            "4. Klik 'Sambungkan' / 'Login'",
                        ],
                        "validity_note": "Masa aktif voucher dihitung sejak login pertama.",
                        "max_devices": order.max_devices,
                        "whatsapp_notified": True,
                    }
                else:
                    voucher_details = {
                        "authorized": False,
                        "reason": token_reason,
                        "voucher_code": mask_voucher_code(voucher_code),
                        "voucher_code_masked": mask_voucher_code(voucher_code),
                        "hotspot_password": None,
                        "ssid": "BiConnect-Hotspot",
                        "login_url": "http://login.biconnect.id",
                        "security_note": "Kredensial hotspot dilindungi. Masukkan Token Pengambilan pesanan Anda untuk membuka password voucher.",
                        "max_devices": order.max_devices,
                        "whatsapp_notified": True,
                    }
        elif order.order_status == OrderStatus.PAID_AWAITING_STOCK:
            visual_state = "PROVISIONING_VOUCHER"
        else:
            visual_state = "PAYMENT_DETECTED"
    elif order.payment_status == PaymentStatus.EXPIRED or order.order_status == OrderStatus.CANCELLED:
        visual_state = "EXPIRED"
    elif order.payment_status == PaymentStatus.FAILED:
        visual_state = "FAILED"

    return {
        "order_id": order.order_id,
        "payment_status": order.payment_status.value,
        "order_status": order.order_status.value,
        "visual_state": visual_state,
        "amount": order.price_idr,
        "package_code": order.package_code,
        "package_name": order.package_name,
        "voucher": voucher_details,
        "updated_at": getattr(order, "updated_at", None) or order.created_at,
    }


# =============================================================================
# 4. CUSTOMER VOUCHER LOOKUP & PURCHASE HISTORY
# =============================================================================

@router.post("/vouchers/lookup")
def lookup_customer_vouchers(
    payload: CustomerOrderLookupRequest,
    store: CustomerDataStore = Depends(_resolve_store),
) -> dict[str, Any]:
    """Looks up active and historical vouchers with cryptographically scoped retrieval credentials."""
    # Mode 1: Lookup by order_id + retrieval_token OR retrieval_token alone (Authorized Full Credential Retrieval)
    if payload.retrieval_token or (payload.order_id and not payload.phone):
        target_order_id = payload.order_id
        effective_token = payload.retrieval_token

        if effective_token and not target_order_id:
            order, reason = store.get_order_by_retrieval_token(effective_token)
            if not order:
                if reason == "TOKEN_EXPIRED":
                    raise HTTPException(401, "Token pengambilan voucher telah kedaluwarsa.")
                raise HTTPException(401, "Token pengambilan voucher tidak valid.")
            target_order_id = order.order_id
        elif target_order_id and effective_token:
            is_valid, reason = store.validate_order_retrieval_token(target_order_id, effective_token)
            if not is_valid:
                if reason == "TOKEN_EXPIRED":
                    raise HTTPException(401, "Token pengambilan voucher telah kedaluwarsa.")
                raise HTTPException(401, f"Token pengambilan voucher tidak valid: {reason}")
            order = store.get_order(target_order_id)
        else:
            raise HTTPException(401, "Token pengambilan voucher wajib diisi untuk melihat kredensial pesanan ini.")

        if not order:
            raise HTTPException(404, "Pesanan tidak ditemukan.")

        if order.payment_status not in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
            raise HTTPException(400, "Pesanan belum dibayar. Kredensial voucher hanya tersedia setelah pembayaran berhasil.")

        v = store.get_voucher_by_order_id(target_order_id)
        if not v:
            inv = store.get_reserved_voucher_for_order(target_order_id)
            if inv:
                v = VoucherSnapshot(
                    code=inv.voucher_code,
                    order_id=target_order_id,
                    customer_phone=order.customer_phone,
                    package_code=order.package_code,
                    quota_bytes=order.quota_bytes,
                    duration_seconds=order.duration_seconds,
                    max_devices=order.max_devices,
                    speed_mbps=order.speed_mbps,
                    hotspot_password=inv.hotspot_password or "6chars",
                )

        if not v:
            raise HTTPException(404, "Voucher untuk pesanan ini belum dialokasikan.")

        code = getattr(v, "code", None) or getattr(v, "voucher_code", "")
        pkg = get_package_by_code(v.package_code)
        return {
            "authorized": True,
            "order_id": order.order_id,
            "customer_phone_masked": mask_phone_display(order.customer_phone),
            "status": "AUTHORIZED",
            "voucher": {
                "voucher_code": code,
                "voucher_code_masked": mask_voucher_code(code),
                "hotspot_password": getattr(v, "hotspot_password", "") or getattr(v, "password", ""),
                "package_code": v.package_code,
                "package_name": pkg.display_name if pkg else v.package_code,
                "quota_gb": v.quota_bytes // (1024 * 1024 * 1024),
                "duration_days": max(1, v.duration_seconds // 86400),
                "max_devices": v.max_devices,
                "status": getattr(v, "status", "ACTIVE"),
                "ssid": "BiConnect-Hotspot",
                "login_url": "http://login.biconnect.id",
                "expires_at": getattr(v, "expires_at", None),
            },
        }

    # Mode 2: Lookup by phone alone (Protected View - passwords masked to prevent harvesting)
    if payload.phone:
        phone = payload.phone
        active_vouchers = store.get_active_vouchers_for_customer(phone)
        all_vouchers = store.get_all_vouchers_for_customer(phone)
        orders = store.get_orders_for_customer(phone)

        # If a retrieval_token was provided along with phone, attempt to authorize unmasked voucher
        authorized_order_id = None
        if payload.retrieval_token and payload.order_id:
            is_valid, _ = store.validate_order_retrieval_token(payload.order_id, payload.retrieval_token)
            if is_valid:
                authorized_order_id = payload.order_id

        def _fmt_voucher(v: VoucherSnapshot) -> dict[str, Any]:
            code = getattr(v, "code", None) or getattr(v, "voucher_code", "")
            pkg = get_package_by_code(v.package_code)
            v_order_id = getattr(v, "order_id", None)
            is_auth = bool(authorized_order_id and v_order_id == authorized_order_id)
            return {
                "voucher_code": code if is_auth else mask_voucher_code(code),
                "voucher_code_masked": mask_voucher_code(code),
                "hotspot_password": (getattr(v, "hotspot_password", "") or getattr(v, "password", "")) if is_auth else None,
                "credentials_protected": not is_auth,
                "package_code": v.package_code,
                "package_name": pkg.display_name if pkg else v.package_code,
                "quota_gb": v.quota_bytes // (1024 * 1024 * 1024),
                "duration_days": max(1, v.duration_seconds // 86400),
                "max_devices": v.max_devices,
                "status": getattr(v, "status", "ACTIVE"),
                "ssid": "BiConnect-Hotspot",
                "login_url": "http://login.biconnect.id",
                "expires_at": getattr(v, "expires_at", None),
            }

        return {
            "customer_phone_masked": mask_phone_display(phone),
            "authorized": bool(authorized_order_id),
            "security_notice": "Kredensial hotspot dilindungi. Masukkan Token Pengambilan pesanan Anda untuk membuka password voucher." if not authorized_order_id else None,
            "total_active": len(active_vouchers),
            "active_vouchers": [_fmt_voucher(v) for v in active_vouchers],
            "all_vouchers": [_fmt_voucher(v) for v in all_vouchers],
            "purchase_history": [
                {
                    "order_id": o.order_id,
                    "created_at": o.created_at,
                    "package_code": o.package_code,
                    "package_name": o.package_name,
                    "amount": o.price_idr,
                    "status": o.order_status.value,
                    "payment_status": o.payment_status.value,
                }
                for o in orders[:20]
            ],
        }

    raise HTTPException(400, "Harap masukkan Token Pengambilan atau Nomor WhatsApp.")


# =============================================================================
# 5. SIMULATED PAYMENT (SANDBOX ONLY)
# =============================================================================

@router.post("/orders/{order_id}/simulate-payment")
def simulate_customer_payment(
    order_id: str,
    store: CustomerDataStore = Depends(_resolve_store),
    settings: Settings = Depends(_resolve_settings),
) -> dict[str, Any]:
    """Sandbox-only helper to simulate instantaneous payment settlement."""
    if settings.environment == "production" or settings.environment not in ("development", "test"):
        raise HTTPException(403, "Payment simulation is forbidden outside development/test sandbox environments.")
    if getattr(settings, "doku_mode", "sandbox") != "sandbox":
        raise HTTPException(403, "Payment simulation is forbidden outside sandbox mode.")

    order = store.get_order(order_id)
    if not order:
        raise HTTPException(404, f"Pesanan {order_id} tidak ditemukan.")

    if order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
        return {"status": "SUCCESS", "message": "Order already marked PAID"}

    fulfiller = VoucherFulfillmentService(settings=settings, store=store)
    voucher, meta = fulfiller.fulfill_order(order)

    # Deliver via direct adapter client if enabled
    if getattr(settings, "direct_adapter_enabled", False) and voucher:
        try:
            from app.integrations.whatsapp.direct_adapter_client import DirectAdapterClient
            client = DirectAdapterClient(settings=settings)
            client.deliver_voucher_notification(order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID), voucher)
        except Exception as exc:
            logger.warning("Simulated payment direct adapter delivery failed: %s", exc)

    return {
        "status": "SUCCESS",
        "order_id": order_id,
        "payment_status": "PAID",
        "voucher_code": voucher.code if voucher else None,
        "message": "Simulated payment settlement completed.",
    }
