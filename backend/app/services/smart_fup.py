"""Smart FUP (Fair Usage Policy) Normalization and Assessment Service.

Provides:
- Normalized status: NORMAL, FUP_ACTIVE, QUOTA_EXHAUSTED, EXPIRED, UNKNOWN.
- Strict non-fabrication: Never labels finite bonus quota as 'Unlimited'.
- Clear quota accounting: Main quota vs Additional/FUP quota vs Consumed quota.
- Configurable reminder evaluation (quota approaching exhaustion, FUP active, expiry).
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import logging
from typing import Any

logger = logging.getLogger("biconnect.smart_fup")


class SmartFupStatus(str, Enum):
    NORMAL = "NORMAL"
    FUP_ACTIVE = "FUP_ACTIVE"
    QUOTA_EXHAUSTED = "QUOTA_EXHAUSTED"
    EXPIRED = "EXPIRED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class SmartFupReport:
    status: SmartFupStatus
    package_code: str
    original_quota_mb: int
    consumed_quota_mb: int
    remaining_main_quota_mb: int
    additional_fup_quota_mb: int | None
    remaining_fup_quota_mb: int | None
    normal_speed_mbps: int = 5
    throttled_speed_kbps: int | None = None
    is_throttled: bool = False
    expires_at_iso: str | None = None
    remaining_seconds: int | None = None
    display_title: str = "Status Normal"
    display_summary: str = ""
    fup_policy_verifiable: bool = True
    notes: str | None = None


class SmartFupService:
    """Service to evaluate voucher quota consumption and determine FUP status."""

    def __init__(self, default_fup_speed_kbps: int = 512):
        self.default_fup_speed_kbps = default_fup_speed_kbps

    def evaluate(
        self,
        package_code: str,
        total_quota_mb: int,
        consumed_quota_mb: int,
        *,
        expires_at_iso: str | None = None,
        additional_fup_quota_mb: int | None = None,
        consumed_fup_quota_mb: int | None = None,
        user_group_policy_fup_enabled: bool = False,
        provider_telemetry_available: bool = True,
    ) -> SmartFupReport:
        """Evaluates customer consumption and returns an authoritative, un-fabricated SmartFupReport."""
        if not provider_telemetry_available:
            return SmartFupReport(
                status=SmartFupStatus.UNKNOWN,
                package_code=package_code,
                original_quota_mb=total_quota_mb,
                consumed_quota_mb=consumed_quota_mb,
                remaining_main_quota_mb=max(0, total_quota_mb - consumed_quota_mb),
                additional_fup_quota_mb=None,
                remaining_fup_quota_mb=None,
                fup_policy_verifiable=False,
                display_title="Status Tidak Diketahui",
                display_summary="Telemetri provider tidak tersedia.",
            )

        # Check time expiration first
        remaining_seconds = None
        is_expired = False
        if expires_at_iso:
            try:
                # Handle possible formats
                clean_iso = expires_at_iso.replace("Z", "+00:00")
                if "WIB" in clean_iso:
                    # Strip WIB for parsing
                    clean_iso = clean_iso.replace("WIB", "").strip()
                    dt = datetime.strptime(clean_iso, "%d-%m-%Y %H:%M").replace(tzinfo=timezone.utc)
                else:
                    dt = datetime.fromisoformat(clean_iso)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                delta = (dt - now).total_seconds()
                remaining_seconds = int(delta)
                if delta <= 0:
                    is_expired = True
            except Exception as e:
                logger.debug(f"Could not parse expiry '{expires_at_iso}': {e}")

        if is_expired:
            return SmartFupReport(
                status=SmartFupStatus.EXPIRED,
                package_code=package_code,
                original_quota_mb=total_quota_mb,
                consumed_quota_mb=consumed_quota_mb,
                remaining_main_quota_mb=0,
                additional_fup_quota_mb=additional_fup_quota_mb,
                remaining_fup_quota_mb=0,
                is_throttled=True,
                expires_at_iso=expires_at_iso,
                remaining_seconds=0,
                display_title="Masa Aktif Habis",
                display_summary="Masa aktif voucher Anda telah berakhir. Silakan beli voucher baru.",
            )

        remaining_main = max(0, total_quota_mb - consumed_quota_mb)

        # Case 1: Main quota remaining -> NORMAL
        if remaining_main > 0:
            remaining_gb = remaining_main / 1024.0
            return SmartFupReport(
                status=SmartFupStatus.NORMAL,
                package_code=package_code,
                original_quota_mb=total_quota_mb,
                consumed_quota_mb=consumed_quota_mb,
                remaining_main_quota_mb=remaining_main,
                additional_fup_quota_mb=additional_fup_quota_mb,
                remaining_fup_quota_mb=additional_fup_quota_mb,
                is_throttled=False,
                expires_at_iso=expires_at_iso,
                remaining_seconds=remaining_seconds,
                display_title="Kecepatan Normal (5 Mbps)",
                display_summary=f"Sisa kuota utama Anda: {remaining_gb:.1f} GB. Kecepatan maksimal hingga 5 Mbps.",
            )

        # Case 2: Main quota exhausted, but FUP policy is active with additional quota
        if user_group_policy_fup_enabled and additional_fup_quota_mb is not None and additional_fup_quota_mb > 0:
            used_fup = consumed_fup_quota_mb or 0
            rem_fup = max(0, additional_fup_quota_mb - used_fup)
            if rem_fup > 0:
                rem_fup_gb = rem_fup / 1024.0
                return SmartFupReport(
                    status=SmartFupStatus.FUP_ACTIVE,
                    package_code=package_code,
                    original_quota_mb=total_quota_mb,
                    consumed_quota_mb=consumed_quota_mb,
                    remaining_main_quota_mb=0,
                    additional_fup_quota_mb=additional_fup_quota_mb,
                    remaining_fup_quota_mb=rem_fup,
                    normal_speed_mbps=5,
                    throttled_speed_kbps=self.default_fup_speed_kbps,
                    is_throttled=True,
                    expires_at_iso=expires_at_iso,
                    remaining_seconds=remaining_seconds,
                    display_title="FUP Aktif (Kecepatan Terbatas)",
                    display_summary=f"Kuota utama habis. Mode hemat aktif dengan sisa kuota FUP {rem_fup_gb:.1f} GB pada kecepatan {self.default_fup_speed_kbps} Kbps.",
                )

        # Case 3: Both main and FUP quota exhausted
        return SmartFupReport(
            status=SmartFupStatus.QUOTA_EXHAUSTED,
            package_code=package_code,
            original_quota_mb=total_quota_mb,
            consumed_quota_mb=consumed_quota_mb,
            remaining_main_quota_mb=0,
            additional_fup_quota_mb=additional_fup_quota_mb,
            remaining_fup_quota_mb=0,
            is_throttled=True,
            expires_at_iso=expires_at_iso,
            remaining_seconds=remaining_seconds,
            display_title="Kuota Habis",
            display_summary="Kuota internet Anda telah habis. Akses internet dihentikan sementara. Silakan beli ulang paket.",
        )

    def evaluate_reminder_events(
        self,
        report: SmartFupReport,
        *,
        warn_at_percent: float = 0.20,  # 20% remaining
        warn_at_hours_remaining: float = 6.0,  # 6 hours remaining
    ) -> list[str]:
        """Returns list of eligible reminder events based on report state."""
        events = []
        if report.status == SmartFupStatus.EXPIRED:
            events.append("VOUCHER_EXPIRED")
            return events

        if report.status == SmartFupStatus.QUOTA_EXHAUSTED:
            events.append("QUOTA_EXHAUSTED")
            return events

        if report.status == SmartFupStatus.FUP_ACTIVE:
            events.append("FUP_ACTIVATED")

        # Quota low warning
        if report.original_quota_mb > 0:
            ratio = report.remaining_main_quota_mb / report.original_quota_mb
            if 0 < ratio <= warn_at_percent:
                events.append("QUOTA_LOW_WARNING")

        # Expiry approaching warning
        if report.remaining_seconds is not None and report.remaining_seconds > 0:
            hours_left = report.remaining_seconds / 3600.0
            if hours_left <= warn_at_hours_remaining:
                events.append("EXPIRY_APPROACHING_WARNING")

        return events
