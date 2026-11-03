"""Start local FastAPI + Vite simulator. No external messages or API mutations."""
from pathlib import Path
import getpass
import secrets
import re
import shutil
import subprocess
import sys
import argparse
BACKEND=Path(__file__).resolve().parents[1];ROOT=BACKEND.parent
sys.path.insert(0,str(BACKEND))
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from app.core.config import Settings
from app.core.local_runtime import validate_database,validate_mock,database_readiness,check_ports,LocalProblem
import uvicorn

def main():
    parser=argparse.ArgumentParser(description='Local MOCK simulator; optional authenticated admin on the same backend.')
    parser.add_argument('--with-admin',action='store_true',help='Prompt for local admin credentials; also start dashboard on 5174')
    parser.add_argument('--with-scheduler',action='store_true',help='Also run the owned fake-only durable scheduler; no LIVE provider')
    parser.add_argument('--mode', choices=['mock', 'whatsapp-test'], default='mock', help='No production mode; TEST starts unpaired information-only bridge')
    parser.add_argument('--with-whatsapp-bridge', action='store_true', help='Start private loopback bridge on 8787; no automatic pairing')
    parser.add_argument('--without-worker', action='store_true', help='Keep explicit simulator fulfillment controls only')
    parser.add_argument('--backend-port', type=int, default=8000)
    parser.add_argument('--simulator-port', type=int, default=5176)
    parser.add_argument('--admin-port', type=int, default=5174)
    parser.add_argument('--bridge-port', type=int, default=8787)
    parser.add_argument('--check',action='store_true',help='Read-only port/config/database preflight, no prompts or migration')
    parser.add_argument('--demo',action='store_true',help='BICONNECT_DEMO: persistent isolated PostgreSQL schema, MOCK only')
    parser.add_argument('--demo-profile',type=Path,help='Private isolated demo directory; defaults backend/.private/biconnect-demo')
    parser.add_argument('--run-seconds',type=int,help='Stop owned local services normally after this duration')
    parser.add_argument('--stop-file',type=Path,help='Request graceful shutdown by creating this file')
    args=parser.parse_args()
    if args.run_seconds is not None and args.run_seconds < 1:parser.error('run-seconds must be positive')
    if args.demo and (args.mode!='mock' or args.with_whatsapp_bridge):parser.error('DEMO uses simulator only; WhatsApp bridge is excluded')
    if args.demo_profile and not args.demo:parser.error('demo-profile requires --demo')
    ports=[args.backend_port,args.simulator_port]+([args.admin_port] if args.with_admin else [])+([args.bridge_port] if args.with_whatsapp_bridge else [])
    if len(set(ports))!=len(ports) or any(not 1024<=port<=65535 for port in ports):parser.error('Service ports must be distinct values from1024 to65535')
    if args.mode=='whatsapp-test' and not args.with_whatsapp_bridge: parser.error('whatsapp-test requires --with-whatsapp-bridge')
    local=BACKEND/'.env.bot.local'
    if args.demo:
        from app.core.demo_runtime import prepare_profile,PROFILE,validate_profile
        directory=args.demo_profile or PROFILE
        if args.check:
            local=directory/'profile.env'
            if not local.exists():raise LocalProblem('DEMO_NOT_INITIALIZED: jalankan --demo sekali untuk membuat profil privat.')
        else:
            try:local=prepare_profile(directory)
            except LocalProblem:raise
            except Exception:raise LocalProblem('DEMO_CONFIG_INVALID: periksa profil privat; detail sensitif disembunyikan.') from None
    try:baseline=Settings(_env_file=local) if args.demo else Settings()
    except Exception:raise SystemExit('Konfigurasi environment tidak valid; nilai sensitif disembunyikan.') from None
    if baseline.environment!='development':raise SystemExit('Development environment required; production is blocked.')
    try:
        validate_database(baseline)
        check_ports(ports)
    except LocalProblem as error:raise SystemExit(str(error)) from None
    node=shutil.which('node');vite=ROOT/'whatsapp-bot/node_modules/vite/bin/vite.js'
    if not node or not vite.exists():raise SystemExit('Install Node >=22.12; run npm ci in whatsapp-bot first.')
    if not local.exists():
        if args.check:raise SystemExit('Konfigurasi lokal bot belum tersedia. Jalankan launcher interaktif untuk membuatnya; tidak ada file ditulis oleh --check.')
        key=getpass.getpass('Buat kunci operator lokal (32-128 huruf/angka/underscore/tanda minus): ')
        confirmation=getpass.getpass('Ulangi kunci operator: ')
        if key!=confirmation or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',key):
            raise SystemExit('Kunci tidak cocok atau format tidak valid.')
        data={'BICONNECT_BOT_SIMULATOR_ENABLED':'true','BICONNECT_BOT_SIMULATOR_KEY':key,
            'BICONNECT_BOT_ENCRYPTION_KEY':Fernet.generate_key().decode(),'BICONNECT_BOT_OWNERSHIP_SECRET':secrets.token_urlsafe(32),
            'BICONNECT_DOKU_MOCK_ENABLED':'true','BICONNECT_DOKU_MOCK_WEBHOOK_SECRET':baseline.doku_mock_webhook_secret.get_secret_value() if baseline.doku_mock_webhook_secret and baseline.doku_mock_webhook_secret.get_secret_value() else secrets.token_urlsafe(32),
            'BICONNECT_RUIJIE_MOCK_ENABLED':'true','BICONNECT_RUIJIE_MOCK_ENCRYPTION_KEY':baseline.ruijie_mock_encryption_key.get_secret_value() if baseline.ruijie_mock_encryption_key and baseline.ruijie_mock_encryption_key.get_secret_value() else Fernet.generate_key().decode()}
        # Exclusive create; do not overwrite an existing local configuration.
        with local.open('x',encoding='utf-8') as file:
            file.write('# LOCAL SECRETS - never commit or print this file.\n')
            for name,value in data.items():file.write(name+'="'+value.replace('\\','\\\\').replace('"','\\"')+'"\n')
        del key,confirmation,data
    try:config=Settings(_env_file=local) if args.demo else Settings(_env_file=[BACKEND/'.env',local])
    except Exception:raise SystemExit('Konfigurasi bot lokal tidak valid; detail sensitif disembunyikan.') from None
    if config.environment!='development' or not config.database_url:raise SystemExit('Development database required; credentials omitted.')
    url=make_url(config.database_url.get_secret_value())
    if url.drivername!='postgresql+psycopg' or url.host not in ('localhost','127.0.0.1','::1'):
        raise SystemExit('Launcher requires loopback PostgreSQL development; connection details omitted.')
    try:validate_database(config);validate_mock(config)
    except LocalProblem as error:raise SystemExit(str(error)) from None
    config=config.model_copy(update={'session_recovery_mock_enabled':True,'meta_webhook_test_enabled':False,'bot_legacy_account_test_enabled':False})
    if args.demo:validate_profile(config)
    bridge_env=None
    if args.with_whatsapp_bridge:
        from app.core.bridge_runtime import prepare
        from pydantic import SecretStr
        bridge=ROOT/'whatsapp-bot/bridge'
        if not (bridge/'node_modules/baileys/package.json').exists():raise SystemExit('Run bootstrap_local.py --install or npm ci --ignore-scripts in whatsapp-bot/bridge.')
        version=subprocess.run([node,'--version'],capture_output=True,text=True,check=True).stdout.strip().lstrip('v').split('.')
        if int(version[0])<24:raise SystemExit('Bridge requires Node >=24; no automatic system installation.')
        bridge_env,internal_key,ui_key=prepare(config,BACKEND,args.mode,args.check)
        if not args.check:print('Profil bridge privat siap: kunci tersimpan dipakai ulang; bila belum ada, kunci acak aman dibuat sekali. Nilai tidak ditampilkan.')
        bridge_env['BICONNECT_BRIDGE_BACKEND']=f'http://127.0.0.1:{args.backend_port}'
        bridge_env['BICONNECT_BRIDGE_PORT']=str(args.bridge_port)
        config=config.model_copy(update={'bridge_enabled':True,'bridge_internal_key':SecretStr(internal_key)})
    admin_vite=ROOT/'admin-dashboard/node_modules/vite/bin/vite.js'
    if args.with_admin and not args.check and not args.demo:
        if not admin_vite.exists():raise SystemExit('Run npm ci in admin-dashboard first.')
        from app.core.admin_auth import hash_admin_password
        from pydantic import SecretStr
        username=input('Nama pengguna admin lokal: ').strip()
        if not username.isascii() or not username or ':' in username or len(username)>64:raise SystemExit('Invalid local admin username.')
        password=getpass.getpass('Password admin lokal (12-128 ASCII tanpa spasi): ')
        confirmation=getpass.getpass('Ulangi password: ')
        if password!=confirmation:raise SystemExit('Password tidak cocok.')
        try:encoded=hash_admin_password(password)
        except ValueError:raise SystemExit('Format password admin tidak valid.') from None
        config=config.model_copy(update={'admin_enabled':True,'admin_username':username,'admin_password_hash':SecretStr(encoded),'bot_legacy_account_test_enabled':False})
        del password,confirmation,encoded
    engine=create_engine(config.database_url.get_secret_value(),hide_parameters=True,connect_args={'connect_timeout':3})
    try:
        from sqlalchemy.orm import Session
        with Session(engine) as session:database_readiness(session)
    except LocalProblem as error:raise SystemExit(str(error)) from None
    except Exception:raise SystemExit('Database/schema belum siap. Periksa PostgreSQL dan Alembic lokal; launcher tidak menjalankan migrasi.') from None
    finally:engine.dispose()
    if args.check:
        if args.with_admin and (not config.admin_enabled or not config.admin_username or not config.admin_password_hash):
            raise SystemExit('Database/bot siap; admin belum dikonfigurasi. Launcher interaktif --with-admin meminta credential, bukan membuat akun default.')
        print('Preflight PASS: port, konfigurasi MOCK, database dan revision siap; tidak ada migrasi atau service dimulai.');return
    print(f'SIMULASI LOKAL: http://127.0.0.1:{args.simulator_port} | FastAPI http://127.0.0.1:{args.backend_port}')
    print('Masuk dengan kunci operator yang Anda buat. Tidak ada kredensial dicetak. Ctrl+C untuk berhenti.')
    children=[]
    try:
        from app.main import create_app
        import threading,time,httpx
        server=uvicorn.Server(uvicorn.Config(create_app(config),host='127.0.0.1',port=args.backend_port,proxy_headers=False,access_log=False,log_level='error'))
        server.config.app.state.bridge_ui_key=ui_key if args.with_whatsapp_bridge else None
        server.config.app.state.bridge_port=args.bridge_port
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        for _ in range(100):
            if server.started:break
            if not thread.is_alive():raise LocalProblem('Backend gagal bind/start; periksa port8000. Tidak ada proses existing dihentikan.')
            time.sleep(.1)
        if not server.started:raise LocalProblem('Backend startup timeout.')
        with httpx.Client(trust_env=False,timeout=3) as client:
            result=client.get(f'http://127.0.0.1:{args.backend_port}/bot/readiness',headers={'Authorization':'Bearer '+config.bot_simulator_key.get_secret_value()})
            if result.status_code!=200 or result.json().get('mode')!='MOCK':raise LocalProblem('Backend hidup tetapi layanan MOCK belum ready; frontend tidak dimulai.')
        if not args.without_worker:
            from datetime import datetime,timezone
            from app.services.fulfillment_worker import tick
            scope=local.parent/'worker-since' if args.demo else BACKEND/'.env.worker.local'
            if not scope.exists():
                with scope.open('x',encoding='ascii') as handle:handle.write(datetime.now(timezone.utc).isoformat())
            since=datetime.fromisoformat(scope.read_text(encoding='ascii').strip())
            if since.tzinfo is None:raise LocalProblem('Worker scope timestamp invalid; no orders processed.')
            worker_stop=threading.Event()
            def work():
                while not worker_stop.wait(2):
                    try:
                        with server.config.app.state.session_factory() as session:tick(session,config,since)
                    except Exception:
                        print('Worker MOCK berhenti aman; periksa database dan audit. Tidak ada detail credential dicetak.')
                        worker_stop.set()
            worker=threading.Thread(target=work,daemon=True);worker.start()
            print('Worker fulfillment MOCK aktif; scope persisten, retry maksimal3, tanpa provider nyata.')
        import os
        frontend_env=dict(os.environ,BICONNECT_SIMULATOR_BACKEND=f'http://127.0.0.1:{args.backend_port}',BICONNECT_ADMIN_BACKEND=f'http://127.0.0.1:{args.backend_port}')
        children.append(subprocess.Popen([node,str(vite),'--host','127.0.0.1','--port',str(args.simulator_port),'--strictPort'],cwd=ROOT/'whatsapp-bot',env=frontend_env))
        if args.with_admin:
            children.append(subprocess.Popen([node,str(admin_vite),'--host','127.0.0.1','--port',str(args.admin_port),'--strictPort'],cwd=ROOT/'admin-dashboard',env=frontend_env))
            print(f'Admin lokal: http://127.0.0.1:{args.admin_port} | backend yang sama; tidak ada default credential.')
        if args.with_scheduler:
            # Share this launcher's validated config/session factory rather than
            # reloading a potentially different root .env in a child process.
            from app.services import bot,notifications,network_intelligence
            from app.api.meta_fake import get_cloud_adapter
            from app.db.models import now
            scheduler_stop=threading.Event()
            def schedule():
                while not scheduler_stop.is_set():
                    try:
                        with server.config.app.state.session_factory() as session:
                            with bot.serialize(session):
                                network_intelligence.operational_alerts(session,config,now())
                                notifications.tick(session,config,get_cloud_adapter())
                    except Exception:
                        print('Scheduler MOCK berhenti aman; periksa database/audit. Nilai credential disembunyikan.')
                        scheduler_stop.set();break
                    if scheduler_stop.wait(900):break
            scheduler=threading.Thread(target=schedule,daemon=True);scheduler.start()
            print('Scheduler MOCK aktif; cadence15menit, durable jobs, tidak ada provider LIVE.')
        if args.with_whatsapp_bridge:
            children.append(subprocess.Popen([node,'--experimental-strip-types','src/main.ts'],cwd=ROOT/'whatsapp-bot/bridge',env=bridge_env))
            print(f'Bridge lokal: http://127.0.0.1:{args.bridge_port} | akses memakai kunci UI pada profil privat; pairing belum dimulai.')
        deadline=time.monotonic()+args.run_seconds if args.run_seconds else None
        if args.demo:
            import json
            with httpx.Client(trust_env=False,timeout=1) as client:
                for frontend_port in [args.simulator_port]+([args.admin_port] if args.with_admin else []):
                    for _ in range(150):
                        if any(child.poll() is not None for child in children):raise LocalProblem('DEMO_FRONTEND_EXITED')
                        try:
                            if client.get(f'http://127.0.0.1:{frontend_port}/').status_code==200:break
                        except httpx.HTTPError:pass
                        time.sleep(.1)
                    else:raise LocalProblem('DEMO_FRONTEND_NOT_READY')
            state={'mode':'BICONNECT_DEMO','pid':os.getpid(),'backend_port':args.backend_port,'simulator_port':args.simulator_port,'admin_port':args.admin_port,'stop_file':str(args.stop_file.resolve()) if args.stop_file else None}
            (local.parent/'active.json').write_text(json.dumps(state),encoding='utf-8')
            print('BICONNECT_DEMO READY: provider MOCK, schema terisolasi; tidak ada voucher Wi-Fi nyata.',flush=True)
        while thread.is_alive():
            if (deadline and time.monotonic()>=deadline) or (args.stop_file and args.stop_file.exists()):break
            if 'scheduler_stop' in locals() and scheduler_stop.is_set():raise LocalProblem('Scheduler MOCK berhenti; layanan ditutup aman.')
            if 'worker_stop' in locals() and worker_stop.is_set():raise LocalProblem('Worker MOCK berhenti; layanan ditutup aman.')
            if any(child.poll() is not None for child in children):raise LocalProblem('Frontend berhenti saat startup; periksa dependency/port. Backend milik launcher dihentikan dengan aman.')
            thread.join(.5)
    except KeyboardInterrupt:pass
    except Exception:raise SystemExit('Startup lokal gagal. Periksa port, dependency dan readiness; detail sensitif disembunyikan.') from None
    finally:
        if 'worker_stop' in locals():worker_stop.set()
        if 'scheduler_stop' in locals():scheduler_stop.set()
        if 'scheduler' in locals():scheduler.join(timeout=10)
        if 'worker' in locals():worker.join(timeout=10)
        if args.with_whatsapp_bridge and 'httpx' in locals():
            try:
                with httpx.Client(trust_env=False,timeout=3) as client:
                    client.post(f'http://127.0.0.1:{args.bridge_port}/shutdown',headers={'Authorization':'Bearer '+ui_key},json={'confirmed':True})
            except httpx.HTTPError:pass
        if 'server' in locals():server.should_exit=True
        if 'thread' in locals():thread.join(timeout=10)
        for child in children:
            # Node bridge exits itself after authenticated shutdown; only owned
            # unresponsive children need termination. Vite has no pending jobs.
            if args.with_whatsapp_bridge and child is children[-1]:
                try:child.wait(timeout=10);continue
                except subprocess.TimeoutExpired:pass
            if child.poll() is None:child.terminate()
            try:child.wait(timeout=10)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        if args.demo:
            print('BICONNECT_DEMO STOPPED: semua proses milik launcher ditutup; data tetap tersimpan.',flush=True)
def cli():
    from app.integrations.whatsapp.api_co_id import ProviderProblem
    try:
        if '--demo' in sys.argv:
            from app.integrations.whatsapp.api_co_id_polling import worker_lock
            from app.core.demo_runtime import launcher_lock_path
            private=BACKEND/'.private';private.mkdir(exist_ok=True)
            lock_parser=argparse.ArgumentParser(add_help=False,allow_abbrev=False)
            lock_parser.add_argument('--demo-profile',type=Path)
            selected,_=lock_parser.parse_known_args()
            with worker_lock(launcher_lock_path(selected.demo_profile)):main()
        else:main()
    except LocalProblem as error:
        raise SystemExit('Launcher dihentikan: ' + str(error)) from None
    except ProviderProblem:
        raise SystemExit('Launcher dihentikan: worker untuk profil ini sudah aktif atau koordinasi tidak tersedia. Tidak ada proses existing dihentikan.') from None
    except (EOFError, KeyboardInterrupt):
        raise SystemExit('Launcher dibatalkan. Input terminal tidak tersedia atau dibatalkan; tidak ada nilai credential ditampilkan.') from None


if __name__=='__main__':cli()
