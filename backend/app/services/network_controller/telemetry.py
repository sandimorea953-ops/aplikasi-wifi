"""
BiConnect AI Network Controller — Telemetry Service
Collects, validates, and manages network telemetry from hardware adapters,
marking missing metrics explicitly and calculating strict freshness status.
"""

from abc import ABC, abstractmethod
from collections import deque
from datetime import datetime, timezone, timedelta
from typing import Deque, List, Optional
from .models import (
    FreshnessStatus,
    MetricSource,
    NetworkMetricPoint,
    TelemetrySnapshot,
)


class BaseTelemetryAdapter(ABC):
    """Abstract telemetry adapter interface."""

    @abstractmethod
    def collect(self) -> NetworkMetricPoint:
        """Collect current metric point."""
        pass


class RuijieReadMetricAdapter(BaseTelemetryAdapter):
    """
    Adapter reading from Ruijie read-only endpoints.
    Only client presence and device status are available.
    Throughput, latency, and packet loss are explicitly set to None.
    """

    def __init__(self, active_client_count: Optional[int] = None, gateway_online: bool = True):
        self.active_client_count = active_client_count
        self.gateway_online = gateway_online

    def collect(self) -> NetworkMetricPoint:
        now = datetime.now(timezone.utc)
        return NetworkMetricPoint(
            observed_at=now,
            source=MetricSource.RUIJIE_CLOUD_API,
            freshness=FreshnessStatus.FRESH,
            active_clients=self.active_client_count,
            download_mbps=None,  # Not available via Ruijie Cloud Open API
            upload_mbps=None,    # Not available via Ruijie Cloud Open API
            latency_ms=None,     # Not available via Ruijie Cloud Open API
            packet_loss_pct=None,# Not available via Ruijie Cloud Open API
            wan_ip=None,
            dishy_connected=None,
            gateway_connected=self.gateway_online,
        )


class MockTelemetryAdapter(BaseTelemetryAdapter):
    """Adapter providing deterministic synthetic telemetry for simulation and testing."""

    def __init__(
        self,
        active_clients: int = 12,
        download_mbps: Optional[float] = 45.0,
        upload_mbps: Optional[float] = 15.0,
        latency_ms: Optional[float] = 42.0,
        packet_loss_pct: Optional[float] = 0.2,
        observed_at: Optional[datetime] = None,
        source: MetricSource = MetricSource.MOCK,
    ):
        self.active_clients = active_clients
        self.download_mbps = download_mbps
        self.upload_mbps = upload_mbps
        self.latency_ms = latency_ms
        self.packet_loss_pct = packet_loss_pct
        self.observed_at = observed_at
        self.source = source

    def collect(self) -> NetworkMetricPoint:
        now = self.observed_at or datetime.now(timezone.utc)
        return NetworkMetricPoint(
            observed_at=now,
            source=self.source,
            freshness=FreshnessStatus.FRESH,
            active_clients=self.active_clients,
            download_mbps=self.download_mbps,
            upload_mbps=self.upload_mbps,
            latency_ms=self.latency_ms,
            packet_loss_pct=self.packet_loss_pct,
            wan_ip="100.64.12.34",
            dishy_connected=True,
            gateway_connected=True,
        )


class NetworkTelemetryService:
    """
    Manages telemetry ingestion, sliding history window, and data freshness tracking.
    Never invents missing network measurements.
    """

    def __init__(self, max_history_size: int = 120):
        self.max_history_size = max_history_size
        self._history: Deque[NetworkMetricPoint] = deque(maxlen=max_history_size)
        self._adapter: BaseTelemetryAdapter = MockTelemetryAdapter()

    def set_adapter(self, adapter: BaseTelemetryAdapter) -> None:
        """Configure active telemetry adapter."""
        self._adapter = adapter

    def record_metric_point(self, point: NetworkMetricPoint) -> None:
        """Store a verified metric point in history."""
        self._history.append(point)

    def poll_and_record(self) -> NetworkMetricPoint:
        """Poll the configured adapter and store the point."""
        point = self._adapter.collect()
        self._history.append(point)
        return point

    def calculate_freshness(self, observed_at: Optional[datetime], now: datetime) -> FreshnessStatus:
        """
        Calculates strict freshness:
        < 60s -> FRESH
        60s - 300s -> STALE
        > 300s or None -> UNAVAILABLE
        """
        if not observed_at:
            return FreshnessStatus.UNAVAILABLE
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        age = (now - observed_at).total_seconds()
        if age < -5:  # Future timestamp anomaly
            return FreshnessStatus.UNAVAILABLE
        if age <= 60:
            return FreshnessStatus.FRESH
        if age <= 300:
            return FreshnessStatus.STALE
        return FreshnessStatus.UNAVAILABLE

    def get_snapshot(self, as_of: Optional[datetime] = None) -> TelemetrySnapshot:
        """Produces a validated TelemetrySnapshot from the latest historical data."""
        now = as_of or datetime.now(timezone.utc)
        if not self._history:
            # No data collected yet
            empty_point = NetworkMetricPoint(
                observed_at=now - timedelta(days=1),
                source=MetricSource.UNAVAILABLE,
                freshness=FreshnessStatus.UNAVAILABLE,
            )
            return TelemetrySnapshot(
                observed_at=None,
                fetched_at=now,
                freshness=FreshnessStatus.UNAVAILABLE,
                current_metrics=empty_point,
                available_metrics=[],
                missing_metrics=[
                    "active_clients",
                    "download_mbps",
                    "upload_mbps",
                    "latency_ms",
                    "packet_loss_pct",
                    "wan_ip",
                    "dishy_connected",
                    "gateway_connected",
                ],
                telemetry_note="No network telemetry recorded yet. Metrics are marked UNAVAILABLE.",
            )

        latest = self._history[-1]
        freshness = self.calculate_freshness(latest.observed_at, now)

        # Update point freshness
        point = latest.model_copy()
        point.freshness = freshness

        # Identify available vs missing fields
        available = []
        missing = []
        fields = [
            ("active_clients", point.active_clients),
            ("download_mbps", point.download_mbps),
            ("upload_mbps", point.upload_mbps),
            ("latency_ms", point.latency_ms),
            ("packet_loss_pct", point.packet_loss_pct),
            ("wan_ip", point.wan_ip),
            ("dishy_connected", point.dishy_connected),
            ("gateway_connected", point.gateway_connected),
        ]
        for name, val in fields:
            if val is not None:
                available.append(name)
            else:
                missing.append(name)

        note_parts = []
        if freshness == FreshnessStatus.FRESH:
            note_parts.append("Telemetry is FRESH (<60s age).")
        elif freshness == FreshnessStatus.STALE:
            note_parts.append("Telemetry is STALE (60-300s age). Measurements may not reflect real-time conditions.")
        else:
            note_parts.append("Telemetry is UNAVAILABLE or EXPIRED (>300s).")

        if missing:
            note_parts.append(f"Missing provider metrics: {', '.join(missing)}.")

        return TelemetrySnapshot(
            observed_at=latest.observed_at,
            fetched_at=now,
            freshness=freshness,
            current_metrics=point,
            available_metrics=available,
            missing_metrics=missing,
            telemetry_note=" ".join(note_parts),
        )

    def get_history(self, count: int = 30) -> List[NetworkMetricPoint]:
        """Returns the most recent metric points up to count."""
        return list(self._history)[-count:]

    def clear_history(self) -> None:
        """Clears all stored history."""
        self._history.clear()
