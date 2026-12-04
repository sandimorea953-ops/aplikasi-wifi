"""
BiConnect AI Network Controller — Safe Policy Engine
Enforces canonical package ceilings (5.0 Mbps), operational usability guardrails (1.0 Mbps),
max step dampening (20%), cooldown windows (300s), emergency disable switch,
and deterministic policy rollback.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from app.domain.packages import PACKAGES
from .detector import HEURISTIC_MIN_USABLE_MBPS, NOMINAL_PACKAGE_CEILING
from .models import (
    CongestionAnalysis,
    CongestionLevel,
    ControllerMode,
    ControllerState,
    PolicyAdjustment,
)


class SafePolicyEngine:
    """
    Safely translates AI recommendations into constrained policy adjustments.
    Phase 1 executes strictly in DRY_RUN / Simulation mode.
    """

    def __init__(
        self,
        cooldown_seconds: int = 300,
        max_step_pct: float = 0.20,  # Max 20% change per step
        dry_run: bool = True,
    ):
        self.cooldown_seconds = cooldown_seconds
        self.max_step_pct = max_step_pct
        self.dry_run = dry_run
        self.emergency_disabled: bool = False

        # Current active limits per package (Mbps)
        self._current_limits: Dict[str, float] = {
            pkg.code: NOMINAL_PACKAGE_CEILING for pkg in PACKAGES
        }

        # Last adjustment timestamp
        self._last_adjustment_at: Optional[datetime] = None

        # Rollback stack of previous policy states
        self._history_stack: List[Dict[str, float]] = []

    def get_state(self, as_of: Optional[datetime] = None) -> ControllerState:
        """Returns the current state of the policy engine."""
        now = as_of or datetime.now(timezone.utc)
        cooldown_rem = self.get_remaining_cooldown(now)

        can_adjust = True
        cannot_reason = None

        if self.emergency_disabled:
            can_adjust = False
            cannot_reason = "EMERGENCY_DISABLE_ACTIVE: All adjustments frozen by operator switch."
        elif cooldown_rem > 0:
            can_adjust = False
            cannot_reason = f"COOLDOWN_ACTIVE: {cooldown_rem}s remaining before next policy adjustment permitted."

        return ControllerState(
            mode=ControllerMode.DRY_RUN if self.dry_run else ControllerMode.READ_ONLY,
            emergency_disabled=self.emergency_disabled,
            cooldown_remaining_seconds=cooldown_rem,
            active_congestion_level=CongestionLevel.UNKNOWN,
            active_policies=dict(self._current_limits),
            last_adjustment_at=self._last_adjustment_at,
            can_adjust=can_adjust,
            cannot_adjust_reason=cannot_reason,
            rollback_available=len(self._history_stack) > 0,
        )

    def get_remaining_cooldown(self, now: Optional[datetime] = None) -> int:
        """Returns remaining cooldown in seconds, or 0 if cooldown expired."""
        if not self._last_adjustment_at:
            return 0
        current_time = now or datetime.now(timezone.utc)
        elapsed = (current_time - self._last_adjustment_at).total_seconds()
        remaining = self.cooldown_seconds - elapsed
        return max(0, int(remaining))

    def set_emergency_disabled(self, disabled: bool) -> None:
        """Toggle emergency disable switch."""
        self.emergency_disabled = disabled

    def apply_recommendations(
        self,
        analysis: CongestionAnalysis,
        force_ignore_cooldown: bool = False,
        now: Optional[datetime] = None,
    ) -> Tuple[bool, str, List[PolicyAdjustment]]:
        """
        Applies recommendations if all safety gates pass.
        Returns: (success: bool, status_message: str, adjustments: List[PolicyAdjustment])
        """
        current_time = now or datetime.now(timezone.utc)

        # Gate 1: Emergency Disable Check
        if self.emergency_disabled:
            return False, "REJECTED: Emergency disable switch is active. All adjustments frozen.", []

        # Gate 2: Cooldown Check
        if not force_ignore_cooldown:
            rem = self.get_remaining_cooldown(current_time)
            if rem > 0:
                return False, f"REJECTED: Cooldown active ({rem}s remaining). Maximum change frequency enforced.", []

        # Gate 3: Analysis Valid Check
        if analysis.level == CongestionLevel.UNKNOWN:
            return False, "REJECTED: Congestion level is UNKNOWN (telemetry stale or unavailable). Failing closed.", []

        # Save snapshot for rollback
        self._history_stack.append(dict(self._current_limits))
        if len(self._history_stack) > 20:
            self._history_stack.pop(0)

        adjustments: List[PolicyAdjustment] = []

        for rec in analysis.recommendations:
            pkg = rec.target_package
            current_limit = self._current_limits.get(pkg, NOMINAL_PACKAGE_CEILING)
            target_limit = rec.recommended_limit_mbps
            floor = rec.heuristic_min_usable_mbps
            ceiling = rec.nominal_ceiling_mbps

            # Gate 4: Ceiling & Usability Boundary Enforcement
            # 1. Target must NEVER exceed canonical package ceiling (5.0 Mbps)
            if target_limit > ceiling:
                target_limit = ceiling
            # 2. Target must NEVER breach operational usability floor (1.0 Mbps)
            if target_limit < floor:
                target_limit = floor

            # Gate 5: Step Dampening (Max 20% adjustment per step)
            diff = target_limit - current_limit
            max_delta = current_limit * self.max_step_pct
            if abs(diff) > max_delta:
                if diff > 0:
                    clamped_target = round(current_limit + max_delta, 1)
                else:
                    clamped_target = round(current_limit - max_delta, 1)
                # Re-clamp within [floor, ceiling]
                target_limit = max(min(clamped_target, ceiling), floor)

            # Record adjustment
            if abs(target_limit - current_limit) > 0.05:
                adjustment = PolicyAdjustment(
                    adjustment_id=f"ADJ-{pkg}-{int(current_time.timestamp())}",
                    applied_at=current_time,
                    package_code=pkg,
                    nominal_ceiling_mbps=ceiling,
                    previous_limit_mbps=current_limit,
                    new_limit_mbps=target_limit,
                    heuristic_min_usable_mbps=floor,
                    guaranteed_floor_mbps=floor,
                    dry_run=self.dry_run,
                    applied_reason=f"{rec.action}: Shaped from {current_limit:.1f}M to {target_limit:.1f}M (Ceiling: {ceiling:.1f}M, Floor: {floor:.1f}M).",
                )
                self._current_limits[pkg] = target_limit
                adjustments.append(adjustment)

        if adjustments:
            self._last_adjustment_at = current_time
            msg = f"SUCCESS ({'DRY_RUN' if self.dry_run else 'LIVE'}): Computed {len(adjustments)} policy adjustments."
        else:
            msg = "MAINTAIN: Current bandwidth limits already match optimal policy; zero changes needed."

        return True, msg, adjustments

    def rollback(self) -> Tuple[bool, str, Dict[str, float]]:
        """
        Reverts active policies to the preceding snapshot in the history stack.
        """
        if not self._history_stack:
            return False, "REJECTED: No previous policy snapshot available for rollback.", dict(self._current_limits)

        previous_state = self._history_stack.pop()
        self._current_limits = dict(previous_state)
        self._last_adjustment_at = datetime.now(timezone.utc)
        return True, "SUCCESS: Rolled back to preceding policy snapshot.", dict(self._current_limits)

    def reset_to_nominal(self) -> None:
        """Resets all packages to full nominal speed (5.0 Mbps)."""
        self._current_limits = {pkg.code: NOMINAL_PACKAGE_CEILING for pkg in PACKAGES}
        self._last_adjustment_at = None
        self._history_stack.clear()
