"""Test-environment authorization enforcement. Never issues a LIVE capability."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from typing import Literal
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .client import RuijieApiError
from .preflight import run_mock_preflight
from .read_only_client import NetworkFixtureTransport
from .read_only_policy import HOST, AUTH_PATH, operation_for


class GateDenied(RuijieApiError):
    def __init__(self):
        super().__init__('OFFLINE_GATE_DENIED')


class AuditUnavailable(RuijieApiError):
    def __init__(self):
        super().__init__('AUDIT_UNAVAILABLE')


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    event_id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    actor: Literal['fixture-admin', 'fixture-operator']
    action: Literal['ISSUE_TEST_ONLY', 'REVOKE', 'PLAN', 'TOKEN', 'DATA', 'FINISH']
    permit_id: UUID | None
    outcome: Literal['ALLOW', 'DENY', 'PASS', 'BLOCKED']
    tenant: Literal['fixture-tenant'] = 'fixture-tenant'
    network: Literal[8141116] = 8141116
    host: Literal['cloud-as.ruijienetworks.com'] = HOST
    correlation_id: UUID


_locks = {}
_locks_guard = threading.Lock()


class AppendOnlyAudit:
    """Local offline JSONL sink, hash chained and fsynced; no update/delete API.

    Cooperating threads share a path lock. Not a multi-process/WORM audit store.
    Caller must choose a private local path; never stores arbitrary payloads.
    """
    def __init__(self, path):
        self.path = Path(path).absolute()
        with _locks_guard:
            self.lock = _locks.setdefault(str(self.path), threading.RLock())

    @staticmethod
    def _digest(data):
        return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def _read(self):
        previous = '0' * 64
        records = []
        if self.path.is_symlink():
            raise AuditUnavailable()
        if self.path.exists():
            for line in self.path.read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                if set(row) != {'seq', 'previous', 'event', 'digest'}:
                    raise AuditUnavailable()
                AuditEvent.model_validate(row['event'])
                data = {k: row[k] for k in ('seq', 'previous', 'event')}
                if row['seq'] != len(records) + 1 or row['previous'] != previous or row['digest'] != self._digest(data):
                    raise AuditUnavailable()
                previous = row['digest']
                records.append(row)
        return records

    def read(self):
        try:
            with self.lock:
                return self._read()
        except Exception:
            raise AuditUnavailable() from None

    def append(self, event: AuditEvent):
        try:
            if type(event) is not AuditEvent:
                raise AuditUnavailable()
            with self.lock:
                rows = self._read()
                data = {'seq': len(rows) + 1, 'previous': rows[-1]['digest'] if rows else '0' * 64,
                    'event': event.model_dump(mode='json')}
                line = (json.dumps({**data, 'digest': self._digest(data)}, sort_keys=True) + '\n').encode()
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, 'O_NOFOLLOW', 0), 0o600)
                try:
                    if os.write(fd, line) != len(line):
                        raise AuditUnavailable()
                    os.fsync(fd)
                finally:
                    os.close(fd)
        except Exception:
            raise AuditUnavailable() from None


@dataclass(frozen=True)
class PlannedRead:
    method: str
    path: str
    params: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ReadPlan:
    operations: tuple[PlannedRead, ...]
    host: str = HOST
    tenant: str = 'fixture-tenant'
    network: int = 8141116
    max_requests: int = 12
    deadline_seconds: int = 120


def smoke_plan():
    return ReadPlan((
        PlannedRead('GET', '/service/api/org/account/info'),
        PlannedRead('GET', '/service/api/group/single/tree', (('depth', 'BUILDING'),)),
        *(PlannedRead('GET', '/service/api/maint/devices',
            (('group_id', '8141116'), ('common_type', kind), ('page', '0'), ('per_page', '5')))
            for kind in ('Gateway', 'AP', 'Switch')),
        PlannedRead('GET', '/service/api/open/v1/dev/user/current-user',
            (('group_id', '8141116'), ('page_index', '0'), ('page_size', '5'))),
    ))


@dataclass(frozen=True)
class FakePermit:
    """Incompatible with LiveReadOnlyAuthorization; fixture identity only."""
    permit_id: UUID
    approver: str
    actor: str
    issued_at: datetime
    expires_at: datetime
    plan: ReadPlan
    token_allowed: bool = True


class OfflineAuthority:
    """Explicit test-only fixture authority, not production identity verification."""
    def __init__(self, config, audit, *, clock=None):
        if config.environment != 'test' or config.ruijie_open_api_transport_mode != 'MOCK':
            raise GateDenied()
        self.audit = audit
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.lock = threading.RLock()
        self._permits = {}
        self._revoked = set()
        self._used = set()
        self._unhealthy = False

    def record(self, actor, action, permit_id, outcome, correlation):
        try:
            self.audit.append(AuditEvent(actor=actor, action=action, permit_id=permit_id,
                outcome=outcome, correlation_id=correlation))
        except Exception:
            self._unhealthy = True
            raise AuditUnavailable() from None

    def issue_fixture(self, plan=None, *, approver='fixture-admin', actor='fixture-operator'):
        # Fixed fixture registry verifies role membership; no arbitrary identity/role flags.
        if approver != 'fixture-admin' or actor != 'fixture-operator':
            raise GateDenied()
        now = self.clock()
        permit = FakePermit(uuid4(), approver, actor, now, now + timedelta(minutes=10), plan or smoke_plan())
        with self.lock:
            self.record(approver, 'ISSUE_TEST_ONLY', permit.permit_id, 'ALLOW', uuid4())
            self._permits[permit.permit_id] = permit
        return permit

    def revoke(self, permit):
        with self.lock:
            self._revoked.add(permit.permit_id)
            self.record('fixture-admin', 'REVOKE', permit.permit_id, 'DENY', uuid4())

    def validate(self, permit, plan):
        now = self.clock()
        if self._unhealthy or type(permit) is not FakePermit:
            raise GateDenied()
        if self._permits.get(permit.permit_id) != permit or permit.permit_id in self._revoked:
            raise GateDenied()
        if permit.issued_at.tzinfo is None or permit.expires_at.tzinfo is None or not permit.issued_at <= now < permit.expires_at:
            raise GateDenied()
        if not 0 < (permit.expires_at - permit.issued_at).total_seconds() <= 600 or not permit.token_allowed:
            raise GateDenied()
        if permit.plan != plan or permit.approver != 'fixture-admin' or permit.actor != 'fixture-operator':
            raise GateDenied()
        if plan.host != HOST or plan.tenant != 'fixture-tenant' or plan.network != 8141116:
            raise GateDenied()
        if type(plan.max_requests) is not int or not 7 <= plan.max_requests <= 12:
            raise GateDenied()
        if type(plan.deadline_seconds) is not int or not 0 < plan.deadline_seconds <= 120:
            raise GateDenied()
        # Minimal fixed smoke scope. No wildcard, account/history/voucher operations.
        if plan.operations != smoke_plan().operations:
            raise GateDenied()
        for entry in plan.operations:
            operation_for(httpx.Request(entry.method, 'https://' + plan.host + entry.path,
                params=entry.params), plan.network)


def execute_offline_gate(config, authority, permit, plan, *, wire=None, monotonic=time.monotonic, shared=None, identity=None):
    """Authorize the complete immutable plan before creating a token manager."""
    correlation = uuid4()
    if config.environment != 'test' or config.ruijie_open_api_transport_mode != 'MOCK':
        raise GateDenied()
    if wire is not None and type(wire) is not httpx.MockTransport:
        raise GateDenied()
    with authority.lock:
        try:
            authority.validate(permit, plan)
            if permit.permit_id in authority._used:
                raise GateDenied()
            if identity is not None:
                identity.consume(plan, correlation)
            if shared is not None:
                shared.consume(permit, plan, correlation)
            authority.record(permit.actor, 'PLAN', permit.permit_id, 'ALLOW', correlation)
            authority._used.add(permit.permit_id)
        except Exception:
            authority.record('fixture-operator', 'PLAN', permit.permit_id if type(permit) is FakePermit else None,
                'DENY', correlation)
            raise GateDenied() from None
    fixture = NetworkFixtureTransport()
    delegate = wire or httpx.MockTransport(fixture.handle)
    used = 0
    started = monotonic()
    allowed = {(p.method, p.path, tuple(sorted(p.params))) for p in plan.operations}

    def dispatch(request):
        nonlocal used
        with authority.lock:
            try:
                authority.validate(permit, plan)
                if identity is not None:
                    identity.check(plan)
                if used >= plan.max_requests or monotonic() - started >= plan.deadline_seconds:
                    raise GateDenied()
                token = request.url.path == AUTH_PATH
                operation_for(request, plan.network, authentication=token)
                params = tuple(sorted((k, v) for k, v in request.url.params.multi_items() if k != 'access_token'))
                if not token and (request.method, request.url.path, params) not in allowed:
                    raise GateDenied()
                if shared is not None:
                    shared.attempt(permit, plan, correlation)
                authority.record(permit.actor, 'TOKEN' if token else 'DATA', permit.permit_id, 'ALLOW', correlation)
                used += 1
            except Exception:
                authority.record(permit.actor, 'PLAN', permit.permit_id, 'DENY', correlation)
                raise GateDenied() from None
        response = delegate.handle_request(request)
        try:
            if shared is not None and response.status_code == 429:
                from .http_transport import retry_after
                import math
                delay = retry_after(response.headers.get('Retry-After'), datetime.now(timezone.utc))
                # Unknown/excessive vendor delay is uncertain: revoke this mock run.
                if delay is None or delay > 3600:
                    shared.revoke(permit)
                else:
                    shared.cooldown(permit, max(1, math.ceil(delay)))
        except Exception:
            response.close()
            raise
        return response

    report = run_mock_preflight(wire=httpx.MockTransport(dispatch))
    with authority.lock:
        try:
            authority.validate(permit, plan)
            if identity is not None:
                identity.check(plan)
            if monotonic() - started >= plan.deadline_seconds:
                raise GateDenied()
        except Exception:
            report.status = 'BLOCKED'
    authority.record(permit.actor, 'FINISH', permit.permit_id, report.status, correlation)
    return report
