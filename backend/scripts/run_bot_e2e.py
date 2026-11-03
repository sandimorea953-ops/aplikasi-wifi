"""Browser tests against FastAPI + migrated isolated PostgreSQL schema, no external APIs."""
from pathlib import Path
import os
import secrets
import subprocess
import sys
import threading
import time
import shutil
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND));sys.path.insert(0,str(BACKEND/'tests'))
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy.engine import make_url
from app.core.config import Settings
from app.main import create_app
import test_orders
import uvicorn

def main():
    settings=Settings()
    if settings.environment=='production' or not settings.database_url:
        print('Development PostgreSQL required; connection information omitted.');return 1
    url=settings.database_url.get_secret_value()
    if make_url(url).drivername!='postgresql+psycopg':
        print('PostgreSQL psycopg required.');return 1
    fixture=test_orders.OrderTests('test_create_snapshot_and_get');fixture.postgres_url=url
    server=None;thread=None
    try:
        fixture.setUp()
        key=secrets.token_urlsafe(32)
        config=Settings(_env_file=None,environment='test',bot_simulator_enabled=True,
            session_recovery_mock_enabled=True,bot_simulator_key=key,bot_encryption_key=Fernet.generate_key().decode(),bot_ownership_secret=secrets.token_urlsafe(32),
            doku_mock_enabled=True,doku_mock_webhook_secret=secrets.token_urlsafe(32),ruijie_mock_enabled=True,
            ruijie_mock_encryption_key=Fernet.generate_key().decode())
        app=create_app(config);app.state.session_factory=fixture.factory
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=8011,access_log=False,log_level='error',proxy_headers=False))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        for _ in range(100):
            if server.started:break
            if not thread.is_alive():raise RuntimeError('Test server unavailable')
            time.sleep(.1)
        if not server.started:raise RuntimeError('Test server unavailable')
        env=dict(os.environ,BICONNECT_BOT_TEST_KEY=key,BICONNECT_SIMULATOR_BACKEND='http://127.0.0.1:8011')
        print('Browser E2E: isolated PostgreSQL schema, mock transports only; credentials never printed.')
        node=shutil.which('node')
        return subprocess.run([node,'node_modules/@playwright/test/cli.js','test',*sys.argv[1:]],cwd=BACKEND.parent/'whatsapp-bot',env=env).returncode
    finally:
        if server:server.should_exit=True
        if thread:thread.join(timeout=15)
        if not thread or not thread.is_alive():fixture.doCleanups()
        else:print('Test server still stopping; isolated schema retained for safe manual inspection.')
if __name__=='__main__':raise SystemExit(main())
