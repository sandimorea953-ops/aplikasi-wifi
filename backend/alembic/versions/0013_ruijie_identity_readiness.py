"""Individual identity and encrypted fake-cache foundations; isolated tests only."""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ruijie_individuals',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('username', sa.String(128), unique=True, nullable=False),
        sa.Column('password_hash', sa.String(256), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('tenant', sa.String(128), nullable=False),
        sa.Column('network', sa.Integer, nullable=False),
        sa.Column('active', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('auth_epoch', sa.Integer, nullable=False, server_default='0'),
        sa.Column('test_only', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.CheckConstraint("role IN ('operator','approver','executor')", name='ck_ruijie_individual_role'),
        sa.CheckConstraint('test_only = true', name='ck_ruijie_individual_offline'))
    op.create_table('ruijie_identity_sessions',
        sa.Column('digest', sa.String(64), primary_key=True),
        sa.Column('subject', sa.String(36), sa.ForeignKey('ruijie_individuals.id'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('auth_epoch', sa.Integer, nullable=False),
        sa.Column('revoked', sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table('ruijie_identity_approvals',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('request_session', sa.String(64), sa.ForeignKey('ruijie_identity_sessions.digest'), nullable=False),
        sa.Column('approve_session', sa.String(64), sa.ForeignKey('ruijie_identity_sessions.digest')),
        sa.Column('plan_hash', sa.String(64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('executor', sa.String(36), sa.ForeignKey('ruijie_individuals.id')))
    op.create_table('ruijie_identity_audit',
        sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('subject', sa.String(36), sa.ForeignKey('ruijie_individuals.id')),
        sa.Column('action', sa.String(16), nullable=False),
        sa.Column('outcome', sa.String(8), nullable=False),
        sa.Column('reference', sa.String(36)),
        sa.CheckConstraint("action IN ('LOGIN','LOGOUT','REQUEST','APPROVE','CONSUME','REVOKE')", name='ck_ruijie_identity_action'),
        sa.CheckConstraint("outcome IN ('ALLOW','DENY')", name='ck_ruijie_identity_outcome'))
    op.create_table('ruijie_offline_token_cache',
        sa.Column('scope', sa.String(64), primary_key=True),
        sa.Column('ciphertext', sa.Text, nullable=False),
        sa.Column('fence', sa.BigInteger, nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_fake_cache_scope'))
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('CREATE TRIGGER ruijie_identity_audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON ruijie_identity_audit FOR EACH STATEMENT EXECUTE FUNCTION ruijie_offline_audit_no_mutation()')
    elif op.get_bind().dialect.name == 'sqlite':
        for action in ('UPDATE','DELETE'):
            op.execute(f"CREATE TRIGGER ruijie_identity_no_{action.lower()} BEFORE {action} ON ruijie_identity_audit BEGIN SELECT RAISE(ABORT, 'identity audit is append only'); END")


def downgrade():
    raise RuntimeError('Identity audit retention review required')
