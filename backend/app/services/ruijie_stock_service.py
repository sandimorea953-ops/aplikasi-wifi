"""Ruijie Hybrid Stock Service.

Coordinates:
- CLOUD_STOCK: Live telemetric status from Ruijie Cloud Open API V2.0.3.
- SELLABLE_STOCK: Cryptographically verified AES-256-GCM encrypted local pre-provisioned inventory.
- Enforces strict segregation: Never sells based on Cloud metadata alone without valid local credentials.
- Adheres strictly to Zero-Write policy to Ruijie Cloud.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import PACKAGES, get_package_by_code
from app.integrations.ruijie_open_api.readers import RuijieVoucherReader

logger = logging.getLogger("biconnect.ruijie_stock_service")


@dataclass
class PackageStockItem:
    code: str
    display_name: str
    quota_mb: int
    duration_minutes: int
    price_idr: int
    max_devices: int
    user_group_id: int | None
    cloud_total: int
    cloud_unused: int
    cloud_active: int
    cloud_expired: int
    sellable_stock: int
    status: str  # SELLABLE, CATALOG_READY, PROFILE_NOT_AVAILABLE


@dataclass
class HybridStockReport:
    timestamp: str
    ruijie_api_status: str
    verified_tenant: str
    group_id: int
    total_cloud: int
    total_sellable: int
    packages: list[PackageStockItem]
    alerts: list[str] = field(default_factory=list)


class RuijieStockService:
    def __init__(self, store: CustomerDataStore | None = None, settings: Settings | None = None, audit_file_path: Path | None = None):
        self.settings = settings or get_settings()
        self.store = store or CustomerDataStore()
        self.audit_file_path = audit_file_path or (Path(".private") / "ruijie_live_stock_audit.json")

    def get_cloud_stock_telemetry(self) -> dict[str, Any]:
        """Loads last verified cloud telemetry from .private/ruijie_live_stock_audit.json."""
        audit_file = self.audit_file_path
        if audit_file.exists():
            try:
                with open(audit_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning("Failed to read ruijie_live_stock_audit.json: %s", e)

        # Default fallback when live audit hasn't succeeded yet
        return {
            "AUTHENTICATION_STATUS": "BLOCKED_AWAITING_LOCAL_CREDENTIALS",
            "VERIFIED_TENANT": "UNVERIFIED",
            "LIVE_STOCK_TOTAL": 0,
            "UNUSED": 0,
            "IN_USE": 0,
            "USED": 0,
            "EXPIRED": 0,
            "UNKNOWN": 0,
            "PACKAGE_BREAKDOWN": []
        }

    def get_hybrid_stock(self) -> HybridStockReport:
        """Computes current hybrid stock comparing Ruijie Cloud telemetries and Sellable Local Stock."""
        cloud_data = self.get_cloud_stock_telemetry()
        auth_status = cloud_data.get("AUTHENTICATION_STATUS", "BLOCKED_AWAITING_LOCAL_CREDENTIALS")
        verified_tenant = cloud_data.get("VERIFIED_TENANT", "UNVERIFIED")

        # Map cloud breakdown by package_code
        cloud_by_pkg = {}
        for item in cloud_data.get("PACKAGE_BREAKDOWN", []):
            code = item.get("package_code")
            if code:
                cloud_by_pkg[code] = item

        # Query local sellable inventory summary
        local_summary = self.store.get_inventory_summary()

        items: list[PackageStockItem] = []
        alerts: list[str] = []
        total_cloud_count = 0
        total_sellable_count = 0

        now_iso = datetime.now(timezone.utc).isoformat()

        if auth_status != "SUCCESS":
            alerts.append(f"Ruijie Open API: {auth_status}")

        for pkg in PACKAGES:
            c_info = cloud_by_pkg.get(pkg.code, {})
            c_total = c_info.get("stok_total", 0)
            c_unused = c_info.get("unused", 0)
            c_active = c_info.get("in_use", 0)
            c_expired = c_info.get("expired", 0)

            total_cloud_count += c_total

            # Local sellable count
            pkg_local = local_summary.get(pkg.code, {})
            sellable = pkg_local.get("AVAILABLE", 0)
            total_sellable_count += sellable

            # Determine sellable status
            if pkg.mock_only or pkg.user_group_id is None:
                status = "PROFILE_NOT_AVAILABLE"
                alerts.append(f"Paket {pkg.code}: Profil belum dibuat di Ruijie Cloud (mock_only)")
            elif sellable > 0:
                status = "SELLABLE"
            else:
                status = "CATALOG_READY"
                if not pkg.mock_only:
                    alerts.append(f"Paket {pkg.code}: Belum ada voucher nyata di inventory (CATALOG_READY)")

            duration_hours = pkg.duration_minutes // 60
            if duration_hours >= 24:
                duration_str = f"{duration_hours // 24} Hari"
            elif duration_hours >= 1:
                duration_str = f"{duration_hours} Jam"
            else:
                duration_str = f"{pkg.duration_minutes} Menit"

            quota_str = f"{pkg.quota_mb // 1024} GB" if pkg.quota_mb >= 1024 else f"{pkg.quota_mb} MB"
            disp_name = pkg.display_name or f"{quota_str} / {duration_str}"

            items.append(PackageStockItem(
                code=pkg.code,
                display_name=disp_name,
                quota_mb=pkg.quota_mb,
                duration_minutes=pkg.duration_minutes,
                price_idr=pkg.price_idr,
                max_devices=pkg.max_devices,
                user_group_id=pkg.user_group_id,
                cloud_total=c_total,
                cloud_unused=c_unused,
                cloud_active=c_active,
                cloud_expired=c_expired,
                sellable_stock=sellable,
                status=status
            ))

        return HybridStockReport(
            timestamp=now_iso,
            ruijie_api_status=auth_status,
            verified_tenant=verified_tenant,
            group_id=self.settings.ruijie_open_api_group_id,
            total_cloud=total_cloud_count,
            total_sellable=total_sellable_count,
            packages=items,
            alerts=alerts
        )
