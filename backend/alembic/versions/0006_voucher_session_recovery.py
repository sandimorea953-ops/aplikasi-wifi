"""Voucher session-only recovery mock and append-only request audit."""
from alembic import op
import sqlalchemy as sa
revision='0006'
down_revision='0005'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('voucher_session_mock',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('account_id', sa.Uuid(), sa.ForeignKey('bot_mock_accounts.id'), nullable=False),
        sa.Column('voucher_id', sa.Uuid(), sa.ForeignKey('mock_hotspot_vouchers.id'), nullable=False),
        sa.Column('entitlement_order_id', sa.Uuid(), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('package_code', sa.String(length=32), nullable=False),
        sa.Column('quota_total_bytes', sa.BigInteger(), nullable=False),
        sa.Column('quota_used_bytes', sa.BigInteger(), nullable=False),
        sa.Column('activated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('voucher_status', sa.String(length=20), nullable=False),
        sa.Column('session_id', sa.String(length=64), nullable=False),
        sa.Column('device_mac', sa.String(length=17), nullable=False),
        sa.Column('bound_mac', sa.String(length=17), nullable=True),
        sa.Column('online', sa.Boolean(), nullable=False),
        sa.Column('traffic_state', sa.String(length=16), nullable=False),
        sa.Column('last_traffic_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('identity_confirmed', sa.Boolean(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('account_id', name=None),
        sa.CheckConstraint('quota_total_bytes > 0 AND quota_used_bytes >= 0 AND quota_used_bytes <= quota_total_bytes',name='ck_recovery_quota'),
        sa.UniqueConstraint('voucher_id', name=None),
        sa.CheckConstraint('revision >= 1',name='ck_recovery_revision'),
        sa.CheckConstraint('expires_at > activated_at',name='ck_recovery_expiry'),
    )
    op.create_table('session_recovery_requests',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('account_id', sa.Uuid(), sa.ForeignKey('bot_mock_accounts.id'), nullable=False),
        sa.Column('voucher_id', sa.Uuid(), sa.ForeignKey('mock_hotspot_vouchers.id'), nullable=False),
        sa.Column('actor_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('request_key', sa.String(length=80), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('action', sa.String(length=16), nullable=False),
        sa.Column('result', sa.String(length=40), nullable=False),
        sa.Column('http_status', sa.Integer(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('retry_after', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('account_id','request_key', name='uq_recovery_request'),
    )
    op.create_index('ix_session_recovery_requests_account_id','session_recovery_requests',['account_id'])
    op.create_index('ix_session_recovery_requests_created_at','session_recovery_requests',['created_at'])
    op.create_table('session_recovery_audit',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('account_id', sa.Uuid(), sa.ForeignKey('bot_mock_accounts.id'), nullable=True),
        sa.Column('voucher_id', sa.Uuid(), sa.ForeignKey('mock_hotspot_vouchers.id'), nullable=True),
        sa.Column('actor_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('request_id', sa.Uuid(), sa.ForeignKey('session_recovery_requests.id'), nullable=True),
        sa.Column('action', sa.String(length=16), nullable=False),
        sa.Column('result', sa.String(length=40), nullable=False),
        sa.Column('protected_before', sa.String(length=64), nullable=True),
        sa.Column('protected_after', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_session_recovery_audit_account_id','session_recovery_audit',['account_id'])
    op.create_index('ix_session_recovery_audit_created_at','session_recovery_audit',['created_at'])

def downgrade():
    op.drop_table('session_recovery_audit')
    op.drop_table('session_recovery_requests')
    op.drop_table('voucher_session_mock')
