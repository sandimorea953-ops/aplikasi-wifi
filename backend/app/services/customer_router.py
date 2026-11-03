"""Customer Session Router for WhatsApp Multi-Turn Conversation.

Maintains customer conversation state across operational phases:
- MENU, CATALOG, PACKAGE_DETAIL, PURCHASE, PAYMENT_MOCK, QUOTA,
  DEVICES, UNBIND, HISTORY, REPURCHASE, SUPPORT

Guarantees:
- WhatsApp Native Interactive List & Reply Buttons (via app.domain.interactive_messages).
- Formatted human-readable text fallbacks for compatibility.
- Resolves number collisions (e.g. choice 5 in MENU vs choice 5 in CATALOG).
- Preserves canonical 8 packages and pricing (5GB = Rp11.000).
- Reusable across any transport (Meta Cloud API, API.CO.ID, Simulator).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import re
import uuid
from app.domain.packages import PACKAGES
from app.domain.interactive_messages import list_message, buttons_message


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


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
        "title": "Perangkat Terhubung",
        "description": "Daftar MAC terhubung dan status",
    },
    {
        "id": "menu_unbind",
        "title": "Ganti HP / Unbind",
        "description": "Permintaan pelepasan MAC perangkat",
    },
    {
        "id": "menu_history",
        "title": "Riwayat Transaksi",
        "description": "Riwayat pembelian voucher Anda",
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


class CustomerSessionRouter:
    """Stateful conversation router for customer WhatsApp interaction."""

    def __init__(self, recipient: str, max_outbound: int = 60, unlimited: bool = False):
        self.packages = PACKAGES
        self.recipient = recipient
        self.max_outbound = max_outbound
        self.unlimited = unlimited
        self.outbound_sent = 0
        self.state = "MENU"
        self.last_selected_pkg = PACKAGES[1]  # Default 5 GB
        self.active_demo_voucher = None
        self.last_interactive: dict | None = None
        self.history = [
            {"order_id": "ORD-SIM-01", "package": "5 GB / 1 Hari", "price": 11000, "status": "PAID (MOCK)", "date": "Hari ini"},
            {"order_id": "ORD-SIM-02", "package": "2 GB / 8 Jam", "price": 6000, "status": "PAID (MOCK)", "date": "Kemarin"},
        ]

    def _match_pkg(self, text: str, selected_id: str):
        for p in self.packages:
            if p.code.lower() == text or p.code.lower() in text:
                return p
            clean_code = p.code.lower().replace("_", "")
            if clean_code in text.replace(" ", "").replace("_", ""):
                return p
        if selected_id:
            for p in self.packages:
                if p.code.lower() in selected_id.lower() or f"pkg_{p.code.lower()}" in selected_id.lower():
                    return p
        return None

    def get_current_interactive(self) -> dict | None:
        """Return the latest rendered interactive wire payload."""
        return self.last_interactive

    def render_interactive(self, phase: str | None = None) -> dict | None:
        """Render interactive payload for specified phase or current state."""
        p = phase or self.state
        if p in ("MENU", "MENU_REPLY"):
            return self.get_menu_interactive()
        elif p in ("CATALOG", "PACKAGES_REPLY", "CATALOG_HINT_REPLY"):
            return self.get_packages_interactive()
        elif p in ("PACKAGE_DETAIL", "DETAIL_REPLY", "DETAIL_HINT_REPLY"):
            return self.get_detail_interactive(self.last_selected_pkg)
        elif p in ("PURCHASE", "BUY_SIMULATION_REPLY", "PURCHASE_HINT_REPLY"):
            return self.get_buy_simulation_interactive()
        elif p in ("PAYMENT_MOCK", "PAYMENT_CONFIRMED_REPLY", "PAYMENT_HINT_REPLY"):
            return self.get_payment_confirmed_interactive()
        elif p in ("QUOTA", "QUOTA_REPLY"):
            return self.get_quota_interactive()
        elif p in ("DEVICES", "DEVICES_REPLY", "DEVICES_HINT_REPLY"):
            return self.get_devices_interactive()
        elif p in ("UNBIND", "UNBIND_REPLY"):
            return self.get_unbind_interactive()
        elif p in ("HISTORY", "HISTORY_REPLY", "HISTORY_HINT_REPLY"):
            return self.get_history_interactive()
        elif p in ("REPURCHASE", "REPURCHASE_REPLY", "REPURCHASE_HINT_REPLY"):
            return self.get_repurchase_interactive()
        elif p in ("SUPPORT", "SUPPORT_REPLY"):
            return self.get_support_interactive()
        elif p == "NETWORK_STATUS_REPLY":
            return self.get_network_status_interactive()
        elif p == "FAQ_REPLY":
            return self.get_faq_interactive()
        elif p in ("FALLBACK_REPLY", "GENERIC_HINT_REPLY"):
            return self.get_fallback_interactive()
        return None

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
                desc = f"{price_str} · {dur} · {p.max_devices} HP · Kuota Bersama"[:72]
            else:
                desc = f"{price_str} · {dur} · {p.max_devices} HP · 5 Mbps"[:72]

            rows.append({
                "id": row_id,
                "title": title,
                "description": desc,
            })
        return list_message(
            body="Pilih paket internet BiConnect sesuai kebutuhan Anda. Kecepatan hingga 5 Mbps.",
            rows=rows,
            button="Pilih Paket",
            header="Katalog Paket Internet",
            section_title="Daftar Paket Resmi",
        )

    def get_detail_interactive(self, pkg) -> dict:
        self.last_selected_pkg = pkg
        dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
        price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
        quota_gb = pkg.quota_mb // 1024
        mock_note = "\n⚠️ _Profil MOCK ONLY; Ruijie LIVE BLOCKED._" if pkg.mock_only else ""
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
        pkg = self.last_selected_pkg
        dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
        price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
        quota_gb = pkg.quota_mb // 1024
        body = (
            f"🛒 *Konfirmasi Pesanan*\n\n"
            f"• Paket: *{quota_gb} GB / {dur}*\n"
            f"• Total: *{price_str}*\n"
            "• Metode: *QRIS / DOKU Sandbox*\n"
            "• Status: *Menunggu Pembayaran (MOCK)*\n\n"
            "Lanjutkan ke pembayaran simulasi?"
        )
        buttons = [
            ("btn_confirm_pay", "Konfirmasi"),
            ("btn_change_pkg", "Ubah Paket"),
            ("btn_cancel", "Batalkan"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def _ensure_demo_voucher(self):
        if not self.active_demo_voucher:
            pkg = self.last_selected_pkg
            vcode = f"VC-{pkg.quota_mb // 1024}GB-{uuid.uuid4().hex[:4].upper()}"
            self.active_demo_voucher = {
                "code": vcode,
                "package": pkg.code,
                "quota_total": pkg.quota_mb,
                "quota_remaining": int(pkg.quota_mb * 0.95),
                "expires": (datetime.now(timezone.utc) + timedelta(minutes=pkg.duration_minutes)).strftime("%d-%m-%Y %H:%M WIB"),
                "devices": f"1/{pkg.max_devices}",
            }
        return self.active_demo_voucher

    def get_payment_confirmed_interactive(self) -> dict:
        v = self._ensure_demo_voucher()
        body = (
            "✅ *SIMULASI PEMBAYARAN BERHASIL (MOCK)*\n\n"
            f"• Kode Voucher: *`{v['code']}`*\n"
            f"• Paket: *{v['package']}*\n"
            f"• Kuota: *{v['quota_total'] // 1024} GB*\n"
            f"• Masa Berlaku: *s/d {v['expires']}*\n\n"
            "Hubungkan ke WiFi 'BiConnect Hotspot' dan masukkan kode voucher."
        )
        buttons = [
            ("btn_quota", "Cek Kuota"),
            ("btn_buy_more", "Beli Lagi"),
            ("btn_main_menu", "Menu Utama"),
        ]
        return buttons_message(body=body, buttons=buttons)

    def get_quota_interactive(self) -> dict:
        return buttons_message(
            body=self.get_quota_text(),
            buttons=[
                ("btn_buy_more", "Beli Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_devices_interactive(self) -> dict:
        return buttons_message(
            body=self.get_devices_text(),
            buttons=[
                ("btn_unbind", "Ganti HP / Unbind"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_unbind_interactive(self) -> dict:
        return buttons_message(
            body=self.get_unbind_text(),
            buttons=[
                ("btn_support", "Bantuan Admin"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_history_interactive(self) -> dict:
        return buttons_message(
            body=self.get_history_text(),
            buttons=[
                ("btn_repurchase", "Beli Lagi"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_repurchase_interactive(self) -> dict:
        return buttons_message(
            body=self.get_repurchase_text(),
            buttons=[
                ("btn_confirm_pay", "Konfirmasi"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_support_interactive(self) -> dict:
        return buttons_message(
            body=self.get_support_text(),
            buttons=[
                ("btn_buy_more", "Beli Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_network_status_interactive(self) -> dict:
        return buttons_message(
            body=self.get_network_status_text(),
            buttons=[
                ("btn_buy_more", "Beli Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_faq_interactive(self) -> dict:
        return buttons_message(
            body=self.get_faq_text(),
            buttons=[
                ("btn_buy_more", "Beli Voucher"),
                ("btn_main_menu", "Menu Utama"),
            ]
        )

    def get_fallback_interactive(self) -> dict:
        return buttons_message(
            body=self.get_fallback_text(),
            buttons=[
                ("btn_main_menu", "Menu Utama"),
                ("btn_buy_more", "Beli Voucher"),
            ]
        )

    # -------------------------------------------------------------------------
    # TEXT FALLBACK BUILDERS
    # -------------------------------------------------------------------------
    def get_menu_text(self) -> str:
        quota_header = (
            "Status: Percakapan Aktif (Tanpa Batas)"
            if self.unlimited
            else f"Sisa Kuota UAT: {max(0, self.max_outbound - self.outbound_sent)} balasan"
        )
        return (
            "🌟 *BiConnect — Menu Utama Layanan WiFi*\n"
            f"Nomor Penguji: {mask_phone(self.recipient)} | {quota_header}\n\n"
            "Selamat datang di BiConnect! Silakan pilih layanan yang ingin digunakan:\n"
            "1. 📦 *Katalog Paket Internet* (8 Paket, 5 Mbps)\n"
            "2. 🛒 *Beli Voucher WiFi* (Simulasi Order & Mock Payment)\n"
            "3. 📊 *Cek Kuota & Masa Aktif*\n"
            "4. 📱 *Perangkat Terhubung* (Info MAC)\n"
            "5. 🔓 *Permintaan Unbind MAC* (Simulasi Tiket)\n"
            "6. 📜 *Riwayat Pembelian*\n"
            "7. 🔄 *Beli Lagi* (Repurchase Simulasi)\n"
            "8. ℹ️ *Bantuan Pelanggan & FAQ*\n\n"
            "_Balas angka *1* s/d *8* untuk memilih layanan._\n"
            "_Balas *STOP* untuk mengakhiri sesi kapan saja._"
        )

    def get_packages_text(self) -> str:
        lines = [
            "📦 *BiConnect — Katalog 8 Paket Internet (5 Mbps):*\n",
        ]
        sorted_pkgs = sorted(self.packages, key=lambda p: p.quota_mb)
        for idx, p in enumerate(sorted_pkgs, 1):
            dur = f"{p.duration_minutes // 1440} hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} jam"
            mock_note = " [MOCK ONLY]" if p.mock_only else ""
            lines.append(f"*{idx}*. {p.code} — {p.quota_mb // 1024} GB / {dur} — Rp{p.price_idr:,}".replace(",", ".") + f" ({p.max_devices} HP){mock_note}")
        lines.extend([
            "",
            "Balas angka *1* s/d *8* untuk melihat rincian paket.",
            "Balas *Kembali* atau *Menu* untuk kembali ke menu utama.",
        ])
        return "\n".join(lines)

    def get_detail_text(self, pkg) -> str:
        self.last_selected_pkg = pkg
        dur = f"{pkg.duration_minutes // 1440} hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} jam"
        mock_note = "\n⚠️ _Profil MOCK ONLY; Ruijie LIVE BLOCKED._" if pkg.mock_only else ""
        return (
            f"📋 *Rincian Paket: {pkg.code}*\n\n"
            f"• Kuota: *{pkg.quota_mb // 1024} GB*\n"
            f"• Masa Aktif: *{dur}*\n"
            f"• Kecepatan: *5 Mbps*\n"
            f"• Batas Perangkat: *{pkg.max_devices} HP*\n"
            f"• Harga: *Rp{pkg.price_idr:,}*".replace(",", ".") + "\n\n"
            f"Status: *Informasi Katalog*{mock_note}\n\n"
            "Pilihan navigasi:\n"
            "• Balas *'1'* atau *'Beli'* untuk simulasi pembelian paket ini.\n"
            "• Balas *'2'* atau *'Kembali'* untuk katalog paket.\n"
            "• Balas *'3'* atau *'Menu'* untuk menu utama."
        )

    def get_buy_simulation_text(self) -> str:
        pkg = self.last_selected_pkg
        order_id = f"ORD-SIM-{uuid.uuid4().hex[:6].upper()}"
        return (
            "🛒 *SIMULASI PEMBELIAN VOUCHER*\n\n"
            f"Paket: *{pkg.code}* ({pkg.quota_mb // 1024} GB)\n"
            f"Harga: *Rp{pkg.price_idr:,}*".replace(",", ".") + "\n"
            f"Order ID: *{order_id}*\n"
            "Metode Bayar: *QRIS / DOKU Sandbox*\n"
            "Status: *MENUNGGU PEMBAYARAN (MOCK)*\n\n"
            "💡 _Ini adalah transaksi simulasi (tanpa biaya nyata)._\n"
            "• Balas *'BAYAR'* atau *'1'* untuk menyelesaikan simulasi pembayaran.\n"
            "• Balas *'Kembali'* untuk memilih paket lain."
        )

    def get_payment_confirmed_text(self) -> str:
        pkg = self.last_selected_pkg
        vcode = f"VC-{pkg.quota_mb // 1024}GB-{uuid.uuid4().hex[:4].upper()}"
        self.active_demo_voucher = {
            "code": vcode,
            "package": pkg.code,
            "quota_total": pkg.quota_mb,
            "quota_remaining": int(pkg.quota_mb * 0.95),
            "expires": (datetime.now(timezone.utc) + timedelta(minutes=pkg.duration_minutes)).strftime("%d-%m-%Y %H:%M WIB"),
            "devices": f"1/{pkg.max_devices}",
        }
        return (
            "✅ *SIMULASI PEMBAYARAN BERHASIL (MOCK)*\n\n"
            f"Status Pembayaran: *LUNAS (PAID_MOCK)*\n"
            f"Paket: *{pkg.code}*\n\n"
            "🎫 *VOUCHER DEMO ANDA:*\n"
            f"Kode Voucher: *`{vcode}`*\n"
            f"Kuota: *{pkg.quota_mb // 1024} GB* (5 Mbps)\n"
            f"Masa Berlaku: *s/d {self.active_demo_voucher['expires']}*\n"
            f"Maks Perangkat: *{pkg.max_devices} HP*\n\n"
            "Cara Pakai: Hubungkan ke WiFi 'BiConnect Hotspot' lalu masukkan kode voucher di atas.\n\n"
            "• Balas *'3'* atau *'Cek Kuota'* untuk memantau status voucher ini.\n"
            "• Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_quota_text(self) -> str:
        if self.active_demo_voucher:
            v = self.active_demo_voucher
            return (
                "📊 *CEK KUOTA & MASA AKTIF (SIMULASI)*\n\n"
                f"Kode Voucher: *`{v['code']}`*\n"
                f"Paket: *{v['package']}*\n"
                f"Sisa Kuota: *{v['quota_remaining']:,} MB* / {v['quota_total']:,} MB\n".replace(",", ".") +
                f"Masa Berlaku: *{v['expires']}*\n"
                f"Status: *AKTIF (MOCK)*\n"
                f"Perangkat Terikat: *{v['devices']}*\n\n"
                "ℹ️ _Data berasal dari snapshot telemetri MOCK. Operasi live Ruijie BLOCKED._\n"
                "Balas *'Menu'* untuk kembali."
            )
        return (
            "📊 *CEK KUOTA & MASA AKTIF (SIMULASI)*\n\n"
            "Voucher Aktif Terdaftar: *VC-DEMO-***4660*\n"
            "Paket: *5 GB / 1 Hari*\n"
            "Sisa Kuota: *4.850 MB* / 5.120 MB\n"
            "Masa Berlaku: *Aktif s/d Besok 21:00 WIB*\n"
            "Status: *AKTIF (MOCK)*\n"
            "Perangkat Terikat: *1 / 1 HP*\n\n"
            "ℹ️ _Data berasal dari snapshot telemetri MOCK. Operasi live Ruijie BLOCKED._\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_devices_text(self) -> str:
        return (
            "📱 *PERANGKAT TERHUBUNG (SIMULASI)*\n\n"
            "Voucher: *VC-DEMO-***4660*\n"
            "Daftar Perangkat Terikat:\n"
            "1. MAC: *02:00:***:12:34*\n"
            "   Status: *ONLINE (MOCK)*\n"
            "   IP: *192.168.110.101*\n"
            "   Koneksi: *AP-Lobby-01*\n\n"
            "💡 _Kick Offline dan Unbind MAC berbeda; Offline bukan Unbound._\n"
            "Balas *'5'* atau *'Unbind'* jika Anda ingin mengajukan pelepasan MAC perangkat ini.\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_unbind_text(self) -> str:
        ref = f"UNBIND-REF-{uuid.uuid4().hex[:6].upper()}"
        return (
            "🔓 *PERMINTAAN UNBIND MAC (SIMULASI)*\n\n"
            f"Nomor Tiket: *`{ref}`*\n"
            "Perangkat Target: *02:00:***:12:34*\n"
            "Status: *PERMOHONAN TERCATAT (SIMULASI)*\n\n"
            "🛡️ *Catatan Keamanan:* Operasi WRITE Ruijie Cloud saat ini *BLOCKED AS DESIGNED*. "
            "Tiket ini disimpan untuk verifikasi operator dan tidak memutus koneksi gateway nyata.\n\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_history_text(self) -> str:
        return (
            "📜 *RIWAYAT TRANSAKSI (SIMULASI)*\n\n"
            "1. *ORD-SIM-01* | 5 GB / 1 Hari | Rp11.000\n"
            "   Status: *PAID (MOCK)* | Tgl: Hari ini\n"
            "2. *ORD-SIM-02* | 2 GB / 8 Jam | Rp6.000\n"
            "   Status: *PAID (MOCK)* | Tgl: Kemarin\n\n"
            "💡 _Semua riwayat di atas berlabel simulasi sandbox/mock._\n"
            "Balas *'7'* atau *'Beli Lagi'* untuk membeli ulang paket terakhir.\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_repurchase_text(self) -> str:
        return (
            "🔄 *PEMBELIAN KEMBALI (REPURCHASE SIMULASI)*\n\n"
            f"Paket Terakhir Anda: *{self.last_selected_pkg.code}* (Rp{self.last_selected_pkg.price_idr:,})\n\n".replace(",", ".") +
            "Apakah Anda ingin membeli paket ini kembali?\n"
            "Balas *'BAYAR'* untuk membuat order simulasi baru secara instan.\n"
            "Balas *'Menu'* untuk kembali."
        )

    def get_support_text(self) -> str:
        return (
            "ℹ️ *BANTUAN PELANGGAN BICONNECT*\n\n"
            "1. *Cara Beli:* Pilih paket di menu -> Balas 'Bayar' -> Dapatkan kode voucher.\n"
            "2. *Cara Pakai:* Hubungkan ke WiFi 'BiConnect Hotspot' -> Masukkan kode voucher di halaman portal login.\n"
            "3. *Cek Kuota:* Balas '3' atau 'Cek Kuota' kapan saja.\n"
            "4. *Pindah HP / Unbind:* Ajukan melalui menu '5' atau hubungi admin.\n"
            "5. *Kontak Admin:* WhatsApp 085121114667 (Jam operasional: 08:00 - 22:00 WIB).\n\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_network_status_text(self) -> str:
        return (
            "🌐 *STATUS JARINGAN BICONNECT*\n\n"
            "• Gateway Utama: *ONLINE (Normal)*\n"
            "• Access Points: *Semua AP Beroperasi Normal*\n"
            "• Kestabilan Sinyal: *99.8% Optimal*\n"
            "• Rata-rata Latensi: *12 ms*\n\n"
            "💡 _Jaringan hotspot beroperasi normal tanpa gangguan terdeteksi._\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_faq_text(self) -> str:
        return (
            "ℹ️ *FAQ & PANDUAN PENGGUNAAN BICONNECT*\n\n"
            "1. *Bagaimana cara menghubungkan perangkat?*\n"
            "   Pilih WiFi 'BiConnect Hotspot' -> Buka browser -> Masukkan kode voucher Anda.\n\n"
            "2. *Apakah kuota bisa dipakai di banyak HP?*\n"
            "   Paket standar untuk 1 HP. Untuk multi-device, pilih paket khusus 2 HP atau 3 HP.\n\n"
            "3. *Bagaimana jika ingin ganti HP?*\n"
            "   Gunakan menu 'Ganti HP / Unbind' untuk mengajukan pelepasan MAC perangkat lama.\n\n"
            "4. *Ke mana harus menghubungi bantuan?*\n"
            "   Pilih menu 'Bantuan Admin' atau hubungi CS di 085121114667.\n\n"
            "Balas *'Menu'* untuk kembali ke menu utama."
        )

    def get_admin_denied_text(self) -> str:
        return (
            "🔒 *AKSES DITOLAK*\n\n"
            "Nomor Anda terdaftar sebagai *Nomor Pelanggan Penguji*, bukan administrator.\n"
            "Perintah monitoring jaringan hanya dapat diakses oleh admin BiConnect yang terautentikasi.\n\n"
            "Balas *'Menu'* untuk kembali ke menu pelanggan."
        )

    def get_fallback_text(self) -> str:
        return (
            "BiConnect: Pesan belum dikenali.\n\n"
            "Balas *'Halo'* atau *'Menu'* untuk membuka menu 8 layanan BiConnect.\n"
            "Balas *'1'* untuk katalog paket atau *'STOP'* untuk berhenti."
        )

    # -------------------------------------------------------------------------
    # MAIN FSM PROCESSOR
    # -------------------------------------------------------------------------
    def process(self, text_raw: str, selected_id: str = "") -> tuple[str, str, str]:
        text = (text_raw or "").strip().lower()
        sel = (selected_id or "").strip().lower()
        sorted_pkgs = sorted(self.packages, key=lambda p: p.quota_mb)

        # 1. Stop / Opt-out
        if text in ("stop", "berhenti", "unsubscribe"):
            self.state = "STOPPED"
            self.last_interactive = None
            return ("Sesi UAT dihentikan atas permintaan Anda. Terima kasih telah menguji BiConnect!", "STOP_ACK", self.state)

        # 2. Global Reset to Main Menu
        if text in ("halo", "hi", "hai", "menu", "mulai") or sel in ("menu", "btn_main_menu", "main"):
            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # 3. Admin Command Guard
        if text.upper() in [
            "RINGKASAN_JARINGAN", "GATEWAY", "ACCESS_POINTS", "SWITCH",
            "PENGGUNA_ONLINE", "TRAFIK", "TOP_TRAFFIC", "CPU_RAM",
            "WAN_LAN", "PORT_POE", "RIWAYAT_GANGGUAN", "INVENTORY",
            "VOUCHER_STATUS", "PESANAN_BERMASALAH", "LAPORAN_HARIAN"
        ]:
            self.last_interactive = None
            return (self.get_admin_denied_text(), "ADMIN_DENIED_REPLY", self.state)

        # 4. Handle Direct Interactive List / Button Selection IDs (Global Actions)
        if sel.startswith("pkg_") or sel.startswith("pkg-"):
            pkg = self._match_pkg(text, sel)
            if pkg:
                self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)

        if sel in ("menu_packages", "menu_buy", "btn_other_pkg", "btn_change_pkg", "btn_buy_more"):
            self.state = "CATALOG"
            self.last_interactive = self.get_packages_interactive()
            return (self.get_packages_text(), "PACKAGES_REPLY", self.state)

        if sel in ("btn_buy_now",):
            self.state = "PURCHASE"
            self.last_interactive = self.get_buy_simulation_interactive()
            return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)

        if sel in ("btn_confirm_pay",):
            if self.state in ("PURCHASE", "REPURCHASE"):
                self.state = "PAYMENT_MOCK"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)
            else:
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)

        if sel in ("btn_cancel", "btn_batal"):
            self.state = "MENU"
            self.last_interactive = self.get_menu_interactive()
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        if sel in ("btn_back", "btn_kembali"):
            if self.state == "PURCHASE":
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

        if sel in ("menu_quota", "btn_quota"):
            self.state = "QUOTA"
            self.last_interactive = self.get_quota_interactive()
            return (self.get_quota_text(), "QUOTA_REPLY", self.state)

        if sel in ("menu_devices",):
            self.state = "DEVICES"
            self.last_interactive = self.get_devices_interactive()
            return (self.get_devices_text(), "DEVICES_REPLY", self.state)

        if sel in ("menu_unbind", "btn_unbind"):
            self.state = "UNBIND"
            self.last_interactive = self.get_unbind_interactive()
            return (self.get_unbind_text(), "UNBIND_REPLY", self.state)

        if sel in ("menu_history",):
            self.state = "HISTORY"
            self.last_interactive = self.get_history_interactive()
            return (self.get_history_text(), "HISTORY_REPLY", self.state)

        if sel in ("menu_repurchase", "btn_repurchase"):
            self.state = "REPURCHASE"
            self.last_interactive = self.get_repurchase_interactive()
            return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)

        if sel in ("menu_support", "btn_support"):
            self.state = "SUPPORT"
            self.last_interactive = self.get_support_interactive()
            return (self.get_support_text(), "SUPPORT_REPLY", self.state)

        if sel in ("menu_network",):
            self.state = "SUPPORT"
            self.last_interactive = self.get_network_status_interactive()
            return (self.get_network_status_text(), "NETWORK_STATUS_REPLY", self.state)

        if sel in ("menu_faq",):
            self.state = "SUPPORT"
            self.last_interactive = self.get_faq_interactive()
            return (self.get_faq_text(), "FAQ_REPLY", self.state)

        # 5. State-Specific Input Handling (Text & State Machine)
        if self.state == "MENU":
            if text in ("1", "paket", "katalog", "paket internet", "beli paket"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            elif text in ("2", "beli", "beli voucher"):
                self.state = "PURCHASE"
                self.last_interactive = self.get_buy_simulation_interactive()
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)
            elif text in ("3", "kuota", "cek kuota", "masa aktif", "cek masa aktif"):
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)
            elif text in ("4", "perangkat", "perangkat saya", "mac", "cek perangkat"):
                self.state = "DEVICES"
                self.last_interactive = self.get_devices_interactive()
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)
            elif text in ("5", "unbind", "ajukan unbind", "lepas mac", "ajukan lepas", "ganti hp"):
                self.state = "UNBIND"
                self.last_interactive = self.get_unbind_interactive()
                return (self.get_unbind_text(), "UNBIND_REPLY", self.state)
            elif text in ("6", "riwayat", "status", "riwayat pembelian"):
                self.state = "HISTORY"
                self.last_interactive = self.get_history_interactive()
                return (self.get_history_text(), "HISTORY_REPLY", self.state)
            elif text in ("7", "beli lagi", "repurchase"):
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)
            elif text in ("8", "bantuan", "help", "support", "bantuan admin"):
                self.state = "SUPPORT"
                self.last_interactive = self.get_support_interactive()
                return (self.get_support_text(), "SUPPORT_REPLY", self.state)
            elif text in ("jaringan", "status jaringan"):
                self.state = "SUPPORT"
                self.last_interactive = self.get_network_status_interactive()
                return (self.get_network_status_text(), "NETWORK_STATUS_REPLY", self.state)
            elif text in ("faq", "panduan"):
                self.state = "SUPPORT"
                self.last_interactive = self.get_faq_interactive()
                return (self.get_faq_text(), "FAQ_REPLY", self.state)
            elif any(p.code.lower() in text for p in self.packages):
                pkg = self._match_pkg(text, sel)
                if pkg:
                    self.last_selected_pkg = pkg
                    self.state = "PACKAGE_DETAIL"
                    self.last_interactive = self.get_detail_interactive(pkg)
                    return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            self.last_interactive = self.get_fallback_interactive()
            return (self.get_fallback_text(), "FALLBACK_REPLY", self.state)

        elif self.state == "CATALOG":
            if text in ("kembali", "batal", "back", "menu"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            if text in [str(i) for i in range(1, 9)]:
                idx = int(text) - 1
                pkg = sorted_pkgs[idx]
                self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            pkg = self._match_pkg(text, sel)
            if pkg:
                self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            self.last_interactive = self.get_packages_interactive()
            return (
                "📦 *Katalog BiConnect (8 Paket):*\n\n"
                "Balas angka *1* s/d *8* untuk rincian paket:\n"
                "1. 2 GB (8 jam)\n"
                "2. 5 GB (1 hari - Rp11.000)\n"
                "3. 12 GB (3 hari)\n"
                "4. 25 GB (7 hari)\n"
                "5. 50 GB (14 hari)\n"
                "6. 80 GB (30 hari)\n"
                "7. 140 GB (30 hari / 2 HP / MOCK)\n"
                "8. 190 GB (30 hari / 3 HP / MOCK)\n\n"
                "Balas *'Kembali'* atau *'Menu'* untuk kembali ke menu utama.",
                "CATALOG_HINT_REPLY",
                self.state
            )

        elif self.state == "PACKAGE_DETAIL":
            if text in ("1", "beli", "beli paket", "beli voucher", "lanjut", "order"):
                self.state = "PURCHASE"
                self.last_interactive = self.get_buy_simulation_interactive()
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)
            elif text in ("2", "kembali", "batal", "paket", "katalog", "back"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            elif text in ("3", "menu"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            if text in [str(i) for i in range(1, 9)]:
                idx = int(text) - 1
                pkg = sorted_pkgs[idx]
                self.last_selected_pkg = pkg
                self.last_interactive = self.get_detail_interactive(pkg)
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            self.last_interactive = self.get_detail_interactive(self.last_selected_pkg)
            return (
                f"📋 *Rincian Paket: {self.last_selected_pkg.code}*\n\n"
                "• Balas *'1'* atau *'Beli'* untuk simulasi pembelian.\n"
                "• Balas *'2'* atau *'Kembali'* untuk katalog paket.\n"
                "• Balas *'3'* atau *'Menu'* untuk menu utama.",
                "DETAIL_HINT_REPLY",
                self.state
            )

        elif self.state == "PURCHASE":
            if text in ("1", "bayar", "konfirmasi", "confirm", "ya", "ok", "bayar lagi"):
                self.state = "PAYMENT_MOCK"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)
            elif text in ("2", "kembali", "ubah", "back"):
                self.state = "PACKAGE_DETAIL"
                self.last_interactive = self.get_detail_interactive(self.last_selected_pkg)
                return (self.get_detail_text(self.last_selected_pkg), "DETAIL_REPLY", self.state)
            elif text in ("3", "batal", "menu", "cancel"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            self.last_interactive = self.get_buy_simulation_interactive()
            return (
                "🛒 *Simulasi Pembelian:*\n\n"
                f"Paket terpilih: *{self.last_selected_pkg.code}*\n"
                "• Balas *'BAYAR'* atau *'1'* untuk menyelesaikan simulasi pembayaran.\n"
                "• Balas *'Kembali'* untuk kembali ke rincian paket.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "PURCHASE_HINT_REPLY",
                self.state
            )

        elif self.state == "PAYMENT_MOCK":
            if text in ("3", "kuota", "cek kuota", "masa aktif"):
                self.state = "QUOTA"
                self.last_interactive = self.get_quota_interactive()
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            self.last_interactive = self.get_payment_confirmed_interactive()
            return (
                "✅ Pembayaran simulasi telah berhasil.\n\n"
                "• Balas *'3'* atau *'Cek Kuota'* untuk info kuota voucher demo.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "PAYMENT_HINT_REPLY",
                self.state
            )

        elif self.state == "DEVICES":
            if text in ("1", "5", "unbind", "ajukan unbind", "lepas mac", "ajukan lepas", "ganti hp"):
                self.state = "UNBIND"
                self.last_interactive = self.get_unbind_interactive()
                return (self.get_unbind_text(), "UNBIND_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            self.last_interactive = self.get_devices_interactive()
            return (
                "📱 *Perangkat Terhubung:*\n\n"
                "• Balas *'5'* atau *'Unbind'* untuk permohonan pelepasan MAC.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "DEVICES_HINT_REPLY",
                self.state
            )

        elif self.state == "HISTORY":
            if text in ("1", "7", "beli lagi", "repurchase"):
                self.state = "REPURCHASE"
                self.last_interactive = self.get_repurchase_interactive()
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            self.last_interactive = self.get_history_interactive()
            return (
                "📜 *Riwayat Transaksi:*\n\n"
                "• Balas *'7'* atau *'Beli Lagi'* untuk membeli ulang paket terakhir.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "HISTORY_HINT_REPLY",
                self.state
            )

        elif self.state == "REPURCHASE":
            if text in ("1", "bayar", "konfirmasi", "confirm", "beli lagi"):
                self.state = "PAYMENT_MOCK"
                self.last_interactive = self.get_payment_confirmed_interactive()
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            self.last_interactive = self.get_repurchase_interactive()
            return (
                "🔄 *Pembelian Kembali (Repurchase):*\n\n"
                f"Paket: *{self.last_selected_pkg.code}*\n"
                "• Balas *'BAYAR'* untuk simulasi order baru.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "REPURCHASE_HINT_REPLY",
                self.state
            )

        else:
            if text in ("1", "paket", "katalog", "beli"):
                self.state = "CATALOG"
                self.last_interactive = self.get_packages_interactive()
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                self.last_interactive = self.get_menu_interactive()
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            self.last_interactive = self.get_fallback_interactive()
            return (
                "Balas *'Kembali'* atau *'Menu'* untuk kembali ke menu utama layanan BiConnect.",
                "GENERIC_HINT_REPLY",
                self.state
            )

    def process_input(self, text: str, selected_id: str = "") -> tuple[str, str, str]:
        """Backwards-compatible alias for process()."""
        return self.process(text, selected_id)
