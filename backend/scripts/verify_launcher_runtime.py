"""Exercise the actual interactive launcher with generated test credentials and owned ports.

Only input/config adapters are supplied by the harness; launcher startup, worker,
FastAPI, Vite proxies and Node bridge are real. Business storage is an owned PG
schema. No private root environment/profile is written.
"""
import _thread
from datetime import datetime, timezone
from pathlib import Path
import os
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND)); sys.path.insert(0, str(BACKEND / 'tests')); sys.path.insert(0, str(BACKEND / 'scripts'))
import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select, func
from app.core.config import Settings
from app.core.local_runtime import validate_database
from app.main import create_app
from app.db.models import Order, MockHotspotVoucher
import test_orders
import run_bot_local as launcher


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0)); return probe.getsockname()[1]


def main():
    baseline = Settings(); validate_database(baseline)
    fixture = test_orders.OrderTests('test_create_snapshot_and_get'); fixture.postgres_url = baseline.database_url.get_secret_value()
    ports = [free_port() for _ in range(4)]
    if len(set(ports)) != 4: raise RuntimeError('Port selection conflict')
    backend_port, bot_port, admin_port, bridge_port = ports
    key, ui_key, internal_key, password = [secrets.token_urlsafe(32) for _ in range(4)]
    suffix = 'uat-' + uuid.uuid4().hex
    storage = ROOT / '.private/whatsapp-bridge' / suffix
    finished, failures = threading.Event(), []
    fixture.setUp()
    config = Settings(_env_file=None, environment='development', database_url=baseline.database_url,
        bot_simulator_enabled=True, bot_simulator_key=key, bot_encryption_key=Fernet.generate_key().decode(),
        bot_ownership_secret=secrets.token_urlsafe(32), doku_mock_enabled=True,
        doku_mock_webhook_secret=secrets.token_urlsafe(32), ruijie_mock_enabled=True,
        ruijie_mock_encryption_key=Fernet.generate_key().decode())
    env = dict(os.environ, BICONNECT_BRIDGE_MODE='MOCK', BICONNECT_BRIDGE_UI_KEY=ui_key,
        BICONNECT_BRIDGE_OPERATOR_KEY=key, BICONNECT_BRIDGE_ENCRYPTION_KEY=secrets.token_hex(32),
        BICONNECT_BRIDGE_STORAGE_SUFFIX=suffix, BICONNECT_BRIDGE_INTERNAL_KEY=internal_key)

    def app_factory(settings):
        app = create_app(settings); app.state.session_factory = fixture.factory; return app

    def exercise():
        try:
            with httpx.Client(trust_env=False, timeout=5) as client:
                def await_url(url):
                    for _ in range(200):
                        if finished.is_set(): raise RuntimeError('Launcher stopped early')
                        try:
                            if client.get(url).status_code == 200: return
                        except httpx.HTTPError: pass
                        time.sleep(.1)
                    raise RuntimeError('Service startup timeout')
                await_url(f'http://127.0.0.1:{bot_port}/')
                await_url(f'http://127.0.0.1:{admin_port}/')
                await_url(f'http://127.0.0.1:{bridge_port}/health')
                result = client.get(f'http://127.0.0.1:{admin_port}/api/admin/me', auth=('launcher-uat', password))
                assert result.status_code == 200
                status = client.get(f'http://127.0.0.1:{admin_port}/api/admin/whatsapp-status', auth=('launcher-uat', password))
                assert status.status_code == 200 and status.json()['state'] == 'MOCK_READY'
                base = f'http://127.0.0.1:{backend_port}/bot'
                op = {'Authorization': 'Bearer ' + key}
                created = client.post(base + '/voucher-sessions', headers=op, json={'label': 'Launcher UAT'}).json()
                path = base + '/sessions/' + created['id']; headers = {**op, 'X-Bot-Session': created['token']}
                for text in ['paket', '6', 'konfirmasi']:
                    assert client.post(path + '/messages', headers=headers, json={'text': text, 'message_id': uuid.uuid4().hex}).status_code == 200
                assert client.post(path + '/simulate-payment', headers=headers, json={'status': 'SUCCESS', 'event_id': 'launcher-payment'}).status_code == 200
                # Do NOT call /process: the actual launcher-owned worker must fulfill.
                for _ in range(100):
                    result = client.get(path, headers=headers)
                    if result.status_code == 200 and result.json()['order']['stage'] == 'MOCK_DELIVERED': break
                    time.sleep(.1)
                else: raise RuntimeError('Worker did not fulfill verified MOCK order')
                with fixture.factory() as session:
                    assert session.scalar(select(func.count()).select_from(Order)) == 1
                    assert session.scalar(select(func.count()).select_from(MockHotspotVoucher)) == 1
        except BaseException as error: failures.append(type(error).__name__)
        finally:
            if not finished.is_set(): _thread.interrupt_main()

    try:
        with tempfile.TemporaryDirectory(prefix='biconnect-launcher-uat-') as directory:
            local = Path(directory); (local / '.env.bot.local').write_text('# owned test profile\n', encoding='ascii')
            # Scope permits only this test run, not pre-existing operational orders.
            (local / '.env.worker.local').write_text(datetime.now(timezone.utc).isoformat(), encoding='ascii')
            args = ['run_bot_local.py', '--mode', 'mock', '--with-admin', '--with-whatsapp-bridge',
                '--backend-port', str(backend_port), '--simulator-port', str(bot_port), '--admin-port', str(admin_port), '--bridge-port', str(bridge_port)]
            thread = threading.Thread(target=exercise, daemon=True)
            with patch.object(launcher, 'BACKEND', local), patch.object(launcher, 'Settings', return_value=config), \
                    patch('app.core.bridge_runtime.prepare', return_value=(env, internal_key, ui_key)), \
                    patch('app.main.create_app', side_effect=app_factory), patch('builtins.input', return_value='launcher-uat'), \
                    patch('getpass.getpass', return_value=password), patch.object(sys, 'argv', args):
                thread.start(); launcher.main()
            finished.set(); thread.join(10)
            if failures or thread.is_alive(): raise RuntimeError('Launcher exercise failed')
        print('PASS: actual launcher + generated interactive inputs, isolated PostgreSQL, FastAPI, Vite admin/simulator, Node bridge, automatic paid-order worker and shutdown. No external provider call.')
        return 0
    finally:
        finished.set(); fixture.doCleanups()
        if storage.name == suffix and storage.parent.resolve() == (ROOT / '.private/whatsapp-bridge').resolve() and storage.exists(): shutil.rmtree(storage)


if __name__ == '__main__':
    try: raise SystemExit(main())
    except Exception: raise SystemExit('Launcher UAT FAILED; credentials/details suppressed. No existing service was terminated.') from None
