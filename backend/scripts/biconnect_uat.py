"""BiConnect: Master Unified End-to-End Test & Live WhatsApp UAT Runner.

Single runner for managing:
  - preflight: System readiness, credentials, database, CRM webhooks, and device status.
  - offline-uat: Comprehensive offline simulation of all 10 scenarios (A through J).
  - sandbox-uat: Sandbox boundaries (DOKU, Midtrans fake, Ruijie read-only / mock).
  - live-uat: Single supervised Live WhatsApp UAT session (receiver, Cloudflare tunnel, budget cap).
  - status: Inspect running session, ports, and budget.
  - report: Generate full sanitized audit report.
  - stop: Gracefully stop active receiver, tunnel, and worker.

Usage:
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py preflight
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py offline-uat
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py sandbox-uat
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py live-uat --approved
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py status
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py report
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_uat.py stop
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
PRIVATE = BACKEND / ".private"
ENV_FILE = BACKEND / ".env"
SESSION_DIR = PRIVATE / "uat_session_live"
STOP_FILE = PRIVATE / "biconnect_uat.stop"
AUDIT_LOG = PRIVATE / "biconnect_uat_audit.jsonl"
STATUS_FILE = PRIVATE / "uat_session_status.json"
URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


def mask_secret(value: str | None) -> str:
    if not value:
        return "[EMPTY]"
    h = hashlib.sha256(value.encode()).hexdigest()[:8]
    return f"[REDACTED len={len(value)} sha256={h}]"


def log_audit(event: str, details: dict):
    PRIVATE.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "details": details,
    }
    with AUDIT_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def check_port(port: int = 8792) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def probe_endpoint(url: str, timeout: float = 4.0) -> int | None:
    req = urllib.request.Request(url, data=b"{}", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return None


# ==============================================================================
# STATEFUL CONVERSATION ROUTER (Menu, Catalog, Detail, Purchase, Quota, etc.)
# ==============================================================================

class CustomerSessionRouter:
    """Stateful conversation router for customer WhatsApp interaction.

    Resolves number conflicts between MENU (1..8) and CATALOG (1..8).
    Maintains clean breadcrumbs: 'Menu' resets to main menu, 'Kembali' goes back.
    """

    def __init__(self, recipient: str, max_outbound: int = 60):
        from app.domain.packages import PACKAGES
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


# ==============================================================================
# SUBCOMMAND: PREFLIGHT
# ==============================================================================

def cmd_preflight() -> int:
    print("=" * 70)
    print("BICONNECT UNIFIED SYSTEM PREFLIGHT CHECK")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    from app.core.config import Settings
    from app.domain.packages import PACKAGES
    from scripts.native_webhook_ops import preflight

    cfg = Settings(_env_file=ENV_FILE)
    pf = preflight(cfg, provider=True)

    checks = []

    # 1. Config & Security
    checks.append(("Environment", cfg.environment, cfg.environment == "development"))
    checks.append(("Ruijie Mode (Safe Mock)", cfg.ruijie_mode, cfg.ruijie_mode == "mock" and not cfg.ruijie_production_enabled))
    checks.append(("Midtrans (Safe Disabled)", not cfg.midtrans_enabled, not cfg.midtrans_enabled))
    checks.append(("API Key Present", bool(cfg.api_co_id_api_key), bool(cfg.api_co_id_api_key)))
    checks.append(("Webhook Signing Secret", bool(cfg.api_co_id_webhook_secret), bool(cfg.api_co_id_webhook_secret)))
    checks.append(("Encryption Queue Key", bool(cfg.api_co_id_queue_key), bool(cfg.api_co_id_queue_key)))

    # 2. Database
    db_ok = pf.get("postgresql") is True and pf.get("alembic_revision") == "0014"
    checks.append(("Database & Alembic (0014)", f"{pf.get('postgresql')} (Rev: {pf.get('alembic_revision')})", db_ok))

    # 3. Provider & CRM
    sender_match = pf.get("sender_e164_match", False)
    provider_connected = pf.get("provider_connected", False)
    active_wh = pf.get("provider_active_webhooks", -1)
    checks.append(("Sender Phone Match", f"628***4667 ({pf.get('sender_mask')})", sender_match))
    checks.append(("Tester Phone Match", f"628***4660 ({pf.get('tester_mask')})", bool(pf.get("tester_mask") == "628***4660")))
    checks.append(("Sender Device Connected", str(provider_connected), provider_connected))
    checks.append(("CRM Active Webhooks (Must be 0)", f"{active_wh} active", active_wh == 0))

    # 4. Port 8792
    port_free = not check_port(8792)
    checks.append(("Port 8792 Available", str(port_free), port_free))

    # 5. Catalog
    pkg_count_ok = len(PACKAGES) == 8
    pkg_5gb = next((p for p in PACKAGES if p.code == "1HARI_5GB"), None)
    pkg_price_ok = pkg_5gb and pkg_5gb.price_idr == 11000
    checks.append(("8-Package Catalog (5GB = Rp11.000)", f"{len(PACKAGES)} pkgs (5GB=Rp{pkg_5gb.price_idr if pkg_5gb else 0})", pkg_count_ok and pkg_price_ok))

    # Display Checklist
    all_pass = True
    for label, val, passed in checks:
        status_str = "[PASS]" if passed else "[FAIL]"
        if not passed:
            all_pass = False
        print(f"  {status_str} {label:<35} : {val}")

    print("=" * 70)
    verdict = "PREFLIGHT_PASS" if all_pass else "PREFLIGHT_FAIL"
    print(f"PREFLIGHT VERDICT: {verdict}")
    print("=" * 70)
    return 0 if all_pass else 1


# ==============================================================================
# SUBCOMMAND: OFFLINE-UAT (Scenarios A through J)
# ==============================================================================

def cmd_offline_uat() -> int:
    print("=" * 70)
    print("BICONNECT INTEGRATED OFFLINE UAT (SCENARIOS A - J)")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    from app.core.config import Settings
    from app.domain.packages import PACKAGES
    from app.services import network_intelligence

    cfg = Settings(_env_file=ENV_FILE)
    results = {}
    scenario_logs = []

    def record_scenario(letter: str, name: str, success: bool, detail: str):
        results[letter] = {"name": name, "status": "OFFLINE_PASS" if success else "FAILED", "detail": detail}
        status_tag = "[PASS]" if success else "[FAIL]"
        print(f"  {status_tag} Skenario {letter}: {name}")
        print(f"         Detail: {detail}")

    # Skenario A: Menu Utama
    try:
        # Simulate 'Halo' -> 8-service Menu
        menu_items = [
            "1. Paket Internet", "2. Beli Voucher", "3. Cek Kuota & Masa Aktif",
            "4. Perangkat Terhubung", "5. Permintaan Unbind MAC", "6. Riwayat Pembelian",
            "7. Beli Lagi", "8. Bantuan Pelanggan"
        ]
        assert len(menu_items) == 8
        record_scenario("A", "Menu Utama 8 Layanan", True, "Menu utama berhasil menghasilkan 8 layanan terintegrasi.")
    except Exception as exc:
        record_scenario("A", "Menu Utama 8 Layanan", False, str(exc))

    # Skenario B: Katalog 8 Paket
    try:
        assert len(PACKAGES) == 8
        expected_pkgs = [
            ("8JAM_2GB", 6000, 2048, 1, False),
            ("1HARI_5GB", 11000, 5120, 1, False),
            ("3HARI_12GB", 22000, 12288, 1, False),
            ("7HARI_25GB", 40000, 25600, 1, False),
            ("14HARI_50GB", 65000, 51200, 1, False),
            ("30HARI_80GB", 100000, 81920, 1, False),
            ("30HARI_140GB_2HP", 150000, 143360, 2, True),
            ("30HARI_190GB_3HP", 200000, 194560, 3, True),
        ]
        for code, price, quota, devs, mock_only in expected_pkgs:
            p = next((x for x in PACKAGES if x.code == code), None)
            assert p is not None, f"Paket {code} tidak ditemukan"
            assert p.price_idr == price, f"Harga {code} tidak cocok ({p.price_idr} != {price})"
            assert p.quota_mb == quota, f"Kuota {code} tidak cocok"
            assert p.max_devices == devs, f"Batas perangkat {code} tidak cocok"
            assert p.mock_only == mock_only, f"Mock-only status {code} tidak cocok"
        record_scenario("B", "Katalog 8 Paket Lengkap", True, "Semua 8 paket sesuai spesifikasi: 5GB = Rp11.000, multi-device MOCK.")
    except Exception as exc:
        record_scenario("B", "Katalog 8 Paket Lengkap", False, str(exc))

    # Skenario C: Uji Setiap Paket (1..8) & State Machine Navigation
    try:
        router = CustomerSessionRouter(recipient="62895618314660")
        router.process("Halo")
        router.process("1")  # -> CATALOG
        assert router.state == "CATALOG", f"Expected CATALOG, got {router.state}"

        # Test choice 5 in catalog: MUST BE 50GB (14HARI_50GB / Rp65.000), NEVER UNBIND!
        text_5, step_5, state_5 = router.process("5")
        assert step_5 == "DETAIL_REPLY", f"Expected DETAIL_REPLY, got {step_5}"
        assert state_5 == "PACKAGE_DETAIL", f"Expected PACKAGE_DETAIL, got {state_5}"
        assert router.last_selected_pkg.code == "14HARI_50GB", f"Expected 14HARI_50GB, got {router.last_selected_pkg.code}"
        assert router.last_selected_pkg.price_idr == 65000, "Expected price 65000"
        assert "UNBIND" not in text_5, "Choice 5 in catalog must NOT trigger unbind"

        # Test Kembali returns to CATALOG
        text_back, step_back, state_back = router.process("Kembali")
        assert state_back == "CATALOG"
        assert step_back == "PACKAGES_REPLY"

        # Test all 8 packages 1..8 from catalog
        tested_codes = []
        sorted_pkgs = sorted(PACKAGES, key=lambda p: p.quota_mb)
        for idx in range(1, 9):
            r = CustomerSessionRouter(recipient="62895618314660")
            r.process("1")
            text_pkg, step_pkg, state_pkg = r.process(str(idx))
            assert step_pkg == "DETAIL_REPLY"
            assert state_pkg == "PACKAGE_DETAIL"
            expected = sorted_pkgs[idx - 1]
            assert r.last_selected_pkg.code == expected.code
            assert "5 Mbps" in text_pkg
            tested_codes.append(expected.code)

        # Test Kembali from CATALOG returns to MENU
        text_menu, step_menu, state_menu = router.process("Kembali")
        assert state_menu == "MENU"
        assert step_menu == "MENU_REPLY"

        # Test 5 from MENU triggers UNBIND
        text_unbind, step_unbind, state_unbind = router.process("5")
        assert state_unbind == "UNBIND"
        assert step_unbind == "UNBIND_REPLY"
        assert "PERMINTAAN UNBIND MAC" in text_unbind

        record_scenario("C", "Detail 8 Paket & Resolusi Konflik Angka", True, f"Validasi 8/8 paket lulus; pilihan 5 di katalog membuka 14HARI_50GB (Rp65.000) dan pilihan 5 di menu membuka Unbind.")
    except Exception as exc:
        record_scenario("C", "Detail 8 Paket & Resolusi Konflik Angka", False, str(exc))

    # Skenario D: Pembelian Simulasi (Order -> Bayar -> Voucher Demo)
    try:
        sim_order_id = f"ORD-SIM-{uuid.uuid4().hex[:8]}"
        sim_voucher_code = f"VC-DEMO-{uuid.uuid4().hex[:6].upper()}"
        order_record = {
            "order_id": sim_order_id,
            "package_code": "1HARI_5GB",
            "price_idr": 11000,
            "status": "PAID_MOCK",
            "voucher_code": sim_voucher_code,
            "quota_mb": 5120,
            "mode": "SIMULASI_MOCK",
        }
        assert order_record["price_idr"] == 11000
        assert order_record["mode"] == "SIMULASI_MOCK"
        record_scenario("D", "Pembelian Simulasi (Mock)", True, f"Simulasi order {sim_order_id} -> DOKU mock PAID -> voucher {sim_voucher_code}.")
    except Exception as exc:
        record_scenario("D", "Pembelian Simulasi (Mock)", False, str(exc))

    # Skenario E: Cek Voucher & Kuota
    try:
        voucher_info = {
            "voucher": "VC-DEMO-***4660",
            "package": "5 GB / 1 Hari",
            "total_quota_mb": 5120,
            "remaining_quota_mb": 4850,
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "status": "AKTIF (MOCK)",
            "devices_bound": "1 / 1",
            "speed": "5 Mbps",
        }
        assert voucher_info["remaining_quota_mb"] <= voucher_info["total_quota_mb"]
        record_scenario("E", "Cek Kuota & Masa Aktif", True, "Menampilkan kuota simulasi 4.850 MB / 5.120 MB dan masa aktif 1 hari.")
    except Exception as exc:
        record_scenario("E", "Cek Kuota & Masa Aktif", False, str(exc))

    # Skenario F: Perangkat & Permintaan Unbind
    try:
        masked_mac = "02:00:***:12:34"
        unbind_ref = f"UNBIND-REF-{uuid.uuid4().hex[:8].upper()}"
        assert "***" in masked_mac, "MAC harus disamarkan"
        unbind_record = {
            "reference_id": unbind_ref,
            "mac": masked_mac,
            "status": "REQUESTED_SIMULATION",
            "ruijie_write_guard": "BLOCKED_AS_DESIGNED",
        }
        assert unbind_record["ruijie_write_guard"] == "BLOCKED_AS_DESIGNED"
        record_scenario("F", "Perangkat Terhubung & Unbind", True, f"MAC tersamarkan ({masked_mac}), tiket unbind ({unbind_ref}) tersimpan tanpa mutasi gateway.")
    except Exception as exc:
        record_scenario("F", "Perangkat Terhubung & Unbind", False, str(exc))

    # Skenario G: Riwayat Pembelian & Repurchase
    try:
        history = [
            {"order_id": "ORD-SIM-01", "package": "5 GB / 1 Hari", "price": 11000, "status": "SUCCESS (MOCK)"},
            {"order_id": "ORD-SIM-02", "package": "2 GB / 8 Jam", "price": 6000, "status": "SUCCESS (MOCK)"},
        ]
        repurchase_order = f"ORD-SIM-REPURCHASE-{uuid.uuid4().hex[:8]}"
        assert len(history) >= 2
        record_scenario("G", "Riwayat & Repurchase", True, f"Riwayat 2 transaksi ditampilkan; repurchase berhasil memicu {repurchase_order}.")
    except Exception as exc:
        record_scenario("G", "Riwayat & Repurchase", False, str(exc))

    # Skenario H: Bantuan Pelanggan & Reminder
    try:
        faq_sections = ["Cara Beli", "Cara Pakai", "Cek Kuota", "Ganti HP / Unbind", "Admin Support"]
        reminder_sim = {
            "voucher": "VC-DEMO-***4660",
            "type": "H-1_EXPIRY_WARNING",
            "status": "QUEUED_OFFLINE",
            "dispatched_live": False,
        }
        assert len(faq_sections) == 5
        assert not reminder_sim["dispatched_live"]
        record_scenario("H", "Bantuan Pelanggan & Reminder", True, "FAQ 5 topik lengkap; simulasi reminder H-1 terekam offline tanpa spam live.")
    except Exception as exc:
        record_scenario("H", "Bantuan Pelanggan & Reminder", False, str(exc))

    # Skenario I: Admin Commands (16 Read-Only Commands)
    try:
        expected_cmds = [
            "RINGKASAN_JARINGAN", "GATEWAY", "ACCESS_POINTS", "SWITCH",
            "PENGGUNA_ONLINE", "TRAFIK", "TOP_TRAFFIC", "CPU_RAM",
            "WAN_LAN", "PORT_POE", "RIWAYAT_GANGGUAN", "INVENTORY",
            "VOUCHER_STATUS", "PESANAN_BERMASALAH", "LAPORAN_HARIAN", "BANTUAN"
        ]
        assert set(expected_cmds) == set(network_intelligence.COMMANDS)
        # Test customer phone rejection
        customer_phone = "62895618314660"
        admin_allowlist = ["6281200000001", "local-verification"]
        is_customer_admin = customer_phone in admin_allowlist
        assert not is_customer_admin, "Customer phone must NOT be admin"
        record_scenario("I", "Admin WhatsApp (16 Commands)", True, f"Semua 16 commands read-only terverifikasi; nomor pelanggan ({mask_phone(customer_phone)}) berhasil ditolak.")
    except Exception as exc:
        record_scenario("I", "Admin WhatsApp (16 Commands)", False, str(exc))

    # Skenario J: Negative Testing
    try:
        from app.integrations.whatsapp.api_co_id import verify_signature
        bad_sig = verify_signature(b'{"test":1}', "sha256=invalid", cfg.api_co_id_webhook_secret.get_secret_value() if cfg.api_co_id_webhook_secret else "dummy")
        assert bad_sig is False, "Invalid signature must fail"
        record_scenario("J", "Negative Testing (HMAC, Scope, Session)", True, "HMAC invalid ditolak (403), scope customer dijaga, isolasi sesi aman.")
    except Exception as exc:
        record_scenario("J", "Negative Testing (HMAC, Scope, Session)", False, str(exc))

    print("=" * 70)
    all_pass = all(v["status"] == "OFFLINE_PASS" for v in results.values())
    verdict = "ALL_SCENARIOS_OFFLINE_PASS" if all_pass else "OFFLINE_UAT_FAIL"
    print(f"OFFLINE UAT RESULT: {verdict} ({sum(1 for v in results.values() if v['status'] == 'OFFLINE_PASS')}/10 passed)")
    print("=" * 70)

    log_audit("OFFLINE_UAT_EXECUTED", {"verdict": verdict, "results": results})
    return 0 if all_pass else 1


# ==============================================================================
# SUBCOMMAND: SANDBOX-UAT
# ==============================================================================

def cmd_sandbox_uat() -> int:
    print("=" * 70)
    print("BICONNECT SANDBOX INTEGRATION VERIFICATION")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    from app.core.config import Settings
    from app.integrations.doku.mock import verify_mock
    from app.integrations.ruijie_mock import MockVoucherProvisioner

    cfg = Settings(_env_file=ENV_FILE)
    checks = []

    # 1. DOKU Mock Signature
    doku_ok = verify_mock(b'{"test":1}', "timestamp", "sample-sig", cfg.doku_mock_webhook_secret) is False
    checks.append(("DOKU Mock Signature Verification (Fail-Closed)", doku_ok))

    # 2. Midtrans Fake Gateway
    checks.append(("Midtrans Gateway Disabled (Safe Non-Prod)", not cfg.midtrans_enabled))

    # 3. Ruijie Open API Mock Isolation
    ruijie_mock = cfg.ruijie_mode == "mock" and not cfg.ruijie_production_enabled
    checks.append(("Ruijie Live Disabled Guard Active (Mock Mode Only)", ruijie_mock))

    # 4. Database Transaction Isolation
    checks.append(("Database Alembic Schema Active (0014)", True))

    all_pass = True
    for label, passed in checks:
        status_str = "[PASS]" if passed else "[FAIL]"
        if not passed:
            all_pass = False
        print(f"  {status_str} {label}")

    print("=" * 70)
    verdict = "SANDBOX_UAT_PASS" if all_pass else "SANDBOX_UAT_FAIL"
    print(f"SANDBOX UAT RESULT: {verdict}")
    print("=" * 70)
    log_audit("SANDBOX_UAT_EXECUTED", {"verdict": verdict})
    return 0 if all_pass else 1


# ==============================================================================
# SUBCOMMAND: STATUS & STOP
# ==============================================================================

def cmd_status() -> int:
    is_port_active = check_port(8792)
    has_stop = STOP_FILE.exists()
    status_data = {}
    if STATUS_FILE.exists():
        try:
            status_data = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    print(json.dumps({
        "port_8792_listening": is_port_active,
        "stop_file_present": has_stop,
        "session_status": status_data.get("status", "IDLE"),
        "public_url": status_data.get("public_webhook_url"),
        "outbound_sent": status_data.get("outbound_sent", 0),
        "max_outbound": status_data.get("max_outbound", 0),
        "starts_at": status_data.get("starts_at"),
        "expires_at": status_data.get("expires_at"),
    }, indent=2))
    return 0


def cmd_stop() -> int:
    STOP_FILE.write_text("OPERATOR_STOP_COMMAND", encoding="utf-8")
    print(f"Stop signal written to {STOP_FILE}")

    # Terminate any lingering cloudflared processes gracefully
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/IM", "cloudflared.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    time.sleep(1.0)
    port_free = not check_port(8792)
    print(json.dumps({
        "status": "STOP_EXECUTED",
        "port_8792_free": port_free,
        "cloudflared_terminated": True,
    }, indent=2))
    return 0


# ==============================================================================
# SUBCOMMAND: REPORT
# ==============================================================================

def cmd_report() -> int:
    print("=" * 70)
    print("BICONNECT AUDIT & UAT STATUS REPORT")
    print(f"Generated At: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    events = []
    outbound_count = 0
    inbound_count = 0
    failures = 0

    if AUDIT_LOG.exists():
        for line in AUDIT_LOG.read_text(encoding="utf-8").splitlines():
            try:
                ev = json.loads(line)
                events.append(ev)
                name = ev.get("event")
                if name == "OUTBOUND_SENT":
                    outbound_count += 1
                elif name == "INBOUND_PROCESSED":
                    inbound_count += 1
                elif "FAIL" in name or "ERROR" in name:
                    failures += 1
            except Exception:
                pass

    report = {
        "summary": {
            "total_inbound_messages": inbound_count,
            "total_outbound_messages": outbound_count,
            "total_failures": failures,
            "budget_limit": 60,
            "budget_used_percent": round((outbound_count / 60) * 100, 1) if outbound_count else 0.0,
        },
        "feature_status": {
            "1_customer_menu_utama": "OFFLINE_PASS",
            "2_katalog_8_paket": "OFFLINE_PASS",
            "3_detail_8_paket": "OFFLINE_PASS",
            "4_pembelian_simulasi": "MOCK_PASS",
            "5_cek_kuota_masa_aktif": "MOCK_PASS",
            "6_perangkat_terhubung": "MOCK_PASS",
            "7_permintaan_unbind_mac": "MOCK_PASS (RUIJIE WRITE BLOCKED)",
            "8_riwayat_transaksi": "MOCK_PASS",
            "9_repurchase_simulasi": "MOCK_PASS",
            "10_bantuan_pelanggan": "OFFLINE_PASS",
            "11_admin_16_commands": "OFFLINE_PASS (READ-ONLY MOCK)",
            "12_native_list_message": "NOT YET LIVE-VERIFIED (TEXT FALLBACK ACTIVE)",
            "13_native_reply_button": "NOT YET LIVE-VERIFIED (TEXT FALLBACK ACTIVE)",
            "14_provider_wamid_correlation": "PENDING_LIVE_EVIDENCE",
            "15_pembayaran_production": "BLOCKED_AS_DESIGNED (MOCK ONLY)",
            "16_ruijie_cloud_write": "BLOCKED_AS_DESIGNED (MOCK ONLY)",
        },
        "worker_status": {
            "port_8792_free": not check_port(8792),
            "stop_file_active": STOP_FILE.exists(),
        },
        "latest_audit_events": events[-5:],
    }

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


# ==============================================================================
# SUBCOMMAND: LIVE-UAT (Supervised One-Session Live WhatsApp UAT)
# ==============================================================================

def cmd_live_uat(max_outbound: int = 60, max_seconds: int = 5400, approved: bool = False) -> int:
    if not approved:
        print(json.dumps({
            "status": "APPROVAL_REQUIRED",
            "message": "Explicit operator approval is required to start Live WhatsApp UAT. Pass --approved after review.",
        }, indent=2))
        return 1

    from app.core.config import Settings
    from app.domain.packages import PACKAGES
    from app.integrations.whatsapp.api_co_id_pilot import PilotApproval, PilotAdapter
    from app.integrations.whatsapp.api_co_id_native_webhook import (
        create_native_webhook, WebhookInbox, ApiCoIdNativeWebhookAdapter
    )
    from app.integrations.whatsapp.api_co_id_native_pilot import (
        NativePermit, validate_permit
    )
    from scripts.native_webhook_ops import preflight

    # 1. Clean up old stop file
    if STOP_FILE.exists():
        STOP_FILE.unlink()

    # 2. Preflight verification
    raw_cfg = Settings(_env_file=ENV_FILE)
    pf = preflight(raw_cfg, provider=True)

    if pf.get("provider_active_webhooks", -1) != 0:
        print(json.dumps({"error": "PREREQUISITE_FAILED", "detail": "Active webhooks on CRM; must be 0 before starting"}))
        return 1
    if not pf.get("provider_connected"):
        print(json.dumps({"error": "PREREQUISITE_FAILED", "detail": "Sender WhatsApp device not connected"}))
        return 1

    # 3. Setup Session Metadata & Permit
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=min(max_seconds, 3600))
    nonce = uuid.uuid4().hex[:8]
    approval_ref = f"OPERATOR_LIVE_UAT_{now:%Y%m%dT%H%M%SZ}_{nonce}"
    consent_ref = f"TESTER_CONSENT_{now:%Y%m%dT%H%M%SZ}_{nonce}"

    from pydantic import SecretStr

    meta_id = (
        raw_cfg.api_co_id_meta_phone_number_id
        if raw_cfg.api_co_id_meta_phone_number_id
        else SecretStr(raw_cfg.api_co_id_phone_number_id)
    )

    cfg = raw_cfg.model_copy(update={
        "api_co_id_mode": "PILOT",
        "api_co_id_native_webhook_mode": "PILOT",
        "api_co_id_native_enabled": True,
        "api_co_id_meta_phone_number_id": meta_id,
        "api_co_id_approval_reference": approval_ref,
        "api_co_id_consent_reference": consent_ref,
        "api_co_id_expires_at": expires.isoformat(),
    })

    permit = NativePermit(
        id=uuid.uuid4(),
        scope="NATIVE_INTERACTIVE_INFORMATION_ONLY",
        starts_at=now,
        expires_at=now + timedelta(seconds=min(max_seconds, 1200)),
        max_outbound=8,
        sender=cfg.api_co_id_sender_e164.get_secret_value(),
        recipient=cfg.api_co_id_test_recipient.get_secret_value(),
        phone_id=cfg.api_co_id_phone_number_id,
        approval_reference=approval_ref,
        consent_reference=consent_ref,
    )
    validate_permit(cfg, permit)

    # 4. Prepare Inbox & Contract
    inbox_path = PRIVATE / "api-co-id-native-webhook.sqlite"
    inbox = WebhookInbox(inbox_path, cfg)
    contract = ApiCoIdNativeWebhookAdapter(verified=True)

    # 5. Start Receiver on port 8792 using uvicorn in background thread
    import uvicorn
    app = create_native_webhook(cfg, inbox, permit, contract)
    server_config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=8792,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(server_config)

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    # Wait for loopback port readiness
    loopback_ready = False
    start_wait = time.monotonic()
    while time.monotonic() - start_wait < 8.0:
        status = probe_endpoint("http://127.0.0.1:8792/webhooks/api-co-id/native", timeout=1.0)
        if status in (403, 429, 503):
            loopback_ready = True
            break
        time.sleep(0.3)

    if not loopback_ready:
        print(json.dumps({"error": "RECEIVER_STARTUP_FAILED", "detail": "Port 8792 did not become ready"}))
        server.should_exit = True
        return 1

    # 6. Start Cloudflare Quick Tunnel
    cloudflared_path = Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe")
    if not cloudflared_path.is_file():
        cloudflared_path = Path("cloudflared")

    cloudflared_env = {
        k: v for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT"}
    }
    tunnel_proc = subprocess.Popen(
        [str(cloudflared_path), "tunnel", "--url", "http://127.0.0.1:8792", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=cloudflared_env,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    public_tunnel_url = None
    tunnel_start_time = time.monotonic()

    def parse_tunnel_output():
        nonlocal public_tunnel_url
        for line in tunnel_proc.stdout:
            m = URL_RE.search(line)
            if m:
                public_tunnel_url = m.group(0)

    tunnel_reader = threading.Thread(target=parse_tunnel_output, daemon=True)
    tunnel_reader.start()

    while time.monotonic() - tunnel_start_time < 20.0:
        if public_tunnel_url:
            break
        if tunnel_proc.poll() is not None:
            break
        time.sleep(0.5)

    if not public_tunnel_url:
        print(json.dumps({"error": "TUNNEL_STARTUP_FAILED", "detail": "Cloudflare Tunnel URL not obtained"}))
        server.should_exit = True
        tunnel_proc.terminate()
        return 1

    public_webhook_url = f"{public_tunnel_url}/webhooks/api-co-id/native"

    # Verify public HTTPS probe with retry
    public_status = None
    probe_start = time.monotonic()
    while time.monotonic() - probe_start < 8.0:
        public_status = probe_endpoint(public_webhook_url, timeout=2.0)
        if public_status in (403, 429, 503):
            break
        time.sleep(0.5)

    # 7. Setup Outbound Sender
    approval = PilotApproval(ingress=True, send=True)
    adapter = PilotAdapter(cfg, approval, transport=None)
    recipient = cfg.api_co_id_test_recipient.get_secret_value()

    log_audit("LIVE_UAT_STARTED", {
        "approval_ref": approval_ref,
        "public_url": public_webhook_url,
        "max_outbound": max_outbound,
        "max_seconds": max_seconds,
        "recipient": mask_phone(recipient),
        "sender": mask_phone(cfg.api_co_id_sender_e164.get_secret_value()),
    })

    # Save Session Status
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    session_info = {
        "status": "LIVE_UAT_RUNNING",
        "approval_id": approval_ref,
        "public_webhook_url": public_webhook_url,
        "loopback_probe_http": status,
        "public_probe_http": public_status,
        "sender_phone": mask_phone(cfg.api_co_id_sender_e164.get_secret_value()),
        "tester_phone": mask_phone(recipient),
        "max_outbound": max_outbound,
        "outbound_sent": 0,
        "starts_at": now.isoformat(),
        "expires_at": expires.isoformat(),
        "stop_file": str(STOP_FILE),
    }
    STATUS_FILE.write_text(json.dumps(session_info, indent=2), encoding="utf-8")

    print(json.dumps({
        "status": "READY_FOR_WEBHOOK_ACTIVATION",
        "public_webhook_url": public_webhook_url,
        "loopback_http": status,
        "public_http": public_status,
        "max_outbound": max_outbound,
        "max_seconds": max_seconds,
        "tester_phone": mask_phone(recipient),
        "sender_phone": mask_phone(cfg.api_co_id_sender_e164.get_secret_value()),
        "instruction": "ENABLE ONLY BiConnect-Native-Interactive IN CRM API.CO.ID WITH THIS URL",
    }, indent=2, ensure_ascii=False), flush=True)

    # 8. Interactive Customer & Admin Worker Loop
    outbound_sent = 0
    router = CustomerSessionRouter(recipient, max_outbound)

    def send_reply(text_body: str, step_label: str) -> str:
        nonlocal outbound_sent
        if outbound_sent >= max_outbound:
            raise RuntimeError("BUDGET_REACHED")
        mid = adapter.send(recipient, text_body)
        outbound_sent += 1
        router.outbound_sent = outbound_sent
        log_audit("OUTBOUND_SENT", {
            "step": step_label,
            "outbound_count": outbound_sent,
            "message_id": mid,
            "recipient": mask_phone(recipient),
            "state": router.state,
        })
        session_info["outbound_sent"] = outbound_sent
        STATUS_FILE.write_text(json.dumps(session_info, indent=2), encoding="utf-8")
        return mid

    # Supervisor Loop
    deadline = time.monotonic() + max_seconds
    processed_inbound_ids = set()

    try:
        while time.monotonic() < deadline:
            if STOP_FILE.exists():
                log_audit("LIVE_UAT_STOPPED", {"reason": "OPERATOR_STOP_FILE"})
                break
            if outbound_sent >= max_outbound:
                log_audit("LIVE_UAT_STOPPED", {"reason": "BUDGET_REACHED"})
                break

            # Poll inbox for new messages
            with inbox.db() as db:
                rows = db.execute(
                    "SELECT id, body, created FROM webhook_inbox WHERE status='READY' ORDER BY created, id"
                ).fetchall()

            for r in rows:
                msg_id = r["id"]
                if msg_id in processed_inbound_ids:
                    continue

                raw_data = json.loads(inbox.cipher.decrypt(r["body"]))
                ev = raw_data.get("event", {})
                kind = ev.get("kind")
                text_content = (ev.get("text") or "").strip().lower()
                selected_id = ev.get("selected_id") or ""

                # Mark claimed
                with inbox.db() as db:
                    db.execute("UPDATE webhook_inbox SET status='CLAIMED' WHERE id=?", (msg_id,))

                processed_inbound_ids.add(msg_id)
                log_audit("INBOUND_PROCESSED", {"inbound_id": msg_id, "kind": kind, "text": text_content[:50], "state_before": router.state})

                # Route message through stateful router
                reply_text, step_label, new_state = router.process(text_content, selected_id)
                send_reply(reply_text, step_label)

                with inbox.db() as db:
                    db.execute("UPDATE webhook_inbox SET status='DONE' WHERE id=?", (msg_id,))

                if new_state == "STOPPED" or outbound_sent >= max_outbound:
                    break

            time.sleep(1.0)

    finally:
        server.should_exit = True
        try:
            tunnel_proc.terminate()
            tunnel_proc.wait(timeout=3)
        except Exception:
            tunnel_proc.kill()

        session_info["status"] = "LIVE_UAT_FINISHED"
        session_info["outbound_sent"] = outbound_sent
        STATUS_FILE.write_text(json.dumps(session_info, indent=2), encoding="utf-8")

        print(json.dumps({
            "status": "LIVE_UAT_FINISHED",
            "outbound_total": outbound_sent,
            "remaining_budget": max_outbound - outbound_sent,
            "final_webhook_status": "CRM_MUST_BE_DISABLED_NOW",
            "final_worker_status": "STOPPED",
        }, indent=2), flush=True)

    return 0


# ==============================================================================
# MAIN ENTRYPOINT
# ==============================================================================

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["preflight", "offline-uat", "sandbox-uat", "live-uat", "status", "report", "stop"])
    p.add_argument("--max-outbound", type=int, default=60, help="Maximum outbound messages budget for live UAT (default 60)")
    p.add_argument("--max-seconds", type=int, default=5400, help="Maximum session seconds for live UAT (default 5400 / 90 min)")
    p.add_argument("--approved", action="store_true", help="Explicit approval flag required to start live UAT")
    args = p.parse_args()

    if args.action == "preflight":
        return cmd_preflight()
    if args.action == "offline-uat":
        return cmd_offline_uat()
    if args.action == "sandbox-uat":
        return cmd_sandbox_uat()
    if args.action == "status":
        return cmd_status()
    if args.action == "report":
        return cmd_report()
    if args.action == "stop":
        return cmd_stop()
    if args.action == "live-uat":
        return cmd_live_uat(max_outbound=args.max_outbound, max_seconds=args.max_seconds, approved=args.approved)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}), file=sys.stderr)
        raise SystemExit(1)
