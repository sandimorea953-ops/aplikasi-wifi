"""
BiConnect AI Network Controller — API Endpoints
Authenticated admin endpoints for telemetry, AI congestion detection, safe policy states,
simulation runner, and hardened per-agent Local Probe telemetry ingestion.
"""

from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from threading import Lock
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ValidationError

from app.core.admin_auth import require_admin
from app.core.config import Settings, get_settings
from app.services.network_controller import (
    NetworkControllerManager,
    get_capability_matrix,
)
from app.services.network_controller.models import (
    LocalAgentReport,
    MetricSource,
    NetworkMetricPoint,
)

logger = logging.getLogger("biconnect.network_ai")

admin_router = APIRouter(prefix="/network-ai", dependencies=[Depends(require_admin)])
ingest_router = APIRouter(prefix="/network-ai", include_in_schema=False)

_MAX_TELEMETRY_BODY_BYTES = 32768
_NONCE_TTL_SECONDS = 600.0
_MAX_NONCES = 10000


class _AgentSecurityGuard:
    """Thread-safe bounded replay cache and per-agent sliding-window rate limiter."""

    def __init__(self):
        self._lock = Lock()
        self._nonces: dict[tuple[str, str], float] = {}
        self._rate_windows: dict[str, deque[float]] = {}

    def reset(self) -> None:
        with self._lock:
            self._nonces.clear()
            self._rate_windows.clear()

    def check_rate_limit(self, agent_id: str, limit_per_minute: int) -> bool:
        now = time.monotonic()
        with self._lock:
            dq = self._rate_windows.setdefault(agent_id, deque())
            while dq and now - dq[0] > 60.0:
                dq.popleft()
            if len(dq) >= limit_per_minute:
                return False
            dq.append(now)
            return True

    def check_and_record_nonce(self, agent_id: str, nonce: str) -> bool:
        now = time.monotonic()
        with self._lock:
            key = (agent_id, nonce)
            prev = self._nonces.get(key)
            if prev is not None and (now - prev) <= _NONCE_TTL_SECONDS:
                return False
            self._nonces[key] = now
            if len(self._nonces) > _MAX_NONCES:
                expired = [k for k, ts in self._nonces.items() if (now - ts) > _NONCE_TTL_SECONDS]
                for k in expired:
                    self._nonces.pop(k, None)
                while len(self._nonces) > _MAX_NONCES:
                    self._nonces.pop(next(iter(self._nonces)))
            return True


_agent_guard = _AgentSecurityGuard()


def reset_telemetry_ingest_security() -> None:
    """Clears replay cache and rate limiters for testing."""
    _agent_guard.reset()


def _get_runtime_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


async def _read_bounded_body(request: Request, max_bytes: int = _MAX_TELEMETRY_BODY_BYTES) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_bytes:
            raise HTTPException(status_code=413, detail="Telemetry payload exceeds 32KB size limit")
        body.extend(chunk)
    return bytes(body)


def _load_agent_tokens(settings: Settings) -> dict[str, str]:
    if not settings.local_agent_tokens_json:
        return {}
    try:
        parsed = json.loads(settings.local_agent_tokens_json.get_secret_value())
        if not isinstance(parsed, dict):
            return {}
        return {str(k): str(v) for k, v in parsed.items() if k and v}
    except Exception:
        return {}


class SimulateRequest(BaseModel):
    scenario_id: str
    confirmed: Literal[True] = True


class EmergencySwitchRequest(BaseModel):
    emergency_disabled: bool
    confirmed: Literal[True] = True


class RollbackRequest(BaseModel):
    confirmed: Literal[True] = True


@admin_router.get("/capabilities")
def get_capabilities():
    """Returns the capability matrix separating mock fixtures from undocumented or blocked operations."""
    items = get_capability_matrix()
    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "total": len(items),
        "items": [item.model_dump() for item in items],
    }


