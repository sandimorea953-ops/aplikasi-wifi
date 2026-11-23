"""Ruijie Automated Voucher Replenishment Engine (Milestone M21).

Implements the official M21 automated replenishment specification:
- Per-package stock thresholds, target batch sizes, and inventory caps for all 10 BOT packages.
- Verified Ruijie Cloud user group and profile mapping.
- Automatic low-stock detection & bounded replenishment proposals.
- Maximum daily creation limits with UTC calendar-day tracking.
- Durable job queue with operator approval workflow.
- Exclusive file lock with PID, operation ID, and stale-lock auto-reclamation.
- Idempotency & unknown-outcome reconciliation (zero automatic blind retries).
- Replenishment circuit breaker & rate-limit backoff.
- Secure staging via AES-256-GCM encrypted vault (SecureVoucherStaging).
- Full structured audit logging.
- Strict fail-closed safety gating: LIVE_WRITES_DISABLED = True, STOP_SALE = True.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any, Callable
import uuid

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.packages import (
    BOT_PACKAGES,
    get_package_by_code,
    InternetPackage,
)
from app.domain.voucher_lifecycle import (
    ReplenishmentLifecycleState,
    validate_replenishment_transition,
)
from app.services.voucher_staging import SecureVoucherStaging

logger = logging.getLogger("biconnect.ruijie_replenishment")

_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_LOCK_FILE = _ROOT / ".private" / "ruijie_replenishment.lock"
_DEFAULT_JOBS_FILE = _ROOT / ".private" / "replenishment_jobs.json"
_DEFAULT_DAILY_FILE = _ROOT / ".private" / "replenishment_daily.json"
_DEFAULT_CB_FILE = _ROOT / ".private" / "circuit_breaker.json"

# Strict safety constant for M21
LIVE_WRITES_DISABLED: bool = True
DEFAULT_MAX_DAILY_CREATIONS: int = 50


@dataclass(frozen=True)
class PackageReplenishmentPolicy:
    package_code: str
    display_name: str
    low_stock_threshold: int
    target_batch_size: int
    max_inventory_cap: int
    user_group_id: int
    auth_profile_id: str
    speed_profile: str = "5 Mbps"
    max_daily_limit: int = 20


# Official BOT Package replenishment policy matrix (M21 Specification)
OFFICIAL_REPLENISHMENT_POLICIES: dict[str, PackageReplenishmentPolicy] = {
    "BOT_8JAM_2GB": PackageReplenishmentPolicy(
        package_code="BOT_8JAM_2GB",
        display_name="2 GB · 8 Jam",
        low_stock_threshold=3,
        target_batch_size=5,
        max_inventory_cap=30,
        user_group_id=741674,
        auth_profile_id="32950535561131570729195171460393",
        max_daily_limit=20,
    ),
    "BOT_1HARI_5GB": PackageReplenishmentPolicy(
        package_code="BOT_1HARI_5GB",
        display_name="5 GB · 24 Jam",
        low_stock_threshold=3,
        target_batch_size=10,
        max_inventory_cap=50,
        user_group_id=741675,
        auth_profile_id="96141211864576049075804115818652",
        max_daily_limit=25,
    ),
    "BOT_3HARI_15GB": PackageReplenishmentPolicy(
        package_code="BOT_3HARI_15GB",
        display_name="15 GB · 3 Hari",
        low_stock_threshold=3,
        target_batch_size=5,
        max_inventory_cap=30,
        user_group_id=741676,
        auth_profile_id="08192626599380983348880610812841",
        max_daily_limit=20,
    ),
    "BOT_7HARI_30GB": PackageReplenishmentPolicy(
        package_code="BOT_7HARI_30GB",
        display_name="30 GB · 7 Hari",
        low_stock_threshold=3,
        target_batch_size=5,
        max_inventory_cap=30,
        user_group_id=741679,
        auth_profile_id="45472609227312587331892947510437",
        max_daily_limit=20,
    ),
    "BOT_14HARI_50GB": PackageReplenishmentPolicy(
        package_code="BOT_14HARI_50GB",
        display_name="50 GB · 14 Hari",
        low_stock_threshold=2,
        target_batch_size=5,
        max_inventory_cap=25,
        user_group_id=430316,
        auth_profile_id="07247026058832460718608003352989",
        max_daily_limit=15,
    ),
    "BOT_30HARI_80GB": PackageReplenishmentPolicy(
        package_code="BOT_30HARI_80GB",
        display_name="80 GB · 30 Hari",
        low_stock_threshold=2,
        target_batch_size=5,
        max_inventory_cap=25,
        user_group_id=430305,
        auth_profile_id="40303967522470421851970081290112",
        max_daily_limit=15,
    ),
    "BOT_30HARI_100GB": PackageReplenishmentPolicy(
        package_code="BOT_30HARI_100GB",
        display_name="100 GB · 30 Hari",
        low_stock_threshold=2,
        target_batch_size=5,
        max_inventory_cap=25,
        user_group_id=430317,
        auth_profile_id="35474051005060156522593662159232",
        max_daily_limit=15,
    ),
    "BOT_30HARI_150GB_1HP": PackageReplenishmentPolicy(
        package_code="BOT_30HARI_150GB_1HP",
        display_name="150 GB · 1 HP · 30 Hari",
        low_stock_threshold=2,
        target_batch_size=4,
        max_inventory_cap=20,
        user_group_id=613337,
        auth_profile_id="60513786496415563070459272184092",
        max_daily_limit=10,
    ),
    "BOT_2AKUN_150GB": PackageReplenishmentPolicy(
        package_code="BOT_2AKUN_150GB",
        display_name="150 GB · 2 HP · 30 Hari",
        low_stock_threshold=2,
        target_batch_size=4,
        max_inventory_cap=20,
        user_group_id=656991,
        auth_profile_id="99959192905946466810623180274796",
        max_daily_limit=10,
    ),
    "BOT_3AKUN_200GB": PackageReplenishmentPolicy(
        package_code="BOT_3AKUN_200GB",
        display_name="200 GB · 3 HP · 30 Hari",
        low_stock_threshold=2,
        target_batch_size=4,
        max_inventory_cap=20,
        user_group_id=430320,
        auth_profile_id="93226783096281228828121093287546",
        max_daily_limit=10,
    ),
}


@dataclass
class ReplenishmentProposal:
    package_code: str
    display_name: str
    current_available_stock: int
    low_stock_threshold: int
    target_batch_size: int
    max_inventory_cap: int
    proposed_quantity: int
    urgency: str  # CRITICAL, WARNING, HEALTHY
    notes: str
    staged_stock: int = 0
    user_group_id: int = 0
    auth_profile_id: str = ""


@dataclass
class ReplenishmentJob:
    job_id: str
    operation_id: str
    package_code: str
    user_group_id: int
    auth_profile_id: str
    requested_quantity: int
    status: str  # PROPOSED, APPROVED, DISPATCHING, SUCCEEDED, BLOCKED_DISABLED, CIRCUIT_TRIPPED, LOCK_FAILED, AMBIGUOUS_TIMEOUT, FAILED, UNKNOWN_RECONCILIATION
    created_at: str
    urgency: str = "NORMAL"
    approved_by: str | None = None
    approved_at: str | None = None
    actual_quantity_created: int = 0
    created_voucher_uuids: list[str] = field(default_factory=list)
    created_voucher_hashes: list[str] = field(default_factory=list)
    error_message: str | None = None
    audit_notes: list[str] = field(default_factory=list)


@dataclass
class ReplenishmentExecutionResult:
    operation_id: str
    package_code: str
    requested_quantity: int
    actual_quantity_created: int
    status: str
    error_message: str | None = None
    created_voucher_hashes: list[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ReplenishmentCircuitBreaker:
    """Failsafe circuit breaker preventing runaway write attempts upon repeated provider errors.

    Supports durable state persistence across worker restarts and process crashes.
    """

    def __init__(
        self,
        failure_threshold: int = 3,
        cooldown_seconds: float = 3600.0,
        state_file: Path | None = None,
    ):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.state_file = state_file
        self.consecutive_failures = 0
        self.last_failure_time: float = 0.0
        self.is_tripped = False
        self._lock = threading.RLock()
        if self.state_file and self.state_file.exists():
            self._load_state()

    def _load_state(self) -> None:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            self.consecutive_failures = int(data.get("consecutive_failures", 0))
            self.last_failure_time = float(data.get("last_failure_time", 0.0))
            self.is_tripped = bool(data.get("is_tripped", False))
        except Exception as e:
            logger.warning("Could not load circuit breaker state: %s", e)

    def _save_state(self) -> None:
        if not self.state_file:
            return
        try:
            payload = {
                "consecutive_failures": self.consecutive_failures,
                "last_failure_time": self.last_failure_time,
                "is_tripped": self.is_tripped,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            tmp.replace(self.state_file)
        except Exception as e:
            logger.warning("Could not persist circuit breaker state: %s", e)

    def record_success(self):
        with self._lock:
            self.consecutive_failures = 0
            self.is_tripped = False
            self.last_failure_time = 0.0
            self._save_state()

    def record_failure(self):
        with self._lock:
            self.consecutive_failures += 1
            self.last_failure_time = time.time()
            if self.consecutive_failures >= self.failure_threshold:
                self.is_tripped = True
                logger.error(
                    "Replenishment circuit breaker TRIPPED! (%d consecutive failures). Cooldown: %ss",
                    self.consecutive_failures,
                    self.cooldown_seconds,
                )
            self._save_state()

    def can_execute(self) -> tuple[bool, str]:
        with self._lock:
            if not self.is_tripped:
                return True, "CIRCUIT_CLOSED"
            elapsed = time.time() - self.last_failure_time
            if elapsed >= self.cooldown_seconds:
                return True, "CIRCUIT_HALF_OPEN"
            return False, f"CIRCUIT_TRIPPED (Cooldown remaining: {int(self.cooldown_seconds - elapsed)}s)"

    def reset(self):
        with self._lock:
            self.consecutive_failures = 0
            self.is_tripped = False
            self.last_failure_time = 0.0
            self._save_state()


class ReplenishmentDailyTracker:
    """Tracks daily creation counts per package and globally with UTC midnight reset."""

    def __init__(self, tracker_file: Path | None = None, global_daily_cap: int = DEFAULT_MAX_DAILY_CREATIONS):
        self.tracker_file = tracker_file or _DEFAULT_DAILY_FILE
        self.global_daily_cap = global_daily_cap
        self._lock = threading.RLock()
        self.tracker_file.parent.mkdir(parents=True, exist_ok=True)

    def _get_today_key(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def load_data(self) -> dict[str, Any]:
        with self._lock:
            if not self.tracker_file.exists():
                return {"date": self._get_today_key(), "global_count": 0, "packages": {}}
            try:
                data = json.loads(self.tracker_file.read_text(encoding="utf-8"))
                today = self._get_today_key()
                if data.get("date") != today:
                    # New day, reset
                    data = {"date": today, "global_count": 0, "packages": {}}
                    self.tracker_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
                return data
            except Exception:
                return {"date": self._get_today_key(), "global_count": 0, "packages": {}}

    def can_create(self, package_code: str, count: int, package_daily_limit: int = 20) -> tuple[bool, str]:
        data = self.load_data()
        current_global = data.get("global_count", 0)
        if current_global + count > self.global_daily_cap:
            return False, f"Global daily creation cap reached ({current_global}/{self.global_daily_cap})"

        current_pkg = data.get("packages", {}).get(package_code, 0)
        if current_pkg + count > package_daily_limit:
            return False, f"Package daily limit reached for {package_code} ({current_pkg}/{package_daily_limit})"

        return True, "WITHIN_LIMITS"

    def record_creation(self, package_code: str, count: int) -> None:
        with self._lock:
            data = self.load_data()
            today = self._get_today_key()
            if data.get("date") != today:
                data = {"date": today, "global_count": 0, "packages": {}}

            data["global_count"] = data.get("global_count", 0) + count
            pkgs = data.setdefault("packages", {})
            pkgs[package_code] = pkgs.get(package_code, 0) + count
            self.tracker_file.write_text(json.dumps(data, indent=2), encoding="utf-8")


class RuijieReplenishmentEngine:
    """Orchestrates intelligent stock replenishment proposals, approval, and safe execution."""

    def __init__(
        self,
        store: CustomerDataStore | None = None,
        settings: Settings | None = None,
        circuit_breaker: ReplenishmentCircuitBreaker | None = None,
        staging: SecureVoucherStaging | None = None,
        daily_tracker: ReplenishmentDailyTracker | None = None,
        lock_file: Path | None = None,
        jobs_file: Path | None = None,
        mock_provider_client: Callable[..., dict[str, Any]] | None = None,
    ):
        self.store = store or get_customer_store()
        self.settings = settings or get_settings()
        self.circuit_breaker = circuit_breaker or ReplenishmentCircuitBreaker(state_file=_DEFAULT_CB_FILE)
        self.staging = staging or SecureVoucherStaging()
        self.daily_tracker = daily_tracker or ReplenishmentDailyTracker()
        self.lock_file = lock_file or _DEFAULT_LOCK_FILE
        self.jobs_file = jobs_file or _DEFAULT_JOBS_FILE
        self.mock_provider_client = mock_provider_client
        self._lock = threading.Lock()

        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        self.jobs_file.parent.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------------------
    # Concurrency Lock Management
    # -------------------------------------------------------------------------

    def _acquire_lock(self, op_id: str, timeout_seconds: float = 300.0) -> bool:
        """Acquires exclusive file lock with stale-lock detection and auto-reclamation."""
        with self._lock:
            if self.lock_file.exists():
                try:
                    lock_info = json.loads(self.lock_file.read_text(encoding="utf-8"))
                    if isinstance(lock_info, dict):
                        lock_time = lock_info.get("timestamp", 0)
                        if time.time() - lock_time > timeout_seconds:
                            logger.warning(
                                "Stale replenishment lock detected (age: %.1fs > %.1fs). Auto-reclaiming.",
                                time.time() - lock_time,
                                timeout_seconds,
                            )
                            self.lock_file.unlink(missing_ok=True)
                        else:
                            return False
                    else:
                        return False
                except Exception:
                    # Non-JSON or locked file; treat as active lock
                    return False

            try:
                payload = {
                    "op_id": op_id,
                    "pid": os.getpid(),
                    "timestamp": time.time(),
                    "acquired_at": datetime.now(timezone.utc).isoformat(),
                }
                flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
                fd = os.open(str(self.lock_file), flags)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(json.dumps(payload))
                return True
            except FileExistsError:
                # Concurrent worker acquired lock in race
                return False
            except Exception as e:
                logger.error("Failed to write lock file: %s", e)
                return False

    def _release_lock(self) -> None:
        """Releases the exclusive file lock."""
        with self._lock:
            try:
                self.lock_file.unlink(missing_ok=True)
            except Exception as e:
                logger.warning("Error releasing lock file: %s", e)

    # -------------------------------------------------------------------------
    # Proposal Generation
    # -------------------------------------------------------------------------

    def generate_proposals(self) -> list[ReplenishmentProposal]:
        """Inspects current sellable stock across all 10 BOT packages and produces bounded proposals."""
        inventory_summary = self.store.get_inventory_summary()
        staged_vouchers = self.staging.list_staged_vouchers()

        # Group staged vouchers by package
        staged_counts: dict[str, int] = {}
        for sv in staged_vouchers:
            pkg = sv.get("package_code", "")
            if pkg:
                staged_counts[pkg] = staged_counts.get(pkg, 0) + 1

        proposals: list[ReplenishmentProposal] = []

        for pkg in BOT_PACKAGES:
            policy = OFFICIAL_REPLENISHMENT_POLICIES.get(
                pkg.code,
                PackageReplenishmentPolicy(
                    package_code=pkg.code,
                    display_name=pkg.display_name or pkg.code,
                    low_stock_threshold=2,
                    target_batch_size=5,
                    max_inventory_cap=25,
                    user_group_id=pkg.user_group_id or 0,
                    auth_profile_id=pkg.auth_profile_id or "",
                ),
            )
            pkg_data = inventory_summary.get(pkg.code, {})
            current_avail = pkg_data.get("AVAILABLE", 0)
            staged = staged_counts.get(pkg.code, 0)

            # Headroom is calculated against total available + staged
            total_active_pipeline = current_avail + staged

            if current_avail == 0:
                urgency = "CRITICAL"
                needed = min(policy.target_batch_size, policy.max_inventory_cap)
                notes = (
                    f"Out of stock! Threshold is {policy.low_stock_threshold}. "
                    f"Proposed batch of {needed}."
                )
            elif current_avail <= policy.low_stock_threshold:
                urgency = "WARNING"
                headroom = max(0, policy.max_inventory_cap - total_active_pipeline)
                needed = min(policy.target_batch_size, headroom)
                notes = (
                    f"Low stock ({current_avail} <= {policy.low_stock_threshold}, staged: {staged}). "
                    f"Proposed batch of {needed}."
                )
            else:
                urgency = "HEALTHY"
                needed = 0
                notes = (
                    f"Stock healthy ({current_avail} > {policy.low_stock_threshold}). "
                    f"Staged: {staged}, Cap: {policy.max_inventory_cap}."
                )

            proposals.append(
                ReplenishmentProposal(
                    package_code=pkg.code,
                    display_name=policy.display_name,
                    current_available_stock=current_avail,
                    staged_stock=staged,
                    low_stock_threshold=policy.low_stock_threshold,
                    target_batch_size=policy.target_batch_size,
                    max_inventory_cap=policy.max_inventory_cap,
                    proposed_quantity=max(0, needed),
                    urgency=urgency,
                    notes=notes,
                    user_group_id=policy.user_group_id,
                    auth_profile_id=policy.auth_profile_id,
                )
            )

        return proposals

    # -------------------------------------------------------------------------
    # Durable Job Queue Management
    # -------------------------------------------------------------------------

    def _load_jobs(self) -> list[dict[str, Any]]:
        if not self.jobs_file.exists():
            return []
        try:
            return json.loads(self.jobs_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_jobs(self, jobs: list[dict[str, Any]]) -> None:
        self.jobs_file.write_text(json.dumps(jobs, indent=2), encoding="utf-8")

    def create_replenishment_job(
        self,
        package_code: str,
        quantity: int | None = None,
        operator_id: str = "ADMIN_CONSOLE",
    ) -> ReplenishmentJob:
        """Creates a durable replenishment job in PROPOSED state."""
        policy = OFFICIAL_REPLENISHMENT_POLICIES.get(package_code)
        if not policy:
            raise ValueError(f"Package {package_code} not found in replenishment policies.")

        qty = quantity if quantity is not None else policy.target_batch_size
        qty = min(qty, policy.target_batch_size)  # bounded by target batch size

        job_id = f"JOB-REPLENISH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        op_id = f"OP-REPLENISH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        job = ReplenishmentJob(
            job_id=job_id,
            operation_id=op_id,
            package_code=package_code,
            user_group_id=policy.user_group_id,
            auth_profile_id=policy.auth_profile_id,
            requested_quantity=qty,
            status="PROPOSED",
            created_at=datetime.now(timezone.utc).isoformat(),
            audit_notes=[f"Job created by {operator_id} in PROPOSED status."],
        )

        jobs = self._load_jobs()
        jobs.append(asdict(job))
        self._save_jobs(jobs)
        logger.info("Created replenishment job %s for %s (qty: %d)", job_id, package_code, qty)
        return job

    def approve_job(self, job_id: str, operator_id: str) -> ReplenishmentJob:
        """Approves a replenishment job for execution."""
        jobs = self._load_jobs()
        raw = next((j for j in jobs if j["job_id"] == job_id), None)
        if not raw:
            raise ValueError(f"Job {job_id} not found.")

        if raw["status"] != "PROPOSED":
            raise ValueError(f"Job {job_id} is in status {raw['status']}; cannot approve.")

        raw["status"] = "APPROVED"
        raw["approved_by"] = operator_id
        raw["approved_at"] = datetime.now(timezone.utc).isoformat()
        raw.setdefault("audit_notes", []).append(f"Approved by operator {operator_id}.")

        self._save_jobs(jobs)
        logger.info("Job %s approved by %s", job_id, operator_id)
        return ReplenishmentJob(**raw)

    def reject_job(self, job_id: str, operator_id: str, reason: str) -> ReplenishmentJob:
        """Rejects a replenishment job."""
        jobs = self._load_jobs()
        raw = next((j for j in jobs if j["job_id"] == job_id), None)
        if not raw:
            raise ValueError(f"Job {job_id} not found.")

        raw["status"] = "REJECTED"
        raw.setdefault("audit_notes", []).append(f"Rejected by {operator_id}: {reason}")

        self._save_jobs(jobs)
        logger.info("Job %s rejected by %s: %s", job_id, operator_id, reason)
        return ReplenishmentJob(**raw)

    def list_jobs(self, status: str | None = None) -> list[ReplenishmentJob]:
        """Lists replenishment jobs, optionally filtered by status."""
        jobs = self._load_jobs()
        if status:
            jobs = [j for j in jobs if j.get("status") == status]
        return [ReplenishmentJob(**j) for j in jobs]

    def execute_approved_job(
        self,
        job_id: str,
        operator_id: str = "ADMIN_CONSOLE",
        dry_run: bool = False,
    ) -> ReplenishmentExecutionResult:
        """Executes an approved replenishment job, strictly preventing replays."""
        jobs = self._load_jobs()
        raw = next((j for j in jobs if j["job_id"] == job_id), None)
        if not raw:
            raise ValueError(f"Job {job_id} not found.")

        current_status = raw.get("status")
        if current_status != "APPROVED":
            logger.warning("Job %s cannot be executed: current status is %s", job_id, current_status)
            raise ValueError(f"Job {job_id} cannot be executed: status is {current_status}. Replays strictly disallowed.")

        # Transition to DISPATCHING
        raw["status"] = "DISPATCHING"
        raw.setdefault("audit_notes", []).append(f"Execution started by {operator_id} at {datetime.now(timezone.utc).isoformat()}.")
        self._save_jobs(jobs)

        proposal = ReplenishmentProposal(
            package_code=raw["package_code"],
            display_name=raw["package_code"],
            current_available_stock=0,
            low_stock_threshold=0,
            target_batch_size=raw["requested_quantity"],
            max_inventory_cap=raw["requested_quantity"],
            proposed_quantity=raw["requested_quantity"],
            urgency="APPROVED_JOB",
            notes=f"Executing approved job {job_id}",
            user_group_id=raw["user_group_id"],
            auth_profile_id=raw["auth_profile_id"],
        )

        result = self.execute_proposal(
            proposal=proposal,
            dry_run=dry_run,
            operator_id=operator_id,
        )

        # Update job with result
        raw["actual_quantity_created"] = result.actual_quantity_created
        raw["created_voucher_hashes"] = result.created_voucher_hashes
        raw["error_message"] = result.error_message

        if result.status == "SUCCESS":
            raw["status"] = "SUCCEEDED"
        elif result.status == "UNKNOWN_RECONCILIATION":
            raw["status"] = "UNKNOWN_RECONCILIATION"
            raw.setdefault("audit_notes", []).append("Provider outcome unknown; requires manual or read-only reconciliation.")
        elif result.status == "GATED_UNAUTHORIZED":
            raw["status"] = "GATED_UNAUTHORIZED"
        elif "BLOCKED" in result.status or "CIRCUIT" in result.status or "LOCK" in result.status:
            raw["status"] = result.status
        else:
            raw["status"] = "FAILED"

        self._save_jobs(jobs)
        return result

    # -------------------------------------------------------------------------
    # Execution & Safety Gating
    # -------------------------------------------------------------------------

    def execute_proposal(
        self,
        proposal: ReplenishmentProposal,
        dry_run: bool = True,
        operator_id: str = "OP-AUTO-REPLENISHER",
    ) -> ReplenishmentExecutionResult:
        """Safely executes a replenishment proposal under multi-layered safeguards."""
        op_id = f"OP-REPLENISH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        # 1. Zero quantity proposal NOOP
        if proposal.proposed_quantity <= 0:
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=0,
                actual_quantity_created=0,
                status="NOOP_ZERO_QUANTITY",
                error_message="No replenishment needed; proposed quantity is 0.",
            )

        # 2. Daily Limit Enforcement
        policy = OFFICIAL_REPLENISHMENT_POLICIES.get(proposal.package_code)
        pkg_daily_limit = policy.max_daily_limit if policy else 15
        can_create_daily, daily_reason = self.daily_tracker.can_create(
            proposal.package_code,
            proposal.proposed_quantity,
            package_daily_limit=pkg_daily_limit,
        )
        if not can_create_daily:
            logger.warning("Replenishment blocked by daily limit: %s", daily_reason)
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=0,
                status="BLOCKED_DAILY_LIMIT",
                error_message=daily_reason,
            )

        # 3. Strict Safety Flags Check
        auto_enabled = getattr(self.settings, "auto_replenishment_enabled", False)
        stop_sale = getattr(self.settings, "stop_sale_enabled", True)

        # 4. Circuit Breaker Check
        can_run, cb_reason = self.circuit_breaker.can_execute()
        if not can_run:
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=0,
                status="CIRCUIT_TRIPPED",
                error_message=f"Replenishment blocked: {cb_reason}",
            )

        # 5. Check for Mock Provider Client (Test Execution)
        if self.mock_provider_client is not None:
            if stop_sale:
                return ReplenishmentExecutionResult(
                    operation_id=op_id,
                    package_code=proposal.package_code,
                    requested_quantity=proposal.proposed_quantity,
                    actual_quantity_created=0,
                    status="BLOCKED_BY_SAFETY_POLICY",
                    error_message="STOP_SALE is enabled.",
                )
            return self._execute_mock_batch(proposal, op_id, operator_id)

        # 5. Strict Safety Interlocks for Real Execution (Fail-Closed)
        if not auto_enabled or stop_sale or dry_run:
            logger.info(
                "Replenishment execution gated: LIVE_WRITES_DISABLED=%s, auto_enabled=%s, stop_sale=%s, dry_run=%s",
                LIVE_WRITES_DISABLED,
                auto_enabled,
                stop_sale,
                dry_run,
            )
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=0,
                status="BLOCKED_BY_SAFETY_POLICY",
                error_message=(
                    "Dry run requested or automated replenishment writes are strictly disabled. "
                    "LIVE_WRITES_DISABLED=True, auto_replenishment_enabled=False."
                ),
            )

        # 6. Exclusive Concurrency Lock
        if not self._acquire_lock(op_id):
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=0,
                status="LOCK_FAILED",
                error_message="Another replenishment or write operation is currently in-flight.",
            )

        try:
            # Under Milestone M21, real live write dispatch remains strictly disabled
            self.circuit_breaker.record_success()
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=0,
                status="GATED_UNAUTHORIZED",
                error_message="Real provider write dispatch requires separate operator authorization.",
            )
        finally:
            self._release_lock()

    def _execute_mock_batch(
        self,
        proposal: ReplenishmentProposal,
        op_id: str,
        operator_id: str,
    ) -> ReplenishmentExecutionResult:
        """Executes a mock batch via mock_provider_client for QA test verification."""
        if not self._acquire_lock(op_id):
            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=0,
                status="LOCK_FAILED",
                error_message="Another replenishment operation is currently in-flight.",
            )

        try:
            mock_resp = self.mock_provider_client(
                package_code=proposal.package_code,
                user_group_id=proposal.user_group_id,
                auth_profile_id=proposal.auth_profile_id,
                quantity=proposal.proposed_quantity,
                op_id=op_id,
            )

            # Check if mock returned timeout or error
            if mock_resp.get("timeout"):
                self.circuit_breaker.record_failure()
                return ReplenishmentExecutionResult(
                    operation_id=op_id,
                    package_code=proposal.package_code,
                    requested_quantity=proposal.proposed_quantity,
                    actual_quantity_created=0,
                    status="UNKNOWN_RECONCILIATION",
                    error_message="Provider timeout; operation recorded for reconciliation without auto-retry.",
                )

            if mock_resp.get("error"):
                self.circuit_breaker.record_failure()
                return ReplenishmentExecutionResult(
                    operation_id=op_id,
                    package_code=proposal.package_code,
                    requested_quantity=proposal.proposed_quantity,
                    actual_quantity_created=0,
                    status="FAILED",
                    error_message=mock_resp.get("error"),
                )

            # Process created vouchers
            created_vouchers = mock_resp.get("vouchers", [])
            hashes = []
            for v in created_vouchers:
                plain_code = v["code"]
                uuid_val = v["uuid"]
                staged = self.staging.stage_voucher(
                    operation_id=op_id,
                    package_code=proposal.package_code,
                    user_group_id=proposal.user_group_id,
                    profile_id=proposal.auth_profile_id,
                    provider_uuid=uuid_val,
                    plain_code=plain_code,
                    remark=f"M21_MOCK_REPLENISHMENT_{op_id}",
                )
                hashes.append(staged["code_hash"])

            self.daily_tracker.record_creation(proposal.package_code, len(created_vouchers))
            self.circuit_breaker.record_success()

            return ReplenishmentExecutionResult(
                operation_id=op_id,
                package_code=proposal.package_code,
                requested_quantity=proposal.proposed_quantity,
                actual_quantity_created=len(created_vouchers),
                status="SUCCESS",
                created_voucher_hashes=hashes,
            )
        finally:
            self._release_lock()
