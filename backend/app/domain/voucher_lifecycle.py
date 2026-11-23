"""Canonical Voucher Lifecycle Domain Model.

Implements the official 11-state voucher lifecycle:
- AVAILABLE: In inventory, ready for reservation.
- RESERVED: Locked for an in-flight order awaiting payment confirmation.
- ISSUING: Payment confirmed, provisioning in progress.
- ISSUED: Provisioned / assigned to order, awaiting first customer connection.
- ACTIVE: In use by customer on network, normal speed.
- FUP_ACTIVE: Main quota consumed, throttled to FUP speed.
- EXHAUSTED: All quota (including FUP allowance) completely exhausted.
- EXPIRED: Validity duration elapsed, internet disconnected.
- REVOKED: Cancelled or revoked by administrator.
- FAILED: Provisioning or inventory assignment failed.
- UNKNOWN: Ambiguous provider or network outcome; requires reconciliation.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import logging
from typing import Any

logger = logging.getLogger("biconnect.voucher_lifecycle")


class VoucherLifecycleState(str, Enum):
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    ISSUING = "ISSUING"
    ISSUED = "ISSUED"
    ACTIVE = "ACTIVE"
    FUP_ACTIVE = "FUP_ACTIVE"
    EXHAUSTED = "EXHAUSTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


VALID_TRANSITIONS: dict[VoucherLifecycleState, set[VoucherLifecycleState]] = {
    VoucherLifecycleState.AVAILABLE: {
        VoucherLifecycleState.RESERVED,
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.EXPIRED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.RESERVED: {
        VoucherLifecycleState.AVAILABLE,  # Order cancelled or expired
        VoucherLifecycleState.ISSUING,    # Payment verified, issuing started
        VoucherLifecycleState.ISSUED,     # Direct assignment
        VoucherLifecycleState.FAILED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.ISSUING: {
        VoucherLifecycleState.ISSUED,
        VoucherLifecycleState.FAILED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.ISSUED: {
        VoucherLifecycleState.ACTIVE,      # First packet / connection seen
        VoucherLifecycleState.EXPIRED,
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.ACTIVE: {
        VoucherLifecycleState.FUP_ACTIVE,  # Main quota hit, FUP policy active
        VoucherLifecycleState.EXHAUSTED,   # Quota completely zero
        VoucherLifecycleState.EXPIRED,     # Time expired
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.FUP_ACTIVE: {
        VoucherLifecycleState.ACTIVE,      # Top-up or quota refresh
        VoucherLifecycleState.EXHAUSTED,
        VoucherLifecycleState.EXPIRED,
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.EXHAUSTED: {
        VoucherLifecycleState.ACTIVE,      # Repurchase / renewal
        VoucherLifecycleState.EXPIRED,
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.EXPIRED: {
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.REVOKED: {
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.FAILED: {
        VoucherLifecycleState.AVAILABLE,   # Released back on cleanup
        VoucherLifecycleState.RESERVED,
        VoucherLifecycleState.ISSUING,
        VoucherLifecycleState.UNKNOWN,
    },
    VoucherLifecycleState.UNKNOWN: {
        # Reconciliation can resolve UNKNOWN to any verified provider state
        VoucherLifecycleState.AVAILABLE,
        VoucherLifecycleState.RESERVED,
        VoucherLifecycleState.ISSUING,
        VoucherLifecycleState.ISSUED,
        VoucherLifecycleState.ACTIVE,
        VoucherLifecycleState.FUP_ACTIVE,
        VoucherLifecycleState.EXHAUSTED,
        VoucherLifecycleState.EXPIRED,
        VoucherLifecycleState.REVOKED,
        VoucherLifecycleState.FAILED,
    },
}


def can_transition(current: VoucherLifecycleState, target: VoucherLifecycleState) -> bool:
    """Returns True if the transition from current to target is structurally allowed."""
    if current == target:
        return True
    return target in VALID_TRANSITIONS.get(current, set())


def validate_transition(current: VoucherLifecycleState, target: VoucherLifecycleState) -> None:
    """Validates transition and raises ValueError if invalid."""
    if not can_transition(current, target):
        raise ValueError(f"Invalid voucher lifecycle transition: {current.value} -> {target.value}")


def is_usable_state(state: VoucherLifecycleState) -> bool:
    """Returns True if the customer can currently access WiFi with this voucher."""
    return state in (VoucherLifecycleState.ISSUED, VoucherLifecycleState.ACTIVE, VoucherLifecycleState.FUP_ACTIVE)


def is_terminal_state(state: VoucherLifecycleState) -> bool:
    """Returns True if the state is terminal and cannot transition to an active service."""
    return state in (VoucherLifecycleState.EXPIRED, VoucherLifecycleState.REVOKED)


def map_provider_status_to_lifecycle(
    provider_status: str | None,
    *,
    remaining_quota_mb: int | None = None,
    is_expired: bool = False,
    is_throttled: bool = False,
) -> VoucherLifecycleState:
    """Maps vendor/provider telemetry into canonical BiConnect lifecycle state.
    
    Guarantees:
    - Never fabricates ACTIVE if time has expired.
    - Honors FUP throttling telemetry when present.
    - Resolves unknown strings to VoucherLifecycleState.UNKNOWN.
    """
    if is_expired:
        return VoucherLifecycleState.EXPIRED

    if provider_status is None:
        return VoucherLifecycleState.UNKNOWN

    norm = str(provider_status).strip().upper()

    # Provider status token classification
    if norm in ("EXPIRED", "KADALUWARSA", "DEAD"):
        return VoucherLifecycleState.EXPIRED

    if norm in ("REVOKED", "DISABLED", "CANCELLED", "VOID"):
        return VoucherLifecycleState.REVOKED

    if is_throttled:
        return VoucherLifecycleState.FUP_ACTIVE

    if remaining_quota_mb is not None and remaining_quota_mb <= 0:
        return VoucherLifecycleState.EXHAUSTED

    if norm in ("ACTIVE", "IN_USE", "ONLINE", "TERPAKAI"):
        return VoucherLifecycleState.ACTIVE

    if norm in ("ISSUED", "ASSIGNED", "PRINTED", "UNACTIVATED", "NOT_USED", "BELUM_TERPAKAI"):
        return VoucherLifecycleState.ISSUED

    if norm in ("RESERVED", "PENDING_CONFIRMATION"):
        return VoucherLifecycleState.RESERVED

    if norm in ("AVAILABLE", "UNUSED", "READY", "STOCK"):
        return VoucherLifecycleState.AVAILABLE

    if norm in ("FAILED", "ERROR"):
        return VoucherLifecycleState.FAILED

    return VoucherLifecycleState.UNKNOWN


@dataclass
class VoucherLifecycleRecord:
    voucher_code: str
    order_id: str | None
    customer_phone: str | None
    current_state: VoucherLifecycleState
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    audit_trail: list[dict[str, Any]] = field(default_factory=list)

    def transition_to(self, new_state: VoucherLifecycleState, reason: str = "") -> None:
        validate_transition(self.current_state, new_state)
        now_iso = datetime.now(timezone.utc).isoformat()
        self.audit_trail.append({
            "from_state": self.current_state.value,
            "to_state": new_state.value,
            "reason": reason,
            "timestamp": now_iso,
        })
        self.current_state = new_state
        self.updated_at = now_iso


# =============================================================================
# REPLENISHMENT & PROVISIONING PIPELINE LIFECYCLE (M21)
# =============================================================================

class ReplenishmentLifecycleState(str, Enum):
    """Explicit state machine governing voucher replenishment from creation to issuance."""
    CREATED = "CREATED"
    PROVIDER_VERIFIED = "PROVIDER_VERIFIED"
    ENCRYPTED_STAGED = "ENCRYPTED_STAGED"
    IMPORT_APPROVED = "IMPORT_APPROVED"
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    ISSUED = "ISSUED"
    QUARANTINED = "QUARANTINED"
    FAILED = "FAILED"
    EXCLUDED = "EXCLUDED"
    UNKNOWN_RECONCILIATION = "UNKNOWN_RECONCILIATION"


REPLENISHMENT_VALID_TRANSITIONS: dict[ReplenishmentLifecycleState, set[ReplenishmentLifecycleState]] = {
    ReplenishmentLifecycleState.CREATED: {
        ReplenishmentLifecycleState.PROVIDER_VERIFIED,
        ReplenishmentLifecycleState.UNKNOWN_RECONCILIATION,
        ReplenishmentLifecycleState.FAILED,
    },
    ReplenishmentLifecycleState.UNKNOWN_RECONCILIATION: {
        ReplenishmentLifecycleState.PROVIDER_VERIFIED,
        ReplenishmentLifecycleState.FAILED,
    },
    ReplenishmentLifecycleState.PROVIDER_VERIFIED: {
        ReplenishmentLifecycleState.ENCRYPTED_STAGED,
        ReplenishmentLifecycleState.QUARANTINED,
        ReplenishmentLifecycleState.FAILED,
    },
    ReplenishmentLifecycleState.ENCRYPTED_STAGED: {
        ReplenishmentLifecycleState.IMPORT_APPROVED,
        ReplenishmentLifecycleState.EXCLUDED,
        ReplenishmentLifecycleState.QUARANTINED,
    },
    ReplenishmentLifecycleState.IMPORT_APPROVED: {
        ReplenishmentLifecycleState.AVAILABLE,
        ReplenishmentLifecycleState.EXCLUDED,
        ReplenishmentLifecycleState.QUARANTINED,
    },
    ReplenishmentLifecycleState.AVAILABLE: {
        ReplenishmentLifecycleState.RESERVED,
        ReplenishmentLifecycleState.QUARANTINED,
    },
    ReplenishmentLifecycleState.RESERVED: {
        ReplenishmentLifecycleState.AVAILABLE,
        ReplenishmentLifecycleState.ISSUED,
        ReplenishmentLifecycleState.FAILED,
    },
    ReplenishmentLifecycleState.ISSUED: set(),
    ReplenishmentLifecycleState.QUARANTINED: {
        ReplenishmentLifecycleState.EXCLUDED,
    },
    ReplenishmentLifecycleState.FAILED: set(),
    ReplenishmentLifecycleState.EXCLUDED: set(),
}


def can_transition_replenishment(
    current: ReplenishmentLifecycleState,
    target: ReplenishmentLifecycleState,
) -> bool:
    """Returns True if replenishment pipeline state transition is structurally allowed."""
    if current == target:
        return True
    return target in REPLENISHMENT_VALID_TRANSITIONS.get(current, set())


def validate_replenishment_transition(
    current: ReplenishmentLifecycleState,
    target: ReplenishmentLifecycleState,
) -> None:
    """Validates replenishment pipeline transition and raises ValueError if invalid."""
    if not can_transition_replenishment(current, target):
        raise ValueError(f"Invalid replenishment lifecycle transition: {current.value} -> {target.value}")


def is_sellable_state(state: ReplenishmentLifecycleState) -> bool:
    """Returns True if the state represents sellable stock available for reservation."""
    return state == ReplenishmentLifecycleState.AVAILABLE


def is_staged_state(state: ReplenishmentLifecycleState) -> bool:
    """Returns True if the voucher is in isolated staging (not sellable)."""
    return state in (
        ReplenishmentLifecycleState.CREATED,
        ReplenishmentLifecycleState.PROVIDER_VERIFIED,
        ReplenishmentLifecycleState.ENCRYPTED_STAGED,
        ReplenishmentLifecycleState.IMPORT_APPROVED,
        ReplenishmentLifecycleState.UNKNOWN_RECONCILIATION,
    )

