"""
BiConnect AI Network Controller — Simulation Engine
Simulates network congestion events, calculates expected QoS policy adjustments,
and records before/after metrics without claiming real hardware improvements.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional
import uuid
from .detector import CongestionDetector
from .models import (
    MetricSource,
    NetworkMetricPoint,
    PolicyAdjustment,
    SimulationResult,
    SimulationScenario,
    TelemetrySnapshot,
)
from .policy import SafePolicyEngine
from .telemetry import NetworkTelemetryService, MockTelemetryAdapter


PREDEFINED_SCENARIOS: Dict[str, SimulationScenario] = {
    "STARLINK_RAIN_FADE": SimulationScenario(
        scenario_id="STARLINK_RAIN_FADE",
        name="Starlink Tropical Rain Fade",
        description="Atmospheric attenuation drops satellite downlink capacity to 35 Mbps, latency spikes to 195ms, packet loss rises to 5.2%.",
        duration_seconds=300,
        injected_download_mbps=35.0,
        injected_upload_mbps=4.0,
        injected_latency_ms=195.0,
        injected_packet_loss_pct=5.2,
        injected_active_clients=24,
    ),
    "PEAK_HOUR_HOTSPOT_SURGE": SimulationScenario(
        scenario_id="PEAK_HOUR_HOTSPOT_SURGE",
        name="Peak Hour Hotspot Surge",
        description="Evening traffic surge with 48 concurrent active clients saturating WAN downlink at 194 Mbps (97% capacity).",
        duration_seconds=300,
        injected_download_mbps=194.0,
        injected_upload_mbps=18.0,
        injected_latency_ms=145.0,
        injected_packet_loss_pct=2.8,
        injected_active_clients=48,
    ),
    "NORMAL_OFF_PEAK": SimulationScenario(
        scenario_id="NORMAL_OFF_PEAK",
        name="Normal Off-Peak Clear Weather",
        description="Optimal satellite connection, 8 active clients, nominal latency of 38ms, and 0.1% packet loss.",
        duration_seconds=300,
        injected_download_mbps=42.0,
        injected_upload_mbps=8.0,
        injected_latency_ms=38.0,
        injected_packet_loss_pct=0.1,
        injected_active_clients=8,
    ),
    "SATELLITE_HANDOVER_BLIP": SimulationScenario(
        scenario_id="SATELLITE_HANDOVER_BLIP",
        name="Transient Satellite Handover Blip",
        description="Short transient handoff causing brief packet loss spike (12.0%) to test anti-flapping hysteresis filter.",
        duration_seconds=60,
        injected_download_mbps=120.0,
        injected_upload_mbps=15.0,
        injected_latency_ms=210.0,
        injected_packet_loss_pct=12.0,
        injected_active_clients=16,
    ),
}


class NetworkControllerSimulator:
    """
    Simulates congestion scenarios and computes dry-run policy outcomes.
    All outputs are explicitly stamped SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT.
    """

    def __init__(
        self,
        telemetry_service: Optional[NetworkTelemetryService] = None,
        detector: Optional[CongestionDetector] = None,
        policy_engine: Optional[SafePolicyEngine] = None,
    ):
        self.telemetry_service = telemetry_service or NetworkTelemetryService()
        self.detector = detector or CongestionDetector()
        self.policy_engine = policy_engine or SafePolicyEngine(dry_run=True)
        self._simulation_history: List[SimulationResult] = []

    def get_available_scenarios(self) -> List[SimulationScenario]:
        """Returns all predefined simulation scenarios."""
        return list(PREDEFINED_SCENARIOS.values())

    def run_simulation(
        self,
        scenario_id: str,
        custom_scenario: Optional[SimulationScenario] = None,
        now: Optional[datetime] = None,
    ) -> SimulationResult:
        """
        Executes a deterministic simulation scenario and returns predicted outcomes.
        """
        exec_time = now or datetime.now(timezone.utc)
        scenario = custom_scenario or PREDEFINED_SCENARIOS.get(scenario_id)
        if not scenario:
            raise ValueError(f"Unknown simulation scenario: {scenario_id}")

        # 1. Capture Before Metrics
        before_snapshot = self.telemetry_service.get_snapshot(as_of=exec_time)
        before_state = self.policy_engine.get_state(as_of=exec_time)
        before_metrics = {
            "freshness": before_snapshot.freshness.value,
            "active_clients": before_snapshot.current_metrics.active_clients,
            "download_mbps": before_snapshot.current_metrics.download_mbps,
            "upload_mbps": before_snapshot.current_metrics.upload_mbps,
            "latency_ms": before_snapshot.current_metrics.latency_ms,
            "packet_loss_pct": before_snapshot.current_metrics.packet_loss_pct,
            "active_policies": dict(before_state.active_policies),
        }

        # 2. Inject Scenario Telemetry (generate multi-sample history for sustained detection)
        simulated_points = []
        for i in range(5):
            pt_time = exec_time - datetime.resolution * (5 - i) * 10
            pt = NetworkMetricPoint(
                observed_at=pt_time,
                source=MetricSource.MOCK,
                active_clients=scenario.injected_active_clients,
                download_mbps=scenario.injected_download_mbps,
                upload_mbps=scenario.injected_upload_mbps,
                latency_ms=scenario.injected_latency_ms,
                packet_loss_pct=scenario.injected_packet_loss_pct,
                wan_ip="100.64.99.1",
                dishy_connected=True,
                gateway_connected=True,
            )
            simulated_points.append(pt)
            self.telemetry_service.record_metric_point(pt)

        # 3. Analyze Injected Telemetry
        sim_snapshot = self.telemetry_service.get_snapshot(as_of=exec_time)
        analysis = self.detector.analyze(sim_snapshot, simulated_points)

        # 4. Apply Safe Policy (DRY_RUN mode, force ignore cooldown for simulation testing)
        success, status_msg, adjustments = self.policy_engine.apply_recommendations(
            analysis, force_ignore_cooldown=True, now=exec_time
        )

        # 5. Model After Metrics (Simulated Prediction)
        after_state = self.policy_engine.get_state(as_of=exec_time)
        # In a simulated environment, shaping traffic models a predicted latency reduction
        predicted_latency = scenario.injected_latency_ms
        if predicted_latency and analysis.level.value in ("CONGESTED", "CRITICAL") and adjustments:
            predicted_latency = max(45.0, round(predicted_latency * 0.72, 1))

        after_metrics = {
            "simulated_active_clients": scenario.injected_active_clients,
            "simulated_download_mbps": scenario.injected_download_mbps,
            "simulated_upload_mbps": scenario.injected_upload_mbps,
            "predicted_modeled_latency_ms": predicted_latency,
            "predicted_modeled_packet_loss_pct": round((scenario.injected_packet_loss_pct or 0.0) * 0.65, 2),
            "updated_active_policies": dict(after_state.active_policies),
            "mode_note": "Values represent simulated mathematical predictions, NOT verified real hardware improvements.",
        }

        summary = (
            f"Scenario '{scenario.name}' evaluated: Congestion Level is {analysis.level.value}. "
            f"Primary bottleneck: {analysis.primary_bottleneck}. "
            f"{len(adjustments)} policy adjustments computed (DRY_RUN). "
            f"{status_msg}"
        )

        result = SimulationResult(
            simulation_id=f"SIM-{uuid.uuid4().hex[:8].upper()}",
            scenario_id=scenario.scenario_id,
            executed_at=exec_time,
            mode_tag="SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT",
            before_metrics=before_metrics,
            after_metrics=after_metrics,
            congestion_analysis=analysis,
            proposed_adjustments=adjustments,
            summary=summary,
        )

        self._simulation_history.append(result)
        if len(self._simulation_history) > 50:
            self._simulation_history.pop(0)

        return result

    def get_simulation_history(self) -> List[SimulationResult]:
        """Returns recorded simulation history."""
        return list(self._simulation_history)