@admin_router.get("/telemetry")
def get_telemetry():
    """Returns the current network telemetry snapshot or marks UNAVAILABLE."""
    manager = NetworkControllerManager.get_instance()
    snapshot = manager.telemetry.get_snapshot()
    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "snapshot": snapshot.model_dump(),
    }


@admin_router.post("/telemetry/report")
def admin_ingest_local_agent_report(report: LocalAgentReport):
    """Admin-authenticated telemetry report ingestion endpoint."""
    return _record_agent_report(report)


@ingest_router.post("/telemetry/report")
async def ingest_local_agent_report(
    request: Request,
    settings: Settings = Depends(_get_runtime_settings),
):
    """
    Hardened ingestion endpoint for on-site Local Starlink Monitoring Agent.
    Enforces:
    - Bounded 32KB request payload
    - Explicit agent feature flag and non-empty credential registry
    - Per-agent HMAC-SHA256 signature (preferred) or per-agent Bearer token
    - Timestamp drift window (-60s to +300s)
    - Nonce replay protection (600s window)
    - Per-agent sliding-window rate limiting
    - Strict source authenticity separation (SIMULATED -> MetricSource.MOCK)
    """
    if not settings.local_agent_enabled:
        raise HTTPException(status_code=503, detail="Local telemetry ingestion is disabled")

    tokens = _load_agent_tokens(settings)
    if not tokens:
        raise HTTPException(status_code=503, detail="Local agent credentials are not configured")

    raw_body = await _read_bounded_body(request, _MAX_TELEMETRY_BODY_BYTES)

    try:
        report = LocalAgentReport.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid telemetry schema") from exc

    expected_secret = tokens.get(report.agent_id)
    if not expected_secret:
        raise HTTPException(status_code=401, detail="Unknown monitoring agent identity")

    # Credential check: HMAC signature or per-agent Bearer header
    headers = {k.lower(): v for k, v in request.headers.items()}
    sig_header = headers.get("x-agent-signature")
    ts_header = headers.get("x-agent-timestamp")
    nonce_header = headers.get("x-agent-nonce") or report.nonce
    auth_header = headers.get("authorization", "")

    authenticated = False
    if sig_header and ts_header and nonce_header:
        # Validate header timestamp freshness before HMAC check
        try:
            header_epoch = float(ts_header)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid X-Agent-Timestamp header") from None
        drift = time.time() - header_epoch
        if drift > 300.0 or drift < -60.0:
            raise HTTPException(status_code=422, detail="Telemetry signature timestamp outside allowed window")

        signed_payload = f"{report.agent_id}:{ts_header}:{nonce_header}:".encode("utf-8") + raw_body
        expected_sig = hmac.new(expected_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        authenticated = hmac.compare_digest(expected_sig.lower(), sig_header.strip().lower())
    elif auth_header.lower().startswith("bearer "):
        provided_bearer = auth_header[7:].strip()
        authenticated = hmac.compare_digest(provided_bearer, expected_secret)

    if not authenticated:
        logger.warning("Rejected unauthenticated telemetry report for agent_id=%s", report.agent_id)
        raise HTTPException(status_code=401, detail="Invalid agent credentials or signature")

    # Rate limit per authenticated agent_id (prevents unauthenticated DoS starvation)
    if not _agent_guard.check_rate_limit(report.agent_id, settings.local_agent_rate_limit_per_minute):
        raise HTTPException(
            status_code=429,
            detail="Telemetry agent rate limit exceeded",
            headers={"Retry-After": "60"},
        )

    # Timestamp drift check on observed_at
    now = datetime.now(timezone.utc)
    obs = report.observed_at if report.observed_at.tzinfo else report.observed_at.replace(tzinfo=timezone.utc)
    obs_age = (now - obs).total_seconds()
    if obs_age > 300.0 or obs_age < -60.0:
        raise HTTPException(status_code=422, detail="observed_at timestamp is stale or too far in the future")

    # Replay protection
    if not nonce_header or len(nonce_header) < 8:
        raise HTTPException(status_code=422, detail="Telemetry replay protection nonce required")
    if not _agent_guard.check_and_record_nonce(report.agent_id, nonce_header):
        raise HTTPException(status_code=409, detail="Telemetry replay detected (duplicate nonce)")

    return _record_agent_report(report)


def _record_agent_report(report: LocalAgentReport) -> dict:
    manager = NetworkControllerManager.get_instance()
    is_simulated = report.source_mode == "SIMULATED"
    source = MetricSource.MOCK if is_simulated else MetricSource.LOCAL_AGENT
    reporter_tag = f"SIMULATED:{report.agent_id}" if is_simulated else report.agent_id

    metric_point = NetworkMetricPoint(
        observed_at=report.observed_at,
        source=source,
        active_clients=report.active_clients,
        download_mbps=report.download_mbps,
        upload_mbps=report.upload_mbps,
        latency_ms=report.pop_ping_latency_ms,
        packet_loss_pct=report.packet_loss_pct,
        dishy_connected=report.dishy_reachable,
        gateway_connected=report.gateway_online,
        reported_by=reporter_tag,
    )
    manager.telemetry.record_metric_point(metric_point)
    snapshot = manager.telemetry.get_snapshot()

    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "source_classification": report.source_mode,
        "status": "INGESTED",
        "agent_id": report.agent_id,
        "freshness": snapshot.freshness.value,
        "observed_at": report.observed_at.isoformat(),
    }


