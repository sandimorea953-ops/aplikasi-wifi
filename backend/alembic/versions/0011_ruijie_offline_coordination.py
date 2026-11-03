"""Offline-only coordination and durable security audit foundation."""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ruijie_offline_permits',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_hash', sa.String(64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('revoked', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('attempts', sa.Integer, nullable=False, server_default='0'),
        sa.Column('max_requests', sa.Integer, nullable=False),
        sa.Column('requestor', sa.String(32), nullable=False),
        sa.Column('approver', sa.String(32), nullable=False),
        sa.Column('executor', sa.String(32), nullable=False),
        sa.Column('test_only', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.CheckConstraint('test_only = true', name='ck_ruijie_offline_only'),
        sa.CheckConstraint('max_requests BETWEEN 7 AND 12 AND attempts BETWEEN 0 AND max_requests', name='ck_ruijie_offline_budget'),
        sa.CheckConstraint("requestor = 'fixture-requestor' AND approver = 'fixture-admin' AND executor = 'fixture-operator'", name='ck_ruijie_fixture_roles'))
    op.create_table('ruijie_offline_scope_budget',
        sa.Column('scope', sa.String(64), primary_key=True),
        sa.Column('window_end', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cooldown_until', sa.DateTime(timezone=True), nullable=False),
        sa.Column('reserved', sa.Integer, nullable=False),
        sa.Column('capacity', sa.Integer, nullable=False),
        sa.CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_fixture_scope'),
        sa.CheckConstraint('capacity > 0 AND reserved >= 0 AND reserved <= capacity', name='ck_ruijie_scope_capacity'))
    op.create_table('ruijie_offline_security_audit',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('permit_id', sa.String(36), sa.ForeignKey('ruijie_offline_permits.id'), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('actor', sa.String(32), nullable=False),
        sa.Column('action', sa.String(24), nullable=False),
        sa.Column('outcome', sa.String(12), nullable=False),
        sa.Column('scope', sa.String(64), nullable=False),
        sa.Column('correlation_id', sa.String(36), nullable=False),
        sa.CheckConstraint("actor IN ('fixture-admin','fixture-operator')", name='ck_ruijie_audit_actor'),
        sa.CheckConstraint("action IN ('REGISTER','CONSUME','ATTEMPT','REVOKE','COOLDOWN')", name='ck_ruijie_audit_action'),
        sa.CheckConstraint("outcome IN ('ALLOW','DENY')", name='ck_ruijie_audit_outcome'),
        sa.CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_audit_scope'))
    op.create_index('ix_ruijie_offline_audit_permit', 'ruijie_offline_security_audit', ['permit_id', 'id'])
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("""CREATE FUNCTION ruijie_offline_audit_no_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'security audit is append only'; END; $$""")
        op.execute('CREATE TRIGGER ruijie_offline_audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON ruijie_offline_security_audit FOR EACH STATEMENT EXECUTE FUNCTION ruijie_offline_audit_no_mutation()')
    elif op.get_bind().dialect.name == 'sqlite':
        for action in ('UPDATE', 'DELETE'):
            op.execute(f"CREATE TRIGGER ruijie_audit_no_{action.lower()} BEFORE {action} ON ruijie_offline_security_audit BEGIN SELECT RAISE(ABORT, 'security audit is append only'); END")


def downgrade():
    raise RuntimeError('Security audit downgrade requires explicit retention review')
