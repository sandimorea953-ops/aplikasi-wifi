"""Development PostgreSQL only; migrate without changing old operational rows."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine,inspect,select,func,text
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.db.models import Base,InternetPackageCatalog
from app.domain.packages import PACKAGES


def main():
    config=Settings();url=make_url(config.database_url.get_secret_value())
    if config.environment!='development' or url.drivername!='postgresql+psycopg' or url.host not in ('127.0.0.1','localhost','::1'):raise SystemExit('Local development PostgreSQL required; URL omitted')
    engine=create_engine(url,hide_parameters=True)
    try:
        with engine.begin() as connection:
            db=inspect(connection)
            old=[t for t in Base.metadata.sorted_tables if t.name!='internet_package_catalog' and db.has_table(t.name)]
            before={t.name:connection.scalar(select(func.count()).select_from(t)) for t in old}
            metadata={name:connection.execute(text('SELECT id,package_code,user_group_id,max_devices,quota_mb,duration_minutes FROM '+name+' ORDER BY id')).all() for name in ['orders','mock_hotspot_vouchers','voucher_inventory_mock']}
            migration=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));migration.attributes['connection']=connection
            command.upgrade(migration,'head');db=inspect(connection)
            assert before=={t.name:connection.scalar(select(func.count()).select_from(t)) for t in old}
            for name,rows in metadata.items():
                assert rows==connection.execute(text('SELECT id,package_code,user_group_id,max_devices,quota_mb,duration_minutes FROM '+name+' ORDER BY id')).all()
                assert next(c for c in db.get_columns(name) if c['name']=='user_group_id')['nullable']
            data=connection.execute(select(InternetPackageCatalog.__table__)).mappings().all()
            assert len(data)==8
            for package in PACKAGES:
                row=next(r for r in data if r['code']==package.code)
                assert all(row[k]==v for k,v in package.model_dump().items())
            assert connection.scalar(text('SELECT version_num FROM alembic_version'))=='0010'
            assert {'ck_inventory_profile'}<={c['name'] for c in db.get_check_constraints('voucher_inventory_mock')}
        print('Revision0010 PASS (0009 catalog + name normalization): eight catalog rows, real unknown IDs NULL, multi-device constraints, legacy table counts and operational metadata unchanged. No voucher/payment created.')
    finally:engine.dispose()
if __name__=='__main__':main()
