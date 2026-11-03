"""Independent encrypted Meta pilot inbox/outbox; main head remains0014."""
from alembic import op
import sqlalchemy as sa
revision='p0001'
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('meta_pilot_contacts',sa.Column('identity',sa.String(64),primary_key=True),sa.Column('recipient_ciphertext',sa.Text(),nullable=False),sa.Column('opted_out',sa.Boolean(),nullable=False),sa.Column('last_inbound_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('meta_pilot_events',sa.Column('id',sa.String(64),primary_key=True),sa.Column('scope',sa.String(64),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),sa.Column('kind',sa.String(16),nullable=False),sa.Column('identity',sa.String(64),nullable=False),sa.Column('payload_ciphertext',sa.Text(),nullable=False),sa.Column('status',sa.String(24),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('meta_pilot_outbox',sa.Column('id',sa.Uuid(),primary_key=True),sa.Column('event_id',sa.String(64),sa.ForeignKey('meta_pilot_events.id'),unique=True,nullable=False),sa.Column('scope',sa.String(64),nullable=False),sa.Column('identity',sa.String(64),sa.ForeignKey('meta_pilot_contacts.identity'),nullable=False),sa.Column('body_ciphertext',sa.Text(),nullable=False),sa.Column('status',sa.String(24),nullable=False),sa.Column('attempts',sa.Integer(),nullable=False),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('retry_at',sa.DateTime(timezone=True),nullable=False),sa.Column('provider_hash',sa.String(64),unique=True),sa.Column('provider_ciphertext',sa.Text()),sa.Column('failure',sa.String(48)),sa.Column('delivered_at',sa.DateTime(timezone=True)),sa.CheckConstraint('attempts >= 0 AND attempts <= 3',name='ck_pilot_attempts'))
    op.create_table('meta_pilot_budget',sa.Column('scope',sa.String(64),primary_key=True),sa.Column('attempts',sa.Integer(),nullable=False),sa.Column('next_send_at',sa.DateTime(timezone=True),nullable=False),sa.CheckConstraint('attempts >= 0',name='ck_pilot_budget'))
    for table,cols in [('meta_pilot_events',['scope','status']),('meta_pilot_outbox',['scope','status'])]:
        for col in cols:op.create_index('ix_'+table+'_'+col,table,[col])

def downgrade():
    for name in ['meta_pilot_outbox','meta_pilot_events','meta_pilot_contacts','meta_pilot_budget']:op.drop_table(name)
