"""Expose ONLY the existing receive-disabled webhook handlers. No outbound worker."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from dotenv import dotenv_values
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.api.bot import router
from app.core.config import Settings
from app.db.models import MetaInbox

SECRET_FILE = ROOT / '.private' / 'meta-webhook.env'


def create_app(secret=None, token=None, database=None):
    values = dotenv_values(SECRET_FILE)
    # Explicit defaults prevent inherited LIVE/database settings from being loaded.
    config = Settings(_env_file=None, environment='development')
    config.meta_webhook_test_enabled = True
    from pydantic import SecretStr
    config.meta_verify_token = SecretStr(token or values['BICONNECT_META_VERIFY_TOKEN'])
    app_secret = secret or values.get('BICONNECT_META_APP_SECRET')
    config.meta_app_secret = SecretStr(app_secret) if app_secret else None
    config.meta_provider_mode = 'MOCK'
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.router.redirect_slashes = False
    app.state.settings = config
    db = database or ROOT / '.private' / 'meta-webhook.sqlite3'
    engine = create_engine('sqlite:///' + str(db), connect_args={'check_same_thread': False}, hide_parameters=True)
    MetaInbox.__table__.create(engine, checkfirst=True)
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    app.state.db_engine = engine
    for route in router.routes:
        if route.path == '/meta/webhook':
            app.router.add_api_route('/bot/meta/webhook', route.endpoint, methods=list(route.methods))
    return app


if __name__ == '__main__':
    import uvicorn
    from app.core.local_runtime import check_ports
    check_ports([8031])
    uvicorn.run(create_app(), host='127.0.0.1', port=8031, access_log=False,
                proxy_headers=False, log_level='error', limit_concurrency=20, timeout_keep_alive=5)
