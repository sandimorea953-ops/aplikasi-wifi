"""Bounded single-host pilot, distinct from production and offline fixtures."""
import re
import time
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import nullcontext

import httpx
from .api_co_id import ApiCoIdAdapter, ProviderProblem
from .channel_registry import sender_lease


@dataclass(frozen=True)
class PilotApproval:
    """Explicit local operator action, never accepted from webhook/client input."""
    ingress: bool = False
    send: bool = False


def authorize_pilot(config, approval, *, send):
    if type(approval) is not PilotApproval or not approval.ingress or send and not approval.send:
        raise ProviderProblem('PILOT_CONFIGURATION_OR_APPROVAL_INCOMPLETE')
    validate_configuration(config, send=send)


def validate_configuration(config, *, send):
    """Offline syntax/scope preflight; grants no permission and makes no call."""
    try:
        if config.api_co_id_mode != 'PILOT' or config.environment not in ('development', 'test'):
            raise ValueError()
        if not config.api_co_id_approval_reference or not config.api_co_id_consent_reference:
            raise ValueError()
        expires = datetime.fromisoformat(config.api_co_id_expires_at.replace('Z', '+00:00'))
        now = datetime.now(timezone.utc)
        if expires.tzinfo is None or not 0 < (expires-now).total_seconds() <= 3600:
            raise ValueError()
        if not re.fullmatch(r'628[0-9]{7,12}', config.api_co_id_test_recipient.get_secret_value()):
            raise ValueError()
        if not re.fullmatch(r'628[0-9]{7,12}', config.api_co_id_sender_e164.get_secret_value()):
            raise ValueError()
        if not config.api_co_id_phone_number_id or not config.api_co_id_webhook_secret or not config.api_co_id_queue_key:
            raise ValueError()
        if send and not config.api_co_id_api_key:
            raise ValueError()
        if config.ruijie_mode != 'mock' or config.ruijie_production_enabled:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ProviderProblem('PILOT_CONFIGURATION_OR_APPROVAL_INCOMPLETE') from None


class PilotAdapter(ApiCoIdAdapter):
    def __init__(self, config, approval, transport=None):
        self.approval = approval
        super().__init__(config, transport)

    def authorize(self):
        authorize_pilot(self.config, self.approval, send=True)
        if self.config.environment == 'test':
            if type(self.transport) is not httpx.MockTransport:
                raise ProviderProblem('TEST_SOCKET_DENIED')
        elif self.transport is not None:
            raise ProviderProblem('FIXTURE_NOT_ALLOWED_IN_PILOT')

    def send(self, recipient, content):
        self.authorize()
        try:
            lease = (nullcontext() if self.config.environment == 'test' else
                     sender_lease(self.config.api_co_id_sender_e164.get_secret_value(), exclusive_host=True, provider='API_CO_ID'))
            with lease:
                return super().send(recipient, content)
        except (RuntimeError, OSError, sqlite3.Error):
            raise ProviderProblem('SENDER_COORDINATION_UNAVAILABLE') from None


def bounded_process(queue, adapter):
    """Persisted budget/cooldown/opt-out. No network inside SQLite transaction."""
    adapter.authorize()
    with queue.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS api_co_id_pilot_budget (id INTEGER PRIMARY KEY CHECK(id=1), attempts INTEGER NOT NULL, last_at REAL NOT NULL, stopped INTEGER NOT NULL)')
        db.execute('INSERT OR IGNORE INTO api_co_id_pilot_budget VALUES (1,0,0,0)')
        budget = db.execute('SELECT attempts,last_at,stopped FROM api_co_id_pilot_budget WHERE id=1').fetchone()
        if budget[2] or budget[0] >= 10 or time.time()-budget[1] < 5:
            return False
        if db.execute("SELECT 1 FROM api_co_id_queue WHERE status IN ('SENDING','UNKNOWN') LIMIT 1").fetchone():
            raise ProviderProblem('RECONCILE_AMBIGUOUS_SEND_FIRST')
        if not db.execute("SELECT 1 FROM api_co_id_queue WHERE status='QUEUED' LIMIT 1").fetchone():
            return False
        db.execute('UPDATE api_co_id_pilot_budget SET attempts=attempts+1,last_at=? WHERE id=1', (time.time(),))
    result = queue.process_one(adapter)
    with queue.connect() as db:
        if db.execute("SELECT 1 FROM api_co_id_queue WHERE status='STOPPED' LIMIT 1").fetchone():
            db.execute('UPDATE api_co_id_pilot_budget SET stopped=1 WHERE id=1')
    return result
