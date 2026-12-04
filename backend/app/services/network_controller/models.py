"""
BiConnect AI Network Controller — Phase 1 Domain Models
Audited Read-only and Simulation-only models for network telemetry, congestion detection,
canonical package policy constraints, and local monitoring agent ingestion.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class MetricSource(str, Enum):
    MOCK = "MOCK"
    LOCAL_AGENT = "LOCAL_AGENT"
    RUIJIE_CLOUD_API = "RUIJIE_CLOUD_API"
    STARLINK_LOCAL_GRPC = "STARLINK_LOCAL_GRPC"
    ESTIMATED = "ESTIMATED"
    UNAVAILABLE = "UNAVAILABLE"


class FreshnessStatus(str, Enum):
    FRESH = "FRESH"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


class CongestionLevel(str, Enum):
    HEALTHY = "HEALTHY"
    ELEVATED = "ELEVATED"
    CONGESTED = "CONGESTED"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


class ControllerMode(str, Enum):
    DRY_RUN = "DRY_RUN"
    SIMULATION_ONLY = "SIMULATION_ONLY"
    READ_ONLY = "READ_ONLY"


class NetworkMetricPoint(BaseModel):
    model_config = ConfigDict(extra="ignore")
    observed_at: datetime
    source: MetricSource = MetricSource.UNAVAILABLE
    freshness: FreshnessStatus = FreshnessStatus.UNAVAILABLE
    active_clients: int | None = None
    download_mbps: float | None = None
    upload_mbps: float | None = None
    latency_ms: float | None = None
    packet_loss_pct: float | None = None
    wan_ip: str | None = None
    dishy_connected: bool | None = None
    gateway_connected: bool | None = None
    reported_by: str | None = None


class TelemetrySnapshot(BaseModel):
    model_config = ConfigDict(extra="ignore")
    observed_at: datetime | None = None
    fetched_at: datetime
    freshness: FreshnessStatus = FreshnessStatus.UNAVAILABLE
    current_metrics: NetworkMetricPoint
    available_metrics: list[str] = Field(default_factory=list)
    missing_metrics: list[str] = Field(default_factory=list)
    telemetry_note: str = ""


class LocalAgentReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    observed_at: datetime
    nonce: str | None = Field(default=None, min_length=8, max_length=128)
    source_mode: Literal["SIMULATED", "HARDWARE_PROBE"] = "SIMULATED"
    dishy_reachable: bool = False
    download_mbps: float | None = Field(default=None, ge=0.0, le=10000.0)
    upload_mbps: float | None = Field(default=None, ge=0.0, le=10000.0)
    pop_ping_latency_ms: float | None = Field(default=None, ge=0.0, le=60000.0)
    packet_loss_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    active_clients: int | None = Field(default=None, ge=0, le=10000)
    gateway_online: bool = True
    auth_token: str | None = None


class QosRecommendation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    recommendation_id: str
    created_at: datetime
    target_package: str
    current_nominal_mbps: float = 5.0
    nominal_ceiling_mbps: float = 5.0
    recommended_limit_mbps: float
    heuristic_min_usable_mbps: float = 1.0
    guaranteed_floor_mbps: float = 1.0  # Alias for backward compatibility
    action: Literal["MAINTAIN", "SHAPE_DOWN", "RESTORE_UP", "FREEZE"]
    reason: str
    reasons: list[str] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.5)


class CongestionAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")
    analyzed_at: datetime
    level: CongestionLevel
    sustained_samples: int
    trend: Literal["STABLE", "INCREASING", "DECREASING", "VOLATILE", "INSUFFICIENT_HISTORY"]
    primary_bottleneck: Literal[
        "NONE", "WAN_DOWNLINK", "WAN_UPLINK", "HIGH_LATENCY", "PACKET_LOSS", "CLIENT_DENSITY", "TELEMETRY_UNAVAILABLE"
    ]
    reasons: list[str] = Field(default_factory=list)
    recommendations: list[QosRecommendation] = Field(default_factory=list)


class PolicyAdjustment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    adjustment_id: str
    applied_at: datetime
    package_code: str
    nominal_ceiling_mbps: float = 5.0
    previous_limit_mbps: float
    new_limit_mbps: float
    heuristic_min_usable_mbps: float = 1.0
    guaranteed_floor_mbps: float = 1.0  # Alias for backward compatibility
    dry_run: bool = True
    applied_reason: str


class ControllerState(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mode: ControllerMode = ControllerMode.DRY_RUN
    emergency_disabled: bool = False
    cooldown_remaining_seconds: int = 0
    active_congestion_level: CongestionLevel = CongestionLevel.UNKNOWN
    active_policies: dict[str, float] = Field(default_factory=dict)
    last_adjustment_at: datetime | None = None
    can_adjust: bool = False
    cannot_adjust_reason: str | None = None
    rollback_available: bool = False


class SimulationScenario(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scenario_id: str
    name: str
    description: str
    duration_seconds: int = 300
    injected_download_mbps: float | None = None
    injected_upload_mbps: float | None = None
    injected_latency_ms: float | None = None
    injected_packet_loss_pct: float | None = None
    injected_active_clients: int = 0


class SimulationResult(BaseModel):
    model_config = ConfigDict(extra="ignore")
    simulation_id: str
    scenario_id: str
    executed_at: datetime
    mode_tag: Literal["SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT"] = "SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT"
    before_metrics: dict
    after_metrics: dict
    congestion_analysis: CongestionAnalysis
    proposed_adjustments: list[PolicyAdjustment]
    summary: str


class CapabilityItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    component: Literal["RUIJIE_OPEN_API", "STARLINK_TERMINAL", "CONTROLLER_POLICY_ENGINE"]
    capability: str
    status: Literal[
        "VERIFIED_LIVE",
        "MOCK_VERIFIED",
        "DOCUMENTED_UNVERIFIED",
        "BLOCKED_EXTERNAL",
        "UNSUPPORTED_BY_VENDOR",
        "BLOCKED_BY_SAFETY_POLICY",
        "SIMULATED_ONLY",
        "PENDING_HARDWARE_EVIDENCE",
    ]
    details: str
