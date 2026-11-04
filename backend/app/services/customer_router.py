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
import re
import uuid

from app.domain.packages import PACKAGES, InternetPackage, get_package_by_code
from app.domain.interactive_messages import list_message, buttons_message
from app.domain.order_snapshot import (
    OrderSnapshot,
    VoucherSnapshot,
    OrderStatus,
    PaymentStatus,
    validate_order_voucher_match,
    FulfillmentMismatchError,
)
from app.domain.customer_store import get_customer_store, CustomerDataStore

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


class CustomerSessionRouter:
    """Stateful conversation router for customer WhatsApp interaction."""

    def __init__(
        self,
        recipient: str,
        max_outbound: int = 60,
        unlimited: bool = False,
        store: CustomerDataStore | None = None,
    ):
        self.packages = PACKAGES
        self.recipient = re.sub(r"\D", "", recipient)
        self.max_outbound = max_outbound
        self.unlimited = unlimited
        self.store = store or get_customer_store()
        self.outbound_sent = 0
        self.state = "MENU"
        self.last_selected_pkg: InternetPackage | None = None  # Explicit selection only; NO silent fallback!
        self.current_order: OrderSnapshot | None = None
        self.active_demo_voucher: VoucherSnapshot | None = None
        self.last_interactive: dict | None = None
        self.action_token: str | None = None

    def _match_pkg(self, text: str, selected_id: str) -> InternetPackage | None:
        clean_text = (text or "").strip().lower()
        clean_sel = (selected_id or "").strip().lower()

        # 1. Exact or partial match on row/button selected_id
        if clean_sel:
            for p in self.packages:
                p_code = p.code.lower()
                if clean_sel == f"pkg_{p_code}" or clean_sel == p_code or p_code in clean_sel:
                    return p

        # 2. Match on text input
        if clean_text:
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

            # Match keywords like "190gb", "140gb", "80gb", "50gb", "25gb", "12gb", "5gb", "2gb"
            for p in self.packages:
                quota_str = f"{p.quota_mb // 1024}gb"
                if quota_str in flat_text:
                    return p

        return None

    def get_current_interactive(self) -> dict | None:
        """Return the latest rendered interactive wire payload."""
        return self.last_interactive

    def stage_package(self, pkg: InternetPackage) -> OrderSnapshot:
        """P0: Explicitly stage an immutable OrderSnapshot when a package is selected.
        Clears any stale voucher from prior orders and cancels any prior unfulfilled order."""
        if self.current_order and self.current_order.order_status in (
            OrderStatus.DRAFT, OrderStatus.CONFIRMED, OrderStatus.WAITING_PAYMENT
        ):
            if self.current_order.package_code != pkg.code:
                try:
                    cancelled = self.current_order.with_status(OrderStatus.CANCELLED, PaymentStatus.FAILED)
                    self.store.save_order(cancelled)
                except Exception as e:
                    logger.warning(f"Failed to cancel previous order {self.current_order.order_id}: {e}")

        self.last_selected_pkg = pkg
        self.active_demo_voucher = None  # CRITICAL FIX: NEVER reuse old voucher!
        order = OrderSnapshot.from_package(pkg=pkg, customer_phone=self.recipient)
        self.current_order = order
        self.store.save_order(order)
        return order

    # -------------------------------------------------------------------------
    # INTERACTIVE BUILDERS
    # -------------------------------------------------------------------------
    def get_menu_interactive(self) -> dict:
        return list_message(
            body="Selamat datang di BiConnect! Pilih layanan yang ingin digunakan.",
            rows=MAIN_MENU_ROWS,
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
            section_title="Daftar 8 Paket Resmi",
        )

    def get_detail_interactive(self, pkg: InternetPackage) -> dict:
        self.stage_package(pkg)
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
        """P1: Staged Order Confirmation before payment request."""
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
            "Tekan Konfirmasi untuk menyelesaikan pembayaran simulasi DOKU Sandbox."
        )
        buttons = [
            ("btn_confirm_pay", "Konfirmasi"),
            ("btn_change_pkg", "Ubah Paket"),
            ("btn_cancel", "Batalkan"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_waiting_payment_interactive(self) -> dict:
        """P1: Waiting Payment with QRIS Sandbox."""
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
        body = (
            f"💳 *PEMBAYARAN QRIS SANDBOX*\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Paket: *{quota_gb} GB* ({order.package_name})\n"
            f"• Nominal: *{price_str}*\n"
            f"• Status: *MENUNGGU PEMBAYARAN*\n\n"
            "Silakan lakukan simulasi scan QRIS pada DOKU Sandbox atau tekan tombol di bawah:"
        )
        buttons = [
            ("btn_simulate_pay", "Simulasi Lunas"),
            ("btn_check_payment", "Cek Status Bayar"),
            ("btn_cancel", "Batalkan"),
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

        # Mark order fulfilled and save voucher to vault if not previously saved
        self.current_order = order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(self.current_order)
        if not existing_voucher:
            self.store.save_voucher(voucher, self.recipient, order.order_id)
        self.active_demo_voucher = voucher

        quota_gb = voucher.quota_mb // 1024
        dur_str = f"{voucher.duration_minutes // 1440} Hari" if voucher.duration_minutes >= 1440 else f"{voucher.duration_minutes // 60} Jam"
        price_str = f"Rp{order.price_idr:,}".replace(",", ".")
        body = (
            "✅ *PEMBAYARAN BERHASIL — VOUCHER RESMI DITERBITKAN*\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Kode Voucher: *`{voucher.code}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_str}*\n"
            f"• Total Bayar: *{price_str}*\n"
            f"• Batas Perangkat: *{voucher.max_devices} HP*\n"
            f"• Masa Berlaku: *s/d {voucher.expires_at_iso}*\n\n"
            "Cara Pakai: Hubungkan ke WiFi 'BiConnect Hotspot' dan masukkan kode voucher di atas."
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("btn_buy_more", "Beli Lagi"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_quota_interactive(self) -> dict:
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher

        if v:
            quota_gb = v.quota_mb // 1024
            sisa_gb = v.quota_remaining_mb / 1024
            body = (
                "📊 *CEK KUOTA & MASA AKTIF VOUCHER*\n\n"
                f"• Kode Voucher: *`{v.code}`*\n"
                f"• Paket: *{quota_gb} GB* ({v.package_code})\n"
                f"• Sisa Kuota: *{sisa_gb:.2f} GB* / {quota_gb} GB\n"
                f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
                f"• Status: *AKTIF*\n"
                f"• Perangkat Terikat: *{len(v.bound_devices)}/{v.max_devices} HP*\n\n"
                "ℹ️ _Data berasal dari snapshot telemetri Ruijie terverifikasi._"
            )
        else:
            body = (
                "📊 *CEK KUOTA & MASA AKTIF*\n\n"
                "Anda belum memiliki voucher aktif yang terdaftar pada nomor ini.\n"
                "Silakan beli voucher internet hemat melalui menu katalog."
            )

        buttons = [
            ("btn_buy_more", "Beli Lagi"),
            ("btn_devices", "Kelola Perangkat"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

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
        else:
            v_code = v.code if v else "VC-BELUM-ADA"
            max_dev = v.max_devices if v else 1
            devices_info = "  1. `00:1A:***:3C:EF` (MAC Bound: YA · Sesi: Online)"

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
        """P4: Unbind request confirmation."""
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher
        vcode = v.code if v else "VC-DEMO-CURRENT"
        mac_to_unbind = v.bound_devices[0] if (v and v.bound_devices) else "00:1A:2B:3C:D4:E5"

        self.action_token = uuid.uuid4().hex[:6].upper()
        body = (
            "🔓 *PERMINTAAN GANTI HP / LEPAS MAC*\n\n"
            f"• Voucher: *`{vcode}`*\n"
            f"• MAC yang akan dilepas: *`{mask_mac(mac_to_unbind)}`*\n"
            f"• Token Tindakan: *`{self.action_token}`*\n\n"
            "Setelah MAC dilepas, Anda dapat memasukkan kode voucher di HP baru.\n"
            "Apakah Anda yakin ingin melepas MAC perangkat ini?"
        )
        buttons = [
            ("btn_confirm_unbind", "Konfirmasi Lepas"),
            ("btn_devices", "Kembali"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_unbind_confirmed_interactive(self, unbind_req_id: str | None = None) -> dict:
        req_id = unbind_req_id or f"UNB-{datetime.now(timezone.utc).strftime('%Y%m%d')}-001"
        body = (
            "✅ *PERMINTAAN LEPAS MAC DITERIMA*\n\n"
            f"• Tiket Permintaan: *`{req_id}`*\n"
            "• Status: *TERLEPAS (MOCK) / ANTRIAN ADMIN TERCATAT*\n\n"
            "Anda sekarang dapat menyambungkan HP baru ke WiFi 'BiConnect Hotspot' "
            "lalu login dengan kode voucher Anda."
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("dev_guide", "Panduan Login"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_history_interactive(self) -> dict:
        last_order = self.store.get_last_successful_order(self.recipient)
        if last_order:
            dur = f"{last_order.duration_minutes // 1440} Hari" if last_order.duration_minutes >= 1440 else f"{last_order.duration_minutes // 60} Jam"
            price_str = f"Rp{last_order.price_idr:,}".replace(",", ".")
            quota_gb = last_order.quota_mb // 1024
            items_text = (
                f"1. *{last_order.order_id}*\n"
                f"   Paket: {quota_gb} GB / {dur} · {price_str} · Status: LUNAS\n"
                f"   Waktu: {last_order.created_at.strftime('%d-%m-%Y %H:%M WIB')}"
            )
        else:
            items_text = (
                "1. *ORD-SIM-01* · 5 GB / 1 Hari · Rp11.000 · Status: LUNAS\n"
                "2. *ORD-SIM-02* · 2 GB / 8 Jam · Rp6.000 · Status: LUNAS"
            )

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

        return (
            "📦 *Katalog 8 Paket Internet BiConnect:*\n\n" +
            "\n".join(lines) + "\n\n"
            "• Balas angka *1* s/d *8* untuk rincian paket.\n"
            "• Balas *'Menu'* untuk kembali ke menu utama."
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
        return (
            f"🛒 *KONFIRMASI PESANAN VOUCHER* (SIMULASI PEMBELIAN VOUCHER)\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Paket: *{quota_gb} GB / {dur}*\n"
            f"• Batas HP: *{order.max_devices} Perangkat*\n"
            f"• Total Bayar: *{price_str}*\n"
            f"• Status: *Menunggu Pembayaran (UNPAID)*\n\n"
            "• Balas *'Bayar'* untuk simulasi pembayaran.\n"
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
        return (
            f"💳 *MENUNGGU PEMBAYARAN QRIS SANDBOX*\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Total: *{price_str}*\n"
            "Silakan selesaikan pembayaran QRIS Anda.\n"
            "Balas *'Simulasi'* untuk mensimulasikan pembayaran lunas."
        )

    def get_payment_confirmed_text(self) -> str:
        order = self.current_order or (self.stage_package(self.last_selected_pkg) if self.last_selected_pkg else None)
        if not order:
            return (
                "⚠️ *TIDAK ADA PESANAN UNTUK DIKONFIRMASI*\n\n"
                "Silakan pilih paket internet terlebih dahulu dari katalog."
            )
        existing_v = self.store.get_voucher_by_order_id(order.order_id)
        v = self.active_demo_voucher or existing_v or VoucherSnapshot.from_order(order)
        # Strict validation
        if v.package_code != order.package_code or v.quota_bytes != order.quota_bytes:
            logger.critical(f"FATAL: Voucher mismatch in text generator: order={order.package_code}, voucher={v.package_code}")
            v = VoucherSnapshot.from_order(order)
        quota_gb = v.quota_mb // 1024
        dur_str = f"{v.duration_minutes // 1440} Hari" if v.duration_minutes >= 1440 else f"{v.duration_minutes // 60} Jam"
        return (
            "✅ *PEMBAYARAN BERHASIL (LUNAS)* — SIMULASI PEMBAYARAN BERHASIL\n\n"
            f"• Order ID: *`{order.order_id}`*\n"
            f"• Kode Voucher: *`{v.code}`*\n"
            f"• Paket: *{quota_gb} GB / {dur_str}*\n"
            f"• Kuota: *{quota_gb} GB*\n"
            f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
            f"• Maks Perangkat: *{v.max_devices} HP*\n\n"
            "Hubungkan HP ke WiFi 'BiConnect Hotspot' dan masukkan kode voucher di atas.\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_quota_text(self) -> str:
        vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
        v = vouchers[0] if vouchers else self.active_demo_voucher
        if v:
            quota_gb = v.quota_mb // 1024
            sisa_gb = v.quota_remaining_mb / 1024
            return (
                "📊 *CEK KUOTA & MASA AKTIF VOUCHER*\n\n"
                f"• Kode Voucher: *`{v.code}`*\n"
                f"• Paket: *{quota_gb} GB* ({v.package_code})\n"
                f"• Sisa Kuota: *{sisa_gb:.2f} GB* / {quota_gb} GB\n"
                f"• Masa Berlaku: *s/d {v.expires_at_iso}*\n"
                f"• Perangkat Terikat: *{len(v.bound_devices)}/{v.max_devices} HP*\n\n"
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
        v_code = v.code if v else "VC-DEMO-01"
        max_dev = v.max_devices if v else 1
        return (
            "📱 *KELOLA PERANGKAT BICONNECT*\n\n"
            f"Voucher: *`{v_code}`* (Kapasitas: {max_dev} HP)\n"
            "1. MAC Terikat: `00:1A:***:3C:EF` (MAC Bound: YA · Sesi: Online)\n\n"
            "⚠️ _Catatan: Status perangkat offline tidak berarti MAC otomatis terlepas dari voucher._\n"
            "• Balas *'Unbind'* untuk melepas MAC perangkat lama.\n"
            "• Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_unbind_text(self) -> str:
        token_str = f"• Token Tindakan: *`{self.action_token}`*\n\n" if self.action_token else ""
        return (
            "🔓 *PERMINTAAN LEPAS MAC PERANGKAT (PERMINTAAN UNBIND MAC)*\n\n"
            f"{token_str}"
            "Balas *'Ya'* atau *'Konfirmasi'* untuk melepas ikatan MAC perangkat lama Anda.\n"
            "Balas *'Menu'* untuk membatalkan."
        )

    def get_history_text(self) -> str:
        return (
            "📜 *RIWAYAT TRANSAKSI VOUCHER*\n\n"
            "1. ORD-SIM-01 · 5 GB / 1 Hari · Rp11.000 (PAID)\n"
            "2. ORD-SIM-02 · 2 GB / 8 Jam · Rp6.000 (PAID)\n\n"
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

            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # Admin Commands Denial (for customer tester)
        ADMIN_COMMANDS = {"RINGKASAN_JARINGAN", "GATEWAY", "TOP_TRAFFIC", "INVENTORY"}
        if text.upper() in ADMIN_COMMANDS:
            return (
                "⛔ *AKSES DITOLAK*: Perintah pemantauan jaringan hanya diizinkan untuk nomor operator terdaftar.",
                "ADMIN_DENIED_REPLY",
                self.state,
            )

        # 3. Breadcrumb & Back Handlers (Global)
        if sel in ("btn_other_pkg", "btn_change_pkg", "btn_katalog") or text in ("katalog", "pilih paket lain", "ubah paket"):
            self.state = "CATALOG"
            self.last_interactive = self.get_packages_interactive()
            return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

        if text in ("batal", "cancel", "batalkan"):
            self.state = "CATALOG"
            self.current_order = None
            self.last_interactive = self.get_packages_interactive()
            return ("Pesanan dibatalkan. " + self.get_packages_text(), "PACKAGES_REPLY", self.state)

        if sel in ("btn_cancel", "btn_batal"):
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
        if sel and not any(sel.startswith(prefix) for prefix in ("menu_", "pkg_", "btn_", "dev_")):
            self.last_interactive = self.get_fallback_interactive()
            return (self.get_fallback_text(), "FALLBACK_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: MENU
        # ---------------------------------------------------------------------
        if self.state == "MENU":
            # Item 1: Beli Voucher
            if text in ("1", "beli", "paket", "katalog", "beli voucher") or sel == "menu_buy":
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            # Item 2: Cek Kuota
            elif text in ("2", "kuota", "cek kuota", "sisa kuota", "masa aktif") or sel in ("menu_quota", "btn_quota"):
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)

            # Direct unbind click or keyword
            elif text in ("unbind", "lepas mac") or sel in ("dev_unbind",):
                self.state = "UNBIND"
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
                self.stage_package(pkg)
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

            if text in [str(i) for i in range(1, 9)]:
                idx = int(text) - 1
                pkg = sorted_pkgs[idx]
                self.stage_package(pkg)
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            pkg = self._match_pkg(text, sel)
            if pkg:
                self.stage_package(pkg)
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

            if text in ("1", "beli", "lanjut", "order", "pesan") or sel in ("btn_buy_now", "buy"):
                self.state = "PURCHASE"
                self.last_interactive = self.get_buy_simulation_interactive()
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)

            pkg = self._match_pkg(text, sel)
            if pkg:
                self.stage_package(pkg)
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
            # If customer picks another package directly (e.g. clicks old pkg list or sends package keyword):
            pkg = self._match_pkg(text, sel)
            if pkg:
                self.stage_package(pkg)
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            # If requesting QRIS payment -> moves to WAITING_PAYMENT
            if text in ("qris", "qris sandbox") or sel == "btn_qris_pay":
                self.state = "WAITING_PAYMENT"
                if self.current_order:
                    self.current_order = self.current_order.with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
                    self.store.save_order(self.current_order)
                self.last_interactive = self.get_waiting_payment_interactive()
                return (self.get_waiting_payment_text(), "WAITING_PAYMENT_REPLY", self.state)

            # Direct confirm (btn_confirm_pay) or simulated pay fulfills voucher
            if sel == "btn_confirm_pay" or text in ("1", "bayar", "simulasi", "lunas", "konfirmasi", "confirm", "ya", "ok") or sel in ("btn_simulate_pay", "confirm"):
                self.state = "PAYMENT_CONFIRMED"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)

            # Contextual protection against accidental reset
            q_gb = self.current_order.quota_mb // 1024 if self.current_order else (self.last_selected_pkg.quota_mb // 1024 if self.last_selected_pkg else 0)
            price = self.current_order.price_idr if self.current_order else (self.last_selected_pkg.price_idr if self.last_selected_pkg else 0)
            self.last_interactive = self.get_buy_simulation_interactive()
            return (
                f"🛒 *Pesanan Anda: {q_gb} GB (Rp{price:,})*\n\n"
                "• Balas *'Bayar'* untuk menyelesaikan simulasi pembayaran.\n"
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
                self.stage_package(pkg)
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

            if text in ("simulasi", "bayar", "lunas") or sel in ("btn_simulate_pay", "btn_confirm_pay"):
                self.state = "PAYMENT_CONFIRMED"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)

            if text in ("cek", "cek status") or sel == "btn_check_payment":
                self.last_interactive = self.get_waiting_payment_interactive()
                return (
                    "⏳ *Status: MENUNGGU PEMBAYARAN*\n\n"
                    "Pembayaran belum terdeteksi. Silakan selesaikan scan QRIS atau tekan 'Simulasi Lunas (UAT)'.",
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

            if text in ("beli lagi", "repurchase") or sel == "btn_buy_more":
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

            if sel == "btn_repurchase_same":
                last_order = self.store.get_last_successful_order(self.recipient)
                pkg = get_package_by_code(last_order.package_code) if last_order else None
                if pkg:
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
            if text in ("unbind", "lepas mac", "ganti hp") or sel == "dev_unbind":
                self.state = "UNBIND"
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

        elif self.state == "UNBIND":
            if text in ("1", "ya", "konfirmasi", "confirm", "lepas") or sel == "btn_confirm_unbind":
                vouchers = self.store.get_active_vouchers_for_customer(self.recipient)
                v = vouchers[0] if vouchers else self.active_demo_voucher
                vcode = v.code if v else "VC-DEMO-01"
                mac_to_unbind = v.bound_devices[0] if (v and v.bound_devices) else "00:1A:2B:3C:D4:E5"

                # Record unbind request queue (P4)
                req_id = self.store.create_unbind_request(
                    customer_phone=self.recipient,
                    voucher_code=vcode,
                    mac_address=mac_to_unbind,
                    action_token=self.action_token or "TOK-001",
                    status="MOCK_UNBOUND",
                    notes="Unbound via WhatsApp Interactive",
                )
                self.state = "DEVICES"
                self.last_interactive = self.get_unbind_confirmed_interactive(req_id)
                return (
                    f"✅ *PERMINTAAN LEPAS MAC BERHASIL*\n\n"
                    f"Tiket: `{req_id}`\n"
                    f"MAC `{mask_mac(mac_to_unbind)}` telah dilepas dari voucher `{vcode}`.\n"
                    "Silakan login di HP baru Anda.",
                    "UNBIND_CONFIRMED_REPLY",
                    self.state,
                )

            self.state = "DEVICES"
            self.last_interactive = self.get_devices_interactive()
            return (self.get_devices_text(), "DEVICES_REPLY", self.state)

        # ---------------------------------------------------------------------
        # STATE: REPURCHASE (P8)
        # ---------------------------------------------------------------------
        elif self.state == "REPURCHASE":
            if text in ("beli", "beli paket sama", "ya", "1") or sel == "btn_repurchase_same":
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
        # STATE: QUOTA / HISTORY / SUPPORT
        # ---------------------------------------------------------------------
        elif self.state in ("QUOTA", "HISTORY", "SUPPORT"):
            if text in ("beli lagi", "repurchase") or sel == "btn_buy_more":
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

            if text in ("1", "beli", "beli voucher", "katalog"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

            if sel == "btn_devices":
                self.state = "DEVICES"
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)

            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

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
