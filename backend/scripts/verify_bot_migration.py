"""Apply additive bot migration locally and verify constraints/counts, without seeding."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine,inspect,select,func,text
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
    names=['bot_conversations','bot_mock_accounts','bot_mock_ownership','bot_mock_orders','bot_mock_renewals','bot_messages','bot_mock_outbox','meta_disabled_inbox']
    try:
        with engine.begin() as connection:
            old=[table for table in Base.metadata.sorted_tables if table.name not in names and inspect(connection).has_table(table.name)]
            before={table.name:connection.scalar(select(func.count()).select_from(table)) for table in old}
            alembic=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));alembic.attributes['connection']=connection
            command.upgrade(alembic,'head')
            db=inspect(connection)
            for name in names:
                table=Base.metadata.tables[name]
                assert db.has_table(name)
                assert {col['name'] for col in db.get_columns(name)}=={col.name for col in table.columns}
                unique={tuple(item['column_names']) for item in db.get_unique_constraints(name)}
                from sqlalchemy import UniqueConstraint
                for constraint in table.constraints:
                    if isinstance(constraint,UniqueConstraint):assert tuple(col.name for col in constraint.columns) in unique
                assert len(db.get_foreign_keys(name))==len(table.foreign_key_constraints)
                assert {idx.name for idx in table.indexes}.issubset({idx['name'] for idx in db.get_indexes(name)})
            after={table.name:connection.scalar(select(func.count()).select_from(table)) for table in old}
            assert before==after
            assert connection.scalar(text('SELECT version_num FROM alembic_version'))==ScriptDirectory.from_config(alembic).get_current_head()
        print('Bot foundation verified at current migration head on local PostgreSQL: 8 tables, FKs, unique constraints and indexes match; legacy row counts unchanged; no data seeded.')
    finally:engine.dispose()
if __name__=='__main__':main()
