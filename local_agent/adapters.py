"""Read-Only Telemetry Probe Adapters for BiConnect Local Agent."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import socket
from typing import Literal

logger = logging.getLogger("biconnect.local_agent.adapters")


@dataclass(frozen=True)
class ProbeReading:
    observed_at: datetime
    source_mode: Literal["SIMULATED", "HARDWARE_PROBE"]
    dishy_reachable: bool
    gateway_online: bool
    download_mbps: float | None = None
    upload_mbps: float | None = None
    pop_ping_latency_ms: float | None = None
    packet_loss_pct: float | None = None
    active_clients: int | None = None


class BaseProbeAdapter(ABC):
    """Abstract read-only site probe adapter."""

    @abstractmethod
    def sample(self) -> ProbeReading:
        pass


class SimulatedProbeAdapter(BaseProbeAdapter):
    """Synthetic deterministic adapter for lab dry-run testing without physical Dishy."""

    def __init__(
        self,
        download_mbps: float = 85.0,
        upload_mbps: float = 16.0,
        latency_ms: float = 42.0,
        packet_loss_pct: float = 0.2,
        active_clients: int = 14,
    ):
        self.download_mbps = download_mbps
        self.upload_mbps = upload_mbps
        self.latency_ms = latency_ms
        self.packet_loss_pct = packet_loss_pct
        self.active_clients = active_clients

    def sample(self) -> ProbeReading:
        return ProbeReading(
            observed_at=datetime.now(timezone.utc),
            source_mode="SIMULATED",
            dishy_reachable=True,
            gateway_online=True,
            download_mbps=self.download_mbps,
            upload_mbps=self.upload_mbps,
            pop_ping_latency_ms=self.latency_ms,
            packet_loss_pct=self.packet_loss_pct,
            active_clients=self.active_clients,
        )


class StarlinkLocalGrpcAdapter(BaseProbeAdapter):
    """
    Read-only local LAN adapter targeting Starlink Dishy (192.168.100.1:9200) and gateway LAN IP.
    Fail-closed: Only attempts hardware probe when `enabled=True`. Never fabricates numbers when
    hardware is unreachable or gRPC stubs are absent.
    """

    def __init__(
        self,
        dishy_host: str = "192.168.100.1",
        dishy_port: int = 9200,
        gateway_host: str = "192.168.110.1",
        enabled: bool = False,
        timeout_seconds: float = 2.5,
    ):
        self.dishy_host = dishy_host
        self.dishy_port = dishy_port
        self.gateway_host = gateway_host
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds

    def _tcp_reachable(self, host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=self.timeout_seconds):
                return True
        except OSError:
            return False

    def sample(self) -> ProbeReading:
        now = datetime.now(timezone.utc)
        if not self.enabled:
            logger.debug("StarlinkLocalGrpcAdapter is disabled by config; returning unverified probe state.")
            return ProbeReading(
                observed_at=now,
                source_mode="HARDWARE_PROBE",
                dishy_reachable=False,
                gateway_online=False,
            )

        dishy_tcp = self._tcp_reachable(self.dishy_host, self.dishy_port)
        gateway_tcp = self._tcp_reachable(self.gateway_host, 80) or self._tcp_reachable(self.gateway_host, 443)

        if not dishy_tcp:
            return ProbeReading(
                observed_at=now,
                source_mode="HARDWARE_PROBE",
                dishy_reachable=False,
                gateway_online=gateway_tcp,
            )

        # gRPC protobuf extraction requires generated spacex_api stubs; fail safely with None metrics if absent
        logger.info("Dishy TCP reachable at %s:%s; gRPC status decoder awaiting site hardware calibration.", self.dishy_host, self.dishy_port)
        return ProbeReading(
            observed_at=now,
            source_mode="HARDWARE_PROBE",
            dishy_reachable=True,
            gateway_online=gateway_tcp,
            download_mbps=None,
            upload_mbps=None,
            pop_ping_latency_ms=None,
            packet_loss_pct=None,
            active_clients=None,
        )
