"""Pilot-only Alembic context. No operational/MOCK schema upgrades."""
from alembic import context
from sqlalchemy import create_engine,pool
from app.integrations.whatsapp.pilot_store import PilotBase
from app.core.config import Settings

config=context.config

def run(c):
    context.configure(connection=c,target_metadata=PilotBase.metadata,version_table='meta_pilot_alembic_version')
    with context.begin_transaction():context.run_migrations()

connection=config.attributes.get('connection')
if connection is not None:run(connection)
else:
    settings=Settings()
    if not settings.meta_pilot_database_url:raise RuntimeError('Separate pilot database configuration required')
    from app.integrations.whatsapp.pilot import validate_database
    validate_database(settings)
    engine=create_engine(settings.meta_pilot_database_url.get_secret_value(),poolclass=pool.NullPool,hide_parameters=True)
    try:
        with engine.connect() as c:run(c)
    finally:engine.dispose()
