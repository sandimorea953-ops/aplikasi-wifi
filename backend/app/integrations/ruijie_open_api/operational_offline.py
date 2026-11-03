"""Offline PostgreSQL operations; contains no credential/token cache or issuer."""
import re
from uuid import UUID
from sqlalchemy import text
from .offline_gate import GateDenied
from .shared_offline import SCOPE


def verify_audit_integrity(engine):
    """Verify per-permit chains; legacy null hashes remain explicitly unverified."""
    try:
        with engine.connect() as c:
            rows = c.execute(text('''SELECT *, ruijie_offline_audit_digest(id,permit_id,timestamp,
                actor,action,outcome,scope,correlation_id,previous_hash) AS computed
                FROM ruijie_offline_security_audit ORDER BY id''')).mappings()
            tails = {}
            verified = legacy = 0
            for row in rows:
                if row['entry_hash'] is None and row['previous_hash'] is None:
                    legacy += 1
                    tails[row['permit_id']] = 'LEGACY'
                    continue
                if row['previous_hash'] != tails.get(row['permit_id'], '0'*64) or row['entry_hash'] != row['computed']:
                    raise GateDenied()
                tails[row['permit_id']] = row['entry_hash']
                verified += 1
            return {'verified_events': verified, 'legacy_unverified_events': legacy}
    except Exception:
        raise GateDenied() from None


def grant_test_executor(connection, config, schema, role):
    """Grant a pre-created transactional test role. Never creates cluster roles."""
    if (config.environment != 'test' or config.ruijie_open_api_transport_mode != 'MOCK'
            or not re.fullmatch(r'test_[0-9a-f]{32}', schema)
            or not re.fullmatch(r'test_ruijie_[0-9a-f]{32}', role)):
        raise GateDenied()
    from pathlib import Path
    recipe = Path(__file__).resolve().parents[3] / 'sql' / 'ruijie_offline_executor.sql'
    sql = '\n'.join(line for line in recipe.read_text(encoding='utf-8').splitlines() if not line.lstrip().startswith('--'))
    for statement in sql.split(';'):
        if statement.strip():
            connection.exec_driver_sql(statement.format(schema=schema, role=role))



class FencedMockRefresh:
    """Coordinates mock refresh generation only, never stores/returns a real token."""
    def __init__(self, coordinator):
        self.coordinator = coordinator

    def acquire(self, permit, owner, ttl_seconds=5):
        if type(owner) is not UUID or type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 30:
            raise GateDenied()
        try:
            with self.coordinator.engine.begin() as c:
                # Same global order: scope -> permit -> lease. No network while locked.
                scope = c.execute(text('SELECT * FROM ruijie_offline_scope_budget WHERE scope=:s FOR UPDATE'), {'s': SCOPE}).mappings().first()
                row, now = self.coordinator._permit(c, permit, permit.plan)
                if scope is None or scope['cooldown_until'] > now or not row['consumed']:
                    raise GateDenied()
                c.execute(text('''INSERT INTO ruijie_offline_refresh_lease(scope,lease_until,cache_until)
                    VALUES (:s,:n,:n) ON CONFLICT(scope) DO NOTHING'''), {'s': SCOPE, 'n': now})
                lease = c.execute(text('SELECT * FROM ruijie_offline_refresh_lease WHERE scope=:s FOR UPDATE'), {'s': SCOPE}).mappings().one()
                if lease['lease_until'] > now or lease['cache_until'] > now:
                    raise GateDenied()
                fence = c.scalar(text('''UPDATE ruijie_offline_refresh_lease SET owner=:o,fence=fence+1,
                    lease_until=clock_timestamp()+:t * interval '1 second' WHERE scope=:s RETURNING fence'''),
                    {'o': str(owner), 't': ttl_seconds, 's': SCOPE})
                # No new free-form audit action or sensitive token metadata.
                self.coordinator._audit(c, permit.permit_id, 'ATTEMPT', correlation=owner)
                return fence
        except Exception:
            raise GateDenied() from None

    def complete(self, permit, owner, fence):
        if type(owner) is not UUID or type(fence) is not int or fence < 1:
            raise GateDenied()
        try:
            with self.coordinator.engine.begin() as c:
                self.coordinator._permit(c, permit, permit.plan)
                generation = c.scalar(text('''UPDATE ruijie_offline_refresh_lease SET mock_generation=mock_generation+1,
                    owner=NULL,lease_until=clock_timestamp(),cache_until=clock_timestamp()+interval '60 seconds'
                    WHERE scope=:s AND owner=:o AND fence=:f AND lease_until>clock_timestamp()
                    RETURNING mock_generation'''), {'s': SCOPE, 'o': str(owner), 'f': fence})
                if generation is None:
                    raise GateDenied()
                self.coordinator._audit(c, permit.permit_id, 'ATTEMPT', correlation=owner)
                return generation
        except Exception:
            raise GateDenied() from None