@admin_router.get("/state")
def get_state():
    """Returns the comprehensive AI Network Controller operational state."""
    manager = NetworkControllerManager.get_instance()
    snapshot = manager.telemetry.get_snapshot()
    history = manager.telemetry.get_history()
    analysis = manager.detector.analyze(snapshot, history)
    ctrl_state = manager.policy.get_state()
    ctrl_state.active_congestion_level = analysis.level

    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "controller_state": ctrl_state.model_dump(),
        "telemetry_snapshot": snapshot.model_dump(),
        "congestion_analysis": analysis.model_dump(),
        "recommendations": [rec.model_dump() for rec in analysis.recommendations],
    }


@admin_router.get("/scenarios")
def get_scenarios():
    """Returns predefined simulation scenarios."""
    manager = NetworkControllerManager.get_instance()
    scenarios = manager.simulator.get_available_scenarios()
    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "items": [s.model_dump() for s in scenarios],
    }


@admin_router.get("/history")
def get_history():
    """Returns recent simulation decisions and policy adjustments."""
    manager = NetworkControllerManager.get_instance()
    simulations = manager.simulator.get_simulation_history()
    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "total_simulations": len(simulations),
        "simulations": [s.model_dump() for s in simulations],
        "rollback_available": manager.policy.get_state().rollback_available,
    }


@admin_router.post("/simulate")
def run_simulation(payload: SimulateRequest):
    """Executes a simulation scenario in DRY_RUN mode."""
    manager = NetworkControllerManager.get_instance()
    try:
        result = manager.simulator.run_simulation(payload.scenario_id)
        return {
            "mode": "MOCK",
            "source": "DATABASE",
            "result": result.model_dump(),
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@admin_router.post("/emergency-switch")
def toggle_emergency_switch(payload: EmergencySwitchRequest):
    """Toggles emergency disable switch to freeze all adjustments."""
    manager = NetworkControllerManager.get_instance()
    manager.policy.set_emergency_disabled(payload.emergency_disabled)
    state = manager.policy.get_state()
    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "emergency_disabled": state.emergency_disabled,
        "can_adjust": state.can_adjust,
        "message": "Emergency switch engaged; adjustments frozen." if state.emergency_disabled else "Emergency switch released.",
    }


@admin_router.post("/rollback")
def rollback_policy(payload: RollbackRequest):
    """Rolls back policy to previous snapshot."""
    manager = NetworkControllerManager.get_instance()
    success, msg, policies = manager.policy.rollback()
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "mode": "MOCK",
        "source": "DATABASE",
        "success": True,
        "message": msg,
        "active_policies": policies,
    }
