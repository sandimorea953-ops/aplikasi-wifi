"""Offline audit integrity and fenced refresh coordination; no real tokens."""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('ruijie_offline_scope_budget', sa.Column('window_seconds', sa.Integer, nullable=False, server_default='60'))
    # Nullable by design: never invent hashes for pre-existing historical events.
    op.add_column('ruijie_offline_security_audit', sa.Column('previous_hash', sa.String(64)))
    op.add_column('ruijie_offline_security_audit', sa.Column('entry_hash', sa.String(64)))
    op.create_table('ruijie_offline_refresh_lease',
        sa.Column('scope', sa.String(64), primary_key=True),
        sa.Column('owner', sa.String(36)),
        sa.Column('fence', sa.BigInteger, nullable=False, server_default='0'),
        sa.Column('lease_until', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cache_until', sa.DateTime(timezone=True), nullable=False),
        sa.Column('mock_generation', sa.Integer, nullable=False, server_default='0'),
        sa.CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_refresh_scope'),
        sa.CheckConstraint('fence >= 0 AND mock_generation >= 0', name='ck_ruijie_refresh_generation'))
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("""CREATE FUNCTION ruijie_offline_audit_digest(i integer,p text,t timestamptz,a text,x text,o text,s text,c text,h text)
        RETURNS text LANGUAGE sql IMMUTABLE AS $$
        SELECT encode(sha256(convert_to(jsonb_build_array(i,p,
            to_char(t AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US'),a,x,o,s,c,h)::text,'UTF8')),'hex') $$""")
        op.execute("""CREATE FUNCTION ruijie_offline_audit_chain() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE prior text;
        BEGIN
          PERFORM id FROM ruijie_offline_permits WHERE id=NEW.permit_id FOR UPDATE;
          SELECT coalesce(entry_hash,'LEGACY') INTO prior FROM ruijie_offline_security_audit
            WHERE permit_id=NEW.permit_id ORDER BY id DESC LIMIT 1;
          NEW.previous_hash := coalesce(prior,repeat('0',64));
          NEW.entry_hash := ruijie_offline_audit_digest(NEW.id,NEW.permit_id,NEW.timestamp,NEW.actor,
            NEW.action,NEW.outcome,NEW.scope,NEW.correlation_id,NEW.previous_hash);
          RETURN NEW;
        END $$""")
        op.execute('CREATE TRIGGER ruijie_offline_audit_chain_insert BEFORE INSERT ON ruijie_offline_security_audit FOR EACH ROW EXECUTE FUNCTION ruijie_offline_audit_chain()')


def downgrade():
    raise RuntimeError('Audit retention review required before downgrade')
