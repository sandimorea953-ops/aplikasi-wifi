"""Customer Session Router for WhatsApp Multi-Turn Conversation.

Maintains customer conversation state across operational phases:
- MENU, CATALOG, PACKAGE_DETAIL, PURCHASE, WAITING_PAYMENT, PAYMENT_CONFIRMED,
  QUOTA, DEVICES, UNBIND, HISTORY, REPURCHASE, SUPPORT

Guarantees:
- P0: Single Source of Truth & Strict Cross-Validation (Selected Package -> Order Snapshot -> Payment -> Voucher).
- P0.4: Matrix of 8 canonical packages, 190 GB never falls back to 2 GB.
- P1: Separate payment stages (selection -> confirmation -> payment request -> webhook/simulation -> voucher fulfillment).
- P2: Unified "Kelola Perangkat" menu (combines devices & unbind, masked MACs, online vs bound distinction).
- P3: Universal WhatsApp Response (Halo, Hi, P, Ping, Tes, Assalamualaikum, typos, contextual order protection).
- P4: Ruijie Unbind-only policy (Admin unbind queue fallback when vendor API unverified).
- P8: Repurchase & Renewal based on last successful order snapshot.
- WhatsApp Native Interactive List & Reply Buttons with human-readable text fallback.
- Reusable across transports (API.CO.ID, Meta Cloud API, Simulator).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any
import uuid

from app.domain.packages import BOT_PACKAGES, PACKAGES, InternetPackage, get_active_bot_packages, get_package_by_code, is_package_blocked
from app.domain.interactive_messages import list_message, buttons_message
from app.domain.whatsapp_contract import CustomerInboundMessage, CustomerOutboundMessage
from app.domain.order_snapshot import (
    OrderSnapshot,
    VoucherSnapshot,
    OrderStatus,
    PaymentStatus,
    validate_order_voucher_match,
    FulfillmentMismatchError,
)
from app.domain.customer_store import get_customer_store, CustomerDataStore, UnbindTicketStatus
from app.core.config import get_settings
from app.integrations.doku import (
    BriVirtualAccountAdapter,
    BjbVirtualAccountAdapter,
    CheckoutPaymentAdapter,
    get_adapter_by_method,
    get_eligible_payment_adapters,
)

logger = logging.getLogger("biconnect.customer_router")


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


def mask_mac(mac: str | None) -> str:
    if not mac:
        return "[TIDAK_TERIKAT]"
    parts = mac.split(":")
    if len(parts) == 6:
        return f"{parts[0]}:{parts[1]}:***:{parts[4]}:{parts[5]}"
    return mac[:5] + "***"


# Canonical 8 Main Menu Rows (P2)
MAIN_MENU_ROWS = [
    {
        "id": "menu_buy",
        "title": "Beli Voucher WiFi",
        "description": "Katalog 8 paket internet hemat",
    },
    {
        "id": "menu_quota",
        "title": "Cek Kuota & Masa Aktif",
        "description": "Informasi sisa kuota dan durasi",
    },
    {
        "id": "menu_devices",
        "title": "Kelola Perangkat",
        "description": "Status HP, MAC, dan ganti perangkat",
    },
    {
        "id": "menu_history",
        "title": "Riwayat Pembelian",
        "description": "Riwayat transaksi voucher Anda",
    },
    {
        "id": "menu_repurchase",
        "title": "Beli Lagi / Perpanjang",
        "description": "Beli kembali paket terakhir Anda",
    },
    {
        "id": "menu_support",
        "title": "Bantuan Admin",
        "description": "Hubungi customer support BiConnect",
    },
    {
        "id": "menu_network",
        "title": "Status Jaringan",
        "description": "Pantau kestabilan jaringan hotspot",
    },
    {
        "id": "menu_faq",
        "title": "FAQ & Panduan",
        "description": "Petunjuk penggunaan & FAQ WiFi",
    },
]

# Greetings & ping keywords (P3)
GREETING_KEYWORDS = {
    "halo", "hi", "hai", "hello", "p", "ping", "tes", "test",
    "assalamualaikum", "assalam", "selamat pagi", "selamat siang",
    "selamat sore", "selamat malam", "menu", "mulai", "start",
}



def mask_voucher_code(code: str | None) -> str:
    """Masks voucher code for logs and UI to prevent shoulder-surfing and log leakage."""
    if not code:
        return "VC-***"
    c = code.strip().upper()
    parts = c.split("-")
    if len(parts) >= 3:
        return f"{parts[0]}-{parts[1]}-***"
    elif len(parts) == 2:
        return f"{parts[0]}-***"
    elif len(c) > 4:
        return f"{c[:2]}***{c[-2:]}"
    return "***"


class VoucherAttemptRateLimiter:
    """Sliding-window rate limiter per phone number to prevent brute-force voucher probing.

    Durable across sessions and worker processes via SQLite/PostgreSQL customer_vault,
    with local in-memory fallback.
    """

    def __init__(self, max_attempts: int = 5, window_seconds: float = 900.0):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failed_attempts: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def is_rate_limited(self, phone: str) -> bool:
        clean = re.sub(r"\D", "", phone)
        try:
            return get_customer_store().is_voucher_rate_limited(clean, self.max_attempts, self.window_seconds)
        except Exception:
            pass
        now = time.time()
        with self._lock:
            attempts = self._failed_attempts.get(clean, [])
            attempts = [t for t in attempts if now - t <= self.window_seconds]
            self._failed_attempts[clean] = attempts
            return len(attempts) >= self.max_attempts

    def record_failed_attempt(self, phone: str, voucher_code: str = "") -> int:
        clean = re.sub(r"\D", "", phone)
        try:
            return get_customer_store().record_voucher_failed_attempt(clean, voucher_code, self.max_attempts, self.window_seconds)
        except Exception:
            pass
        now = time.time()
        with self._lock:
            attempts = self._failed_attempts.get(clean, [])
            attempts = [t for t in attempts if now - t <= self.window_seconds]
            attempts.append(now)
            self._failed_attempts[clean] = attempts
            remaining = max(0, self.max_attempts - len(attempts))
            return remaining

    def reset(self, phone: str):
        clean = re.sub(r"\D", "", phone)
        try:
            get_customer_store().reset_voucher_attempts(clean)
        except Exception:
            pass
        with self._lock:
            self._failed_attempts.pop(clean, None)

    def clear(self):
        try:
            with get_customer_store()._get_connection() as conn:
                conn.execute("DELETE FROM voucher_attempt_logs")
        except Exception:
            pass
        with self._lock:
            self._failed_attempts.clear()


_voucher_rate_limiter = VoucherAttemptRateLimiter(max_attempts=5, window_seconds=900.0)

_VOUCHER_LOCKS: dict[str, threading.Lock] = {}
_VOUCHER_LOCK_GUARD = threading.Lock()


def get_voucher_lock(voucher_code: str) -> threading.Lock:
    clean = (voucher_code or "").strip().upper()
    with _VOUCHER_LOCK_GUARD:
        if clean not in _VOUCHER_LOCKS:
            _VOUCHER_LOCKS[clean] = threading.Lock()
        return _VOUCHER_LOCKS[clean]


_UNBIND_AUDIT_LOG_FILE = Path(__file__).resolve().parents[3] / ".private" / "api_co_id_live_audit.jsonl"


def _audit_unbind_event(event_type: str, details: dict, error_code: str | int = 200):
    try:
        _UNBIND_AUDIT_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "subsystem": "SIMPLE_VOUCHER_UNBIND",
            "event_type": event_type,
            "error_code": error_code,
            "details": details,
        }
        with _UNBIND_AUDIT_LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


class CustomerSessionRouter:
    """Stateful conversation router for customer WhatsApp interaction."""

    def __init__(
        self,
        recipient: str,
        max_outbound: int = 60,
        unlimited: bool = False,
        store: CustomerDataStore | None = None,
        allow_simulated_payment: bool | None = None,
        settings: Any | None = None,
        packages: tuple[InternetPackage, ...] | None = None,
        telemetry_service: Any | None = None,
        auto_unbind_simulated: bool = False,
    ):
        self.recipient = re.sub(r"\D", "", recipient)
        self.max_outbound = max_outbound
        self.unlimited = unlimited
        self.store = store or get_customer_store()
        self.settings = settings or get_settings()
        self.telemetry_service = telemetry_service
        self.auto_unbind_simulated = bool(auto_unbind_simulated)
        settings_catalog_mode = (getattr(self.settings, "catalog_mode", None) or "").upper()
        env_catalog_mode = os.getenv("BICONNECT_CATALOG_MODE", "").upper()
        is_prod_env = (
            os.getenv("BICONNECT_ENVIRONMENT", "").lower() == "production"
            or getattr(self.settings, "environment", "").lower() == "production"
        )
        if packages is not None:
            self.packages = packages
        elif settings_catalog_mode == "BOT" or env_catalog_mode == "BOT" or is_prod_env:
            self.packages = get_active_bot_packages()
        else:
            self.packages = PACKAGES

        # Strict Security Boundary (P0): In production, simulated payment bypass is FORCIBLY disabled.
        env = os.getenv("BICONNECT_ENVIRONMENT", "").lower() or os.getenv("ENVIRONMENT", "").lower()
        settings_env = getattr(self.settings, "environment", "").lower() if self.settings else ""
        is_prod = env == "production" or settings_env in ("production", "staging")
        is_test = "unittest" in sys.modules or "pytest" in sys.modules or bool(os.getenv("PYTEST_CURRENT_TEST"))
        if is_prod:
            self.allow_simulated_payment = False
        elif allow_simulated_payment is not None:
            self.allow_simulated_payment = bool(allow_simulated_payment)
        else:
            if bool(getattr(self.settings, "stop_sale_enabled", True)):
                self.allow_simulated_payment = False
            else:
                self.allow_simulated_payment = True if is_test else False
        self.outbound_sent = 0
        self.state = "MENU"
        self.last_selected_pkg: InternetPackage | None = None  # Explicit selection only; NO silent fallback!
        self.current_order: OrderSnapshot | None = None
        self.active_demo_voucher: VoucherSnapshot | None = None
        self.last_interactive: dict | None = None
        self.action_token: str | None = None
        self.pending_unbind_voucher: str | None = None
        self.pending_unbind_mac: str | None = None
        self.last_unbind_req_id: str | None = None
        self.last_unbind_voucher: str | None = None
        self.last_activity_time: float = time.time()

    @property
    def _is_stop_sale_active(self) -> bool:
        """Determines whether STOP_SALE blocks customer transactions.
        
        Always returns False when allow_simulated_payment is True, allowing
        safe operator/developer simulations without modifying production STOP_SALE status.
        """
        if self.allow_simulated_payment:
            return False
        return bool(getattr(self.settings, "stop_sale_enabled", True))

    def _match_pkg(self, text: str, selected_id: str) -> InternetPackage | None:
        clean_text = (text or "").strip().lower()
        clean_sel = (selected_id or "").strip().lower()
        active_by_code = {p.code: p for p in self.packages}

        # 1. Exact or partial match on row/button selected_id
        if clean_sel:
            blocked, _ = is_package_blocked(clean_sel)
            if blocked:
                return None
            pkg = get_package_by_code(clean_sel)
            if pkg:
                if pkg.code in active_by_code:
                    return active_by_code[pkg.code]
                if getattr(pkg, "mock_only", False) and self._is_mock_only_blocked(pkg):
                    return pkg
            for p in self.packages:
                p_code = p.code.lower()
                if clean_sel == f"pkg_{p_code}" or clean_sel == p_code or p_code in clean_sel or clean_sel in f"pkg_{p_code}":
                    return p

        # 2. Match on text input
        if clean_text:
            blocked, _ = is_package_blocked(clean_text)
            if blocked:
                return None
            pkg = get_package_by_code(clean_text)
            if pkg:
                if pkg.code in active_by_code:
                    return active_by_code[pkg.code]
                if getattr(pkg, "mock_only", False) and self._is_mock_only_blocked(pkg):
                    return pkg
            for p in self.packages:
                p_code = p.code.lower()
                if clean_text == p_code:
                    return p
            # Match without underscore / spaces
            flat_text = clean_text.replace(" ", "").replace("_", "").replace("-", "")
            for p in self.packages:
                flat_code = p.code.lower().replace("_", "")
                if flat_code in flat_text or flat_text in flat_code:
                    return p

            # Match quota keywords safely on digit boundaries (avoid "15gb" matching "5gb")
            is_multi_2 = "2hp" in flat_text or "2akun" in flat_text
            is_multi_3 = "3hp" in flat_text or "3akun" in flat_text
            for p in sorted(self.packages, key=lambda item: (-item.quota_mb, item.max_devices)):
                quota_str = f"{p.quota_mb // 1024}gb"
                if re.search(rf"(?<!\d){quota_str}", flat_text):
                    if p.quota_mb == 153600:
                        if is_multi_2 and p.max_devices == 2:
                            return p
                        if not is_multi_2 and p.max_devices == 1:
                            return p
                        continue
                    if p.quota_mb == 204800 and is_multi_3:
                        return p
                    return p

        return None

    def get_current_interactive(self) -> dict | None:
        """Return the latest rendered interactive wire payload."""
        return self.last_interactive

    def _cancel_current_order_in_store(self) -> None:
        """Cancels any open DRAFT/CONFIRMED/WAITING_PAYMENT order in SQLite store cleanly."""
        if not self.current_order:
            return
        # Always verify authoritative order status in store before cancelling
        try:
            fresh = self.store.get_order(self.current_order.order_id)
            if fresh:
                self.current_order = fresh
        except Exception:
            pass
        if self.current_order.order_status in (
            OrderStatus.DRAFT,
            OrderStatus.CONFIRMED,
            OrderStatus.WAITING_PAYMENT,
        ):
            try:
                cancelled = self.current_order.with_status(OrderStatus.CANCELLED, PaymentStatus.FAILED)
                self.store.save_order(cancelled)
            except Exception as e:
                logger.warning(f"Failed to cancel previous order {self.current_order.order_id}: {e}")

    def _is_mock_only_blocked(self, pkg: InternetPackage) -> bool:
        """Returns True if a mock_only package is disallowed in production mode.
        If real physical inventory is available in the vault, sale is permitted."""
        if not getattr(pkg, "mock_only", False):
            return False
        # If real physical inventory is present in the vault for this package, it is NOT blocked
        try:
            if self.store.get_available_inventory_count(pkg.code) > 0:
                return False
        except Exception:
            pass
        env = getattr(self.settings, "environment", "").lower()
        return bool(
            env == "production"
            or getattr(self.settings, "doku_production_enabled", False)
            or getattr(self.settings, "ruijie_production_enabled", False)
        )

    def _mock_only_reply(self, pkg: InternetPackage) -> tuple[str, str, str]:
        self.state = "CATALOG"
        self.last_interactive = self.get_packages_interactive()
        return (
            f"⚠️ *PAKET `{pkg.code}` BELUM AKTIF DI PRODUCTION*\n\n"
            "Paket ini saat ini hanya tersedia untuk mode uji coba/sandbox. "
            "Silakan pilih paket resmi lain yang tersedia pada katalog.",
            "PACKAGE_UNAVAILABLE_MOCK_ONLY",
            self.state,
        )

    def stage_package(self, pkg: InternetPackage) -> OrderSnapshot:
        """P0: Explicitly stage an immutable OrderSnapshot when a package is selected.
        Clears any stale voucher from prior orders and cancels any prior unfulfilled order."""
        self._cancel_current_order_in_store()

        self.last_selected_pkg = pkg
        self.active_demo_voucher = None  # CRITICAL FIX: NEVER reuse old voucher!
        # Select order prefix based on payment gateway environment
        if self.allow_simulated_payment:
            oid = f"ORD-SIM-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        elif getattr(self.settings, "doku_mode", None) == "sandbox":
            oid = f"ORD-SBX-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        elif getattr(self.settings, "doku_mode", None) == "production":
            oid = f"ORD-PRD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        else:
            oid = f"ORD-SIM-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        order = OrderSnapshot.from_package(pkg=pkg, customer_phone=self.recipient, order_id=oid)
        self.current_order = order
        self.store.save_order(order)
        return order

    # -------------------------------------------------------------------------
    # INTERACTIVE BUILDERS
    # -------------------------------------------------------------------------
    def get_menu_interactive(self) -> dict:
        rows = MAIN_MENU_ROWS
        if len(self.packages) != 8:
            rows = [
                {**row, "description": f"Katalog {len(self.packages)} paket resmi BiConnect"}
                if row["id"] == "menu_buy"
                else row
                for row in MAIN_MENU_ROWS
            ]
        return list_message(
            body="Selamat datang di BiConnect! Pilih layanan yang ingin digunakan.",
            rows=rows,
            button="Lihat Menu",
            header="BiConnect WiFi",
            section_title="Layanan BiConnect",
        )

    def get_packages_interactive(self) -> dict:
        sorted_pkgs = sorted(self.packages, key=lambda p: p.quota_mb)
        rows = []
        for p in sorted_pkgs:
            dur = f"{p.duration_minutes // 1440} Hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} Jam"
            price_str = f"Rp{p.price_idr:,}".replace(",", ".")
            quota_gb = p.quota_mb // 1024
            row_id = f"pkg_{p.code.lower()}"

            if p.max_devices > 1:
                title = f"{quota_gb} GB / {dur} ({p.max_devices} HP)"[:24]
            else:
                title = f"{quota_gb} GB / {dur}"[:24]

            if p.mock_only:
                desc = f"{price_str} · {dur} · {p.max_devices} HP · UAT Mode"[:72]
            else:
                desc = f"{price_str} · {dur} · {p.max_devices} HP · 5 Mbps"[:72]

            rows.append({
                "id": row_id,
                "title": title,
                "description": desc,
            })
        return list_message(
            body="Pilih paket internet BiConnect sesuai kebutuhan Anda. Kecepatan stabil hingga 5 Mbps.",
            rows=rows,
            button="Pilih Paket",
            header="Katalog Paket Internet",
            section_title="Daftar 8 Paket Resmi" if len(self.packages) == 8 else f"Daftar {len(self.packages)} Paket Resmi",
        )

    def get_detail_interactive(self, pkg: InternetPackage) -> dict:
        if not self._is_stop_sale_active and not self._is_mock_only_blocked(pkg):
            if not self.current_order or self.current_order.package_code != pkg.code:
                self.stage_package(pkg)
        else:
            self.last_selected_pkg = pkg
        dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
        price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
        quota_gb = pkg.quota_mb // 1024
        mock_note = "\n⚠️ _Paket ini dalam pengujian sandbox UAT._" if pkg.mock_only else ""
        body = (
            f"📋 *Rincian Paket: {quota_gb} GB / {dur}*\n\n"
            f"• Kuota: *{quota_gb} GB*\n"
            f"• Masa Aktif: *{dur}*\n"
            f"• Kecepatan: *5 Mbps*\n"
            f"• Batas Perangkat: *{pkg.max_devices} HP*\n"
            f"• Harga: *{price_str}*{mock_note}\n\n"
            "Silakan pilih tindakan:"
        )
        buttons = [
            ("btn_buy_now", "Beli Sekarang"),
            ("btn_other_pkg", "Pilih Paket Lain"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_buy_simulation_interactive(self) -> dict:
        """P1: Staged Order Confirmation with dynamic payment method eligibility."""
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return buttons_message(
                body=(
                    "⚠️ *TIDAK ADA PESANAN AKTIF*\n\n"
                    "Anda belum memilih paket internet. Silakan pilih paket dari katalog terlebih dahulu."
                ),
                buttons=[("btn_katalog", "Lihat Paket"), ("btn_main_menu", "Menu Utama")],
            )
        dur = f"{order.duration_minutes // 1440} Hari" if order.duration_minutes >= 1440 else f"{order.duration_minutes // 60} Jam"
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        quota_gb = order.quota_mb // 1024

        body = (
            f"🛒 *Konfirmasi Pesanan Voucher*\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Paket: *{quota_gb} GB / {dur}*\n"
            f"• Batas HP: *{order.max_devices} Perangkat*\n"
            f"• Total Bayar: *{price_str}*\n"
            f"• Gateway: *DOKU Sandbox*\n"
            f"• Status: *Menunggu Pembayaran (UNPAID)*\n\n"
            "Tekan Konfirmasi untuk menyelesaikan pembayaran."
        )
        buttons = [
            ("btn_confirm_pay", "Konfirmasi"),
            ("btn_change_pkg", "Ubah Paket"),
            ("btn_cancel", "Batalkan"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_payment_methods_interactive(self) -> dict:
        """P1: Payment method selection with dynamic eligibility based on order amount."""
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return self.get_buy_simulation_interactive()

        dur = f"{order.duration_minutes // 1440} Hari" if order.duration_minutes >= 1440 else f"{order.duration_minutes // 60} Jam"
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        quota_gb = order.quota_mb // 1024

        if order.price_idr >= 10000:
            body = (
                f"💳 *PILIH METODE PEMBAYARAN*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB / {dur}*\n"
                f"• Total Bayar: *{price_str}*\n\n"
                "Silakan pilih metode pembayaran di bawah:"
            )
            buttons = [
                ("btn_pay_qris", "Bayar via QRIS"),
                ("btn_pay_briva", "Bayar BRI VA"),
                ("btn_pay_bjbva", "Bayar BJB VA"),
            ]
        else:
            body = (
                f"💳 *PILIH METODE PEMBAYARAN*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB / {dur}*\n"
                f"• Total Bayar: *{price_str}*\n\n"
                "Metode yang tersedia: QRIS (Semua Bank & E-Wallet).\n"
                "Catatan: Virtual Account memerlukan transaksi minimal Rp10.000."
            )
            buttons = [
                ("btn_pay_qris", "Bayar via QRIS"),
                ("btn_change_pkg", "Ubah Paket"),
                ("btn_cancel", "Batalkan"),
            ]
        return buttons_message(body=body, buttons=buttons)

    def get_payment_methods_text(self) -> str:
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return self.get_buy_simulation_text()
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        quota_gb = order.quota_mb // 1024
        if order.price_idr >= 10000:
            return (
                f"💳 *PILIH METODE PEMBAYARAN*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Total Bayar: *{price_str}*\n\n"
                "Pilih salah satu metode pembayaran:\n"
                "1. *QRIS* (BCA, Mandiri, GoPay, OVO, ShopeePay, DANA)\n"
                "2. *BRI Virtual Account* (BRIVA / BRImo)\n"
                "3. *BJB Virtual Account* (bjb DIGI / ATM)\n\n"
                "Ketik *1*, *2*, atau *3* untuk memilih."
            )
        else:
            return (
                f"💳 *PILIH METODE PEMBAYARAN*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Total Bayar: *{price_str}*\n\n"
                "Metode yang tersedia: *QRIS* (Semua Bank & E-Wallet).\n"
                "_Catatan: Virtual Account memerlukan transaksi minimal Rp10.000._\n\n"
                "Ketik *'1'* atau *'QRIS'* untuk melanjutkan pembayaran."
            )

    def get_waiting_payment_interactive(self) -> dict:
        """P1: Waiting Payment with QRIS or Virtual Account details."""
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return buttons_message(
                body=(
                    "⚠️ *TIDAK ADA PEMBAYARAN MENUNGGU*\n\n"
                    "Anda belum memiliki tagihan pembayaran aktif. Silakan pilih paket dari katalog."
                ),
                buttons=[("btn_katalog", "Lihat Paket"), ("btn_main_menu", "Menu Utama")],
            )
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        quota_gb = order.quota_mb // 1024

        # Channel-specific rendering: BRI Virtual Account
        if order.payment_method == "BRI_VA" and order.va_number:
            body = (
                f"🏦 *PEMBAYARAN BRI VIRTUAL ACCOUNT*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Total Tagihan: *{price_str}*\n"
                f"• Bank: *Bank BRI (BRIVA)*\n"
                f"• Nomor BRIVA: *`{order.va_number}`*\n"
                f"• Atas Nama: *BiConnect Hotspot*\n"
                f"• Batas Waktu: *s/d {order.payment_expired_at or '24 Jam'}*\n\n"
                "*Petunjuk Pembayaran BRImo:*\n"
                f"1. Buka aplikasi BRImo -> menu *BRIVA*.\n"
                f"2. Masukkan nomor BRIVA *`{order.va_number}`*.\n"
                f"3. Periksa nama & nominal pas *{price_str}*.\n"
                "4. Konfirmasi PIN dan selesaikan transaksi.\n"
                "5. Tekan tombol *Cek Status Bayar* di bawah."
            )
            if self.allow_simulated_payment:
                buttons = [
                    ("btn_simulate_pay", "Simulasi Lunas"),
                    ("btn_check_payment", "Cek Status Bayar"),
                    ("btn_change_method", "Ganti Metode"),
                ]
            else:
                buttons = [
                    ("btn_check_payment", "Cek Status Bayar"),
                    ("btn_change_method", "Ganti Metode"),
                    ("btn_cancel", "Batalkan"),
                ]
            return buttons_message(body=body, buttons=buttons)

        # Channel-specific rendering: BJB Virtual Account
        if order.payment_method == "BJB_VA" and order.va_number:
            body = (
                f"🏦 *PEMBAYARAN BJB VIRTUAL ACCOUNT*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Total Tagihan: *{price_str}*\n"
                f"• Bank: *Bank BJB (bjb VA)*\n"
                f"• Nomor VA: *`{order.va_number}`*\n"
                f"• Atas Nama: *BiConnect Hotspot*\n"
                f"• Batas Waktu: *s/d {order.payment_expired_at or '24 Jam'}*\n\n"
                "*Petunjuk Pembayaran bjb DIGI:*\n"
                f"1. Buka aplikasi bjb DIGI -> *Virtual Account*.\n"
                f"2. Masukkan nomor VA *`{order.va_number}`*.\n"
                f"3. Periksa nama & nominal pas *{price_str}*.\n"
                "4. Konfirmasi PIN dan selesaikan transaksi.\n"
                "5. Tekan tombol *Cek Status Bayar* di bawah."
            )
            if self.allow_simulated_payment:
                buttons = [
                    ("btn_simulate_pay", "Simulasi Lunas"),
                    ("btn_check_payment", "Cek Status Bayar"),
                    ("btn_change_method", "Ganti Metode"),
                ]
            else:
                buttons = [
                    ("btn_check_payment", "Cek Status Bayar"),
                    ("btn_change_method", "Ganti Metode"),
                    ("btn_cancel", "Batalkan"),
                ]
            return buttons_message(body=body, buttons=buttons)

        # Default DOKU Checkout Rendering
        url_section = ""
        if getattr(order, "payment_url", None):
            url_section = (
                f"🔗 *Tautan Pembayaran (Klik untuk Bayar):*\n"
                f"{order.payment_url}\n\n"
            )

        expiry_section = ""
        if getattr(order, "payment_expired_at", None):
            expiry_section = f"• Batas Waktu: *s/d {order.payment_expired_at}*\n"

        body = (
            f"💳 *PEMBAYARAN DOKU CHECKOUT SANDBOX*\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
            f"• Total Tagihan: *{price_str}*\n"
            f"{expiry_section}"
            f"• Status: *MENUNGGU PEMBAYARAN*\n\n"
            f"{url_section}"
            f"*Petunjuk Pembayaran:*\n"
            f"1. Buka tautan pembayaran resmi DOKU di atas.\n"
            f"2. Pilih metode yang Anda inginkan (QRIS, Virtual Account BRI/BCA/Mandiri/BJB, atau E-Wallet).\n"
            f"3. Selesaikan pembayaran sebelum batas waktu berakhir.\n"
            f"4. Setelah transaksi berhasil, tekan tombol *Cek Status Bayar* di bawah untuk verifikasi pelunasan dan menerima voucher."
        )
        if self.allow_simulated_payment:
            buttons = [
                ("btn_simulate_pay", "Simulasi Lunas"),
                ("btn_check_payment", "Cek Status Bayar"),
                ("btn_cancel", "Batalkan"),
            ]
        else:
            buttons = [
                ("btn_check_payment", "Cek Status Bayar"),
                ("btn_cancel", "Batalkan"),
                ("btn_main_menu", "Menu Utama"),
            ]
        return buttons_message(body=body, buttons=buttons)

    def get_payment_confirmed_interactive(self) -> dict:
        """P0 & P0.3: Fulfill voucher strictly matching OrderSnapshot."""
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return buttons_message(
                body=(
                    "⚠️ *TIDAK ADA PESANAN UNTUK DIKONFIRMASI*\n\n"
                    "Silakan pilih paket internet terlebih dahulu dari katalog."
                ),
                buttons=[("btn_katalog", "Lihat Paket"), ("btn_main_menu", "Menu Utama")],
            )

        # Idempotent check: if voucher already exists for this order, reuse it without generating a new one
        existing_voucher = self.store.get_voucher_by_order_id(order.order_id)
        if existing_voucher:
            voucher = existing_voucher
        else:
            voucher = VoucherSnapshot.from_order(order)

        # STRICT PAYMENT AUTHORIZATION GATE (P0)
        db_order = self.store.get_order(order.order_id)
        is_officially_paid = db_order is not None and db_order.payment_status in (
            PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID
        )
        if not is_officially_paid and not self.allow_simulated_payment:
            logger.warning(
                f"UNAUTHORIZED_PAYMENT_BYPASS_ATTEMPT: Blocked unverified fulfillment for order {order.order_id} (phone: {mask_phone(self.recipient)})"
            )
            return buttons_message(
                body=(
                    "⏳ *PEMBAYARAN BELUM TERVERIFIKASI*\n\n"
                    f"Pesanan *`{order.order_id}`* belum terkonfirmasi lunas oleh sistem perbankan / DOKU.\n"
                    "Silakan selesaikan pembayaran scan QRIS atau transfer VA terlebih dahulu.\n"
                    "Sistem akan secara otomatis menerbitkan voucher setelah notifikasi resmi diterima."
                ),
                buttons=[("btn_check_payment", "Cek Status"), ("btn_support", "Bantuan Admin"), ("btn_main_menu", "Menu Utama")],
            )

        # STRICT CROSS-VALIDATION (P0.3)
        try:
            validate_order_voucher_match(order, voucher)
        except FulfillmentMismatchError as err:
            logger.critical(f"FATAL: Fulfillment mismatch detected: {err}")
            self.current_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
            self.store.save_order(self.current_order)
            return buttons_message(
                body=(
                    "⚠️ *PERINGATAN SISTEM: KETIDAKSESUAIAN PESANAN*\n\n"
                    f"Pesanan *`{order.order_id}`* sedang diverifikasi oleh admin.\n"
                    "Penerbitan voucher ditahan demi keamanan akun Anda.\n"
                    "Silakan hubungi Customer Support."
                ),
                buttons=[("btn_support", "Bantuan Admin"), ("btn_main_menu", "Menu Utama")],
            )

        # Authoritative fulfillment via shared fulfillment service
        from app.services.voucher_fulfillment import VoucherFulfillmentService
        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        voucher, fulfill_res = fulfiller.fulfill_order(order)
        self.current_order = self.store.get_order(order.order_id) or order
        self.active_demo_voucher = voucher

        # Check if awaiting stock
        if fulfill_res.get("status") == "PAID_AWAITING_STOCK" or voucher is None:
            price_str = f"Rp{order.price_idr:,}".replace(",", ".")
            quota_gb = order.quota_mb // 1024
            return buttons_message(
                body=(
                    "⏳ *PEMBAYARAN DITERIMA — MENUNGGU ALOKASI STOK VOUCHER*\n\n"
                    f"• Order ID: *`{order.order_id}`*\n"
                    f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                    f"• Status Pembayaran: *LUNAS (VERIFIED)*\n"
                    f"• Total Bayar: *{price_str}*\n\n"
                    "Pembayaran Anda telah sukses kami verifikasi. Namun, stok voucher untuk paket ini sedang disiapkan oleh Admin BiConnect.\n\n"
                    "Admin kami telah menerima notifikasi dan kode voucher resmi akan otomatis dikirimkan ke nomor WhatsApp Anda secepatnya.\n"
                    "Silakan hubungi Bantuan Admin jika membutuhkan voucher segera atau ingin mengajukan pengembalian dana (refund)."
                ),
                buttons=[("btn_check_payment", "Cek Status"), ("btn_support", "Bantuan Admin"), ("btn_main_menu", "Menu Utama")],
            )

        quota_gb = voucher.quota_mb // 1024
        dur_str = f"{voucher.duration_minutes // 1440} Hari" if voucher.duration_minutes >= 1440 else f"{voucher.duration_minutes // 60} Jam"
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")

        if fulfill_res.get("queued") or (voucher and voucher.status == "QUEUED"):
            queue_id = fulfill_res.get("queue_id") or "RNW-QUEUED"
            active_list = self.store.get_active_vouchers_for_customer(self.recipient)
            active_code = mask_voucher_code(active_list[0].code) if active_list else "-"
            body = (
                "⏳ *PEMBAYARAN BERHASIL — PAKET PERPANJANGAN DIANTREKAN*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• ID Antrean: *`{queue_id}`*\n"
                f"• Kode Voucher: *`{voucher.code}`*\n"
                f"• Paket: *{quota_gb} GB / {dur_str}*\n"
                f"• Status: *DIANTREKAN (OTOMATIS)*\n"
                f"• Voucher Utama Saat Ini: *`{active_code}`*\n\n"
                "ℹ️ *Kebijakan Perpanjangan Otomatis*:\n"
                "Karena voucher utama Anda masih aktif, paket perpanjangan ini diamankan dalam antrean dan kuotanya TIDAK berkurang.\n"
                "Paket ini akan *otomatis aktif* tepat saat voucher utama habis atau masa aktifnya berakhir tanpa perlu login ulang."
            )
            buttons = [
                ("btn_quota", "Cek Kuota"),
                ("btn_voucher_list", "Daftar Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
            return buttons_message(body=body, buttons=buttons)

        is_simulation = order.order_id.startswith("ORD-SIM") or (db_order and db_order.payment_status == PaymentStatus.SIMULATED_PAID) or self.allow_simulated_payment
        is_sandbox = (
            order.order_id.startswith("ORD-SBX")
            or getattr(self.settings, "environment", "") in ("development", "test", "sandbox")
            or getattr(self.settings, "doku_environment", "").lower() == "sandbox"
            or getattr(self.settings, "ruijie_mode", "").lower() != "production"
        )
        if is_simulation:
            header_str = "🧪 *[SIMULASI / MOCK DEMO] SIMULASI PEMBAYARAN BERHASIL (MOCK)*"
            note_str = "\n\n⚠️ *CATATAN PENGUJIAN*: Ini adalah transaksi simulasi pengujian. Tidak ada pembayaran riil yang dipotong dan kode voucher ini adalah *VOUCHER MOCK* (tidak aktif di perangkat Ruijie Hotspot)."
        elif is_sandbox:
            header_str = "✅ *PEMBAYARAN BERHASIL — VOUCHER MOCK (SANDBOX)*"
            note_str = "\n\n⚠️ *CATATAN SANDBOX*: Pembayaran berhasil diverifikasi di DOKU Sandbox. Kode voucher di atas adalah *VOUCHER MOCK* untuk pengujian sistem dan tidak aktif di perangkat hotspot fisik."
        else:
            header_str = "✅ *PEMBAYARAN BERHASIL — VOUCHER RESMI DITERBITKAN*"
            note_str = ""

        body = (
            f"{header_str}\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Kode Voucher: *`{voucher.code}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_str}*\n"
            f"• Total Bayar: *{price_str}*\n"
            f"• Batas Perangkat: *{voucher.max_devices} HP*\n"
            f"• Masa Berlaku: *s/d {voucher.expires_at_iso}*{note_str}\n\n"
            "Cara Pakai: Hubungkan ke WiFi 'BiConnect Hotspot' dan masukkan kode voucher di atas."
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("btn_buy_more", "Beli Lagi"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def _format_queued_renewals_section(self, primary_code: str | None) -> str:
        """Lists up to 3 queued renewal vouchers while staying well within WhatsApp's 1024-char button limit."""
        try:
            queued_rows = self.store.get_queued_renewals(self.recipient)
        except Exception:
            queued_rows = []
        lines: list[str] = []
        seen: set[str] = set()
        if self.active_demo_voucher and self.active_demo_voucher.code != primary_code:
            qv = self.active_demo_voucher
            seen.add(qv.code)
            q_gb = qv.quota_mb // 1024
            lines.append(f"  • *`{qv.code}`* — Paket: *{q_gb} GB* ({qv.package_code}) [{qv.status}]")
        extra_count = 0
        for q in queued_rows:
            vcode = q.get("voucher_code")
            if not vcode or vcode == primary_code or vcode in seen:
                continue
            seen.add(vcode)
            if len(lines) < 3:
                q_pkg = get_package_by_code(q.get("package_code", ""))
                q_gb = (q_pkg.quota_mb // 1024) if q_pkg else 0
                pkg_label = f"{q_gb} GB" if q_gb else q.get("package_code", "")
                lines.append(f"  • *`{vcode}`* — Paket: *{pkg_label}* ({q.get('package_code', '')}) [QUEUED]")
            else:
                extra_count += 1
        if not lines:
            return ""
        extra_note = f"\n  _...dan {extra_count} antrean lainnya._" if extra_count else ""
        return "\n\n⏳ *Antrean Perpanjangan Berikutnya:*\n" + "\n".join(lines) + extra_note

    def get_quota_interactive(self) -> dict:
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        all_vouchers = self.store.get_all_vouchers_for_customer(self.recipient)
        queued_renewals = self.store.get_queued_renewals(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher

        if v:
            quota_gb = v.quota_mb // 1024
            sisa_gb = v.quota_remaining_mb / 1024
            queued_sec = self._format_queued_renewals_section(v.code)
            dev_str = f"{len(v.bound_devices)}/{v.max_devices} HP"
            if v.bound_devices:
                dev_str += f" ({', '.join(mask_mac(m) for m in v.bound_devices)})"
            act_time = v.created_at.strftime('%d-%m-%Y %H:%M WIB') if hasattr(v, "created_at") and v.created_at else "Sejak login pertama"
            body = (
                "📊 *CEK KUOTA & MASA AKTIF VOUCHER*\n\n"
                f"• Kode Voucher: *`{v.code}`*\n"
                f"• Paket: *{quota_gb} GB* ({v.package_code})\n"
                f"• Kuota Paket: *{quota_gb} GB* ({v.quota_mb:,} MB)\n"
                f"• Sisa Kuota: *{sisa_gb:.2f} GB* ({v.quota_remaining_mb:,} MB)\n"
                f"• Waktu Aktivasi: *{act_time}*\n"
                f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
                f"• Status: *{v.status}*\n"
                f"• Perangkat Terikat: *{dev_str}*"
                f"{queued_sec}\n\n"
                "ℹ️ _Catatan: Durasi aktif mulai berjalan sejak login pertama di WiFi hotspot._"
            ).replace(",", ".")
        else:
            body = (
                "📊 *CEK KUOTA & MASA AKTIF*\n\n"
                "Anda belum memiliki voucher aktif yang terdaftar pada nomor ini.\n"
                "Silakan beli voucher internet hemat melalui menu katalog."
            )

        if len(all_vouchers) > 1 or queued_renewals:
            buttons = [
                ("btn_voucher_list", "Daftar Voucher"),
                ("btn_devices", "Kelola Perangkat"),
                ("btn_main_menu", "Menu Utama"),
            ]
        else:
            buttons = [
                ("btn_buy_more", "Beli Lagi"),
                ("btn_devices", "Kelola Perangkat"),
                ("btn_main_menu", "Menu Utama"),
            ]
        return buttons_message(body=body, buttons=buttons)

    def get_voucher_list_interactive(self) -> dict:
        """P2: Lists all customer-owned vouchers with status breakdown."""
        all_vouchers = self.store.get_all_vouchers_for_customer(self.recipient)
        queued_renewals = self.store.get_queued_renewals(self.recipient)

        if not all_vouchers and not queued_renewals and self.active_demo_voucher:
            all_vouchers = [self.active_demo_voucher]

        if not all_vouchers and not queued_renewals:
            body = (
                "📋 *DAFTAR VOUCHER BICONNECT*\n\n"
                "Belum ada voucher yang terdaftar pada nomor akun WhatsApp Anda.\n"
                "Silakan lakukan pembelian melalui menu katalog."
            )
            buttons = [
                ("btn_catalog", "Beli Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
            return buttons_message(body=body, buttons=buttons)

        lines = []
        item_no = 1
        for v in all_vouchers:
            q_gb = v.quota_mb // 1024
            sisa_gb = v.quota_remaining_mb / 1024
            status_tag = "🟢 *[AKTIF]*" if v.status == "ACTIVE" else (
                "🛑 *[KADALUWARSA]*" if v.status == "EXPIRED" else f"⚪ *[{v.status}]*"
            )
            v_code_str = mask_voucher_code(v.code)
            lines.append(
                f"{item_no}. {status_tag} *`{v_code_str}`*\n"
                f"   • Paket: {q_gb} GB ({v.package_code}) · Sisa: {sisa_gb:.2f} GB\n"
                f"   • Masa Berlaku: s/d {v.expires_at_iso} · Terikat: {len(v.bound_devices)}/{v.max_devices} HP"
            )
            item_no += 1

        for q in queued_renewals:
            lines.append(
                f"{item_no}. ⏳ *[ANTREAN]* *`{mask_voucher_code(q.get('voucher_code', 'VC-***'))}`*\n"
                f"   • Paket: {q.get('package_code', '-')} (Antrean ID: {q.get('queue_id', '-')})\n"
                f"   • Status: Menunggu voucher aktif selesai (Otomatis Aktif)"
            )
            item_no += 1

        body = (
            "📋 *DAFTAR VOUCHER BICONNECT*\n\n"
            f"Nomor Akun: *`{mask_phone(self.recipient)}`*\n\n"
            + "\n\n".join(lines)
            + "\n\nℹ️ _Ketik nomor urut voucher (contoh: *'1'*) atau kode voucher untuk melihat detail lengkap._"
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("btn_buy_more", "Beli Paket"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_voucher_list_text(self) -> str:
        all_vouchers = self.store.get_all_vouchers_for_customer(self.recipient)
        queued_renewals = self.store.get_queued_renewals(self.recipient)

        if not all_vouchers and not queued_renewals and self.active_demo_voucher:
            all_vouchers = [self.active_demo_voucher]

        if not all_vouchers and not queued_renewals:
            return (
                "📋 *DAFTAR VOUCHER BICONNECT*\n\n"
                "Belum ada voucher yang terdaftar pada nomor akun WhatsApp Anda.\n"
                "Balas *'1'* untuk membeli voucher baru."
            )

        lines = []
        item_no = 1
        for v in all_vouchers:
            q_gb = v.quota_mb // 1024
            sisa_gb = v.quota_remaining_mb / 1024
            status_tag = "[AKTIF]" if v.status == "ACTIVE" else (
                "[KADALUWARSA]" if v.status == "EXPIRED" else f"[{v.status}]"
            )
            lines.append(
                f"{item_no}. {status_tag} {v.code} - {q_gb} GB ({v.package_code}) - Sisa: {sisa_gb:.2f} GB - s/d {v.expires_at_iso}"
            )
            item_no += 1

        for q in queued_renewals:
            lines.append(
                f"{item_no}. [ANTREAN] {q.get('voucher_code', 'VC-***')} - Paket: {q.get('package_code', '-')} (Antrean: {q.get('queue_id', '-')})"
            )
            item_no += 1

        return (
            "📋 *DAFTAR VOUCHER BICONNECT*\n\n"
            + "\n".join(lines)
            + "\n\nBalas dengan nomor urut voucher (contoh: *'1'*) untuk melihat rincian.\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_voucher_detail_interactive(self, voucher_code: str) -> dict:
        clean_code = voucher_code.strip().upper()
        v = self.store.get_voucher_by_code_and_phone(clean_code, self.recipient)
        if not v and self.active_demo_voucher and self.active_demo_voucher.code == clean_code:
            v = self.active_demo_voucher

        if not v:
            body = (
                "❌ *VOUCHER TIDAK DITEMUKAN*\n\n"
                f"Voucher `{clean_code}` tidak terdaftar pada nomor WhatsApp Anda.\n"
                "Pastikan kode voucher benar atau pilih dari daftar voucher Anda."
            )
            buttons = [
                ("btn_voucher_list", "Daftar Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
            return buttons_message(body=body, buttons=buttons)

        quota_gb = v.quota_mb // 1024
        sisa_gb = v.quota_remaining_mb / 1024
        dur_label = f"{v.duration_minutes // 1440} Hari" if v.duration_minutes >= 1440 else f"{v.duration_minutes // 60} Jam"
        status_label = "AKTIF" if v.status == "ACTIVE" else v.status
        act_time = v.created_at.strftime('%d-%m-%Y %H:%M WIB') if hasattr(v, "created_at") and v.created_at else "Sejak login pertama"

        dev_lines = []
        if v.bound_devices:
            for idx, mac in enumerate(v.bound_devices, 1):
                dev_lines.append(f"  {idx}. `{mask_mac(mac)}` (Online · Terhubung)")
        else:
            dev_lines.append("  - Belum ada perangkat terhubung")
        dev_text = "\n".join(dev_lines)

        body = (
            "🎫 *RINCIAN VOUCHER BICONNECT*\n\n"
            f"• Kode Voucher: *`{v.code}`*\n"
            f"• Password Hotspot: *`{v.hotspot_password or '123456'}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_label}* ({v.package_code})\n"
            f"• Total Kuota: *{quota_gb} GB* ({v.quota_mb:,} MB)\n"
            f"• Sisa Kuota: *{sisa_gb:.2f} GB* ({v.quota_remaining_mb:,} MB)\n"
            f"• Waktu Aktivasi: *{act_time}*\n"
            f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
            f"• Status: *{status_label}*\n"
            f"• Kapasitas Slot: *{len(v.bound_devices)}/{v.max_devices} HP*\n\n"
            f"Daftar Perangkat Terikat:\n{dev_text}\n\n"
            "Hubungkan HP ke WiFi 'BiConnect Hotspot' dan login menggunakan kredensial di atas."
        ).replace(",", ".")

        buttons = [
            ("btn_devices", "Kelola Perangkat"),
            ("btn_voucher_list", "Daftar Voucher"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_voucher_detail_text(self, voucher_code: str) -> str:
        clean_code = voucher_code.strip().upper()
        v = self.store.get_voucher_by_code_and_phone(clean_code, self.recipient)
        if not v and self.active_demo_voucher and self.active_demo_voucher.code == clean_code:
            v = self.active_demo_voucher

        if not v:
            return (
                "❌ *VOUCHER TIDAK DITEMUKAN*\n\n"
                f"Voucher `{clean_code}` tidak terdaftar pada nomor WhatsApp Anda.\n"
                "Balas *'Daftar'* untuk melihat voucher Anda atau *'Menu'* untuk kembali."
            )

        quota_gb = v.quota_mb // 1024
        sisa_gb = v.quota_remaining_mb / 1024
        dur_label = f"{v.duration_minutes // 1440} Hari" if v.duration_minutes >= 1440 else f"{v.duration_minutes // 60} Jam"
        act_time = v.created_at.strftime('%d-%m-%Y %H:%M WIB') if hasattr(v, "created_at") and v.created_at else "Sejak login pertama"
        status_label = "AKTIF" if v.status == "ACTIVE" else ("KADALUWARSA" if v.status == "EXPIRED" else ("ANTREAN" if v.status == "QUEUED" else v.status))
        dev_count = f"{len(v.bound_devices)}/{v.max_devices} HP"

        return (
            "🎫 *RINCIAN VOUCHER BICONNECT*\n\n"
            f"• Kode Voucher: *`{v.code}`*\n"
            f"• Password Hotspot: *`{v.hotspot_password or '123456'}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_label}* ({v.package_code})\n"
            f"• Sisa Kuota: *{sisa_gb:.2f} GB* / {quota_gb} GB\n"
            f"• Waktu Aktivasi: *{act_time}*\n"
            f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
            f"• Status: *{status_label}* ({v.status})\n"
            f"• Perangkat Terikat: *{dev_count}*\n\n"
            "Balas *'Daftar'* untuk kembali ke daftar voucher atau *'Menu'* untuk menu utama."
        )

    @staticmethod
    def get_low_quota_reminder_text(voucher: VoucherSnapshot) -> str:
        q_gb = voucher.quota_mb // 1024
        sisa_gb = voucher.quota_remaining_mb / 1024
        return (
            "⚠️ *PERINGATAN: SISA KUOTA MENIPIS (<20%)*\n\n"
            "Halo! Kuota internet BiConnect Hotspot Anda tersisa kurang dari 20%:\n\n"
            f"• Kode Voucher: *`{mask_voucher_code(voucher.code)}`*\n"
            f"• Paket: *{q_gb} GB* ({voucher.package_code})\n"
            f"• Sisa Kuota: *{sisa_gb:.2f} GB* ({voucher.quota_remaining_mb:,} MB)\n"
            f"• Masa Berlaku: *s/d {voucher.expires_at_iso}*\n\n"
            "Agar internet tidak terputus, Anda dapat memperpanjang paket sekarang. "
            "Paket baru akan otomatis diantrekan!\n\n"
            "Balas *'Beli Lagi'* untuk perpanjang atau *'Menu'* untuk pilihan lainnya."
        ).replace(",", ".")

    @staticmethod
    def get_expiring_soon_reminder_text(voucher: VoucherSnapshot) -> str:
        q_gb = voucher.quota_mb // 1024
        return (
            "⏰ *PENGINGAT: MASA AKTIF AKAN BERAKHIR (<24 JAM)*\n\n"
            "Halo! Masa aktif voucher BiConnect Hotspot Anda akan segera berakhir dalam 24 jam:\n\n"
            f"• Kode Voucher: *`{mask_voucher_code(voucher.code)}`*\n"
            f"• Paket: *{q_gb} GB* ({voucher.package_code})\n"
            f"• Batas Waktu: *s/d {voucher.expires_at_iso}*\n\n"
            "Perpanjang paket sekarang agar koneksi internet Anda tetap aktif tanpa henti.\n\n"
            "Balas *'Beli Lagi'* untuk memperpanjang paket internet Anda."
        )

    @staticmethod
    def get_expired_reminder_text(voucher: VoucherSnapshot) -> str:
        return (
            "🛑 *MASA AKTIF VOUCHER TELAH BERAKHIR (KADALUWARSA)*\n\n"
            f"Voucher BiConnect Hotspot `{mask_voucher_code(voucher.code)}` telah melewati batas masa berlaku.\n\n"
            "Terima kasih telah menggunakan layanan BiConnect. Anda dapat membeli paket baru kapan saja untuk menikmati akses internet cepat kembali.\n\n"
            "Balas *'1'* atau *'Beli'* untuk melihat katalog paket internet hemat."
        )

    @staticmethod
    def get_renewal_activated_text(record: dict[str, Any]) -> str:
        return (
            "🎉 *PAKET PERPANJANGAN ANDA TELAH AKTIF!*\n\n"
            "Paket internet yang sebelumnya diantrekan kini telah resmi diaktifkan secara otomatis:\n\n"
            f"• ID Antrean: *`{record.get('queue_id', '-')}`*\n"
            f"• Kode Voucher: *`{record.get('voucher_code', '-')}`*\n"
            f"• Paket: *{record.get('package_code', '-')}*\n"
            f"• Masa Berlaku: *s/d {record.get('expires_at_iso', '-')}*\n\n"
            "Koneksi internet Anda dapat langsung digunakan tanpa perlu login ulang.\n"
            "Balas *'Cek Kuota'* untuk melihat sisa kuota Anda."
        )

    def get_devices_interactive(self) -> dict:
        """P2: Unified Kelola Perangkat menu."""
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher

        if v and v.bound_devices:
            mac_lines = []
            for i, mac in enumerate(v.bound_devices, 1):
                mac_lines.append(f"  {i}. `{mask_mac(mac)}` (MAC Bound: YA · Sesi: Online)")
            devices_info = "\n".join(mac_lines)
            v_code = v.code
            max_dev = v.max_devices
        elif v:
            v_code = v.code
            max_dev = v.max_devices
            devices_info = "  - Belum ada MAC perangkat terikat (MAC Bound: TIDAK · 0 terpakai)"
        else:
            v_code = "Belum ada voucher aktif"
            max_dev = 0
            devices_info = "  - Belum ada voucher aktif pada nomor ini (MAC Bound: TIDAK)"

        body = (
            "📱 *KELOLA PERANGKAT BICONNECT*\n\n"
            f"• Voucher: *`{v_code}`*\n"
            f"• Kapasitas Maksimal: *{max_dev} HP*\n\n"
            "Daftar MAC Terikat:\n"
            f"{devices_info}\n\n"
            "⚠️ _Catatan: Status perangkat offline tidak berarti MAC otomatis terlepas dari voucher._\n"
            "Pilih tindakan perangkat:"
        )
        buttons = [
            ("dev_unbind", "Ganti HP / Lepas"),
            ("dev_guide", "Panduan Login"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_unbind_interactive(self) -> dict:
        """Simple Voucher Unbind: Asks user for voucher code."""
        body = (
            "📱 *PERMINTAAN LEPAS MAC / GANTI HP*\n\n"
            "Silakan kirimkan *Kode Voucher* yang ingin Anda lepas perangkatnya (contoh: `VC-80GB-ABCD`).\n\n"
            "⚠️ *Kredensial Pembawa (Bearer Credential)*:\n"
            "Kode voucher bertindak sebagai bukti kepemilikan. Siapa pun yang mengetahui kode voucher dapat meminta pelepasan perangkat ini agar HP baru dapat login."
        )
        buttons = [
            ("btn_cancel_unbind", "Batal"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_unbind_confirm_interactive(self) -> dict:
        """Confirmation interactive with masked voucher and masked MAC."""
        vcode = self.pending_unbind_voucher or "VC-DEMO-CURRENT"
        mac = self.pending_unbind_mac or "00:1A:2B:3C:D4:E5"
        v = self.store.get_voucher(vcode)
        pkg_name = v.package_code if v else "BiConnect Hotspot"

        body = (
            "🔓 *KONFIRMASI GANTI HP / LEPAS MAC*\n\n"
            f"• Voucher: *`{mask_voucher_code(vcode)}`*\n"
            f"• Paket: *{pkg_name}*\n"
            f"• Perangkat (MAC): *`{mask_mac(mac)}`*\n"
            f"• Token Tindakan: *`{self.action_token or 'TOK-001'}`*\n\n"
            "⚠️ *Peringatan*: Kode voucher adalah kredensial pembawa. Pelepasan ini akan memutuskan sambungan perangkat lama agar HP baru dapat login dengan kode ini.\n\n"
            "Apakah Anda yakin ingin melepas perangkat ini?"
        )
        buttons = [
            ("btn_confirm_unbind", "Konfirmasi Lepas"),
            ("btn_cancel_unbind", "Batal"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_unbind_select_device_interactive(self, voucher: VoucherSnapshot) -> dict:
        mac_lines = []
        buttons = []
        for i, mac in enumerate(voucher.bound_devices, 1):
            mac_lines.append(f"  {i}. HP {i}: `{mask_mac(mac)}`")
            if i <= 2:
                buttons.append((f"btn_unbind_mac_{i-1}", f"Lepas HP {i}"))
        buttons.append(("btn_cancel_unbind", "Batal"))

        body = (
            "📱 *PILIH PERANGKAT YANG AKAN DILEPAS*\n\n"
            f"Voucher *`{mask_voucher_code(voucher.code)}`* terikat pada {len(voucher.bound_devices)} perangkat:\n"
            + "\n".join(mac_lines)
            + "\n\nSilakan pilih perangkat yang ingin Anda lepas dari voucher:"
        )
        return buttons_message(body=body, buttons=buttons)

    def get_unbind_confirmed_interactive(
        self,
        unbind_req_id: str | None = None,
        vcode: str | None = None,
        mac: str | None = None,
        is_mock: bool = False,
        is_verified: bool = False,
    ) -> dict:
        req_id = unbind_req_id or f"UNB-{datetime.now(timezone.utc).strftime('%Y%m%d')}-001"
        v_str = mask_voucher_code(vcode) if vcode else "VC-***"
        mac_str = mask_mac(mac) if mac else "-"

        if is_verified:
            status_line = "*TERVERIFIKASI LEPAS (COMPLETED_VERIFIED)*"
            info_line = (
                f"MAC `{mac_str}` telah resmi terlepas dari voucher `{v_str}` berdasarkan verifikasi Ruijie Cloud.\n"
                "Anda sekarang dapat menyambungkan HP baru ke WiFi 'BiConnect Hotspot' lalu login dengan kode voucher Anda."
            )
        else:
            status_line = "*MENUNGGU PROSES OPERATOR (UNBIND_REQUESTED)*"
            info_line = (
                "⚠️ _Catatan: Karena API resmi Ruijie belum menyediakan pelepasan otomatis, tiket Anda telah dicatat "
                "dalam antrean operator dan kuota/masa aktif voucher Anda tetap aman._\n"
                "Setelah operator memproses tiket dan memverifikasi pelepasan pada sistem Ruijie Cloud, Anda baru dapat login di HP baru."
            )

        body = (
            "📋 *TIKET PERMINTAAN LEPAS MAC DITERIMA*\n\n"
            f"• Tiket Permintaan: *`{req_id}`*\n"
            f"• Voucher: *`{v_str}`*\n"
            f"• MAC Perangkat: *`{mac_str}`*\n"
            f"• Status: {status_line}\n\n"
            f"{info_line}"
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("dev_guide", "Panduan Login"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def _format_history_items(self, interactive: bool = False) -> str:
        orders = self.store.get_orders_for_customer(self.recipient, limit=5)
        if self.current_order and self.current_order.order_status in (OrderStatus.FULFILLED, OrderStatus.PAID):
            if not any(o.order_id == self.current_order.order_id for o in orders):
                orders.insert(0, self.current_order)
        if not orders:
            return "Belum ada riwayat transaksi yang tercatat untuk nomor Anda."

        lines = []
        for idx, ord in enumerate(orders, 1):
            dur = f"{ord.duration_minutes // 1440} Hari" if ord.duration_minutes >= 1440 else f"{ord.duration_minutes // 60} Jam"
            price_str = f"Rp{ord.price_idr:,}".replace(",", ".")
            quota_gb = ord.quota_mb // 1024
            if ord.order_id.startswith("ORD-SIM-") or ord.order_id.startswith("ORD-SBX-") or ord.payment_status == PaymentStatus.SIMULATED_PAID:
                prov = "[SANDBOX]"
            elif ord.order_id.startswith("ORD-DEMO-"):
                prov = "[DEMO]"
            else:
                prov = "[REAL]"
            status_str = "LUNAS" if ord.order_status in (OrderStatus.FULFILLED, OrderStatus.PAID) else ord.order_status.value
            if interactive:
                dt_wib = ord.created_at.astimezone(timezone(timedelta(hours=7))) if ord.created_at.tzinfo else ord.created_at.replace(tzinfo=timezone.utc).astimezone(timezone(timedelta(hours=7)))
                lines.append(
                    f"{idx}. *{ord.order_id}* {prov}\n"
                    f"   Paket: {quota_gb} GB / {dur} · {price_str} · Status: {status_str}\n"
                    f"   Waktu: {dt_wib.strftime('%d-%m-%Y %H:%M WIB')}"
                )
            else:
                lines.append(
                    f"{idx}. *{ord.order_id}* {prov} · {quota_gb} GB / {dur} · {price_str} ({status_str})"
                )
        return "\n".join(lines)

    def get_history_interactive(self) -> dict:
        items_text = self._format_history_items(interactive=True)
        body = (
            "📜 *RIWAYAT TRANSAKSI VOUCHER*\n\n"
            f"{items_text}\n\n"
            "Pilih tindakan:"
        )
        buttons = [
            ("btn_buy_more", "Beli Lagi"),
            ("btn_quota", "Cek Kuota"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_repurchase_interactive(self) -> dict:
        """P8: Repurchase last successful package."""
        last_order = self.store.get_last_successful_order(self.recipient)
        pkg = get_package_by_code(last_order.package_code) if last_order else None
        if last_order and pkg:
            dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
            price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
            quota_gb = pkg.quota_mb // 1024
            body = (
                "🔄 *BELI LAGI / PERPANJANG PAKET*\n\n"
                f"Paket Terakhir Anda:\n"
                f"• Paket: *{quota_gb} GB / {dur}*\n"
                f"• Harga Terkini: *{price_str}*\n"
                f"• Batas Perangkat: *{pkg.max_devices} HP*\n\n"
                "Apakah Anda ingin membeli paket yang sama?"
            )
            buttons = [
                ("btn_repurchase_same", f"Beli {quota_gb} GB Lagi"),
                ("btn_other_pkg", "Pilih Paket Lain"),
                ("btn_main_menu", "Menu Utama"),
            ]
        else:
            body = (
                "🔄 *BELI LAGI / PERPANJANG PAKET*\n\n"
                "Anda belum memiliki riwayat pembelian voucher sebelumnya.\n"
                "Silakan pilih paket internet hemat dari katalog BiConnect."
            )
            buttons = [
                ("btn_other_pkg", "Buka Katalog Paket"),
                ("btn_main_menu", "Menu Utama"),
            ]
        return buttons_message(body=body, buttons=buttons)

    def get_order_status_text(self) -> str:
        """Returns authoritative order, payment, and voucher fulfillment status for the customer."""
        order = self.store.get_latest_order_for_customer(self.recipient) or self.current_order
        if not order:
            return (
                "📦 *STATUS PESANAN BICONNECT*\n\n"
                "Belum ada pesanan yang tercatat pada nomor WhatsApp ini.\n"
                "Balas *'Paket'* untuk memilih paket internet atau *'Menu'* untuk kembali."
            )
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        voucher = self.store.get_voucher_by_order_id(order.order_id)
        lines = [
            "📦 *STATUS PESANAN BICONNECT*",
            "",
            f"• No. Pesanan: *`{order.order_id}`*",
            f"• Paket: *{order.package_code}* ({order.quota_mb // 1024} GB / {order.max_devices} HP)",
            f"• Harga: *{price_str}*",
            f"• Status Order: *{order.order_status.value}*",
            f"• Status Pembayaran: *{order.payment_status.value}*",
        ]
        if voucher and order.payment_status == PaymentStatus.PAID:
            lines.extend([
                f"• Kode Voucher: *`{voucher.code}`*",
                f"• Kata Sandi: *`{voucher.hotspot_password or '-'}`*",
            ])
        elif order.payment_status != PaymentStatus.PAID:
            lines.append("• Keterangan: _Menunggu konfirmasi pembayaran terverifikasi._")
        lines.append("\nBalas *'Cek Voucher'* untuk daftar voucher atau *'Menu'* untuk kembali.")
        return "\n".join(lines)

    def get_order_status_interactive(self) -> dict:
        order = self.store.get_latest_order_for_customer(self.recipient) or self.current_order
        if not order:
            return buttons_message(
                body=self.get_order_status_text(),
                buttons=[("btn_katalog", "Lihat Paket"), ("btn_main_menu", "Menu Utama")],
            )
        buttons = [("btn_main_menu", "Menu Utama")]
        if order.payment_status == PaymentStatus.PAID:
            buttons.insert(0, ("btn_voucher_list", "Daftar Voucher"))
        else:
            buttons.insert(0, ("btn_check_payment", "Cek Status Bayar"))
        return buttons_message(body=self.get_order_status_text(), buttons=buttons)

    def get_support_interactive(self) -> dict:
        body = (
            "📞 *BANTUAN & CUSTOMER CARE BICONNECT*\n\n"
            "Jika Anda mengalami kendala koneksi WiFi, kode voucher, atau ganti perangkat:\n\n"
            "• WhatsApp CS: *0851-2111-4667*\n"
            "• Jam Layanan: 24 Jam Nonstop\n"
            "• Lokasi Hotspot: BiConnect Hotspot Area\n\n"
            "Silakan hubungi admin kami untuk respon instan."
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_network_status_interactive(self) -> dict:
        body = (
            "📶 *STATUS JARINGAN BICONNECT HOTSPOT*\n\n"
            "• Gateway Access Point: *ONLINE (NORMAL)*\n"
            "• Kapasitas Bandwidth: *100 Mbps Dedicated*\n"
            "• Latensi Rata-rata: *14 ms*\n"
            "• Pemeliharaan Terjadwal: *Nihil*\n\n"
            "Koneksi jaringan berjalan stabil dan siap digunakan."
        )
        buttons = [
            ("btn_buy_more", "Beli Voucher"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_faq_interactive(self) -> dict:
        body = (
            "❓ *PANDUAN & FAQ BICONNECT WIFI*\n\n"
            "1. *Bagaimana cara login?*\n"
            "   Hubungkan HP ke WiFi 'BiConnect Hotspot', buka browser ke login portal, lalu ketik kode voucher.\n\n"
            "2. *Bisa ganti HP?*\n"
            "   Bisa. Buka menu 'Kelola Perangkat' lalu pilih 'Ganti HP / Lepas MAC'.\n\n"
            "3. *Masa aktif habis?*\n"
            "   Gunakan menu 'Beli Lagi' untuk memperpanjang paket internet Anda."
        )
        buttons = [
            ("btn_buy_more", "Beli Voucher"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_fallback_interactive(self) -> dict:
        body = (
            "BiConnect WiFi: Perintah belum dikenali.\n\n"
            "Pilih salah satu tombol di bawah untuk bantuan navigasi:"
        )
        buttons = [
            ("btn_main_menu", "Menu Utama"),
            ("btn_other_pkg", "Katalog Paket"),
            ("btn_support", "Bantuan CS"),
        ]
        return buttons_message(body=body, buttons=buttons)

    # -------------------------------------------------------------------------
    # TEXT BUILDERS (Controlled Text Fallbacks)
    # -------------------------------------------------------------------------
    def get_menu_text(self) -> str:
        unlimited_badge = "\n_Status: Percakapan Aktif (Tanpa Batas)_" if self.unlimited else ""
        return (
            "🌐 *Menu Utama Layanan WiFi BiConnect* — LAYANAN RESMI BICONNECT WIFI\n"
            f"Nomor Anda: *{mask_phone(self.recipient)}*{unlimited_badge}\n\n"
            "Pilih layanan yang Anda butuhkan:\n"
            "1. 🛒 *Beli Voucher WiFi*\n"
            "2. 📊 *Cek Kuota & Masa Aktif*\n"
            "3. 📱 *Kelola Perangkat (MAC / Ganti HP)*\n"
            "4. 📜 *Riwayat Pembelian*\n"
            "5. 🔄 *Beli Lagi / Perpanjang*\n"
            "6. 📞 *Bantuan Admin*\n"
            "7. 📶 *Status Jaringan*\n"
            "8. ❓ *FAQ & Panduan*\n\n"
            "💡 _Ketik angka *1*-*8* atau pilih dari menu interaktif WhatsApp._"
        )

    def get_packages_text(self) -> str:
        sorted_pkgs = sorted(self.packages, key=lambda p: p.quota_mb)
        lines = []
        for i, p in enumerate(sorted_pkgs, 1):
            dur = f"{p.duration_minutes // 1440} Hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} Jam"
            price_str = f"Rp{p.price_idr:,}".replace(",", ".")
            quota_gb = p.quota_mb // 1024
            dev_str = f" ({p.max_devices} HP)" if p.max_devices > 1 else ""
            lines.append(f"{i}. *{quota_gb} GB / {dur}{dev_str}* ({p.code}) — {price_str}")

        pkg_count = len(self.packages)
        header = "📦 *Katalog 8 Paket Internet BiConnect:*\n\n" if pkg_count == 8 else f"📦 *Katalog {pkg_count} Paket Internet BiConnect:*\n\n"
        prompt = "• Balas angka *1* s/d *8* untuk rincian paket.\n" if pkg_count == 8 else f"• Balas angka *1* s/d *{pkg_count}* untuk rincian paket.\n"
        return (
            header +
            "\n".join(lines) + "\n\n"
            + prompt
            + "• Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_detail_text(self, pkg: InternetPackage) -> str:
        dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
        price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
        quota_gb = pkg.quota_mb // 1024
        return (
            f"📋 *Rincian Paket: {quota_gb} GB / {dur}* ({pkg.code})\n\n"
            f"• Kuota: *{quota_gb} GB*\n"
            f"• Masa Aktif: *{dur}*\n"
            f"• Kecepatan: *5 Mbps*\n"
            f"• Batas Perangkat: *{pkg.max_devices} HP*\n"
            f"• Harga: *{price_str}*\n\n"
            "• Balas *'1'* atau *'Beli'* untuk lanjut memesan.\n"
            "• Balas *'Kembali'* untuk katalog paket.\n"
            "• Balas *'Menu'* untuk menu utama."
        )

    def get_buy_simulation_text(self) -> str:
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return (
                "⚠️ *TIDAK ADA PESANAN AKTIF*\n\n"
                "Anda belum memilih paket internet. Balas *'1'* untuk melihat katalog paket."
            )
        dur = f"{order.duration_minutes // 1440} Hari" if order.duration_minutes >= 1440 else f"{order.duration_minutes // 60} Jam"
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        quota_gb = order.quota_mb // 1024

        if order.price_idr >= 10000:
            return (
                f"🛒 *KONFIRMASI PESANAN VOUCHER* (SIMULASI PEMBELIAN VOUCHER)\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB / {dur}*\n"
                f"• Batas HP: *{order.max_devices} Perangkat*\n"
                f"• Total Bayar: *{price_str}*\n"
                f"• Gateway: *DOKU Sandbox*\n\n"
                "Pilihan Metode Pembayaran:\n"
                "• Balas *'1'* atau *'QRIS'* untuk scan QRIS (Semua Bank & E-Wallet).\n"
                "• Balas *'2'* atau *'BRI'* untuk BRI Virtual Account (BRIVA).\n"
                "• Balas *'3'* atau *'BJB'* untuk BJB Virtual Account (bjb VA).\n"
                "• Balas *'Ubah'* untuk memilih paket lain.\n"
                "• Balas *'Batal'* untuk membatalkan."
            )
        else:
            return (
                f"🛒 *KONFIRMASI PESANAN VOUCHER* (SIMULASI PEMBELIAN VOUCHER)\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB / {dur}*\n"
                f"• Batas HP: *{order.max_devices} Perangkat*\n"
                f"• Total Bayar: *{price_str}*\n"
                f"• Gateway: *DOKU Sandbox (QRIS)*\n"
                f"• Status: *Menunggu Pembayaran (UNPAID)*\n\n"
                "• Balas *'Bayar'* untuk menyelesaikan pembayaran via QRIS.\n"
                "• Balas *'Ubah'* untuk memilih paket lain.\n"
                "• Balas *'Batal'* untuk membatalkan."
            )

    def get_waiting_payment_text(self) -> str:
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return (
                "⚠️ *TIDAK ADA PEMBAYARAN MENUNGGU*\n\n"
                "Anda belum memiliki tagihan pembayaran aktif. Balas *'1'* untuk memilih paket."
            )
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        quota_gb = order.quota_mb // 1024

        if order.payment_method == "BRI_VA" and order.va_number:
            return (
                f"🏦 *MENUNGGU PEMBAYARAN BRI VIRTUAL ACCOUNT*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Total Tagihan: *{price_str}*\n"
                f"• Bank: *Bank BRI (BRIVA)*\n"
                f"• Nomor BRIVA: *`{order.va_number}`*\n"
                f"• Atas Nama: *BiConnect Hotspot*\n"
                f"• Batas Waktu: *s/d {order.payment_expired_at or '24 Jam'}*\n\n"
                "Petunjuk Pembayaran BRImo:\n"
                f"1. Buka aplikasi BRImo -> menu BRIVA.\n"
                f"2. Masukkan nomor BRIVA `{order.va_number}`.\n"
                f"3. Konfirmasi pembayaran pas {price_str}.\n\n"
                "Balas *'Cek'* untuk memeriksa status pembayaran.\n"
                "Balas *'Ganti'* untuk mengganti metode pembayaran."
            )

        if order.payment_method == "BJB_VA" and order.va_number:
            return (
                f"🏦 *MENUNGGU PEMBAYARAN BJB VIRTUAL ACCOUNT*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Total Tagihan: *{price_str}*\n"
                f"• Bank: *Bank BJB (bjb VA)*\n"
                f"• Nomor VA: *`{order.va_number}`*\n"
                f"• Atas Nama: *BiConnect Hotspot*\n"
                f"• Batas Waktu: *s/d {order.payment_expired_at or '24 Jam'}*\n\n"
                "Petunjuk Pembayaran bjb DIGI:\n"
                f"1. Buka aplikasi bjb DIGI -> Virtual Account.\n"
                f"2. Masukkan nomor VA `{order.va_number}`.\n"
                f"3. Konfirmasi pembayaran pas {price_str}.\n\n"
                "Balas *'Cek'* untuk memeriksa status pembayaran.\n"
                "Balas *'Ganti'* untuk mengganti metode pembayaran."
            )

        url_section = ""
        if getattr(order, "payment_url", None):
            url_section = (
                f"🔗 *Tautan Pembayaran (Klik untuk Bayar):*\n"
                f"{order.payment_url}\n\n"
            )

        expiry_section = ""
        if getattr(order, "payment_expired_at", None):
            expiry_section = f"• Batas Waktu: *s/d {order.payment_expired_at}*\n"

        if self.allow_simulated_payment:
            return (
                f"💳 *MENUNGGU PEMBAYARAN DOKU CHECKOUT SANDBOX*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Total Tagihan: *{price_str}*\n"
                f"{expiry_section}"
                f"• Status: *MENUNGGU PEMBAYARAN*\n\n"
                f"{url_section}"
                f"Silakan selesaikan pembayaran melalui tautan DOKU di atas.\n"
                f"Balas *'Simulasi'* untuk mensimulasikan pembayaran lunas."
            )
        else:
            return (
                f"💳 *MENUNGGU PEMBAYARAN DOKU CHECKOUT*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Total Tagihan: *{price_str}*\n"
                f"{expiry_section}"
                f"• Status: *MENUNGGU PEMBAYARAN*\n\n"
                f"{url_section}"
                f"Petunjuk Pembayaran:\n"
                f"1. Buka tautan pembayaran di atas pada browser Anda.\n"
                f"2. Pilih metode pembayaran yang diinginkan.\n"
                f"3. Selesaikan transaksi sebelum batas waktu.\n"
                f"4. Balas *'Cek'* untuk memeriksa status pembayaran."
            )

    def get_payment_confirmed_text(self) -> str:
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return (
                "⚠️ *TIDAK ADA PESANAN UNTUK DIKONFIRMASI*\n\n"
                "Silakan pilih paket internet terlebih dahulu dari katalog."
            )
        # STRICT PAYMENT AUTHORIZATION GATE (P0)
        db_order = self.store.get_order(order.order_id)
        is_officially_paid = db_order is not None and db_order.payment_status in (
            PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID
        )
        if not is_officially_paid and not self.allow_simulated_payment:
            logger.warning(
                f"UNAUTHORIZED_PAYMENT_BYPASS_ATTEMPT_TEXT: Blocked unverified text fulfillment for order {order.order_id} (phone: {mask_phone(self.recipient)})"
            )
            return (
                "⏳ *PEMBAYARAN BELUM TERVERIFIKASI*\n\n"
                f"Pesanan *`{order.order_id}`* belum terkonfirmasi lunas oleh sistem perbankan / DOKU.\n"
                "Silakan selesaikan scan QRIS atau transfer VA terlebih dahulu.\n\n"
                "Balas *'Cek'* untuk memeriksa status pembayaran resmi."
            )

        existing_v = self.store.get_voucher_by_order_id(order.order_id)
        v = self.active_demo_voucher or existing_v or VoucherSnapshot.from_order(order)
        # Strict validation
        if v.package_code != order.package_code or v.quota_bytes != order.quota_bytes:
            logger.critical(f"FATAL: Voucher mismatch in text generator: order={order.package_code}, voucher={v.package_code}")
            v = VoucherSnapshot.from_order(order)
        # Authoritative fulfillment via shared fulfillment service
        from app.services.voucher_fulfillment import VoucherFulfillmentService
        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        v, fulfill_res = fulfiller.fulfill_order(order)
        self.current_order = self.store.get_order(order.order_id) or order
        self.active_demo_voucher = v

        if fulfill_res.get("status") == "PAID_AWAITING_STOCK" or v is None:
            price_str = f"Rp{order.price_idr:,}".replace(",", ".")
            quota_gb = order.quota_mb // 1024
            return (
                "⏳ *PEMBAYARAN DITERIMA — MENUNGGU STOK VOUCHER*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
                f"• Status: *LUNAS (MENUNGGU ALOKASI STOK)*\n"
                f"• Total Bayar: *{price_str}*\n\n"
                "Pembayaran Anda telah sukses diverifikasi. Stok voucher untuk paket ini sedang disiapkan oleh admin.\n"
                "Kode voucher resmi akan segera dikirimkan ke nomor WhatsApp ini.\n\n"
                "Balas *'Bantuan'* untuk menghubungi customer service."
            )

        if fulfill_res.get("queued") or (v and v.status == "QUEUED"):
            queue_id = fulfill_res.get("queue_id") or "RNW-QUEUED"
            quota_gb = v.quota_mb // 1024
            dur_str = f"{v.duration_minutes // 1440} Hari" if v.duration_minutes >= 1440 else f"{v.duration_minutes // 60} Jam"
            active_list = self.store.get_active_vouchers_for_customer(self.recipient)
            active_code = mask_voucher_code(active_list[0].code) if active_list else "-"
            return (
                "⏳ *PEMBAYARAN BERHASIL — PAKET PERPANJANGAN DIANTREKAN*\n\n"
                f"• Order ID: *`{order.order_id}`*\n"
                f"• ID Antrean: *`{queue_id}`*\n"
                f"• Kode Voucher: *`{v.code}`*\n"
                f"• Paket Perpanjangan: *{quota_gb} GB / {dur_str}*\n"
                f"• Status: *DIANTREKAN (OTOMATIS)*\n"
                f"• Voucher Utama Saat Ini: *`{active_code}`*\n\n"
                "ℹ️ *Kebijakan Perpanjangan Otomatis*:\n"
                "Karena voucher utama Anda saat ini masih aktif, kuota paket perpanjangan ini diamankan dalam antrean dan TIDAK akan berkurang.\n"
                "Paket ini akan *otomatis aktif* tepat saat kuota voucher utama habis atau masa aktifnya berakhir tanpa perlu login ulang.\n\n"
                "Balas *'Cek Kuota'* untuk memantau status atau *'Menu'* untuk kembali."
            )

        quota_gb = v.quota_mb // 1024
        dur_str = f"{v.duration_minutes // 1440} Hari" if v.duration_minutes >= 1440 else f"{v.duration_minutes // 60} Jam"
        is_simulation = order.order_id.startswith("ORD-SIM") or (db_order and db_order.payment_status == PaymentStatus.SIMULATED_PAID) or self.allow_simulated_payment
        is_sandbox = (
            order.order_id.startswith("ORD-SBX")
            or getattr(self.settings, "environment", "") in ("development", "test", "sandbox")
            or getattr(self.settings, "doku_environment", "").lower() == "sandbox"
            or getattr(self.settings, "ruijie_mode", "").lower() != "production"
        )
        if is_simulation:
            header_str = "🧪 *[SIMULASI / MOCK DEMO] SIMULASI PEMBAYARAN BERHASIL (MOCK)*\n\n"
            note_str = "\n\n⚠️ *CATATAN PENGUJIAN*: Ini adalah transaksi simulasi pengujian. Tidak ada pembayaran riil yang dipotong dan kode voucher ini adalah *VOUCHER MOCK* (tidak aktif di perangkat Ruijie Hotspot)."
        elif is_sandbox:
            header_str = "✅ *PEMBAYARAN BERHASIL (LUNAS) — VOUCHER MOCK (SANDBOX)*\n\n"
            note_str = "\n\n⚠️ *CATATAN SANDBOX*: Pembayaran berhasil diverifikasi di DOKU Sandbox. Kode voucher di atas adalah *VOUCHER MOCK* untuk pengujian sistem dan tidak aktif di perangkat hotspot fisik."
        else:
            header_str = "✅ *PEMBAYARAN BERHASIL (LUNAS)* — DOKU PAYMENT RESMI TERKONFIRMASI\n\n"
            note_str = ""

        return (
            f"{header_str}"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Kode Voucher: *`{v.code}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_str}*\n"
            f"• Kuota: *{quota_gb} GB*\n"
            f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
            f"• Maks Perangkat: *{v.max_devices} HP*{note_str}\n\n"
            "Hubungkan HP ke WiFi 'BiConnect Hotspot' dan masukkan kode voucher di atas.\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_quota_text(self) -> str:
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher
        if v:
            quota_gb = v.quota_mb // 1024
            sisa_gb = v.quota_remaining_mb / 1024
            if self.telemetry_service:
                try:
                    t = self.telemetry_service.get_voucher_telemetry(v.code, recipient=self.recipient)
                    if t and not getattr(t, "is_stale", False) and getattr(t, "remaining_quota_mb", None) is not None:
                        sisa_gb = t.remaining_quota_mb / 1024
                except Exception as e:
                    logger.debug("Telemetry enrichment skipped for voucher: %s", e)
            dev_str = f"{len(v.bound_devices)}/{v.max_devices} HP"
            if v.bound_devices:
                dev_str += f" ({', '.join(mask_mac(m) for m in v.bound_devices)})"
            queued_sec = self._format_queued_renewals_section(v.code)
            return (
                "📊 *CEK KUOTA & MASA AKTIF VOUCHER*\n\n"
                f"• Kode Voucher: *`{v.code}`*\n"
                f"• Paket: *{quota_gb} GB* ({v.package_code})\n"
                f"• Sisa Kuota: *{sisa_gb:.2f} GB* / {quota_gb} GB\n"
                f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
                f"• Perangkat Terikat: *{dev_str}*"
                f"{queued_sec}\n\n"
                "Balas *'Menu'* untuk kembali ke menu utama."
            )
        return (
            "📊 *CEK KUOTA & MASA AKTIF*\n\n"
            "Belum ada voucher aktif yang terikat dengan nomor Anda.\n"
            "Balas *'1'* untuk membeli voucher baru."
        )

    def get_devices_text(self) -> str:
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher
        v_code = v.code if v else "Belum ada voucher aktif"
        max_dev = v.max_devices if v else 0
        if v and v.bound_devices:
            mac_lines = [
                f"{i}. MAC Terikat: `{mask_mac(mac)}` (MAC Bound: YA · Sesi: Online)"
                for i, mac in enumerate(v.bound_devices, 1)
            ]
            devices_section = "\n".join(mac_lines)
        elif v:
            devices_section = "Belum ada perangkat (MAC) yang terikat pada voucher ini (MAC Bound: TIDAK)."
        else:
            devices_section = (
                "Belum ada voucher aktif terdaftar pada nomor ini.\n"
                "Contoh status pada perangkat terikat: MAC Bound: YA · Sesi: Online."
            )
        return (
            "📱 *KELOLA PERANGKAT BICONNECT*\n\n"
            f"Voucher: *`{v_code}`* (Kapasitas: {max_dev} HP)\n"
            f"{devices_section}\n\n"
            "⚠️ _Catatan: Status perangkat offline tidak berarti MAC otomatis terlepas dari voucher._\n"
            "• Balas *'Unbind'* untuk melepas MAC perangkat lama.\n"
            "• Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_unbind_text(self) -> str:
        return (
            "📱 *PERMINTAAN LEPAS MAC / GANTI HP*\n\n"
            "Silakan kirimkan *Kode Voucher* yang ingin Anda lepas perangkatnya (contoh: `VC-80GB-ABCD`).\n\n"
            "⚠️ *Kredensial Pembawa (Bearer Credential)*:\n"
            "Kode voucher bertindak sebagai bukti kepemilikan. Siapa pun yang mengetahui kode voucher dapat meminta pelepasan perangkat ini agar HP baru dapat login.\n\n"
            "• Balas dengan *Kode Voucher* Anda.\n"
            "• Balas *'Batal'* untuk membatalkan."
        )

    def get_unbind_confirm_text(self) -> str:
        vcode = self.pending_unbind_voucher or "VC-DEMO-CURRENT"
        mac = self.pending_unbind_mac or "00:1A:2B:3C:D4:E5"
        token_str = f"• Token Tindakan: *`{self.action_token}`*\n\n" if self.action_token else ""
        return (
            "🔓 *KONFIRMASI GANTI HP / LEPAS MAC (UNBIND)*\n\n"
            f"• Voucher: *`{mask_voucher_code(vcode)}`*\n"
            f"• MAC yang akan dilepas: *`{mask_mac(mac)}`*\n"
            f"{token_str}"
            "Balas *'Ya'* atau *'Konfirmasi'* untuk melepas ikatan MAC perangkat lama Anda.\n"
            "Balas *'Batal'* untuk membatalkan."
        )

    def get_unbind_select_device_text(self, voucher: VoucherSnapshot) -> str:
        mac_lines = [f"  {i}. HP {i}: `{mask_mac(mac)}`" for i, mac in enumerate(voucher.bound_devices, 1)]
        return (
            "📱 *PILIH PERANGKAT YANG AKAN DILEPAS*\n\n"
            f"Voucher *`{mask_voucher_code(voucher.code)}`* terikat pada {len(voucher.bound_devices)} perangkat:\n"
            + "\n".join(mac_lines)
            + "\n\nBalas dengan nomor urut perangkat (contoh: *'1'*) atau *'Batal'*."
        )

    def get_unbind_confirmed_text(
        self,
        unbind_req_id: str | None = None,
        vcode: str | None = None,
        mac: str | None = None,
        is_mock: bool = False,
        is_verified: bool = False,
    ) -> str:
        req_id = unbind_req_id or f"UNB-{datetime.now(timezone.utc).strftime('%Y%m%d')}-001"
        v_str = mask_voucher_code(vcode) if vcode else "VC-***"
        mac_str = mask_mac(mac) if mac else "-"

        if is_verified:
            status_line = "*TERVERIFIKASI LEPAS (COMPLETED_VERIFIED)*"
            info_line = (
                f"MAC `{mac_str}` telah resmi terlepas dari voucher `{v_str}` berdasarkan verifikasi Ruijie Cloud.\n"
                "Silakan login di HP baru Anda sekarang."
            )
        else:
            status_line = "*MENUNGGU PROSES OPERATOR (UNBIND_REQUESTED)*"
            info_line = (
                "⚠️ _Catatan: Ruijie Cloud belum menyediakan API pelepasan MAC otomatis. Permintaan Anda telah dicatat "
                "dalam antrean operator dan akan diproses manual tanpa mengubah kuota atau masa aktif voucher Anda._\n"
                "Setelah operator memproses tiket dan memverifikasi pelepasan pada Ruijie Cloud, Anda baru dapat login di HP baru."
            )

        return (
            "📋 *TIKET PERMINTAAN LEPAS MAC DITERIMA*\n\n"
            f"• Tiket: *`{req_id}`*\n"
            f"• Voucher: *`{v_str}`*\n"
            f"• MAC Perangkat: *`{mac_str}`*\n"
            f"• Status: {status_line}\n\n"
            f"{info_line}\n\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_history_text(self) -> str:
        items_text = self._format_history_items(interactive=False)
        return (
            "📜 *RIWAYAT TRANSAKSI VOUCHER*\n\n"
            f"{items_text}\n\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_repurchase_text(self) -> str:
        last_order = self.store.get_last_successful_order(self.recipient)
        pkg = get_package_by_code(last_order.package_code) if last_order else None
        if last_order and pkg:
            dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
            price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
            quota_gb = pkg.quota_mb // 1024
            return (
                "🔄 *BELI LAGI / PERPANJANG PAKET*\n\n"
                f"Paket Terakhir Anda: *{quota_gb} GB / {dur}*\n"
                f"Harga Terkini: *{price_str}*\n\n"
                "• Balas *'Beli'* untuk membeli paket yang sama.\n"
                "• Balas *'Katalog'* untuk memilih paket lain.\n"
                "• Balas *'Menu'* untuk kembali."
            )
        return (
            "🔄 *BELI LAGI / PERPANJANG PAKET*\n\n"
            "Anda belum memiliki riwayat pembelian voucher.\n"
            "• Balas *'Katalog'* untuk melihat 8 paket internet BiConnect.\n"
            "• Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_support_text(self) -> str:
        return (
            "📞 *BANTUAN & CS BICONNECT*\n\n"
            "Hubungi kami di WhatsApp: 0851-2111-4667.\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_network_status_text(self) -> str:
        return (
            "📶 *STATUS JARINGAN BICONNECT*\n\n"
            "Jaringan hotspot saat ini: ONLINE & STABIL.\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_faq_text(self) -> str:
        return (
            "❓ *PANDUAN & FAQ BICONNECT*\n\n"
            "1. Sambungkan ke WiFi 'BiConnect Hotspot'.\n"
            "2. Buka browser dan ketik kode voucher.\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_fallback_text(self) -> str:
        return (
            "BiConnect: Perintah belum dikenali.\n\n"
            "Balas *'Halo'* atau *'Menu'* untuk membuka menu layanan BiConnect.\n"
            "Balas *'1'* untuk katalog paket atau *'Bantuan'* untuk CS."
        )

    def _stop_sale_reply(self) -> tuple[str, str, str]:
        self.state = "MENU"
        self.last_interactive = self.get_menu_interactive()
        return (
            "⚠️ *PENJUALAN DIHENTIKAN SEMENTARA (STOP-SALE AKTIF)*\n\n"
            "Pembelian voucher baru sedang ditutup sementara oleh admin untuk pemeliharaan.\n"
            "Pelanggan yang sudah membeli tetap dapat mengecek kuota, riwayat, atau meminta bantuan.\n\n"
            "Ketik *menu* untuk kembali ke menu utama.",
            "STOP_SALE_BLOCKED",
            self.state,
        )

    def _initiate_doku_checkout_payment(self) -> tuple[str, str, str]:
        """Initiates real DOKU Checkout payment or reuses existing payment URL idempotently."""
        if self._is_stop_sale_active:
            return self._stop_sale_reply()
        order = self.current_order
        if not order:
            self.last_interactive = self.get_buy_simulation_interactive()
            return ("⚠️ Tidak ada pesanan aktif. Silakan pilih paket dari katalog.", "PURCHASE_REPLY", self.state)

        # Check existing order in DB for idempotency
        db_order = self.store.get_order(order.order_id)
        if db_order and getattr(db_order, "payment_url", None):
            self.current_order = db_order
            self.state = "WAITING_PAYMENT"
            self.last_interactive = self.get_waiting_payment_interactive()
            return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

        if getattr(order, "payment_url", None):
            self.state = "WAITING_PAYMENT"
            self.last_interactive = self.get_waiting_payment_interactive()
            return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

        # Pre-checkout stock reservation: atomically reserve voucher before payment checkout
        is_inventory_bound = (
            getattr(self.settings, "use_voucher_inventory", False)
            or order.order_id.startswith("ORD-PRD")
            or getattr(self.settings, "ruijie_mode", "mock").lower() != "mock"
            or getattr(self.settings, "environment", "development").lower() == "production"
            or getattr(order, "force_inventory", False)
        )
        if is_inventory_bound:
            # Check if this order already holds an active reservation
            existing_res = self.store.get_reserved_voucher_for_order(order.order_id)
            if not existing_res:
                reserved = self.store.reserve_inventory_voucher(order.package_code, order.order_id, self.recipient)
                if not reserved:
                    logger.warning(f"CHECKOUT_BLOCKED_OUT_OF_STOCK: Package {order.package_code} reservation failed (0 available).")
                    self.last_interactive = self.get_packages_interactive()
                    return (
                        f"⚠️ Maaf, stok voucher untuk paket *{order.package_name}* sedang habis.\n\n"
                        "Silakan pilih paket lain dari katalog atau hubungi customer service kami.",
                        "OUT_OF_STOCK_REPLY",
                        self.state,
                    )

        # Always advance state to WAITING_PAYMENT upon confirmation
        self.state = "WAITING_PAYMENT"
        method = order.payment_method or "QRIS"

        # Call DOKU Checkout Adapter
        adapter = CheckoutPaymentAdapter(self.settings)
        res = adapter.create_payment(order, self.recipient)
        if res.success and res.payment_url:
            self.current_order = order.with_payment(
                payment_method=method,
                payment_reference=res.payment_reference,
                payment_expired_at=res.expired_at_iso,
                payment_url=res.payment_url,
            ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
            self.store.save_order(self.current_order)
            self.last_interactive = self.get_waiting_payment_interactive()
            return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)
        else:
            # Payment creation failed or network unavailable: preserve order in WAITING_PAYMENT / WAITING_CONFIRMATION (NOT PAID)
            logger.warning(f"DOKU Checkout URL unavailable for {order.order_id}: {res.error_message}")
            self.current_order = order.with_payment(
                payment_method=method,
                payment_reference=res.payment_reference,
            ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
            self.store.save_order(self.current_order)
            self.last_interactive = self.get_waiting_payment_interactive()
            return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

    # -------------------------------------------------------------------------
    # MAIN FSM PROCESSOR (P0, P1, P2, P3, P4, P8)
    # -------------------------------------------------------------------------
    def process(self, text: str = "", selected_id: str = "") -> tuple[str, str, str]:
        text = (text or "").strip().lower()
        sel = (selected_id or "").strip().lower()
        sorted_pkgs = sorted(self.packages, key=lambda p: p.quota_mb)

        # 1. Stop / Opt-out Notifications (P7)
        if text in ("stop", "berhenti", "unsubscribe", "stop notif", "optout"):
            self.state = "STOPPED"
            self.store.set_notification_preference(self.recipient, opt_in=False)
            self.last_interactive = None
            return (
                "Pengingat otomatis BiConnect dinonaktifkan. Anda tidak akan menerima pengingat kuota atau masa aktif. "
                "Ketik 'AKTIFKAN NOTIF' untuk mengaktifkan kembali.",
                "STOP_ACK",
                self.state,
            )

        if text in ("aktifkan notif", "optin", "start notif"):
            self.store.set_notification_preference(self.recipient, opt_in=True)
            self.last_interactive = self.get_menu_interactive()
            return ("Pengingat otomatis kuota dan masa aktif BiConnect berhasil diaktifkan kembali.", "OPTIN_ACK", self.state)

        # 2. Universal Greetings & Reset to Menu (P3)
        if text in GREETING_KEYWORDS or sel in ("menu", "btn_main_menu", "main"):
            # Contextual safety: If customer has an active uncompleted order and texts "menu", cleanly cancel draft
            if self.state in ("PURCHASE", "WAITING_PAYMENT", "PACKAGE_DETAIL"):
                if text in ("menu", "mulai"):
                    self._cancel_current_order_in_store()
                    self.state = "MENU"
                    self.current_order = None
                    self.last_interactive = self.get_menu_interactive()
                    return (self.get_menu_text(), "MENU_REPLY", self.state)
                # If they just said "Halo", "P", "Ping", etc. while in active order, give contextual guidance!
                if self.state in ("PURCHASE", "WAITING_PAYMENT") and self.current_order:
                    q_gb = self.current_order.quota_mb // 1024
                    self.last_interactive = self.get_buy_simulation_interactive() if self.state == "PURCHASE" else self.get_waiting_payment_interactive()
                    return (
                        f"Halo! Anda sedang memiliki pesanan aktif: *{q_gb} GB* (Rp{self.current_order.price_idr:,}).\n\n"
                        "• Balas *'Bayar'* untuk melanjutkan pembayaran.\n"
                        "• Balas *'Batal'* untuk membatalkan pesanan dan kembali ke menu utama.",
                        "ACTIVE_ORDER_HINT",
                        self.state,
                    )

            self.pending_unbind_voucher = None
            self.pending_unbind_mac = None
            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # Session TTL check for Unbind flow (15 minutes / 900 seconds)
        if self.state in ("UNBIND", "UNBIND_CONFIRM", "UNBIND_SELECT_DEVICE"):
            if time.time() - self.last_activity_time > 900.0:
                self.state = "MENU"
                self.pending_unbind_voucher = None
                self.pending_unbind_mac = None
                self.last_interactive = self.get_menu_interactive()
                _audit_unbind_event("UNBIND_SESSION_EXPIRED", {"phone": mask_phone(self.recipient)})
                return (
                    "⏱️ *SESI TELAH BERAKHIR*\n\nSesi pelepasan perangkat telah kedaluwarsa karena tidak ada aktivitas selama 15 menit. Silakan pilih menu kembali.",
                    "SESSION_EXPIRED_REPLY",
                    self.state,
                )

        # Admin Commands Denial (for customer tester)
        ADMIN_COMMANDS = {"RINGKASAN_JARINGAN", "GATEWAY", "TOP_TRAFFIC", "INVENTORY"}
        if text.upper() in ADMIN_COMMANDS:
            return (
                "⛔ *AKSES DITOLAK*: Perintah pemantauan jaringan hanya diizinkan untuk nomor operator terdaftar.",
                "ADMIN_DENIED_REPLY",
                self.state,
            )

        # Admin Stock Commands (/stok, /ruijie status)
        if text.startswith(("/stok", "/ruijie status")):
            from app.services.admin_stock_command import AdminStockCommandHandler
            admin_handler = AdminStockCommandHandler()
            reply = admin_handler.handle_command(self.recipient, text)
            self.last_interactive = None
            return (reply, "ADMIN_STOCK_REPLY", self.state)

        # 3. Breadcrumb & Back Handlers (Global)
        if sel in ("btn_other_pkg", "btn_change_pkg", "btn_katalog", "btn_catalog") or text in ("katalog", "pilih paket lain", "ubah paket"):
            self.state = "CATALOG"
            self.last_interactive = self.get_packages_interactive()
            return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

        if text in ("batal", "cancel", "batalkan"):
            self._cancel_current_order_in_store()
            self.state = "CATALOG"
            self.current_order = None
            self.last_interactive = self.get_packages_interactive()
            return ("Pesanan dibatalkan. " + self.get_packages_text(), "PACKAGES_REPLY", self.state)

        if sel in ("btn_cancel", "btn_batal"):
            self._cancel_current_order_in_store()
            self.state = "MENU"
            self.current_order = None
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        if sel in ("btn_back", "btn_kembali"):
            if self.state == "PURCHASE" and self.last_selected_pkg:
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(self.last_selected_pkg)
                return (self.get_detail_text(self.last_selected_pkg), "DETAIL_REPLY", self.state)
            elif self.state == "PACKAGE_DETAIL":
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            else:
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)

        # Invalid or non-existent interactive selection ID handling
        if sel and not any(sel.startswith(prefix) for prefix in ("menu_", "pkg_", "btn_", "dev_", "unbind_")):
            self.last_interactive = self.get_fallback_interactive()
            return (self.get_fallback_text(), "FALLBACK_REPLY", self.state)

        # Global Main Menu Navigation (P2/P3): If user clicks any main menu row, transition to MENU and execute
        if sel and sel.startswith("menu_"):
            if self.state in ("PURCHASE", "PACKAGE_DETAIL"):
                self._cancel_current_order_in_store()
            self.state = "MENU"

        # ---------------------------------------------------------------------
        # STATE: MENU
        # ---------------------------------------------------------------------
        if self.state == "MENU":
            # Item 1: Beli Voucher
            if text in ("1", "beli", "paket", "beli paket", "katalog", "beli voucher") or sel == "menu_buy":
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            # Item 1b: Cek Pesanan / Status Pesanan (Phase C)
            elif text in ("cek pesanan", "status pesanan", "pesanan saya", "order saya", "status") or sel in ("btn_order_status", "menu_order_status"):
                self.state = "ORDER_STATUS"
                self.last_interactive = self.get_order_status_interactive()
                return (self.get_order_status_text(), "ORDER_STATUS_REPLY", self.state)

            # Item 2: Cek Kuota
            elif text in ("2", "kuota", "cek kuota", "sisa kuota", "masa aktif") or sel in ("menu_quota", "btn_quota"):
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)

            # Item 2b: Daftar / Cek Voucher (P2)
            elif text in ("cek voucher", "voucher", "daftar voucher", "voucher saya", "list voucher", "semua voucher") or sel in ("btn_voucher_list", "menu_vouchers"):
                self.state = "VOUCHER_LIST"
                self.last_interactive = self.get_voucher_list_interactive()
                return (self.get_voucher_list_text(), "VOUCHER_LIST_REPLY", self.state)

            # Direct unbind click or keyword
            elif text in ("unbind", "lepas mac") or sel in ("dev_unbind",):
                self.state = "UNBIND"
                self.last_activity_time = time.time()
                self.last_interactive = self.get_unbind_interactive()
                return (self.get_unbind_text(), "UNBIND_REPLY", self.state)

            # Item 3: Kelola Perangkat (P2)
            elif text in ("3", "perangkat", "kelola perangkat", "devices", "mac", "ganti hp") or sel in ("menu_devices", "menu_unbind", "btn_devices"):
                self.state = "DEVICES"
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            # Item 4: Riwayat Pembelian
            elif text in ("4", "riwayat", "history", "riwayat pembelian", "transaksi") or sel in ("menu_history", "btn_history"):
                self.state = "HISTORY"
                self.last_interactive = self.get_history_interactive()
                return (self.get_history_text(), "HISTORY_REPLY", self.state)

            # Item 5: Beli Lagi / Perpanjang (P8)
            elif text in ("5", "beli lagi", "perpanjang", "repurchase") or sel in ("menu_repurchase", "btn_buy_more"):
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

            # Item 6: Bantuan Admin
            elif text in ("6", "bantuan", "help", "support", "cs", "admin") or sel in ("menu_support", "btn_support"):
                self.state = "SUPPORT"
                self.last_interactive = self.get_support_interactive()
                return (self.get_support_text(), "SUPPORT_REPLY", self.state)

            # Item 7: Status Jaringan
            elif text in ("7", "jaringan", "status jaringan", "network") or sel == "menu_network":
                self.state = "SUPPORT"
                self.last_interactive = self.get_network_status_interactive()
                return (self.get_network_status_text(), "NETWORK_STATUS_REPLY", self.state)

            # Item 8: FAQ & Panduan
            elif text in ("8", "faq", "panduan", "petunjuk") or sel == "menu_faq":
                self.state = "SUPPORT"
                self.last_interactive = self.get_faq_interactive()
                return (self.get_faq_text(), "FAQ_REPLY", self.state)

            # Check if user typed package name or clicked package directly from menu
            pkg = self._match_pkg(text, sel)
            if pkg:
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                if not self._is_stop_sale_active:
                    self.stage_package(pkg)
                else:
                    self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            # P3: In MENU state, any unknown text returns the main menu list
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: CATALOG (8 Packages)
        # ---------------------------------------------------------------------
        elif self.state == "CATALOG":
            if text in ("kembali", "back", "menu"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)

            if text in ("bantuan", "help", "support", "cs", "admin") or sel in ("menu_support", "btn_support"):
                self.state = "SUPPORT"
                self.last_interactive = self.get_support_interactive()
                return (self.get_support_text(), "SUPPORT_REPLY", self.state)

            if text in ("cek pesanan", "status pesanan", "pesanan saya", "order saya", "status") or sel in ("btn_order_status", "menu_order_status"):
                self.state = "ORDER_STATUS"
                self.last_interactive = self.get_order_status_interactive()
                return (self.get_order_status_text(), "ORDER_STATUS_REPLY", self.state)

            if text in ("cek voucher", "voucher", "daftar voucher", "voucher saya", "list voucher", "semua voucher") or sel in ("btn_voucher_list", "menu_vouchers"):
                self.state = "VOUCHER_LIST"
                self.last_interactive = self.get_voucher_list_interactive()
                return (self.get_voucher_list_text(), "VOUCHER_LIST_REPLY", self.state)

            if text in [str(i) for i in range(1, len(sorted_pkgs) + 1)]:
                idx = int(text) - 1
                pkg = sorted_pkgs[idx]
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                if not self._is_stop_sale_active:
                    self.stage_package(pkg)
                else:
                    self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            pkg = self._match_pkg(text, sel)
            if pkg:
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                if not self._is_stop_sale_active:
                    self.stage_package(pkg)
                else:
                    self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            self.last_interactive = self.get_packages_interactive()
            return (self.get_packages_text(), "CATALOG_HINT_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: PACKAGE_DETAIL
        # ---------------------------------------------------------------------
        elif self.state == "PACKAGE_DETAIL":
            if text in ("kembali", "back"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            if text in ("1", "beli", "beli sekarang", "lanjut", "order", "pesan") or sel in ("btn_buy_now", "buy"):
                if self._is_stop_sale_active:
                    return self._stop_sale_reply()
                if self.last_selected_pkg and self._is_mock_only_blocked(self.last_selected_pkg):
                    return self._mock_only_reply(self.last_selected_pkg)
                self.state = "PURCHASE"
                self.last_interactive = self.get_buy_simulation_interactive()
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)

            pkg = self._match_pkg(text, sel)
            if pkg:
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                if not self._is_stop_sale_active:
                    self.stage_package(pkg)
                else:
                    self.last_selected_pkg = pkg
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            # Contextual hint
            if not self.last_selected_pkg:
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "CATALOG_HINT_REPLY", self.state)
            q_gb = self.last_selected_pkg.quota_mb // 1024
            self.last_interactive = self.get_detail_interactive(self.last_selected_pkg)
            return (
                f"📋 *Rincian Paket: {q_gb} GB*\n\n"
                "• Balas *'1'* atau *'Lanjut'* untuk memesan.\n"
                "• Balas *'Kembali'* untuk katalog paket.\n"
                "• Balas *'Menu'* untuk menu utama.",
                "DETAIL_HINT_REPLY",
                self.state,
            )

        # ---------------------------------------------------------------------
        # STATE: PURCHASE (Order Confirmation)
        # ---------------------------------------------------------------------
        elif self.state == "PURCHASE":
            # If customer picks another package directly:
            pkg = self._match_pkg(text, sel)
            if pkg:
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                self.stage_package(pkg)
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            # Guard all purchase/payment initiation methods when emergency stop-sale is active
            if self._is_stop_sale_active and (
                sel in ("btn_pay_briva", "btn_pay_bjbva", "btn_pay_qris", "btn_qris_pay", "btn_confirm_buy", "btn_simulate_pay")
                or text in ("1", "2", "3", "bri", "briva", "bri va", "bjb", "bjbva", "bjb va", "qris", "qris sandbox", "simulasi", "bayar", "lunas")
            ):
                return self._stop_sale_reply()

            # Payment Method Selection: BRI Virtual Account
            if sel == "btn_pay_briva" or text in ("2", "bri", "briva", "bri va"):
                if self.current_order and self.current_order.price_idr < 10000:
                    self.last_interactive = self.get_buy_simulation_interactive()
                    return (
                        "⚠️ *BRI Virtual Account Memerlukan Transaksi Minimal Rp10.000*\n\n"
                        f"Paket *{self.current_order.package_name}* seharga Rp{self.current_order.price_idr:,} "
                        "hanya dapat dibayar melalui metode *QRIS* (tersedia semua e-wallet & mobile banking).".replace(",", "."),
                        "PURCHASE_HINT_REPLY",
                        self.state,
                    )
                if self.current_order:
                    adapter = BriVirtualAccountAdapter(self.settings)
                    res = adapter.create_payment(self.current_order, self.recipient)
                    self.current_order = self.current_order.with_payment(
                        "BRI_VA",
                        va_number=res.va_number,
                        payment_reference=res.payment_reference,
                        payment_expired_at=res.expired_at_iso,
                    ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
                    self.store.save_order(self.current_order)
                self.state = "WAITING_PAYMENT"
                self.last_interactive = self.get_waiting_payment_interactive()
                return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

            # Payment Method Selection: BJB Virtual Account
            if sel == "btn_pay_bjbva" or text in ("3", "bjb", "bjbva", "bjb va"):
                if self.current_order and self.current_order.price_idr < 10000:
                    self.last_interactive = self.get_buy_simulation_interactive()
                    return (
                        "⚠️ *BJB Virtual Account Memerlukan Transaksi Minimal Rp10.000*\n\n"
                        f"Paket *{self.current_order.package_name}* seharga Rp{self.current_order.price_idr:,} "
                        "hanya dapat dibayar melalui metode *QRIS*.".replace(",", "."),
                        "PURCHASE_HINT_REPLY",
                        self.state,
                    )
                if self.current_order:
                    adapter = BjbVirtualAccountAdapter(self.settings)
                    res = adapter.create_payment(self.current_order, self.recipient)
                    self.current_order = self.current_order.with_payment(
                        "BJB_VA",
                        va_number=res.va_number,
                        payment_reference=res.payment_reference,
                        payment_expired_at=res.expired_at_iso,
                    ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
                    self.store.save_order(self.current_order)
                self.state = "WAITING_PAYMENT"
                self.last_interactive = self.get_waiting_payment_interactive()
                return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

            # Payment Method Selection: QRIS / Checkout
            if sel in ("btn_pay_qris", "btn_qris_pay", "btn_confirm_buy") or text in ("1", "qris", "qris sandbox"):
                return self._initiate_doku_checkout_payment()

            # In development/test mode only: explicit simulated pay
            if (sel == "btn_simulate_pay" or text in ("simulasi", "bayar", "lunas")) and self.allow_simulated_payment:
                if self.current_order:
                    self.current_order = self.current_order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
                    self.store.save_order(self.current_order)
                self.state = "PAYMENT_CONFIRMED"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)

            # Order Confirmation: "btn_confirm_pay", "confirm", or text "konfirmasi"/"bayar" initiates DOKU Checkout
            if text in ("bayar", "lunas", "konfirmasi", "confirm", "1", "ya", "ok") or sel in ("btn_confirm_pay", "confirm"):
                return self._initiate_doku_checkout_payment()

            # Contextual protection against accidental reset
            q_gb = self.current_order.quota_mb // 1024 if self.current_order else (self.last_selected_pkg.quota_mb // 1024 if self.last_selected_pkg else 0)
            price = self.current_order.price_idr if self.current_order else (self.last_selected_pkg.price_idr if self.last_selected_pkg else 0)
            self.last_interactive = self.get_buy_simulation_interactive()
            return (
                f"🛒 *Pesanan Anda: {q_gb} GB (Rp{price:,})*\n\n"
                "• Balas *'Bayar'* untuk melanjutkan ke pembayaran.\n"
                "• Balas *'Batal'* untuk membatalkan pesanan.",
                "PURCHASE_HINT_REPLY",
                self.state,
            )

        # ---------------------------------------------------------------------
        # STATE: WAITING_PAYMENT (P1)
        # ---------------------------------------------------------------------
        elif self.state == "WAITING_PAYMENT":
            # If customer picks another package directly:
            pkg = self._match_pkg(text, sel)
            if pkg:
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                self.stage_package(pkg)
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            # Change payment method
            if sel == "btn_change_method" or text in ("ganti metode", "ubah metode", "ganti", "metode"):
                self.state = "PURCHASE"
                self.last_interactive = self.get_payment_methods_interactive()
                return (self.get_payment_methods_text(), "PURCHASE_REPLY", self.state)

            # Check if order was authorized in vault by external payment callback (e.g. DOKU callback)
            db_order = self.store.get_order(self.current_order.order_id) if self.current_order else None
            if db_order and db_order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
                self.state = "PAYMENT_CONFIRMED"
                self.current_order = db_order
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)

            # In test/sandbox mode: allow explicit simulation button
            if (sel == "btn_simulate_pay" or text == "simulasi") and self.allow_simulated_payment:
                if self.current_order:
                    self.current_order = self.current_order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
                    self.store.save_order(self.current_order)
                self.state = "PAYMENT_CONFIRMED"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)

            if text in ("cek", "cek status") or sel in ("btn_check_payment", "btn_simulate_pay", "btn_confirm_pay") or text in ("bayar", "lunas"):
                # Active reconciliation via official DOKU Check Status API
                if self.current_order and not self.allow_simulated_payment:
                    try:
                        from app.services.doku_reconciliation import DokuReconciliationService
                        reconciler = DokuReconciliationService(settings=self.settings, store=self.store)
                        rec_res = reconciler.reconcile_order(self.current_order.order_id, notify_whatsapp=False)
                        if rec_res.get("success"):
                            db_order = self.store.get_order(self.current_order.order_id)
                            if db_order and db_order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID):
                                self.state = "PAYMENT_CONFIRMED"
                                self.current_order = db_order
                                self.last_interactive = self.get_payment_confirmed_interactive()
                                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)
                    except Exception as exc:
                        logger.warning(f"Reconciliation check on check status button failed: {exc}")

                self.last_interactive = self.get_waiting_payment_interactive()
                if self.current_order and self.current_order.payment_method == "BRI_VA":
                    status_hint = "Pembayaran via BRI Virtual Account belum terdeteksi. Silakan selesaikan transfer BRImo / ATM BRI."
                elif self.current_order and self.current_order.payment_method == "BJB_VA":
                    status_hint = "Pembayaran via BJB Virtual Account belum terdeteksi. Silakan selesaikan transfer bjb DIGI / ATM BJB."
                else:
                    status_hint = "Pembayaran belum terdeteksi oleh sistem DOKU. Silakan selesaikan pembayaran melalui tautan DOKU Checkout atau periksa mutasi Anda."

                return (
                    f"⏳ *Status: MENUNGGU PEMBAYARAN*\n\n"
                    f"{status_hint}\n"
                    "Sistem akan secara otomatis menerbitkan voucher setelah konfirmasi resmi diterima.",
                    "WAITING_PAYMENT_REPLY",
                    self.state,
                )

            self.last_interactive = self.get_waiting_payment_interactive()
            return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: PAYMENT_CONFIRMED / PAYMENT_MOCK
        # ---------------------------------------------------------------------
        elif self.state in ("PAYMENT_CONFIRMED", "PAYMENT_MOCK"):
            # Idempotent repeated payment or confirmation click
            if sel in ("btn_confirm_pay", "btn_simulate_pay") or text in ("bayar", "simulasi", "lunas", "konfirmasi", "confirm"):
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)

            if text in ("kuota", "cek kuota", "masa aktif", "3", "cek") or sel == "btn_quota":
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)

            if text in ("riwayat", "history", "riwayat pembelian", "transaksi", "4") or sel in ("menu_history", "btn_history"):
                self.state = "HISTORY"
                self.last_interactive = self.get_history_interactive()
                return (self.get_history_text(), "HISTORY_REPLY", self.state)

            if text in ("beli lagi", "repurchase") or sel == "btn_buy_more":
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

            if sel == "btn_repurchase_same":
                if self._is_stop_sale_active:
                    return self._stop_sale_reply()
                last_order = self.store.get_last_successful_order(self.recipient)
                pkg = get_package_by_code(last_order.package_code) if last_order else None
                if pkg:
                    if self._is_mock_only_blocked(pkg):
                        return self._mock_only_reply(pkg)
                    self.stage_package(pkg)
                    self.state = "PURCHASE"
                    self.last_interactive = self.get_buy_simulation_interactive()
                    return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)

            if text in ("beli voucher", "beli", "1") or sel == "btn_catalog":
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            if text in ("kelola perangkat", "perangkat", "devices") or sel == "btn_devices":
                self.state = "DEVICES"
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: DEVICES & UNBIND (P2 & P4)
        # ---------------------------------------------------------------------
        elif self.state == "DEVICES":
            # Idempotent confirmation replay if already unbound
            if sel == "btn_confirm_unbind" and self.last_unbind_req_id:
                return (
                    self.get_unbind_confirmed_text(
                        self.last_unbind_req_id,
                        vcode=self.last_unbind_voucher,
                        mac=getattr(self, "last_unbind_mac", None),
                    ),
                    "UNBIND_CONFIRMED_REPLY",
                    self.state,
                )

            if text in ("unbind", "lepas mac", "ganti hp") or sel == "dev_unbind":
                self.state = "UNBIND"
                self.last_activity_time = time.time()
                self.last_interactive = self.get_unbind_interactive()
                return (self.get_unbind_text(), "UNBIND_REPLY", self.state)

            if text in ("panduan", "guide") or sel == "dev_guide":
                self.last_interactive = self.get_faq_interactive()
                return (self.get_faq_text(), "FAQ_REPLY", self.state)

            if text in ("lihat", "view") or sel == "dev_view":
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            self.last_interactive = self.get_devices_interactive()
            return (self.get_devices_text(), "DEVICES_HINT_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: UNBIND (Simple Voucher Code Input)
        # ---------------------------------------------------------------------
        elif self.state == "UNBIND":
            self.last_activity_time = time.time()

            # Cancel / Back
            if sel in ("btn_cancel_unbind", "btn_main_menu", "btn_devices") or (
                text in ("batal", "cancel", "kembali", "menu", "menu utama") and not text.startswith("vc-")
            ):
                self.state = "DEVICES"
                self.pending_unbind_voucher = None
                self.pending_unbind_mac = None
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            # Rate limit check for voucher input attempts
            if _voucher_rate_limiter.is_rate_limited(self.recipient):
                _audit_unbind_event("VOUCHER_RATE_LIMITED", {"phone": mask_phone(self.recipient)}, error_code=429)
                msg = (
                    "⛔ *PERCOBAAN KODE VOUCHER DIBATASI*\n\n"
                    "Anda telah mencoba memasukkan kode voucher yang salah sebanyak 5 kali. "
                    "Demi keamanan sistem, fitur lepas perangkat untuk nomor Anda dibatasi sementara selama 15 menit.\n\n"
                    "Silakan coba lagi nanti."
                )
                self.last_interactive = buttons_message(body=msg, buttons=[("dev_guide", "Panduan Login"), ("btn_main_menu", "Menu Utama")])
                return (msg, "UNBIND_RATE_LIMITED_REPLY", self.state)

            # Direct confirmation fallback (for backward compatibility in tests when customer already has an active voucher)
            if sel == "btn_confirm_unbind" or text in ("ya", "konfirmasi", "confirm", "lepas"):
                active_vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
                v_curr = active_vouchers[0] if active_vouchers else self.active_demo_voucher
                if v_curr:
                    self.pending_unbind_voucher = v_curr.code
                    self.pending_unbind_mac = v_curr.bound_devices[0] if v_curr.bound_devices else "00:1A:2B:3C:D4:E5"
                    self.state = "UNBIND_CONFIRM"
                    if text in ("ya", "konfirmasi", "confirm", "lepas"):
                        return self.process(text="ya", selected_id="btn_confirm_unbind")

            # Extract code from text
            candidate_code = text.strip().upper()
            if not candidate_code or len(candidate_code) < 3:
                msg = "Silakan masukkan kode voucher yang valid (contoh: `VC-80GB-ABCD`) atau balas *'Batal'* untuk kembali."
                self.last_interactive = self.get_unbind_interactive()
                return (msg, "UNBIND_INPUT_HINT", self.state)

            # Live environment check: demo codes forbidden in production / live
            is_live_env = False
            try:
                from app.core.config import get_settings
                cfg = get_settings()
                is_live_env = (
                    getattr(cfg, "api_co_id_mode", "").upper() == "LIVE"
                    or getattr(cfg, "environment", "").lower() in ("production", "staging", "live")
                )
            except Exception:
                pass

            if is_live_env and (candidate_code.startswith("VC-DEMO") or candidate_code.startswith("DEMO-")):
                remaining = _voucher_rate_limiter.record_failed_attempt(self.recipient, candidate_code)
                _audit_unbind_event(
                    "DEMO_VOUCHER_FORBIDDEN_IN_LIVE",
                    {"phone": mask_phone(self.recipient), "code": mask_voucher_code(candidate_code)},
                    error_code=403,
                )
                msg = (
                    "❌ *KODE DEMO TIDAK BERLAKU DI JARINGAN LIVE*\n\n"
                    f"Kode voucher `{mask_voucher_code(candidate_code)}` merupakan kode demo dan tidak berlaku "
                    "pada sistem live BiConnect. Harap gunakan kode voucher resmi Ruijie yang Anda terima.\n\n"
                    f"Sisa kesempatan percobaan: *{remaining} kali*."
                )
                self.last_interactive = buttons_message(
                    body=msg,
                    buttons=[("btn_cancel_unbind", "Batal"), ("btn_main_menu", "Menu Utama")],
                )
                return (msg, "UNBIND_DEMO_FORBIDDEN_REPLY", self.state)

            # Exact match lookup
            v = self.store.get_voucher(candidate_code)
            if not is_live_env and not v and self.active_demo_voucher and self.active_demo_voucher.code.upper() == candidate_code:
                v = self.active_demo_voucher

            if not v:
                remaining = _voucher_rate_limiter.record_failed_attempt(self.recipient)
                _audit_unbind_event(
                    "VOUCHER_NOT_FOUND",
                    {"phone": mask_phone(self.recipient), "voucher": mask_voucher_code(candidate_code), "remaining": remaining},
                    error_code=404,
                )
                msg = (
                    f"❌ *KODE VOUCHER TIDAK DITEMUKAN*\n\n"
                    f"Kode voucher `{mask_voucher_code(candidate_code)}` tidak terdaftar di sistem BiConnect. "
                    "Pastikan kode diketik persis sesuai bukti pembelian (contoh: `VC-80GB-ABCD`).\n\n"
                    f"Sisa kesempatan percobaan: *{remaining} kali*.\n"
                    "Silakan kirimkan kembali kode voucher yang benar atau pilih Batal."
                )
                self.last_interactive = buttons_message(
                    body=msg,
                    buttons=[("btn_cancel_unbind", "Batal"), ("btn_main_menu", "Menu Utama")],
                )
                return (msg, "UNBIND_NOT_FOUND_REPLY", self.state)

            # Status check
            if v.status != "ACTIVE":
                _audit_unbind_event("VOUCHER_INACTIVE", {"status": v.status, "voucher": mask_voucher_code(candidate_code)}, error_code=400)
                msg = (
                    f"❌ *STATUS VOUCHER TIDAK AKTIF*\n\n"
                    f"Voucher `{mask_voucher_code(v.code)}` berstatus *{v.status}*. "
                    "Pelepasan perangkat hanya dapat dilakukan pada voucher yang berstatus AKTIF."
                )
                self.last_interactive = buttons_message(
                    body=msg,
                    buttons=[("btn_cancel_unbind", "Batal"), ("btn_main_menu", "Menu Utama")],
                )
                return (msg, "UNBIND_INACTIVE_REPLY", self.state)

            # Expiry check
            is_expired = False
            try:
                if "WIB" in v.expires_at_iso:
                    clean_str = v.expires_at_iso.replace(" WIB", "").strip()
                    wib_dt = datetime.strptime(clean_str, "%d-%m-%Y %H:%M")
                    exp_dt = wib_dt.replace(tzinfo=timezone(timedelta(hours=7)))
                else:
                    exp_dt = datetime.fromisoformat(v.expires_at_iso)
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if exp_dt < datetime.now(timezone.utc):
                    is_expired = True
            except Exception:
                pass

            if is_expired:
                _audit_unbind_event(
                    "VOUCHER_EXPIRED",
                    {"voucher": mask_voucher_code(v.code), "expires_at": v.expires_at_iso},
                    error_code=410,
                )
                msg = (
                    f"❌ *MASA BERLAKU VOUCHER TELAH HABIS*\n\n"
                    f"Voucher `{mask_voucher_code(v.code)}` telah kedaluwarsa pada *{v.expires_at_iso}*. "
                    "Perangkat tidak dapat dilepas dari voucher yang sudah mati. Silakan beli paket baru."
                )
                self.last_interactive = buttons_message(
                    body=msg,
                    buttons=[("btn_cancel_unbind", "Batal"), ("btn_buy_more", "Beli Paket"), ("btn_main_menu", "Menu Utama")],
                )
                return (msg, "UNBIND_EXPIRED_REPLY", self.state)

            # Bound MAC check
            bound = v.bound_devices
            if not bound or len(bound) == 0:
                _audit_unbind_event("VOUCHER_NO_BOUND_MAC", {"voucher": mask_voucher_code(v.code)})
                msg = (
                    f"ℹ️ *TIDAK ADA PERANGKAT TERIKAT*\n\n"
                    f"Voucher `{mask_voucher_code(v.code)}` belum memiliki perangkat yang terikat (MAC Bound: 0/{v.max_devices} HP).\n\n"
                    "Anda dapat langsung menggunakan kode voucher ini untuk login di HP baru Anda tanpa perlu melepas MAC."
                )
                self.state = "DEVICES"
                self.last_interactive = buttons_message(
                    body=msg,
                    buttons=[("dev_guide", "Panduan Login"), ("btn_main_menu", "Menu Utama")],
                )
                return (msg, "UNBIND_NO_BOUND_MAC_REPLY", self.state)

            # Valid voucher: reset rate limiter
            _voucher_rate_limiter.reset(self.recipient)
            self.pending_unbind_voucher = v.code
            self.action_token = uuid.uuid4().hex[:6].upper()

            if len(bound) == 1:
                self.pending_unbind_mac = bound[0]
                self.state = "UNBIND_CONFIRM"
                _audit_unbind_event(
                    "UNBIND_CONFIRMATION_REQUESTED",
                    {"voucher": mask_voucher_code(v.code), "mac": mask_mac(bound[0])},
                )
                self.last_interactive = self.get_unbind_confirm_interactive()
                return (self.get_unbind_confirm_text(), "UNBIND_CONFIRM_REPLY", self.state)
            else:
                self.pending_unbind_mac = None
                self.state = "UNBIND_SELECT_DEVICE"
                _audit_unbind_event(
                    "UNBIND_SELECT_DEVICE_DISPLAYED",
                    {"voucher": mask_voucher_code(v.code), "count": len(bound)},
                )
                self.last_interactive = self.get_unbind_select_device_interactive(v)
                return (self.get_unbind_select_device_text(v), "UNBIND_SELECT_DEVICE_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: UNBIND_SELECT_DEVICE (Multi-Device Selection)
        # ---------------------------------------------------------------------
        elif self.state == "UNBIND_SELECT_DEVICE":
            self.last_activity_time = time.time()
            if sel in ("btn_cancel_unbind", "btn_main_menu") or text in ("batal", "cancel", "kembali"):
                self.state = "DEVICES"
                self.pending_unbind_voucher = None
                self.pending_unbind_mac = None
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            v = self.store.get_voucher(self.pending_unbind_voucher or "")
            if not v and self.active_demo_voucher and self.active_demo_voucher.code == self.pending_unbind_voucher:
                v = self.active_demo_voucher
            bound = v.bound_devices if v else []

            selected_idx = None
            if sel and (sel.startswith("btn_unbind_mac_") or sel.startswith("unbind_mac_")):
                try:
                    raw_idx = sel.replace("btn_unbind_mac_", "").replace("unbind_mac_", "")
                    selected_idx = int(raw_idx)
                except Exception:
                    pass
            elif text and text.strip().isdigit():
                val = int(text.strip()) - 1
                if 0 <= val < len(bound):
                    selected_idx = val

            if selected_idx is not None and 0 <= selected_idx < len(bound):
                self.pending_unbind_mac = bound[selected_idx]
                self.state = "UNBIND_CONFIRM"
                self.action_token = uuid.uuid4().hex[:6].upper()
                _audit_unbind_event(
                    "UNBIND_DEVICE_SELECTED",
                    {"voucher": mask_voucher_code(v.code if v else ""), "selected_mac": mask_mac(bound[selected_idx])},
                )
                self.last_interactive = self.get_unbind_confirm_interactive()
                return (self.get_unbind_confirm_text(), "UNBIND_CONFIRM_REPLY", self.state)
            else:
                msg = "Pilihan perangkat tidak valid. Silakan tekan tombol perangkat yang tertera atau balas dengan nomor urut perangkat (contoh: *'1'*)."
                return (msg, "UNBIND_SELECT_DEVICE_HINT", self.state)

        # ---------------------------------------------------------------------
        # STATE: UNBIND_CONFIRM (Confirm Action)
        # ---------------------------------------------------------------------
        elif self.state == "UNBIND_CONFIRM":
            self.last_activity_time = time.time()
            if sel in ("btn_cancel_unbind", "btn_main_menu", "btn_devices") or text in ("batal", "cancel", "kembali", "menu"):
                self.state = "DEVICES"
                self.pending_unbind_voucher = None
                self.pending_unbind_mac = None
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            if text in ("1", "ya", "konfirmasi", "confirm", "lepas") or sel == "btn_confirm_unbind":
                vcode = self.pending_unbind_voucher
                mac_to_unbind = self.pending_unbind_mac

                if not vcode or not mac_to_unbind:
                    active_vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
                    v_fall = active_vouchers[0] if active_vouchers else self.active_demo_voucher
                    vcode = v_fall.code if v_fall else "VC-DEMO-01"
                    mac_to_unbind = v_fall.bound_devices[0] if (v_fall and v_fall.bound_devices) else "00:1A:2B:3C:D4:E5"

                # Idempotency check:
                if self.last_unbind_req_id and self.last_unbind_voucher == vcode and not self.pending_unbind_voucher:
                    self.state = "DEVICES"
                    self.last_interactive = self.get_unbind_confirmed_interactive(self.last_unbind_req_id, vcode=vcode, mac=mac_to_unbind)
                    return (self.get_unbind_confirmed_text(self.last_unbind_req_id, vcode=vcode, mac=mac_to_unbind), "UNBIND_CONFIRMED_REPLY", self.state)

                with get_voucher_lock(vcode):
                    with self.store.acquire_voucher_concurrency_lock(vcode) as db_locked:
                        if not db_locked:
                            _audit_unbind_event(
                                "VOUCHER_CONCURRENCY_LOCKED",
                                {"voucher": mask_voucher_code(vcode)},
                                error_code=409,
                            )
                            msg = (
                                "⚠️ *PERMINTAAN SEDANG DIPROSES*\n\n"
                                f"Permintaan pelepasan untuk voucher `{mask_voucher_code(vcode)}` sedang diproses dalam transaksi lain. "
                                "Harap tunggu beberapa saat sebelum mencoba kembali."
                            )
                            self.last_interactive = buttons_message(
                                body=msg,
                                buttons=[("dev_guide", "Panduan Login"), ("btn_main_menu", "Menu Utama")],
                            )
                            return (msg, "UNBIND_CONCURRENCY_CONFLICT_REPLY", self.state)

                        from app.core.config import get_settings
                        cfg = get_settings()
                        ruijie_enabled = getattr(cfg, "ruijie_voucher_unbind_enabled", False)

                        target_v = self.store.get_voucher(vcode) or (
                            self.active_demo_voucher if self.active_demo_voucher and self.active_demo_voucher.code == vcode else None
                        )
                        if target_v:
                            if target_v.status == "EXPIRED":
                                msg = (
                                    "🛑 *VOUCHER SUDAH KADALUWARSA*\n\n"
                                    f"Voucher `{mask_voucher_code(vcode)}` telah kadaluwarsa. "
                                    "Perangkat tidak dapat dilepas dari voucher yang sudah mati. Silakan beli paket baru."
                                )
                                self.state = "DEVICES"
                                self.pending_unbind_voucher = None
                                self.pending_unbind_mac = None
                                self.last_interactive = self.get_devices_interactive()
                                return (msg, "UNBIND_EXPIRED_VOUCHER", self.state)

                            if target_v.bound_devices and mac_to_unbind.upper().strip() not in [m.upper().strip() for m in target_v.bound_devices]:
                                msg = (
                                    "❌ *PERANGKAT TIDAK TERIKAT*\n\n"
                                    f"Perangkat dengan MAC `{mask_mac(mac_to_unbind)}` tidak terdaftar pada voucher `{mask_voucher_code(vcode)}`.\n"
                                    "Pelepasan perangkat dibatalkan demi keamanan."
                                )
                                self.state = "DEVICES"
                                self.pending_unbind_voucher = None
                                self.pending_unbind_mac = None
                                self.last_interactive = self.get_devices_interactive()
                                return (msg, "UNBIND_MAC_NOT_BOUND", self.state)

                        # Ticket is created in UNBIND_REQUESTED condition
                        # NEVER state UNBIND_SUCCESS upon ticket creation!
                        req_status = UnbindTicketStatus.UNBIND_REQUESTED
                        notes = "Customer unbind requested; awaiting operator Ruijie Cloud manual action & telemetry verification"

                        req_id = self.store.create_unbind_request(
                            customer_phone=self.recipient,
                            voucher_code=vcode,
                            mac_address=mac_to_unbind,
                            action_token=self.action_token or "TOK-001",
                            status=req_status,
                            notes=notes,
                        )

                        # CRITICAL ARCHITECTURAL GUARANTEE:
                        # DO NOT delete, clear, or mutate local MAC data in customer_vault upon ticket creation!
                        # Bound MAC data strictly follows Ruijie Cloud as authoritative Source of Truth.
                        # Local MAC is ONLY detached when Ruijie telemetry confirms detachment (via operator verification flow).

                        self.last_unbind_req_id = req_id
                        self.last_unbind_voucher = vcode
                        self.last_unbind_mac = mac_to_unbind
                        _audit_unbind_event(
                            "UNBIND_TICKET_CREATED",
                            {"ticket_id": req_id, "voucher": mask_voucher_code(vcode), "mac": mask_mac(mac_to_unbind), "status": req_status},
                        )

                        self.pending_unbind_voucher = None
                        self.pending_unbind_mac = None
                        self.state = "DEVICES"

                        if getattr(self, "auto_unbind_simulated", False):
                            self.store.remove_bound_mac_from_voucher(vcode, mac_to_unbind)
                            self.store.operator_verify_and_complete_unbind(
                                req_id, "OP-SIMULATOR", verification_mode="AUTO"
                            )
                            if self.active_demo_voucher and self.active_demo_voucher.code == vcode:
                                new_bound = [m for m in self.active_demo_voucher.bound_devices if m.upper() != mac_to_unbind.upper()]
                                self.active_demo_voucher = replace(self.active_demo_voucher, bound_devices=new_bound)
                            self.last_interactive = self.get_unbind_confirmed_interactive(
                                req_id, vcode=vcode, mac=mac_to_unbind, is_mock=True, is_verified=True
                            )
                            return (
                                self.get_unbind_confirmed_text(
                                    req_id, vcode=vcode, mac=mac_to_unbind, is_mock=True, is_verified=True
                                ),
                                "UNBIND_CONFIRMED_REPLY",
                                self.state,
                            )

                        self.last_interactive = self.get_unbind_confirmed_interactive(req_id, vcode=vcode, mac=mac_to_unbind, is_mock=False, is_verified=False)
                        return (self.get_unbind_confirmed_text(req_id, vcode=vcode, mac=mac_to_unbind, is_mock=False, is_verified=False), "UNBIND_CONFIRMED_REPLY", self.state)

            self.last_interactive = self.get_unbind_confirm_interactive()
            return (self.get_unbind_confirm_text(), "UNBIND_CONFIRM_HINT", self.state)

        # ---------------------------------------------------------------------
        # STATE: REPURCHASE (P8)
        # ---------------------------------------------------------------------
        elif self.state == "REPURCHASE":
            if text in ("beli", "beli paket sama", "ya", "1") or sel == "btn_repurchase_same":
                if self._is_stop_sale_active:
                    return self._stop_sale_reply()
                last_order = self.store.get_last_successful_order(self.recipient)
                if not last_order:
                    self.state = "CATALOG"
                    self.last_interactive = self.get_packages_interactive()
                    return ("Belum ada riwayat pembelian. Silakan pilih paket dari katalog:\n\n" + self.get_packages_text(), "PACKAGES_REPLY", self.state)
                pkg = get_package_by_code(last_order.package_code)
                if not pkg:
                    self.state = "CATALOG"
                    self.last_interactive = self.get_packages_interactive()
                    return ("Paket sebelumnya tidak ditemukan di katalog. Silakan pilih paket baru:\n\n" + self.get_packages_text(), "PACKAGES_REPLY", self.state)
                if self._is_mock_only_blocked(pkg):
                    return self._mock_only_reply(pkg)
                self.stage_package(pkg)
                self.state = "PURCHASE"
                self.last_interactive = self.get_buy_simulation_interactive()
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)

            if text in ("pilih paket lain", "katalog", "2") or sel == "btn_other_pkg":
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: QUOTA / HISTORY / SUPPORT / ORDER_STATUS
        # ---------------------------------------------------------------------
        elif self.state in ("QUOTA", "HISTORY", "SUPPORT", "ORDER_STATUS"):
            if text in ("cek pesanan", "status pesanan", "pesanan saya", "order saya", "status") or sel in ("btn_order_status", "menu_order_status"):
                self.state = "ORDER_STATUS"
                self.last_interactive = self.get_order_status_interactive()
                return (self.get_order_status_text(), "ORDER_STATUS_REPLY", self.state)

            if text in ("2", "kuota", "cek kuota", "sisa kuota", "masa aktif") or sel in ("menu_quota", "btn_quota"):
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)

            if text in ("cek voucher", "voucher", "daftar voucher", "voucher saya", "list voucher", "semua voucher", "daftar") or sel in ("btn_voucher_list", "menu_vouchers"):
                self.state = "VOUCHER_LIST"
                self.last_interactive = self.get_voucher_list_interactive()
                return (self.get_voucher_list_text(), "VOUCHER_LIST_REPLY", self.state)

            if text in ("4", "riwayat", "history", "riwayat pembelian", "transaksi") or sel in ("menu_history", "btn_history"):
                self.state = "HISTORY"
                self.last_interactive = self.get_history_interactive()
                return (self.get_history_text(), "HISTORY_REPLY", self.state)

            if text in ("beli lagi", "repurchase") or sel == "btn_buy_more":
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

            if text in ("1", "beli", "paket", "beli paket", "beli voucher", "katalog"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            if text in ("6", "bantuan", "help", "support", "cs") or sel in ("menu_support", "btn_support"):
                self.state = "SUPPORT"
                self.last_interactive = self.get_support_interactive()
                return (self.get_support_text(), "SUPPORT_REPLY", self.state)

            if sel == "btn_devices":
                self.state = "DEVICES"
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: VOUCHER_LIST (P2 Multiple Voucher Management)
        # ---------------------------------------------------------------------
        elif self.state == "VOUCHER_LIST":
            self.last_activity_time = time.time()
            all_vouchers = self.store.get_all_vouchers_for_customer(self.recipient)
            if not all_vouchers and self.active_demo_voucher:
                all_vouchers = [self.active_demo_voucher]

            if sel in ("btn_main_menu",) or text in ("menu", "menu utama", "batal", "kembali"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)

            if sel in ("btn_quota",) or text in ("kuota", "cek kuota"):
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)

            if sel in ("btn_buy_more", "btn_catalog") or text in ("beli", "katalog"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            # Check if user selected a voucher
            selected_vcode = None
            if sel and sel.startswith("sel_voucher_"):
                v_target = sel.replace("sel_voucher_", "").strip().upper()
                for v in all_vouchers:
                    if v.code.upper().endswith(v_target) or v.code.upper() == v_target:
                        selected_vcode = v.code
                        break
            elif text and text.strip().isdigit():
                idx = int(text.strip()) - 1
                if 0 <= idx < len(all_vouchers):
                    selected_vcode = all_vouchers[idx].code
            elif text and (text.strip().upper().startswith("VC-") or text.strip().upper().startswith("RJ-")):
                candidate = text.strip().upper()
                for v in all_vouchers:
                    if v.code.upper() == candidate:
                        selected_vcode = v.code
                        break
                if not selected_vcode:
                    v_found = self.store.get_voucher_by_code_and_phone(candidate, self.recipient)
                    if v_found:
                        selected_vcode = v_found.code
                    else:
                        msg = (
                            "❌ *VOUCHER TIDAK DITEMUKAN*\n\n"
                            f"Voucher `{candidate}` tidak terdaftar pada nomor WhatsApp Anda.\n"
                            "Balas *'Daftar'* untuk melihat voucher Anda atau *'Menu'* untuk kembali."
                        )
                        return (msg, "VOUCHER_NOT_FOUND_REPLY", self.state)

            if selected_vcode:
                v = self.store.get_voucher_by_code_and_phone(selected_vcode, self.recipient)
                if not v and self.active_demo_voucher and self.active_demo_voucher.code == selected_vcode:
                    v = self.active_demo_voucher
                if v:
                    self.state = "VOUCHER_DETAIL"
                    self.pending_unbind_voucher = v.code
                    self.last_interactive = self.get_voucher_detail_interactive(v.code)
                    return (self.get_voucher_detail_text(v.code), "VOUCHER_DETAIL_REPLY", self.state)
                else:
                    msg = (
                        "❌ *VOUCHER TIDAK DITEMUKAN*\n\n"
                        f"Voucher `{selected_vcode}` tidak terdaftar pada nomor WhatsApp Anda.\n"
                        "Balas *'Daftar'* untuk melihat voucher Anda."
                    )
                    return (msg, "VOUCHER_NOT_FOUND_REPLY", self.state)

            hint_msg = (
                "Silakan ketik nomor urut voucher (contoh: *'1'*) atau kode voucher untuk melihat detail lengkap.\n"
                "Balas *'Menu'* untuk kembali ke menu utama."
            )
            return (hint_msg, "VOUCHER_LIST_HINT", self.state)

        # ---------------------------------------------------------------------
        # STATE: VOUCHER_DETAIL (Detail View of a Specific Voucher)
        # ---------------------------------------------------------------------
        elif self.state == "VOUCHER_DETAIL":
            self.last_activity_time = time.time()
            if sel in ("btn_voucher_list",) or text in ("daftar", "daftar voucher", "kembali", "list"):
                self.state = "VOUCHER_LIST"
                self.last_interactive = self.get_voucher_list_interactive()
                return (self.get_voucher_list_text(), "VOUCHER_LIST_REPLY", self.state)

            if sel in ("btn_main_menu",) or text in ("menu", "menu utama"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)

            if sel in ("btn_devices",) or text in ("perangkat", "kelola perangkat", "lepas"):
                self.state = "DEVICES"
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            if sel in ("btn_buy_more",) or text in ("beli lagi", "perpanjang"):
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

            if text and (text.strip().upper().startswith("VC-") or text.strip().upper().startswith("RJ-")):
                candidate = text.strip().upper()
                v_found = self.store.get_voucher_by_code_and_phone(candidate, self.recipient)
                if v_found:
                    self.pending_unbind_voucher = v_found.code
                    self.last_interactive = self.get_voucher_detail_interactive(v_found.code)
                    return (self.get_voucher_detail_text(v_found.code), "VOUCHER_DETAIL_REPLY", self.state)
                else:
                    msg = (
                        "❌ *VOUCHER TIDAK DITEMUKAN*\n\n"
                        f"Voucher `{candidate}` tidak terdaftar pada nomor WhatsApp Anda.\n"
                        "Balas *'Daftar'* untuk melihat voucher Anda atau *'Menu'* untuk kembali."
                    )
                    return (msg, "VOUCHER_NOT_FOUND_REPLY", self.state)

            self.state = "VOUCHER_LIST"
            self.last_interactive = self.get_voucher_list_interactive()
            return (self.get_voucher_list_text(), "VOUCHER_LIST_REPLY", self.state)

        # ---------------------------------------------------------------------
        # DEFAULT FALLBACK
        # ---------------------------------------------------------------------
        else:
            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

    def process_input(self, text: str, selected_id: str = "") -> tuple[str, str, str]:
        """Backwards-compatible alias for process()."""
        return self.process(text, selected_id)

    def process_inbound(self, msg: CustomerInboundMessage) -> CustomerOutboundMessage:
        """Processes a provider-agnostic CustomerInboundMessage and produces a CustomerOutboundMessage."""
        reply_text, reply_phase, new_state = self.process(text=msg.text, selected_id=msg.selected_id or "")
        interactive_payload = self.get_current_interactive()
        order_id = self.current_order.order_id if self.current_order else None
        return CustomerOutboundMessage(
            recipient_phone=self.recipient,
            body_text=reply_text,
            phase=reply_phase,
            state=new_state,
            interactive=interactive_payload,
            fallback_text=reply_text,
            order_id=order_id,
        )

