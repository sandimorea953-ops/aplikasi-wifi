"""Actual local 8000/5174/5176 startup/UAT, owned PostgreSQL schema and fake providers."""
from pathlib import Path
import os,secrets,shutil,subprocess,sys,threading,time,json,socket
BACKEND=Path(__file__).resolve().parents[1];ROOT=BACKEND.parent
sys.path.insert(0,str(BACKEND));sys.path.insert(0,str(BACKEND/'tests'))
from cryptography.fernet import Fernet
from app.core.config import Settings
from app.core.local_runtime import validate_database,validate_mock,check_ports,LocalProblem
from app.core.admin_auth import hash_admin_password
from app.main import create_app
import httpx,uvicorn,test_orders


def main():
    baseline=Settings();validate_database(baseline)
    # Isolated UAT never competes with an operator's running 8000/5174/5176.
    def free_port():
        with socket.socket() as probe:probe.bind(('127.0.0.1',0));return probe.getsockname()[1]
    backend_port=free_port();admin_port=free_port();bot_port=free_port()
    check_ports([backend_port,admin_port,bot_port]);print('Isolated ports:',backend_port,admin_port,bot_port,flush=True)
    fixture=test_orders.OrderTests('test_create_snapshot_and_get')
    fixture.postgres_url=baseline.database_url.get_secret_value()
    children=[];server=None;thread=None
    try:
        fixture.setUp()
        password=secrets.token_urlsafe(24);key=secrets.token_urlsafe(32)
        config=Settings(_env_file=None,environment='test',bot_simulator_enabled=True,bot_simulator_key=key,
            bot_encryption_key=Fernet.generate_key().decode(),bot_ownership_secret=secrets.token_urlsafe(32),
            doku_mock_enabled=True,doku_mock_webhook_secret=secrets.token_urlsafe(32),ruijie_mock_enabled=True,
            ruijie_mock_encryption_key=Fernet.generate_key().decode(),admin_enabled=True,admin_username='isolated-m8-admin',
            admin_password_hash=hash_admin_password(password),session_recovery_mock_enabled=True)
        validate_mock(config)
        app=create_app(config);app.state.session_factory=fixture.factory
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=backend_port,access_log=False,log_level='error',proxy_headers=False))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        node=shutil.which('node')
        if not node:raise LocalProblem('Node unavailable')
        with httpx.Client(trust_env=False,timeout=15) as client:
            for _ in range(100):
                if server.started:break
                if not thread.is_alive():raise LocalProblem('Isolated backend stopped during startup')
                time.sleep(.1)
            result=client.get(f'http://127.0.0.1:{backend_port}/bot/readiness',headers={'Authorization':'Bearer '+key})
            if result.status_code!=200:raise LocalProblem('Isolated backend readiness failed')
            front_env=dict(os.environ,BICONNECT_ADMIN_BACKEND=f'http://127.0.0.1:{backend_port}',BICONNECT_SIMULATOR_BACKEND=f'http://127.0.0.1:{backend_port}')
            for folder,port in [('admin-dashboard',admin_port),('whatsapp-bot',bot_port)]:
                children.append(subprocess.Popen([node,str(ROOT/folder/'node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port',str(port),'--strictPort'],cwd=ROOT/folder,env=front_env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
            for port in (admin_port,bot_port):
                for attempt in range(100):
                    if any(child.poll() is not None for child in children):raise LocalProblem('Owned Vite process failed')
                    try:
                        if client.get(f'http://127.0.0.1:{port}').status_code==200:break
                    except httpx.HTTPError:pass
                    time.sleep(.1)
                else:raise LocalProblem('Frontend startup timeout')
            if client.get(f'http://127.0.0.1:{bot_port}/api/bot/packages',headers={'Authorization':'Bearer '+key}).status_code!=200:raise LocalProblem('Simulator proxy failed')
            if client.get(f'http://127.0.0.1:{admin_port}/api/admin/me',auth=(config.admin_username,password)).status_code!=200:raise LocalProblem('Admin proxy/auth failed')
        env=dict(os.environ,BICONNECT_M8_BOT_KEY=key,BICONNECT_M8_ADMIN_USER=config.admin_username,BICONNECT_M8_ADMIN_PASSWORD=password,
            BICONNECT_M8_BOT_URL=f'http://127.0.0.1:{bot_port}',BICONNECT_M8_ADMIN_URL=f'http://127.0.0.1:{admin_port}',
            BICONNECT_M8_NETWORK_ID=str(config.ruijie_open_api_group_id))
        result=subprocess.run([node,'node_modules/@playwright/test/cli.js','test','--config','playwright.m8.config.ts'],cwd=ROOT/'whatsapp-bot',env=env)
        print('Isolated runtime: real FastAPI/PostgreSQL + both Vite proxies; fake providers only. No credentials printed.')
        return result.returncode
    finally:
        for child in children:
            child.terminate()
            try:child.wait(10)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        if server:server.should_exit=True
        if thread:thread.join(15)
        if not thread or not thread.is_alive():fixture.doCleanups()
        else:print('Owned test schema retained because test server is still stopping.')

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception:raise SystemExit('Runtime UAT unavailable/failed; check safe port preflight, dependencies and isolated PostgreSQL. No existing process terminated.') from None
