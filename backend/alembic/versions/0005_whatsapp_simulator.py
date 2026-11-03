"""Additive local bot tables; existing data is untouched."""
from alembic import op
import sqlalchemy as sa
revision='0005'
down_revision='0004'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('bot_conversations',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('label', sa.String(length=40), nullable=False),
        sa.Column('state', sa.String(length=32), nullable=False),
        sa.Column('package_code', sa.String(length=32), nullable=True),
        sa.Column('username', sa.String(length=32), nullable=True),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('verify_failures', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table('bot_mock_accounts',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('username', sa.String(length=32), nullable=False),
        sa.Column('creator_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('username', name=None),
    )
    op.create_table('bot_mock_ownership',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('conversation_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('account_id', sa.Uuid(), sa.ForeignKey('bot_mock_accounts.id'), nullable=False),
        sa.UniqueConstraint('conversation_id','account_id', name='uq_bot_ownership'),
    )
    op.create_table('bot_mock_orders',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('conversation_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Uuid(), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('account_id', sa.Uuid(), sa.ForeignKey('bot_mock_accounts.id'), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('stage', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('order_id', name=None),
        sa.UniqueConstraint('conversation_id','sequence', name='uq_bot_order_sequence'),
    )
    op.create_index('ix_bot_mock_orders_conversation_id','bot_mock_orders',['conversation_id'])
    op.create_table('bot_mock_renewals',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('account_id', sa.Uuid(), sa.ForeignKey('bot_mock_accounts.id'), nullable=False),
        sa.Column('order_id', sa.Uuid(), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('voucher_id',sa.Uuid(),sa.ForeignKey('mock_hotspot_vouchers.id'),nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('order_id', name=None),
    )
    op.create_index('ix_bot_mock_renewals_account_id','bot_mock_renewals',['account_id'])
    op.create_table('bot_messages',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('conversation_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('message_id', sa.String(length=80), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('body_ciphertext', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('conversation_id','message_id', name='uq_bot_message'),
    )
    op.create_index('ix_bot_messages_conversation_id','bot_messages',['conversation_id'])
    op.create_table('bot_mock_outbox',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('conversation_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('reference', sa.String(length=80), nullable=False),
        sa.Column('body_ciphertext', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('kind','reference', name='uq_bot_outbox'),
    )
    op.create_index('ix_bot_mock_outbox_conversation_id','bot_mock_outbox',['conversation_id'])
    op.create_table('meta_disabled_inbox',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('message_id', sa.String(length=200), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('message_id', name=None),
    )

def downgrade():
    op.drop_table('meta_disabled_inbox')
    op.drop_table('bot_mock_outbox')
    op.drop_table('bot_messages')
    op.drop_table('bot_mock_renewals')
    op.drop_table('bot_mock_orders')
    op.drop_table('bot_mock_ownership')
    op.drop_table('bot_mock_accounts')
    op.drop_table('bot_conversations')
