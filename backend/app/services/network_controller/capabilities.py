"""
BiConnect AI Network Controller — Capability Matrix
Audited capabilities separating verified mock fixtures, documented unverified endpoints,
unsupported vendor features, and safety-blocked operations.
"""

from typing import List
from .models import CapabilityItem


CAPABILITY_MATRIX: List[CapabilityItem] = [
    # Ruijie Cloud Open API Capabilities
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="OAuth 2.0 Access Token Acquisition",
        status="BLOCKED_EXTERNAL",
        details="Endpoint /service/api/oauth20/client/access_token blocked by vendor code 5 (RUIJIE_BLOCKED_ACCOUNT_OWNERSHIP / VENDOR_CODE_5_CAUSE_UNVERIFIED; ticket CS261024-0020 confirmation: Open API App ID is account-bound to applicant Account A, while Network Group 8141116 belongs to Account B or lacks Open API project authorization).",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="Device Inventory & Health Status",
        status="DOCUMENTED_UNVERIFIED",
        details="Endpoint /service/api/maint/devices documented for device ID, model (RG-EG310GH-P-E), local IP, and status. Verified in mock fixtures; 0 live responses due to OAuth code 5.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="Connected Client Presence (IP & Masked MAC)",
        status="DOCUMENTED_UNVERIFIED",
        details="Endpoint /service/api/open/v1/dev/user/current-user documented for connected client IPs and masked MACs. Verified in mock fixtures; 0 live responses due to OAuth code 5.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="User Group Profiles Read",
        status="DOCUMENTED_UNVERIFIED",
        details="Endpoint /service/api/intl/usergroup/list/{groupId} documented for group profiles on Group 8141116. Verified in mock fixtures; 0 live responses due to OAuth code 5.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="Voucher Metadata Read",
        status="DOCUMENTED_UNVERIFIED",
        details="Endpoint /service/api/open/auth/voucher/getList/{groupId} documented for voucher list and package bindings. Verified in mock fixtures; 0 live responses due to OAuth code 5.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="Real-Time WAN Bandwidth Ingress/Egress (Mbps)",
        status="UNSUPPORTED_BY_VENDOR",
        details="Ruijie Cloud Open API provides periodic counters only, not instantaneous throughput (Mbps). Must be marked UNAVAILABLE in telemetry snapshot.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="WAN Latency / RTT Measurement",
        status="UNSUPPORTED_BY_VENDOR",
        details="Ruijie Cloud Open API has no ICMP/ping latency telemetry endpoint. Must be marked UNAVAILABLE or sourced from local on-site probe.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="WAN Packet Loss Percentage",
        status="UNSUPPORTED_BY_VENDOR",
        details="No packet loss metric is exported via Ruijie Cloud Open API. Must be marked UNAVAILABLE without synthetic probe.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="Dynamic Per-Voucher Rate Limit Mutation",
        status="UNSUPPORTED_BY_VENDOR",
        details="Vendor API does not expose dynamic QoS shaping on active individual vouchers without batch re-provisioning.",
    ),
    CapabilityItem(
        component="RUIJIE_OPEN_API",
        capability="Live Router Configuration Write / Hotspot Mutations",
        status="BLOCKED_BY_SAFETY_POLICY",
        details="Write operations to Ruijie Cloud or physical hardware are strictly forbidden by Phase 1 safety policy.",
    ),

    # Starlink User Terminal (Dishy) Capabilities
    CapabilityItem(
        component="STARLINK_TERMINAL",
        capability="Local gRPC Dishy Status (192.168.100.1:9200)",
        status="PENDING_HARDWARE_EVIDENCE",
        details="Starlink Dishy provides local gRPC endpoint DishGetStatus (downlink/uplink throughput, latency, packet loss). Requires local LAN probe; VPS has no direct IP route.",
    ),
    CapabilityItem(
        component="STARLINK_TERMINAL",
        capability="Starlink Cloud Enterprise API",
        status="UNSUPPORTED_BY_VENDOR",
        details="Requires dedicated Starlink Enterprise account token; not configured on standard Starlink terminal setup.",
    ),
    CapabilityItem(
        component="STARLINK_TERMINAL",
        capability="Live Starlink Settings Modification",
        status="BLOCKED_BY_SAFETY_POLICY",
        details="Modification of Starlink terminal configuration is strictly prohibited.",
    ),

    # Controller Policy Engine
    CapabilityItem(
        component="CONTROLLER_POLICY_ENGINE",
        capability="AI Congestion Detection (Sustained Threshold + Hysteresis)",
        status="SIMULATED_ONLY",
        details="Runs deterministic congestion rules with multi-sample smoothing and lightweight forecasting in Phase 1.",
    ),
    CapabilityItem(
        component="CONTROLLER_POLICY_ENGINE",
        capability="Package Rate Ceiling Compliance (Max 5.0 Mbps)",
        status="SIMULATED_ONLY",
        details="Enforces canonical package ceiling of 5.0 Mbps across all packages. AI recommendations never exceed this ceiling.",
    ),
    CapabilityItem(
        component="CONTROLLER_POLICY_ENGINE",
        capability="Operational Usability Guardrail (1.0 Mbps Heuristic Floor)",
        status="SIMULATED_ONLY",
        details="Operational heuristic usability floor (1.0 Mbps) prevents VoIP/DNS packet starvation during satellite fade. Contract contains no statutory CIR.",
    ),
    CapabilityItem(
        component="CONTROLLER_POLICY_ENGINE",
        capability="Oscillation Prevention (Cooldown & Step Dampening)",
        status="SIMULATED_ONLY",
        details="Enforces minimum 300s adjustment interval and max 20% step adjustments to prevent control flap.",
    ),
    CapabilityItem(
        component="CONTROLLER_POLICY_ENGINE",
        capability="Emergency Disable Switch & Policy Rollback",
        status="SIMULATED_ONLY",
        details="Allows instantaneous freeze of policy adjustments and deterministic reversion to previous baseline snapshot.",
    ),
    CapabilityItem(
        component="CONTROLLER_POLICY_ENGINE",
        capability="Autonomous Live QoS Hardware Enforcement",
        status="BLOCKED_BY_SAFETY_POLICY",
        details="Autonomous write control to physical router QoS is NOT AUTHORIZED in Phase 1. Mode is locked to DRY_RUN.",
    ),
]


def get_capability_matrix() -> List[CapabilityItem]:
    """Returns the audited capability matrix."""
    return list(CAPABILITY_MATRIX)


def get_blocked_capabilities() -> List[CapabilityItem]:
    """Returns operations blocked by safety policies or external vendor gates."""
    return [c for c in CAPABILITY_MATRIX if c.status in ("BLOCKED_BY_SAFETY_POLICY", "BLOCKED_EXTERNAL")]


def get_unsupported_capabilities() -> List[CapabilityItem]:
    """Returns capabilities unsupported or undocumented by vendor."""
    return [c for c in CAPABILITY_MATRIX if c.status == "UNSUPPORTED_BY_VENDOR"]


def get_simulated_capabilities() -> List[CapabilityItem]:
    """Returns capabilities running purely in simulation / dry-run."""
    return [c for c in CAPABILITY_MATRIX if c.status == "SIMULATED_ONLY"]
