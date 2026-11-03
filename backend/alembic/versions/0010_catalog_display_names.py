"""Normalize display separators for newly introduced catalog entries only."""
from alembic import op
import sqlalchemy as sa
revision='0010'
down_revision='0009'
branch_labels=None
depends_on=None

def upgrade():
    table=sa.table('internet_package_catalog',sa.column('code',sa.String),sa.column('display_name',sa.String))
    for code,old,new in [('30HARI_140GB_2HP','140 GB ? 2 HP ? 30 Hari','140 GB · 2 HP · 30 Hari'),
                         ('30HARI_190GB_3HP','190 GB ? 3 HP ? 30 Hari','190 GB · 3 HP · 30 Hari')]:
        op.execute(table.update().where(table.c.code==code,table.c.display_name==old).values(display_name=new))

def downgrade():
    raise RuntimeError('Display normalization downgrade disabled')
