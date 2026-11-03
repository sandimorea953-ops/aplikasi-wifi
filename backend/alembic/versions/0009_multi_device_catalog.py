"""Explicit multi-device MOCK packages; never fabricate cloud profile IDs."""
from alembic import op
import sqlalchemy as sa
revision='0009'
down_revision='0008'
branch_labels=None
depends_on=None


def upgrade():
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        # Test databases are empty here. Never rebuild a populated referenced SQLite table.
        if any(connection.scalar(sa.text('SELECT count(*) FROM '+name)) for name in ['orders','mock_hotspot_vouchers','voucher_inventory_mock']):
            raise RuntimeError('Populated SQLite upgrade requires an explicit migration plan; use development PostgreSQL')
    for name in ['orders','mock_hotspot_vouchers','voucher_inventory_mock']:
        with op.batch_alter_table(name) as batch:
            batch.alter_column('user_group_id',existing_type=sa.Integer(),nullable=True)
            if name=='mock_hotspot_vouchers':
                batch.drop_constraint('ck_mock_voucher_limits',type_='check')
                batch.create_check_constraint('ck_mock_voucher_limits','speed_mbps = 5 AND max_devices BETWEEN 1 AND 3')
            if name=='voucher_inventory_mock':
                batch.drop_constraint('ck_inventory_profile',type_='check')
                batch.create_check_constraint('ck_inventory_profile','speed_mbps = 5 AND max_devices BETWEEN 1 AND 3 AND quota_mb > 0 AND duration_minutes > 0')
    catalog=op.create_table('internet_package_catalog',
        sa.Column('code',sa.String(32),primary_key=True),sa.Column('display_name',sa.String(100),nullable=False),
        sa.Column('price_idr',sa.Integer(),nullable=False),sa.Column('quota_mb',sa.Integer(),nullable=False),
        sa.Column('duration_minutes',sa.Integer(),nullable=False),sa.Column('max_devices',sa.Integer(),nullable=False),
        sa.Column('speed_mbps',sa.Integer(),nullable=False),sa.Column('user_group_id',sa.Integer(),nullable=True),
        sa.Column('auth_profile_id',sa.String(128),nullable=True),sa.Column('shared_quota',sa.Boolean(),nullable=False),
        sa.Column('mock_only',sa.Boolean(),nullable=False))
    rows=[('30HARI_80GB',100000,81920,43200,430305),('14HARI_50GB',65000,51200,20160,430316),
        ('7HARI_25GB',40000,25600,10080,430317),('3HARI_12GB',22000,12288,4320,484370),
        ('1HARI_5GB',11000,5120,1440,436676),('8JAM_2GB',6000,2048,480,430324)]
    values=[dict(code=code,display_name='',price_idr=price,quota_mb=quota,duration_minutes=duration,
        max_devices=1,speed_mbps=5,user_group_id=group,auth_profile_id=None,shared_quota=False,mock_only=False)
        for code,price,quota,duration,group in rows]
    for code,title,price,quota,devices in [('30HARI_140GB_2HP','140 GB ? 2 HP ? 30 Hari',150000,143360,2),
        ('30HARI_190GB_3HP','190 GB ? 3 HP ? 30 Hari',200000,194560,3)]:
        values.append(dict(code=code,display_name=title,price_idr=price,quota_mb=quota,duration_minutes=43200,
            max_devices=devices,speed_mbps=5,user_group_id=None,auth_profile_id=None,shared_quota=True,mock_only=True))
    op.bulk_insert(catalog,values)


def downgrade():
    raise RuntimeError('Destructive catalog downgrade disabled')
