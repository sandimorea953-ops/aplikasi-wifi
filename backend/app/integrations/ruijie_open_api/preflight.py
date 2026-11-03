"""Offline rehearsal only. This module cannot construct a live transport or permit."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.domain.data_contracts import Pagination
from .client import RuijieApiError
from .network_readers import RuijieNetworkInventoryReader
from .read_only_client import NetworkFixtureTransport, RuijieReadOnlyHttpClient


class SmokeAuditEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    event_id: UUID = Field(default_factory=uuid4)
    at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    step: Literal['IDENTITY', 'GATEWAY', 'AP', 'SWITCH', 'CURRENT_CLIENTS']
    outcome: Literal['STARTED', 'PASS', 'BLOCKED']
    reason: Literal['OFFLINE_REHEARSAL', 'VALIDATED_MOCK', 'STOPPED_NO_LIVE']


class SmokeStep(BaseModel):
    model_config = ConfigDict(extra='forbid')
    step: Literal['IDENTITY', 'GATEWAY', 'AP', 'SWITCH', 'CURRENT_CLIENTS']
    status: Literal['PASS', 'BLOCKED']
    pagination: Pagination | None = None
    fetched_at: datetime | None = None
    observed_at: None = None
    association_status: Literal['ASSOCIATION_UNVERIFIED'] = 'ASSOCIATION_UNVERIFIED'
    device_online_status: Literal['UNKNOWN'] = 'UNKNOWN'


class SmokeReport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    run_id: UUID = Field(default_factory=uuid4)
    status: Literal['PASS', 'BLOCKED'] = 'PASS'
    source: Literal['MOCK'] = 'MOCK'
    live_authorized: Literal[False] = False
    live_verified: Literal[False] = False
    network_requests: Literal[0] = 0
    fake_http_attempts: int = 0
    steps: list[SmokeStep] = Field(default_factory=list)
    audit: list[SmokeAuditEvent] = Field(default_factory=list)


def run_mock_preflight(*, wire: httpx.MockTransport | None = None) -> SmokeReport:
    """One identity check, one page per device type, then one client page.

    Never reads environment/.env, accepts credentials, permits or a live client.
    Output contains only allowlisted audit metadata, never raw provider payloads.
    A PASS proves only an offline rehearsal; partial pagination stays partial.
    """
    if wire is not None and not isinstance(wire, httpx.MockTransport):
        raise RuijieApiError('MOCK_TRANSPORT_REQUIRED')
    fixture = NetworkFixtureTransport()
    delegate = wire or httpx.MockTransport(fixture.handle)
    report = SmokeReport()
    allowed_paths = {
        '/service/api/oauth20/client/access_token',
        '/service/api/org/account/info', '/service/api/group/single/tree',
        '/service/api/maint/devices', '/service/api/open/v1/dev/user/current-user',
    }

    def dispatch(request):
        if request.url.path not in allowed_paths or report.fake_http_attempts >= 12:
            raise RuijieApiError('PREFLIGHT_REQUEST_BUDGET')
        report.fake_http_attempts += 1
        return delegate.handle_request(request)

    # Construct without reading .env, including when the parent shell requests LIVE.
    config = Settings.model_construct(ruijie_open_api_transport_mode='MOCK',
        ruijie_open_api_readonly_enabled=False)
    client = RuijieReadOnlyHttpClient(config, wire=httpx.MockTransport(dispatch), sleeper=lambda _: None)
    reader = RuijieNetworkInventoryReader(client)
    try:
        actions = [('IDENTITY', client._ensure_scope),
            ('GATEWAY', lambda: reader.devices('Gateway', start=0, page_size=5)),
            ('AP', lambda: reader.devices('AP', start=0, page_size=5)),
            ('SWITCH', lambda: reader.devices('Switch', start=0, page_size=5)),
            ('CURRENT_CLIENTS', lambda: reader.clients(page_index=0, page_size=5))]
        for step, action in actions:
            report.audit.append(SmokeAuditEvent(step=step, outcome='STARTED', reason='OFFLINE_REHEARSAL'))
            try:
                snapshot = action()
                report.steps.append(SmokeStep(step=step, status='PASS',
                    pagination=snapshot.pagination if snapshot is not None else None,
                    fetched_at=snapshot.fetched_at if snapshot is not None else None))
                report.audit.append(SmokeAuditEvent(step=step, outcome='PASS', reason='VALIDATED_MOCK'))
            except Exception:
                # Do not serialize arbitrary provider exception text or kind.
                report.status = 'BLOCKED'
                report.steps.append(SmokeStep(step=step, status='BLOCKED'))
                report.audit.append(SmokeAuditEvent(step=step, outcome='BLOCKED', reason='STOPPED_NO_LIVE'))
                break
    finally:
        client.close()
    return report
