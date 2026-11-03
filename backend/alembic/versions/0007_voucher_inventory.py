"""Voucher-first purchases and encrypted inventory; preserve legacy records."""
from alembic import op
import sqlalchemy as sa
revision='0007'
down_revision='0006'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('bot_messages',sa.Column('checkout_context_ciphertext',sa.Text(),nullable=True))
    op.add_column('bot_conversations',sa.Column('purchase_flow',sa.String(16),nullable=False,server_default='LEGACY'))
    op.create_table('voucher_stock_batches',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('request_key', sa.String(length=80), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('request_key',name=None),
    )
    op.create_table('voucher_inventory_mock',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('batch_id', sa.Uuid(), sa.ForeignKey('voucher_stock_batches.id'), nullable=True),
        sa.Column('package_code', sa.String(length=32), nullable=False),
        sa.Column('user_group_id', sa.Integer(), nullable=False),
        sa.Column('quota_mb', sa.Integer(), nullable=False),
        sa.Column('duration_minutes', sa.Integer(), nullable=False),
        sa.Column('speed_mbps', sa.Integer(), nullable=False),
        sa.Column('max_devices', sa.Integer(), nullable=False),
        sa.Column('code_ciphertext', sa.Text(), nullable=False),
        sa.Column('code_fingerprint', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('allocated_order_id', sa.Uuid(), sa.ForeignKey('orders.id'), nullable=True),
        sa.Column('allocated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('AVAILABLE','ALLOCATED','DISABLED')",name='ck_inventory_status'),
        sa.UniqueConstraint('allocated_order_id',name=None),
        sa.CheckConstraint('speed_mbps = 5 AND max_devices = 1 AND quota_mb > 0 AND duration_minutes > 0',name='ck_inventory_profile'),
        sa.CheckConstraint('length(code_ciphertext) >= 100',name='ck_inventory_ciphertext'),
        sa.CheckConstraint("(status = 'ALLOCATED' AND allocated_order_id IS NOT NULL AND allocated_at IS NOT NULL) OR (status IN ('AVAILABLE','DISABLED') AND allocated_order_id IS NULL AND allocated_at IS NULL)",name='ck_inventory_allocation'),
        sa.UniqueConstraint('code_fingerprint',name=None),
    )
    op.create_index('ix_voucher_inventory_mock_status','voucher_inventory_mock',['status'])
    op.create_index('ix_voucher_inventory_mock_package_code','voucher_inventory_mock',['package_code'])
    op.create_table('voucher_purchases',
        sa.Column('id', sa.Uuid(), nullable=False, primary_key=True),
        sa.Column('conversation_id', sa.Uuid(), sa.ForeignKey('bot_conversations.id'), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Uuid(), sa.ForeignKey('orders.id'), nullable=False),
        sa.Column('inventory_id', sa.Uuid(), sa.ForeignKey('voucher_inventory_mock.id'), nullable=True),
        sa.Column('stage', sa.String(length=32), nullable=False),
        sa.Column('allocation_source', sa.String(length=24), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('order_id',name=None),
        sa.UniqueConstraint('inventory_id',name=None),
        sa.UniqueConstraint('conversation_id','sequence',name='uq_voucher_purchase_sequence'),
    )
    op.create_index('ix_voucher_purchases_conversation_id','voucher_purchases',['conversation_id'])

def downgrade():
    op.drop_table('voucher_purchases')
    op.drop_table('voucher_inventory_mock')
    op.drop_table('voucher_stock_batches')
    op.drop_column('bot_conversations','purchase_flow')
    op.drop_column('bot_messages','checkout_context_ciphertext')
