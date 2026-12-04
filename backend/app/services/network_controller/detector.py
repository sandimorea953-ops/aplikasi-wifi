"""
BiConnect AI Network Controller — AI Congestion Detector
Deterministic congestion rules with multi-sample sustained thresholds,
hysteresis to prevent control flapping, and lightweight trend forecasting.
Enforces canonical package rate ceilings (5.0 Mbps) and operational usability guardrails (1.0 Mbps).
"""

from datetime import datetime, timezone
import statistics
from typing import Dict, List, Optional, Tuple
from app.domain.packages import PACKAGES
from .models import (
    CongestionAnalysis,
    CongestionLevel,
    FreshnessStatus,
    NetworkMetricPoint,
    QosRecommendation,
    TelemetrySnapshot,
)

# Canonical ceiling: All packages have nominal speed of 5.0 Mbps (best-effort)
NOMINAL_PACKAGE_CEILING = 5.0

# Operational usability guardrail: 1.0 Mbps heuristic minimum to prevent total starvation of DNS / messaging.
# Contract contains NO Committed Information Rate (CIR); this is strictly an operational heuristic.
HEURISTIC_MIN_USABLE_MBPS = 1.0

# Canonical package list dictionary mapping package codes to their usability guardrail
# (Retained as PACKAGE_ENTITLEMENT_FLOORS for backward compatibility with existing tests/callers)
PACKAGE_ENTITLEMENT_FLOORS: Dict[str, float] = {
    pkg.code: HEURISTIC_MIN_USABLE_MBPS for pkg in PACKAGES
}
NOMINAL_PACKAGE_SPEED = NOMINAL_PACKAGE_CEILING


