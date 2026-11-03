"""Customer Session Router for WhatsApp Multi-Turn Conversation.

Maintains customer conversation state across 11 phases:
- MENU, CATALOG, PACKAGE_DETAIL, PURCHASE, PAYMENT_MOCK, QUOTA,
  DEVICES, UNBIND, HISTORY, REPURCHASE, SUPPORT

Guarantees:
- Resolves number collisions (e.g. choice 5 in MENU vs choice 5 in CATALOG).
- Preserves canonical 8 packages and pricing (5GB = Rp11.000).
- Reusable across any transport (Meta Cloud API, API.CO.ID, Simulator).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import re
import uuid
from app.domain.packages import PACKAGES


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


class CustomerSessionRouter:
    """Stateful conversation router for customer WhatsApp interaction."""

    def __init__(self, recipient: str, max_outbound: int = 60):
        self.packages = PACKAGES
        self.recipient = recipient
        self.max_outbound = max_outbound
        self.outbound_sent = 0
        self.state = "MENU"
        self.last_selected_pkg = PACKAGES[1]  # Default 5 GB
        self.active_demo_voucher = None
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

    def get_menu_text(self) -> str:
        return (
            "🌟 *BiConnect — Menu Utama Layanan WiFi*\n"
            f"Nomor Penguji: {mask_phone(self.recipient)} | Sisa Kuota UAT: {self.max_outbound - self.outbound_sent} balasan\n\n"
            "Silakan pilih layanan yang ingin diuji:\n"
            "1. 📦 *Katalog Paket Internet* (8 Paket, 5 Mbps)\n"
            "2. 🛒 *Beli Voucher* (Simulasi Order & Mock Payment)\n"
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

    def process(self, text_raw: str, selected_id: str = "") -> tuple[str, str, str]:
        text = (text_raw or "").strip().lower()
        sorted_pkgs = sorted(self.packages, key=lambda p: p.quota_mb)

        # 1. Stop / Opt-out
        if text in ("stop", "berhenti", "unsubscribe"):
            self.state = "STOPPED"
            return ("Sesi UAT dihentikan atas permintaan Anda. Terima kasih telah menguji BiConnect!", "STOP_ACK", self.state)

        # 2. Global Reset to Main Menu
        if text in ("halo", "hi", "hai", "menu", "mulai") or selected_id == "menu":
            self.state = "MENU"
            return (self.get_menu_text(), "MENU_REPLY", self.state)

        # 3. Admin Command Guard
        if text.upper() in [
            "RINGKASAN_JARINGAN", "GATEWAY", "ACCESS_POINTS", "SWITCH",
            "PENGGUNA_ONLINE", "TRAFIK", "TOP_TRAFFIC", "CPU_RAM",
            "WAN_LAN", "PORT_POE", "RIWAYAT_GANGGUAN", "INVENTORY",
            "VOUCHER_STATUS", "PESANAN_BERMASALAH", "LAPORAN_HARIAN"
        ]:
            return (self.get_admin_denied_text(), "ADMIN_DENIED_REPLY", self.state)

        # 4. State: MENU
        if self.state == "MENU":
            if text in ("1", "paket", "katalog", "paket internet") or "menu_packages" in selected_id:
                self.state = "CATALOG"
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            elif text in ("2", "beli", "beli voucher", "beli paket") or "menu_buy" in selected_id:
                self.state = "PURCHASE"
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)
            elif text in ("3", "kuota", "cek kuota", "masa aktif", "cek masa aktif") or "menu_quota" in selected_id or "menu_expiry" in selected_id:
                self.state = "QUOTA"
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)
            elif text in ("4", "perangkat", "perangkat saya", "mac", "cek perangkat") or "menu_devices" in selected_id:
                self.state = "DEVICES"
                return (self.get_devices_text(), "DEVICES_REPLY", self.state)
            elif text in ("5", "unbind", "ajukan unbind", "lepas mac", "ajukan lepas") or "unbind" in selected_id:
                self.state = "UNBIND"
                return (self.get_unbind_text(), "UNBIND_REPLY", self.state)
            elif text in ("6", "riwayat", "status", "riwayat pembelian") or "menu_history" in selected_id:
                self.state = "HISTORY"
                return (self.get_history_text(), "HISTORY_REPLY", self.state)
            elif text in ("7", "beli lagi", "repurchase") or "menu_repurchase" in selected_id:
                self.state = "REPURCHASE"
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)
            elif text in ("8", "bantuan", "help", "support", "bantuan admin") or "menu_support" in selected_id:
                self.state = "SUPPORT"
                return (self.get_support_text(), "SUPPORT_REPLY", self.state)
            elif any(p.code.lower() in text for p in self.packages) or "pkg_" in selected_id:
                pkg = self._match_pkg(text, selected_id)
                if pkg:
                    self.last_selected_pkg = pkg
                    self.state = "PACKAGE_DETAIL"
                    return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            return (self.get_fallback_text(), "FALLBACK_REPLY", self.state)

        # 5. State: CATALOG (numbers 1..8 select packages, NOT services)
        elif self.state == "CATALOG":
            if text in ("kembali", "batal", "back") or "back" in selected_id:
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            if text in [str(i) for i in range(1, 9)]:
                idx = int(text) - 1
                pkg = sorted_pkgs[idx]
                self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            pkg = self._match_pkg(text, selected_id)
            if pkg:
                self.last_selected_pkg = pkg
                self.state = "PACKAGE_DETAIL"
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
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

        # 6. State: PACKAGE_DETAIL
        elif self.state == "PACKAGE_DETAIL":
            if text in ("1", "beli", "beli paket", "beli voucher", "lanjut", "order") or "buy" in selected_id:
                self.state = "PURCHASE"
                return (self.get_buy_simulation_text(), "BUY_SIMULATION_REPLY", self.state)
            elif text in ("2", "kembali", "batal", "paket", "katalog", "back") or "back" in selected_id:
                self.state = "CATALOG"
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            elif text in ("3", "menu") or "menu" in selected_id:
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            if text in [str(i) for i in range(1, 9)]:
                idx = int(text) - 1
                pkg = sorted_pkgs[idx]
                self.last_selected_pkg = pkg
                return (self.get_detail_text(pkg), "DETAIL_REPLY", self.state)
            return (
                f"📋 *Rincian Paket: {self.last_selected_pkg.code}*\n\n"
                "• Balas *'1'* atau *'Beli'* untuk simulasi pembelian.\n"
                "• Balas *'2'* atau *'Kembali'* untuk katalog paket.\n"
                "• Balas *'3'* atau *'Menu'* untuk menu utama.",
                "DETAIL_HINT_REPLY",
                self.state
            )

        # 7. State: PURCHASE
        elif self.state == "PURCHASE":
            if text in ("1", "bayar", "konfirmasi", "confirm", "ya", "ok", "bayar lagi"):
                self.state = "PAYMENT_MOCK"
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)
            elif text in ("2", "kembali", "batal", "back") or "back" in selected_id:
                self.state = "PACKAGE_DETAIL"
                return (self.get_detail_text(self.last_selected_pkg), "DETAIL_REPLY", self.state)
            elif text in ("3", "menu") or "menu" in selected_id:
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            return (
                "🛒 *Simulasi Pembelian:*\n\n"
                f"Paket terpilih: *{self.last_selected_pkg.code}*\n"
                "• Balas *'BAYAR'* atau *'1'* untuk menyelesaikan simulasi pembayaran.\n"
                "• Balas *'Kembali'* untuk kembali ke rincian paket.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "PURCHASE_HINT_REPLY",
                self.state
            )

        # 8. State: PAYMENT_MOCK
        elif self.state == "PAYMENT_MOCK":
            if text in ("3", "kuota", "cek kuota", "masa aktif"):
                self.state = "QUOTA"
                return (self.get_quota_text(), "QUOTA_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            return (
                "✅ Pembayaran simulasi telah berhasil.\n\n"
                "• Balas *'3'* atau *'Cek Kuota'* untuk info kuota voucher demo.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "PAYMENT_HINT_REPLY",
                self.state
            )

        # 9. State: DEVICES
        elif self.state == "DEVICES":
            if text in ("1", "5", "unbind", "ajukan unbind", "lepas mac", "ajukan lepas") or "unbind" in selected_id:
                self.state = "UNBIND"
                return (self.get_unbind_text(), "UNBIND_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            return (
                "📱 *Perangkat Terhubung:*\n\n"
                "• Balas *'5'* atau *'Unbind'* untuk permohonan pelepasan MAC.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "DEVICES_HINT_REPLY",
                self.state
            )

        # 10. State: HISTORY
        elif self.state == "HISTORY":
            if text in ("1", "7", "beli lagi", "repurchase") or "menu_repurchase" in selected_id:
                self.state = "REPURCHASE"
                return (self.get_repurchase_text(), "REPURCHASE_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            return (
                "📜 *Riwayat Transaksi:*\n\n"
                "• Balas *'7'* atau *'Beli Lagi'* untuk membeli ulang paket terakhir.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "HISTORY_HINT_REPLY",
                self.state
            )

        # 11. State: REPURCHASE
        elif self.state == "REPURCHASE":
            if text in ("1", "bayar", "konfirmasi", "confirm", "beli lagi"):
                self.state = "PAYMENT_MOCK"
                return (self.get_payment_confirmed_text(), "PAYMENT_CONFIRMED_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            return (
                "🔄 *Pembelian Kembali (Repurchase):*\n\n"
                f"Paket: *{self.last_selected_pkg.code}*\n"
                "• Balas *'BAYAR'* untuk simulasi order baru.\n"
                "• Balas *'Menu'* untuk kembali ke menu utama.",
                "REPURCHASE_HINT_REPLY",
                self.state
            )

        # 12. State: QUOTA, UNBIND, SUPPORT, or others
        else:
            if text in ("1", "paket", "katalog"):
                self.state = "CATALOG"
                return (self.get_packages_text(), "PACKAGES_REPLY", self.state)
            elif text in ("kembali", "menu", "batal", "back"):
                self.state = "MENU"
                return (self.get_menu_text(), "MENU_REPLY", self.state)
            return (
                "Balas *'Kembali'* atau *'Menu'* untuk kembali ke menu utama layanan BiConnect.",
                "GENERIC_HINT_REPLY",
                self.state
            )

    def process_input(self, text: str, selected_id: str = "") -> tuple[str, str, str]:
        """Alias for process() for backwards/router compatibility."""
        return self.process(text, selected_id)

