"""Ruijie Cloud Automated Stock Monitor & Health Watcher.

Periodically tracks:
- Last successful synchronization.
- API authentication status.
- Cloud stock count vs Sellable stock count.
- Per-package availability and threshold alerts.
- Data freshness and stale warnings.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import time
from typing import Any

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.services.ruijie_stock_service import RuijieStockService, HybridStockReport

logger = logging.getLogger("biconnect.ruijie_stock_monitor")


@dataclass
class StockMonitorState:
    last_poll_timestamp: str = ""
    last_success_timestamp: str = ""
    api_auth_status: str = "INITIALIZING"
    total_cloud_stock: int = 0
    total_sellable_stock: int = 0
    is_fresh: bool = False
    active_alerts: list[str] = field(default_factory=list)
    package_summaries: dict[str, dict[str, int]] = field(default_factory=dict)


class RuijieStockMonitor:
    def __init__(
        self,
        service: RuijieStockService | None = None,
        poll_interval_seconds: int = 300,
        low_stock_threshold: int = 3,
        stale_threshold_seconds: int = 1800,
    ):
        self.service = service or RuijieStockService()
        self.poll_interval_seconds = poll_interval_seconds
        self.low_stock_threshold = low_stock_threshold
        self.stale_threshold_seconds = stale_threshold_seconds
        self.state = StockMonitorState()

    def check_data_freshness(self, timestamp_str: str) -> bool:
        if not timestamp_str:
            return False
        try:
            ts = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
            age = (datetime.now(timezone.utc) - ts).total_seconds()
            return age <= self.stale_threshold_seconds
        except Exception:
            return False

    def poll_once(self) -> StockMonitorState:
        """Executes a single monitoring cycle, assesses inventory health and raises alerts."""
        now_iso = datetime.now(timezone.utc).isoformat()
        self.state.last_poll_timestamp = now_iso

        report: HybridStockReport = self.service.get_hybrid_stock()
        self.state.api_auth_status = report.ruijie_api_status
        self.state.total_cloud_stock = report.total_cloud
        self.state.total_sellable_stock = report.total_sellable

        alerts: list[str] = []

        # 1. API Health Alerts
        if report.ruijie_api_status != "SUCCESS":
            alerts.append(f"ALERT_API_AUTH_FAILED: {report.ruijie_api_status}")

        # 2. Freshness Alerts
        cloud_data = self.service.get_cloud_stock_telemetry()
        audit_ts = cloud_data.get("timestamp") or cloud_data.get("last_success")
        is_fresh = self.check_data_freshness(audit_ts) if audit_ts else False
        self.state.is_fresh = is_fresh
        if not is_fresh and report.ruijie_api_status == "SUCCESS":
            alerts.append("ALERT_SYNC_STALE: Last cloud sync was more than 30 minutes ago")

        # 3. Stock Level Alerts
        pkg_summaries = {}
        for p in report.packages:
            pkg_summaries[p.code] = {
                "cloud_total": p.cloud_total,
                "cloud_unused": p.cloud_unused,
                "sellable": p.sellable_stock,
            }
            if p.status == "PROFILE_NOT_AVAILABLE":
                alerts.append(f"ALERT_PROFILE_MISMATCH: {p.code} user group not created in Ruijie Cloud")
            elif p.sellable_stock == 0 and not p.user_group_id is None:
                alerts.append(f"ALERT_STOCK_UNAVAILABLE: {p.code} sellable stock is 0 (CATALOG_READY)")
            elif 0 < p.sellable_stock <= self.low_stock_threshold:
                alerts.append(f"ALERT_LOW_INVENTORY: {p.code} sellable stock is low ({p.sellable_stock} vouchers left)")

        self.state.package_summaries = pkg_summaries
        self.state.active_alerts = alerts

        if report.ruijie_api_status == "SUCCESS":
            self.state.last_success_timestamp = now_iso

        return self.state

    def export_state_json(self) -> str:
        return json.dumps({
            "last_poll_timestamp": self.state.last_poll_timestamp,
            "last_success_timestamp": self.state.last_success_timestamp,
            "api_auth_status": self.state.api_auth_status,
            "total_cloud_stock": self.state.total_cloud_stock,
            "total_sellable_stock": self.state.total_sellable_stock,
            "is_fresh": self.state.is_fresh,
            "active_alerts": self.state.active_alerts,
            "package_summaries": self.state.package_summaries
        }, indent=2)