class CongestionDetector:
    """
    Evaluates network health using deterministic sustained thresholds,
    hysteresis recovery windows, and trend forecasting.
    """

    def __init__(
        self,
        nominal_wan_down_mbps: float = 200.0,
        nominal_wan_up_mbps: float = 25.0,
        sustained_window_size: int = 3,
        recovery_window_size: int = 5,
    ):
        self.nominal_wan_down_mbps = nominal_wan_down_mbps
        self.nominal_wan_up_mbps = nominal_wan_up_mbps
        self.sustained_window_size = sustained_window_size
        self.recovery_window_size = recovery_window_size

        # Internal state memory for hysteresis
        self._previous_level: CongestionLevel = CongestionLevel.UNKNOWN
        self._consecutive_healthy_samples: int = 0

    def analyze(
        self,
        snapshot: TelemetrySnapshot,
        history: Optional[List[NetworkMetricPoint]] = None,
    ) -> CongestionAnalysis:
        """
        Analyzes the network snapshot and history to determine congestion level,
        bottlenecks, trend, and recommended QoS adjustments.
        """
        now = datetime.now(timezone.utc)
        history_points = history or []

        # 1. Check for missing or stale telemetry (Fail-Closed)
        if snapshot.freshness == FreshnessStatus.UNAVAILABLE or not history_points:
            return CongestionAnalysis(
                analyzed_at=now,
                level=CongestionLevel.UNKNOWN,
                sustained_samples=0,
                trend="INSUFFICIENT_HISTORY",
                primary_bottleneck="TELEMETRY_UNAVAILABLE",
                reasons=[
                    "Network telemetry is UNAVAILABLE or missing.",
                    "Cannot safely diagnose congestion without verified measurements.",
                    "Failing closed: No automated QoS adjustments permitted.",
                ],
                recommendations=self._generate_recommendations(
                    CongestionLevel.UNKNOWN, "Telemetry unavailable; freezing current policy"
                ),
            )

        if snapshot.freshness == FreshnessStatus.STALE:
            return CongestionAnalysis(
                analyzed_at=now,
                level=CongestionLevel.UNKNOWN,
                sustained_samples=0,
                trend="INSUFFICIENT_HISTORY",
                primary_bottleneck="TELEMETRY_UNAVAILABLE",
                reasons=[
                    "Network telemetry is STALE (age > 60 seconds).",
                    "Cached observations cannot be used for dynamic bandwidth decisions.",
                    "Failing closed: Preserving baseline allocations.",
                ],
                recommendations=self._generate_recommendations(
                    CongestionLevel.UNKNOWN, "Stale telemetry; freezing adjustments"
                ),
            )

        # 2. Check for hardware disconnections
        current = snapshot.current_metrics
        if current.dishy_connected is False or current.gateway_connected is False:
            reasons = ["Hardware disconnection detected."]
            if current.dishy_connected is False:
                reasons.append("Starlink Dishy terminal reports DISCONNECTED.")
            if current.gateway_connected is False:
                reasons.append("Ruijie Gateway reports OFFLINE.")
            return CongestionAnalysis(
                analyzed_at=now,
                level=CongestionLevel.CRITICAL,
                sustained_samples=1,
                trend="VOLATILE",
                primary_bottleneck="WAN_DOWNLINK",
                reasons=reasons,
                recommendations=self._generate_recommendations(
                    CongestionLevel.CRITICAL, "Hardware outage detected; emergency freeze"
                ),
            )

        # 3. Analyze recent window of samples for sustained conditions
        window = history_points[-self.sustained_window_size :]
        sample_count = len(window)

        # Extract metrics across window
        latencies = [p.latency_ms for p in window if p.latency_ms is not None]
        packet_losses = [p.packet_loss_pct for p in window if p.packet_loss_pct is not None]
        downlinks = [p.download_mbps for p in window if p.download_mbps is not None]
        uplinks = [p.upload_mbps for p in window if p.upload_mbps is not None]
        active_clients = [p.active_clients for p in window if p.active_clients is not None]

        # Calculate averages or latest values
        avg_latency = statistics.mean(latencies) if latencies else None
        avg_loss = statistics.mean(packet_losses) if packet_losses else None
        avg_down = statistics.mean(downlinks) if downlinks else None
        avg_up = statistics.mean(uplinks) if uplinks else None
        avg_clients = statistics.mean(active_clients) if active_clients else (current.active_clients or 0)

        # If key metrics are absent from all samples, mark UNKNOWN
        if avg_latency is None and avg_down is None:
            return CongestionAnalysis(
                analyzed_at=now,
                level=CongestionLevel.UNKNOWN,
                sustained_samples=0,
                trend="INSUFFICIENT_HISTORY",
                primary_bottleneck="TELEMETRY_UNAVAILABLE",
                reasons=["Throughput and latency telemetry are missing from provider feeds."],
                recommendations=self._generate_recommendations(
                    CongestionLevel.UNKNOWN, "Missing provider throughput/latency metrics"
                ),
            )

        # 4. Evaluate Thresholds & Bottlenecks
        reasons = []
        candidate_levels: List[Tuple[CongestionLevel, str, str]] = []

        # Downlink Utilization Evaluation
        if avg_down is not None:
            down_util = avg_down / self.nominal_wan_down_mbps
            if down_util >= 0.95:
                candidate_levels.append((CongestionLevel.CRITICAL, "WAN_DOWNLINK", f"Sustained WAN downlink saturation at {avg_down:.1f} Mbps ({down_util*100:.1f}% capacity)"))
            elif down_util >= 0.88:
                candidate_levels.append((CongestionLevel.CONGESTED, "WAN_DOWNLINK", f"Sustained heavy WAN downlink load at {avg_down:.1f} Mbps ({down_util*100:.1f}% capacity)"))
            elif down_util >= 0.78:
                candidate_levels.append((CongestionLevel.ELEVATED, "WAN_DOWNLINK", f"Elevated WAN downlink utilization at {avg_down:.1f} Mbps ({down_util*100:.1f}% capacity)"))

        # Uplink Utilization Evaluation
        if avg_up is not None:
            up_util = avg_up / self.nominal_wan_up_mbps
            if up_util >= 0.95:
                candidate_levels.append((CongestionLevel.CRITICAL, "WAN_UPLINK", f"Sustained WAN uplink saturation at {avg_up:.1f} Mbps ({up_util*100:.1f}% capacity)"))
            elif up_util >= 0.88:
                candidate_levels.append((CongestionLevel.CONGESTED, "WAN_UPLINK", f"Heavy WAN uplink load at {avg_up:.1f} Mbps ({up_util*100:.1f}% capacity)"))

        # Latency Evaluation (Starlink baseline ~40ms)
        if avg_latency is not None:
            if avg_latency >= 250.0:
                candidate_levels.append((CongestionLevel.CRITICAL, "HIGH_LATENCY", f"Critical bufferbloat/latency spike at {avg_latency:.1f} ms (threshold: 250ms)"))
            elif avg_latency >= 160.0:
                candidate_levels.append((CongestionLevel.CONGESTED, "HIGH_LATENCY", f"High latency observed at {avg_latency:.1f} ms (threshold: 160ms)"))
            elif avg_latency >= 100.0:
                candidate_levels.append((CongestionLevel.ELEVATED, "HIGH_LATENCY", f"Elevated latency observed at {avg_latency:.1f} ms (threshold: 100ms)"))

        # Packet Loss Evaluation
        if avg_loss is not None:
            if avg_loss >= 8.0:
                candidate_levels.append((CongestionLevel.CRITICAL, "PACKET_LOSS", f"Severe packet loss measured at {avg_loss:.2f}% (threshold: 8%)"))
            elif avg_loss >= 4.0:
                candidate_levels.append((CongestionLevel.CONGESTED, "PACKET_LOSS", f"Significant packet loss measured at {avg_loss:.2f}% (threshold: 4%)"))
            elif avg_loss >= 1.5:
                candidate_levels.append((CongestionLevel.ELEVATED, "PACKET_LOSS", f"Moderate packet loss measured at {avg_loss:.2f}% (threshold: 1.5%)"))

        # Client Density Factor
        if avg_clients >= 40:
            reasons.append(f"High client density ({int(avg_clients)} concurrent active clients on hotspot).")

        # Determine highest candidate level
        level_order = [CongestionLevel.HEALTHY, CongestionLevel.ELEVATED, CongestionLevel.CONGESTED, CongestionLevel.CRITICAL]
        primary_bottleneck = "NONE"

        if candidate_levels:
            candidate_levels.sort(key=lambda x: level_order.index(x[0]), reverse=True)
            raw_level, primary_bottleneck, primary_reason = candidate_levels[0]
            reasons.append(primary_reason)
            for _, _, other_reason in candidate_levels[1:]:
                reasons.append(other_reason)
        else:
            raw_level = CongestionLevel.HEALTHY
            reasons.append(f"All network indicators within normal operating envelopes (Latency: {avg_latency or 'N/A'}ms, Loss: {avg_loss or 'N/A'}%).")

        # 5. Apply Hysteresis (Anti-Flapping Filter)
        effective_level = raw_level
        if raw_level == CongestionLevel.HEALTHY and self._previous_level in (CongestionLevel.CONGESTED, CongestionLevel.CRITICAL):
            self._consecutive_healthy_samples += 1
            if self._consecutive_healthy_samples < self.recovery_window_size:
                effective_level = CongestionLevel.ELEVATED
                reasons.append(
                    f"Hysteresis active: Holding ELEVATED state ({self._consecutive_healthy_samples}/{self.recovery_window_size} recovery samples observed) to prevent control oscillation."
                )
            else:
                self._consecutive_healthy_samples = 0
                effective_level = CongestionLevel.HEALTHY
        else:
            if raw_level != CongestionLevel.HEALTHY:
                self._consecutive_healthy_samples = 0

        self._previous_level = effective_level

        # 6. Lightweight Forecasting Trend
        trend = self._forecast_trend(history_points)

        # 7. Generate Actionable QoS Recommendations
        recommendations = self._generate_recommendations(effective_level, "; ".join(reasons))

        return CongestionAnalysis(
            analyzed_at=now,
            level=effective_level,
            sustained_samples=sample_count,
            trend=trend,
            primary_bottleneck=primary_bottleneck,
            reasons=reasons,
            recommendations=recommendations,
        )

    def _forecast_trend(self, history: List[NetworkMetricPoint]) -> str:
        """
        Calculates simple direction trend using sliding EMA over available points.
        Returns STABLE, INCREASING, DECREASING, VOLATILE, or INSUFFICIENT_HISTORY.
        """
        if len(history) < 5:
            return "INSUFFICIENT_HISTORY"

        latencies = [p.latency_ms for p in history[-10:] if p.latency_ms is not None]
        if len(latencies) < 5:
            return "INSUFFICIENT_HISTORY"

        first_half = latencies[: len(latencies) // 2]
        second_half = latencies[len(latencies) // 2 :]

        mean_first = statistics.mean(first_half)
        mean_second = statistics.mean(second_half)
        diff = mean_second - mean_first

        if abs(diff) < 15.0:
            return "STABLE"
        elif diff >= 15.0:
            return "INCREASING"
        elif diff <= -15.0:
            return "DECREASING"
        return "STABLE"

    def _generate_recommendations(self, level: CongestionLevel, reason: str) -> List[QosRecommendation]:
        """
        Generates per-package QoS recommendations ensuring canonical ceilings (5.0 Mbps)
        and operational usability guardrails (1.0 Mbps heuristic minimum).
        """
        now = datetime.now(timezone.utc)
        recommendations = []

        # Target multipliers by congestion level
        target_multipliers = {
            CongestionLevel.HEALTHY: 1.0,    # 100% nominal ceiling (5.0 Mbps)
            CongestionLevel.ELEVATED: 0.8,   # 80% nominal ceiling (4.0 Mbps)
            CongestionLevel.CONGESTED: 0.6,  # 60% nominal ceiling (3.0 Mbps)
            CongestionLevel.CRITICAL: 0.5,   # 50% nominal ceiling (2.5 Mbps)
            CongestionLevel.UNKNOWN: 1.0,    # Frozen
        }

        multiplier = target_multipliers.get(level, 1.0)

        for pkg in PACKAGES:
            nominal_ceiling = float(pkg.speed_mbps)  # 5.0 Mbps canonical ceiling
            raw_target = round(nominal_ceiling * multiplier, 1)

            # Strict Invariant 1: Target must NEVER exceed canonical package ceiling (5.0 Mbps)
            clamped_target = min(raw_target, nominal_ceiling)

            # Strict Invariant 2: Target must NEVER fall below heuristic usability guardrail (1.0 Mbps)
            enforced_speed = max(clamped_target, HEURISTIC_MIN_USABLE_MBPS)

            if level == CongestionLevel.UNKNOWN:
                action = "FREEZE"
                rec_reason = "Telemetry unknown; preserve nominal allocations."
            elif level == CongestionLevel.HEALTHY:
                action = "MAINTAIN" if enforced_speed == nominal_ceiling else "RESTORE_UP"
                rec_reason = f"Network healthy; maintain canonical ceiling of {nominal_ceiling:.1f} Mbps."
            elif level in (CongestionLevel.ELEVATED, CongestionLevel.CONGESTED, CongestionLevel.CRITICAL):
                action = "SHAPE_DOWN" if enforced_speed < nominal_ceiling else "MAINTAIN"
                rec_reason = (
                    f"Congestion mitigation: recommend limit {enforced_speed:.1f} Mbps "
                    f"(ceiling: {nominal_ceiling:.1f} Mbps, heuristic usability floor: {HEURISTIC_MIN_USABLE_MBPS:.1f} Mbps)."
                )
            else:
                action = "MAINTAIN"
                rec_reason = "Baseline maintained."

            recommendations.append(
                QosRecommendation(
                    recommendation_id=f"REC-{pkg.code}-{level.value}",
                    created_at=now,
                    target_package=pkg.code,
                    current_nominal_mbps=nominal_ceiling,
                    nominal_ceiling_mbps=nominal_ceiling,
                    recommended_limit_mbps=enforced_speed,
                    heuristic_min_usable_mbps=HEURISTIC_MIN_USABLE_MBPS,
                    guaranteed_floor_mbps=HEURISTIC_MIN_USABLE_MBPS,
                    action=action,
                    reason=rec_reason,
                    reasons=[
                        reason,
                        f"Canonical ceiling {nominal_ceiling:.1f} Mbps enforced; operational floor {HEURISTIC_MIN_USABLE_MBPS:.1f} Mbps preserved (contract has no CIR).",
                    ],
                    confidence_score=0.85 if level != CongestionLevel.UNKNOWN else 0.2,
                )
            )

        return recommendations
