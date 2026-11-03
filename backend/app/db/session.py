from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker


def configure_database(app, settings):
    app.state.session_factory = None
    if settings.database_url:
        engine = create_engine(settings.database_url.get_secret_value(), pool_pre_ping=True, hide_parameters=True)
        app.state.db_engine = engine
        app.state.session_factory = sessionmaker(engine, expire_on_commit=False)


def get_session(request: Request):
    factory = request.app.state.session_factory
    if factory is None:
        raise HTTPException(503, "Database is not configured")
    try:
        with factory() as session:
            yield session
    except SQLAlchemyError:
        raise HTTPException(503, "Database operation unavailable") from None
