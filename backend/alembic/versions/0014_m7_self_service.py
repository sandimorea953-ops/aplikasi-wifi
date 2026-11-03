"""M7 MOCK telemetry, consent, durable notifications and network observations."""
from alembic import op
import sqlalchemy as sa
revision='0014'
down_revision='0013'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('voucher_telemetry_mock',
        sa.Column('voucher_id',sa.Uuid(),sa.ForeignKey('mock_hotspot_vouchers.id'),primary_key=True),
        sa.Column('payload',sa.Text(),nullable=False),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('notification_preferences_mock',
        sa.Column('conversation_id',sa.Uuid(),sa.ForeignKey('bot_conversations.id'),primary_key=True),
        sa.Column('operational',sa.Boolean(),nullable=False),sa.Column('marketing',sa.Boolean(),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('notification_jobs_mock',
        sa.Column('id',sa.Uuid(),primary_key=True),sa.Column('dedup_key',sa.String(64),unique=True,nullable=False),
        sa.Column('conversation_id',sa.Uuid(),sa.ForeignKey('bot_conversations.id')),
        sa.Column('voucher_id',sa.Uuid(),sa.ForeignKey('mock_hotspot_vouchers.id')),
        sa.Column('kind',sa.String(32),nullable=False),sa.Column('status',sa.String(24),nullable=False),
        sa.Column('scheduled_at',sa.DateTime(timezone=True),nullable=False),sa.Column('verified_expiry',sa.DateTime(timezone=True)),
        sa.Column('attempts',sa.Integer(),nullable=False),sa.Column('provider_reference',sa.String(64),unique=True),
        sa.Column('sent_at',sa.DateTime(timezone=True)),sa.Column('delivered_at',sa.DateTime(timezone=True)),
        sa.Column('failure',sa.String(64)),sa.Column('choice',sa.String(16)),sa.Column('body_ciphertext',sa.Text(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint('attempts >= 0 AND attempts <= 3',name='ck_notification_attempts'),
        sa.CheckConstraint("status IN ('SCHEDULED','READY','SENDING','SENT','DELIVERED','FAILED','RETRY_PENDING','CANCELLED','EXPIRED')",name='ck_notification_status'))
    for name in ('conversation_id','status','scheduled_at'):op.create_index('ix_notification_jobs_mock_'+name,'notification_jobs_mock',[name])
    op.create_table('network_observations_mock',
        sa.Column('id',sa.Uuid(),primary_key=True),sa.Column('snapshot_key',sa.String(64),unique=True,nullable=False),
        sa.Column('observed_at',sa.DateTime(timezone=True),nullable=False),sa.Column('payload',sa.Text(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_network_observations_mock_observed_at','network_observations_mock',['observed_at'])


def downgrade():
    for name in ('network_observations_mock','notification_jobs_mock','notification_preferences_mock','voucher_telemetry_mock'):op.drop_table(name)
