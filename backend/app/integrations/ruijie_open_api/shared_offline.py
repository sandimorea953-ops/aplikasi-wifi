"""PostgreSQL coordination for fake permits only; no LIVE issuer or transport."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import uuid4

from sqlalchemy import text

from .offline_gate import GateDenied, FakePermit, smoke_plan

SCOPE = 'fixture-tenant:8141116'


def fingerprint(plan):
    return hashlib.sha256(json.dumps(asdict(plan), sort_keys=True).encode()).hexdigest()


class SharedOfflineCoordinator:
    def __init__(self, config, engine, *, quota_capacity=12, window_seconds=60):
        if config.environment != 'test' or config.ruijie_open_api_transport_mode != 'MOCK' or engine.dialect.name != 'postgresql':
            raise GateDenied()
        if type(quota_capacity) is not int or not 1 <= quota_capacity <= 120 or type(window_seconds) is not int or not 1 <= window_seconds <= 3600:
            raise GateDenied()
        self.engine = engine
        self.quota_capacity = quota_capacity
        self.window_seconds = window_seconds

    def _audit(self, connection, permit_id, action, *, correlation=None, actor='fixture-operator'):
        connection.execute(text('INSERT INTO ruijie_offline_security_audit (permit_id,actor,action,outcome,scope,correlation_id) VALUES (:p,:a,:x,\'ALLOW\',:s,:c)'),
            dict(p=str(permit_id), a=actor, x=action, s=SCOPE, c=str(correlation or uuid4())))

    def register_fixture(self, permit):
        if type(permit) is not FakePermit or permit.approver != 'fixture-admin' or permit.actor != 'fixture-operator' or permit.plan != smoke_plan():
            raise GateDenied()
        try:
            with self.engine.begin() as c:
                now = c.scalar(text('SELECT CURRENT_TIMESTAMP'))
                c.execute(text('INSERT INTO ruijie_offline_scope_budget (scope,window_end,cooldown_until,reserved,capacity,window_seconds) VALUES (:s,:w,:n,0,:q,:v) ON CONFLICT (scope) DO NOTHING'),
                    dict(s=SCOPE, w=now+timedelta(seconds=self.window_seconds), n=now, q=self.quota_capacity, v=self.window_seconds))
                c.execute(text('INSERT INTO ruijie_offline_permits (id,plan_hash,expires_at,max_requests,requestor,approver,executor) VALUES (:p,:h,:e,:m,\'fixture-requestor\',\'fixture-admin\',\'fixture-operator\')'),
                    dict(p=str(permit.permit_id), h=fingerprint(permit.plan), e=permit.expires_at, m=permit.plan.max_requests))
                self._audit(c, permit.permit_id, 'REGISTER', actor='fixture-admin')
        except Exception:
            raise GateDenied() from None

    def _permit(self, c, permit, plan):
        if type(permit) is not FakePermit or plan != smoke_plan() or not permit.token_allowed:
            raise GateDenied()
        row = c.execute(text('SELECT * FROM ruijie_offline_permits WHERE id=:p FOR UPDATE'), dict(p=str(permit.permit_id))).mappings().first()
        now = c.scalar(text('SELECT clock_timestamp()'))
        if row is None or row['revoked'] or row['expires_at'] <= now or row['plan_hash'] != fingerprint(plan):
            raise GateDenied()
        if row['approver'] != permit.approver or row['executor'] != permit.actor or not row['test_only']:
            raise GateDenied()
        return row, now

    def consume(self, permit, plan, correlation):
        try:
            from .operational_offline import verify_audit_integrity
            verify_audit_integrity(self.engine)
            with self.engine.begin() as c:
                # Fixed lock order: scope -> one permit. Revocation locks only a permit.
                scope = c.execute(text('SELECT * FROM ruijie_offline_scope_budget WHERE scope=:s FOR UPDATE'), dict(s=SCOPE)).mappings().first()
                row, now = self._permit(c, permit, plan)
                if scope is None or row['consumed'] or scope['cooldown_until'] > now:
                    raise GateDenied()
                reserved = 0 if scope['window_end'] <= now else scope['reserved']
                if reserved + plan.max_requests > scope['capacity']:
                    raise GateDenied()
                c.execute(text('UPDATE ruijie_offline_scope_budget SET reserved=:r,window_end=:w WHERE scope=:s'),
                    dict(r=reserved+plan.max_requests, w=now+timedelta(seconds=scope['window_seconds']) if scope['window_end'] <= now else scope['window_end'], s=SCOPE))
                c.execute(text('UPDATE ruijie_offline_permits SET consumed=true WHERE id=:p'), dict(p=str(permit.permit_id)))
                self._audit(c, permit.permit_id, 'CONSUME', correlation=correlation)
        except Exception:
            raise GateDenied() from None

    def attempt(self, permit, plan, correlation):
        try:
            with self.engine.begin() as c:
                scope = c.execute(text('SELECT * FROM ruijie_offline_scope_budget WHERE scope=:s FOR UPDATE'), dict(s=SCOPE)).mappings().first()
                row, now = self._permit(c, permit, plan)
                if scope is None or scope['cooldown_until'] > now or not row['consumed'] or row['attempts'] >= row['max_requests']:
                    raise GateDenied()
                c.execute(text('UPDATE ruijie_offline_permits SET attempts=attempts+1 WHERE id=:p'), dict(p=str(permit.permit_id)))
                self._audit(c, permit.permit_id, 'ATTEMPT', correlation=correlation)
        except Exception:
            raise GateDenied() from None

    def revoke(self, permit):
        try:
            with self.engine.begin() as c:
                c.execute(text('SELECT id FROM ruijie_offline_permits WHERE id=:p FOR UPDATE'), dict(p=str(permit.permit_id)))
                c.execute(text('UPDATE ruijie_offline_permits SET revoked=true WHERE id=:p'), dict(p=str(permit.permit_id)))
                self._audit(c, permit.permit_id, 'REVOKE', actor='fixture-admin')
        except Exception:
            raise GateDenied() from None

    def cooldown(self, permit, seconds):
        if type(seconds) is not int or not 0 <= seconds <= 3600:
            raise GateDenied()
        try:
            with self.engine.begin() as c:
                c.execute(text('UPDATE ruijie_offline_scope_budget SET cooldown_until=GREATEST(cooldown_until,clock_timestamp()+:n * interval \'1 second\') WHERE scope=:s'), dict(n=seconds, s=SCOPE))
                self._audit(c, permit.permit_id, 'COOLDOWN')
        except Exception:
            raise GateDenied() from None
