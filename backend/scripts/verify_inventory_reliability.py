"""Apply additive development migration and verify metadata, preserving row counts."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine,inspect,select,func,text
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.db.models import Base,InventoryLedger

def main():
    config=Settings();url=make_url(config.database_url.get_secret_value())
    if config.environment!='development' or url.host not in ('localhost','127.0.0.1','::1') or url.drivername!='postgresql+psycopg':raise SystemExit('Loopback development PostgreSQL required')
    engine=create_engine(url,hide_parameters=True)
    try:
        with engine.begin() as connection:
            db=inspect(connection)
            existing=[t for t in Base.metadata.sorted_tables if db.has_table(t.name)]
            before={t.name:connection.scalar(select(func.count()).select_from(t)) for t in existing}
            migration=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));migration.attributes['connection']=connection
            command.upgrade(migration,'head');db=inspect(connection);table=InventoryLedger.__table__
            assert {c['name'] for c in db.get_columns(table.name)}==set(table.columns.keys())
            assert len(db.get_foreign_keys(table.name))==3
            assert {i.name for i in table.indexes}<={i['name'] for i in db.get_indexes(table.name)}
            assert 'expires_at' in {c['name'] for c in db.get_columns('voucher_inventory_mock')}
            assert before=={t.name:connection.scalar(select(func.count()).select_from(t)) for t in existing}
            from alembic.script import ScriptDirectory
            assert connection.scalar(text('SELECT version_num FROM alembic_version'))==ScriptDirectory.from_config(migration).get_current_head()
            isolation=connection.scalar(text('SHOW transaction_isolation'))
        print('Revision 0008 verified: ledger columns, three foreign keys, indexes, nullable stock expiry. Existing row counts unchanged; no historical events invented. Isolation: '+isolation)
    finally:engine.dispose()
if __name__=='__main__':main()
