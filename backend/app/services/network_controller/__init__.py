"""
BiConnect AI Network Controller — Phase 1 Package
"""

from typing import Optional
from .capabilities import get_capability_matrix
from .detector import CongestionDetector, PACKAGE_ENTITLEMENT_FLOORS, NOMINAL_PACKAGE_SPEED
from .models import (
    CapabilityItem,
    CongestionAnalysis,
    CongestionLevel,
    ControllerMode,
    ControllerState,
    FreshnessStatus,
    MetricSource,
    NetworkMetricPoint,
    PolicyAdjustment,
    QosRecommendation,
    SimulationResult,
    SimulationScenario,
    TelemetrySnapshot,
)
from .policy import SafePolicyEngine
from .simulator import NetworkControllerSimulator, PREDEFINED_SCENARIOS
from .telemetry import (
    BaseTelemetryAdapter,
    MockTelemetryAdapter,
    NetworkTelemetryService,
    RuijieReadMetricAdapter,
)


class NetworkControllerManager:
    """
    Central coordinator orchestrating telemetry, congestion detection,
    safe policy enforcement, and dry-run simulation.
    """

    _instance: Optional["NetworkControllerManager"] = None

    def __init__(self):
        self.telemetry = NetworkTelemetryService()
        self.detector = CongestionDetector()
        self.policy = SafePolicyEngine(cooldown_seconds=300, dry_run=True)
        self.simulator = NetworkControllerSimulator(
            telemetry_service=self.telemetry,
            detector=self.detector,
            policy_engine=self.policy,
        )

        # Seed initial mock telemetry point so dashboard has fresh baseline
        self.telemetry.poll_and_record()

    @classmethod
    def get_instance(cls) -> "NetworkControllerManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Reset singleton for test isolation."""
        cls._instance = None


__all__ = [
    "BaseTelemetryAdapter",
    "CapabilityItem",
    "CongestionAnalysis",
    "CongestionDetector",
    "CongestionLevel",
    "ControllerMode",
    "ControllerState",
    "FreshnessStatus",
    "MetricSource",
    "MockTelemetryAdapter",
    "NetworkControllerManager",
    "NetworkControllerSimulator",
    "NetworkMetricPoint",
    "NetworkTelemetryService",
    "NOMINAL_PACKAGE_SPEED",
    "PACKAGE_ENTITLEMENT_FLOORS",
    "PolicyAdjustment",
    "PREDEFINED_SCENARIOS",
    "QosRecommendation",
    "RuijieReadMetricAdapter",
    "SafePolicyEngine",
    "SimulationResult",
    "SimulationScenario",
    "TelemetrySnapshot",
    "get_capability_matrix",
]
