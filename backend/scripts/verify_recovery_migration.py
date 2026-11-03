"""Additive recovery migration on loopback development PostgreSQL; no fixtures seeded."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine,inspect,select,func,text,UniqueConstraint,CheckConstraint
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.config import Settings
from app.db.models import Base

def main():
    config=Settings()
    if config.environment!='development' or not config.database_url:raise SystemExit('Development database required.')
    parsed=make_url(config.database_url.get_secret_value())
    if parsed.drivername!='postgresql+psycopg' or parsed.host not in ('localhost','127.0.0.1','::1'):raise SystemExit('Loopback PostgreSQL required; URL omitted.')
    engine=create_engine(config.database_url.get_secret_value(),hide_parameters=True)
    names=['voucher_session_mock','session_recovery_requests','session_recovery_audit']
    try:
        with engine.begin() as connection:
            old=[table for table in Base.metadata.sorted_tables if table.name not in names and inspect(connection).has_table(table.name)]
            before={t.name:connection.scalar(select(func.count()).select_from(t)) for t in old}
            migration=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));migration.attributes['connection']=connection
            command.upgrade(migration,'head');db=inspect(connection)
            for name in names:
                table=Base.metadata.tables[name]
                assert {c['name'] for c in db.get_columns(name)}=={c.name for c in table.columns}
                unique={tuple(item['column_names']) for item in db.get_unique_constraints(name)}
                for constraint in table.constraints:
                    if isinstance(constraint,UniqueConstraint):assert tuple(c.name for c in constraint.columns) in unique
                    if isinstance(constraint,CheckConstraint):assert constraint.name in {c['name'] for c in db.get_check_constraints(name)}
                assert len(db.get_foreign_keys(name))==len(table.foreign_key_constraints)
                assert {i.name for i in table.indexes}.issubset({i['name'] for i in db.get_indexes(name)})
            assert before=={t.name:connection.scalar(select(func.count()).select_from(t)) for t in old}
            revision=connection.scalar(text('SELECT version_num FROM alembic_version'))
            assert revision==ScriptDirectory.from_config(migration).get_current_head()
        print(f'Recovery migration {revision}: three tables, columns, FKs, unique/check constraints and indexes verified; existing table row counts unchanged; no fixtures seeded.')
    finally:engine.dispose()
if __name__=='__main__':main()
