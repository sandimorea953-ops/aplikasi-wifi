"""Actual Node bridge/FastAPI/PostgreSQL offline UAT. Own isolated schema/storage only."""
from pathlib import Path
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND)); sys.path.insert(0, str(BACKEND / 'tests'))
from cryptography.fernet import Fernet
import httpx
import uvicorn
from sqlalchemy import select, func
from app.core.config import Settings
from app.core.local_runtime import validate_database
from app.core.admin_auth import hash_admin_password
from app.main import create_app
from app.db.models import Order, MockHotspotVoucher, VoucherInventory, VoucherPurchase
import test_orders


def port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); return listener.getsockname()[1]


def main():
    baseline = Settings(); validate_database(baseline)
    fixture = test_orders.OrderTests('test_create_snapshot_and_get')
    fixture.postgres_url = baseline.database_url.get_secret_value()
    backend_port, bridge_port = port(), port()
    suffix = 'uat-' + uuid.uuid4().hex
    owned = ROOT / '.private/whatsapp-bridge' / suffix
    child = server = thread = None
    try:
        fixture.setUp()
        key, ui_key = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        password = secrets.token_urlsafe(24)
        config = Settings(_env_file=None, environment='test', bot_simulator_enabled=True, bot_simulator_key=key,
            bot_encryption_key=Fernet.generate_key().decode(), bot_ownership_secret=secrets.token_urlsafe(32),
            doku_mock_enabled=True, doku_mock_webhook_secret=secrets.token_urlsafe(32), ruijie_mock_enabled=True,
            ruijie_mock_encryption_key=Fernet.generate_key().decode(), admin_enabled=True, admin_username='bridge-uat',
            admin_password_hash=hash_admin_password(password))
        app = create_app(config); app.state.session_factory = fixture.factory
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=backend_port, access_log=False, log_level='error', proxy_headers=False))
        thread = threading.Thread(target=server.run, daemon=True); thread.start()
        env = dict(os.environ, BICONNECT_BRIDGE_MODE='MOCK', BICONNECT_BRIDGE_ENCRYPTION_KEY=secrets.token_hex(32),
            BICONNECT_BRIDGE_UI_KEY=ui_key, BICONNECT_BRIDGE_OPERATOR_KEY=key,
            BICONNECT_BRIDGE_BACKEND=f'http://127.0.0.1:{backend_port}', BICONNECT_BRIDGE_PORT=str(bridge_port),
            BICONNECT_BRIDGE_STORAGE_SUFFIX=suffix)
        node = shutil.which('node')
        if not node: raise RuntimeError('Node required')
        def start():
            return subprocess.Popen([node, '--experimental-strip-types', 'src/main.ts'], cwd=ROOT / 'whatsapp-bot/bridge', env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        child = start()
        with httpx.Client(base_url=f'http://127.0.0.1:{bridge_port}', headers={'Authorization': 'Bearer ' + ui_key}, trust_env=False, timeout=10) as client:
            def ready():
                for _ in range(150):
                    if child.poll() is not None: raise RuntimeError('Bridge stopped')
                    try:
                        if client.get('/health').status_code == 200: return
                    except httpx.HTTPError: pass
                    time.sleep(.1)
                raise RuntimeError('Bridge startup timeout')
            ready()
            assert client.get('/').status_code == 200
            assert client.get('/status', headers={'Authorization': 'wrong'}).status_code == 403
            assert client.post('/pair', json={'confirmed': True, 'pairing_code': False}).status_code != 200
            def say(text, identifier=None):
                identifier = identifier or uuid.uuid4().hex
                result = client.post('/mock/messages', json={'id': identifier, 'customer': 'customer01', 'text': text})
                assert result.status_code == 200
                for _ in range(100):
                    status = client.get('/status').json()
                    pending = [r for r in status['inbox'] if r['status'] == 'PENDING' and r['count']]
                    if not pending: return result
                    time.sleep(.1)
                raise RuntimeError('Queue did not settle')
            say('halo'); say('paket'); say('6'); say('konfirmasi', 'stable-confirmation')
            assert say('konfirmasi', 'stable-confirmation').json()['accepted'] is False
            payment = client.post('/mock/action', json={'action': 'pay', 'event_id': 'stable-payment'})
            assert payment.status_code == 200
            assert client.post('/mock/action', json={'action': 'pay', 'event_id': 'stable-payment'}).status_code == 200
            result = client.post('/mock/action', json={'action': 'process', 'event_id': 'process'})
            assert result.status_code == 200
            assert 'simulasi' in result.json()['reply'].lower()
            # Stop only our Node child. Restart the SAME encrypted queue and keys.
            child.terminate(); child.wait(10)
            # On Windows terminate cannot execute JS signal handlers. Wait for the
            # short lease rather than deleting another process's lease record.
            time.sleep(31)
            child = start(); ready()
            assert say('konfirmasi', 'stable-confirmation').json()['accepted'] is False
            assert client.post('/mock/action', json={'action': 'process', 'event_id': 'process-again'}).status_code == 200
            with fixture.factory() as session:
                assert session.scalar(select(func.count()).select_from(Order)) == 1
                assert session.scalar(select(func.count()).select_from(MockHotspotVoucher)) == 1
                assert session.scalar(select(func.count()).select_from(VoucherInventory)) == 1
                purchase = session.scalar(select(VoucherPurchase)); assert purchase is not None
            assert all(r['status'] != 'UNKNOWN' for r in client.get('/status').json()['outbox'])
        print('PASS: actual MOCK bridge + FastAPI + isolated PostgreSQL, purchase/payment replay, one voucher, encrypted restart; no WhatsApp pairing or external sends.')
        return 0
    finally:
        if child and child.poll() is None: child.terminate(); child.wait(10)
        if server: server.should_exit = True
        if thread: thread.join(15)
        if not thread or not thread.is_alive(): fixture.doCleanups()
        # Remove only our generated UAT directory, never a normal bridge session.
        if owned.name == suffix and owned.parent.resolve() == (ROOT / '.private/whatsapp-bridge').resolve() and owned.exists(): shutil.rmtree(owned)


if __name__ == '__main__':
    try: raise SystemExit(main())
    except Exception: raise SystemExit('Bridge runtime UAT FAILED; details/credentials suppressed. No existing service was stopped.') from None
