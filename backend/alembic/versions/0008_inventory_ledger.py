"""Inventory reliability ledger; existing rows deliberately not backfilled."""
from alembic import op
import sqlalchemy as sa
revision='0008'
down_revision='0007'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('voucher_inventory_mock',sa.Column('expires_at',sa.DateTime(timezone=True),nullable=True))
    op.create_table('inventory_ledger',
        sa.Column('id',sa.Uuid(),primary_key=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('package_code',sa.String(32),nullable=False),
        sa.Column('inventory_id',sa.Uuid(),sa.ForeignKey('voucher_inventory_mock.id')),
        sa.Column('order_id',sa.Uuid(),sa.ForeignKey('orders.id')),
        sa.Column('job_id',sa.Uuid(),sa.ForeignKey('mock_provisioning_requests.id')),
        sa.Column('action',sa.String(40),nullable=False),
        sa.Column('source',sa.String(32),nullable=False),
        sa.Column('before_status',sa.String(16)),sa.Column('after_status',sa.String(16)),
        sa.Column('reason',sa.String(64),nullable=False),sa.Column('available_count',sa.Integer()))
    for column in ('created_at','package_code','order_id'):
        op.create_index('ix_inventory_ledger_'+column,'inventory_ledger',[column])

def downgrade():
    raise RuntimeError('Destructive ledger downgrade disabled')
