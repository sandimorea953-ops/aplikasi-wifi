"""Admin Stock Command Handler for WhatsApp and Management Interfaces.

Handles:
- /stok
- /stok <keyword> (e.g. /stok 2gb)
- /stok semua
- /ruijie status

Strictly Enforces:
- Admin caller authorization.
- Zero credential / voucher code disclosure.
- Truthful reporting: Disconnected/Unverified API status is never masked as connected.
"""
from datetime import datetime, timezone, timedelta
import logging
from typing import Any

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.services.ruijie_stock_service import RuijieStockService, HybridStockReport, PackageStockItem

logger = logging.getLogger("biconnect.admin_stock_command")

# Predefined admin allowlist phones (can also be supplemented by environment)
DEFAULT_ADMIN_PHONES = {
    "62895618314660",
    "6285121114667",
    "15556360251",
}


class AdminStockCommandHandler:
    def __init__(
        self,
        stock_service: RuijieStockService | None = None,
        settings: Settings | None = None,
        admin_phones: set[str] | None = None
    ):
        self.settings = settings or get_settings()
        self.stock_service = stock_service or RuijieStockService(settings=self.settings)
        self.admin_phones = admin_phones or DEFAULT_ADMIN_PHONES

    def is_authorized(self, sender_phone: str) -> bool:
        if not sender_phone:
            return False
        clean = sender_phone.replace("+", "").replace("-", "").strip()
        return clean in self.admin_phones

    def handle_command(self, sender_phone: str, command_text: str) -> str:
        """Processes incoming admin command and returns formatted response."""
        if not self.is_authorized(sender_phone):
            return "⛔ AKSES DITOLAK: Perintah ini hanya dapat dijalankan oleh Operator / Administrator BiConnect."

        cmd = (command_text or "").strip().lower()

        if cmd.startswith("/ruijie status"):
            return self._format_ruijie_status()

        if cmd.startswith("/stok"):
            parts = cmd.split(maxsplit=1)
            filter_arg = parts[1].strip() if len(parts) > 1 else "semua"
            return self._format_stock_table(filter_arg)

        return "Format perintah tidak dikenali. Gunakan `/stok`, `/stok semua`, `/stok <paket>`, atau `/ruijie status`."

    def _get_wib_timestamp_str(self, iso_ts: str) -> str:
        try:
            ts = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
            wib_ts = ts.astimezone(timezone(timedelta(hours=7)))
            return wib_ts.strftime("%d-%m-%Y %H:%M WIB")
        except Exception:
            wib_now = datetime.now(timezone(timedelta(hours=7)))
            return wib_now.strftime("%d-%m-%Y %H:%M WIB")

    def _format_stock_table(self, filter_arg: str = "semua") -> str:
        report: HybridStockReport = self.stock_service.get_hybrid_stock()
        api_label = "CONNECTED" if report.ruijie_api_status == "SUCCESS" else f"DISCONNECTED ({report.ruijie_api_status})"
        sync_time = self._get_wib_timestamp_str(report.timestamp)

        lines = [
            "📡 STOK VOUCHER BICONNECT",
            "",
            f"Ruijie API: {api_label}",
            f"Sync: {sync_time}",
            "",
            f"{'Paket':<18} {'Cloud':<7} {'Siap Jual':<10}",
            "-" * 38
        ]

        filtered_packages = report.packages
        if filter_arg != "semua":
            arg_clean = filter_arg.lower().replace(" ", "").replace("_", "")
            filtered_packages = [
                p for p in report.packages
                if arg_clean in p.code.lower().replace("_", "") or arg_clean in p.display_name.lower().replace(" ", "")
            ]
        # Sort by price ascending for clear operational display
        filtered_packages = sorted(filtered_packages, key=lambda x: x.price_idr)

        total_cloud_shown = 0
        total_sellable_shown = 0

        for p in filtered_packages:
            total_cloud_shown += p.cloud_total
            total_sellable_shown += p.sellable_stock

            c_val = str(p.cloud_total) if report.ruijie_api_status == "SUCCESS" else "-"
            s_val = str(p.sellable_stock)
            if p.status == "PROFILE_NOT_AVAILABLE":
                c_val = "N/A"
                s_val = "N/A*"

            name_col = p.display_name[:17]
            lines.append(f"{name_col:<18} {c_val:<7} {s_val:<10}")

        lines.append("-" * 38)
        c_tot = str(total_cloud_shown) if report.ruijie_api_status == "SUCCESS" else "-"
        lines.append(f"Total Cloud: {c_tot}")
        lines.append(f"Total Siap Jual: {total_sellable_shown}")

        if any(p.status == "PROFILE_NOT_AVAILABLE" for p in filtered_packages):
            lines.append("")
            lines.append("*Catatan: Profil 2HP/3HP belum dibuat di Ruijie Cloud.")

        return "\n".join(lines)

    def _format_ruijie_status(self) -> str:
        report: HybridStockReport = self.stock_service.get_hybrid_stock()
        api_label = "CONNECTED" if report.ruijie_api_status == "SUCCESS" else f"DISCONNECTED ({report.ruijie_api_status})"
        sync_time = self._get_wib_timestamp_str(report.timestamp)

        lines = [
            "⚙️ STATUS RUIJIE OPEN API BICONNECT",
            "",
            f"Status API: {api_label}",
            f"Tenant Terverifikasi: {report.verified_tenant}",
            f"Group ID: {report.group_id}",
            f"Waktu Sinkronisasi: {sync_time}",
            f"Total Voucher Cloud: {report.total_cloud if report.ruijie_api_status == 'SUCCESS' else 'BELUM TERVERIFIKASI'}",
            f"Total Siap Jual (Vault): {report.total_sellable}",
            ""
        ]

        if report.alerts:
            lines.append("⚠️ Peringatan Aktif:")
            for a in report.alerts[:5]:
                lines.append(f"- {a}")
        else:
            lines.append("✅ Semua parameter sistem beroperasi normal.")

        return "\n".join(lines)
