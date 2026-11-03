"""Actual persistent BICONNECT_DEMO UAT, owned schema and fake providers only."""
import json
import secrets
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
import httpx
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from app.core.config import Settings
from app.core.demo_runtime import prepare_profile
from app.db.models import Order, Payment, VoucherInventory, MockHotspotVoucher, MockCredentialDelivery
from app.domain.packages import PACKAGES
from app.core.security import is_valid_hotspot_password


def main():
    profile = BACKEND / '.private' / ('biconnect-demo-uat-' + uuid.uuid4().hex)
    username = 'uat-' + uuid.uuid4().hex[:12]
    password, operator = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    path = prepare_profile(profile, credentials=(username, password, operator))
    config = Settings(_env_file=path)
    def port():
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0)); return probe.getsockname()[1]
    ports = [port() for _ in range(3)]
    backend, simulator, admin = ports
    process = None
    with httpx.Client(trust_env=False, timeout=10) as client:
        def start(index):
            stop = profile / ('uat-' + str(index) + '.stop')
            log = (profile / ('runtime-' + str(index) + '.log')).open('w', encoding='utf-8')
            child = subprocess.Popen([sys.executable, str(BACKEND/'scripts/run_bot_local.py'), '--demo',
                '--demo-profile', str(profile), '--with-admin', '--with-scheduler', '--backend-port', str(backend),
                '--simulator-port', str(simulator), '--admin-port', str(admin), '--stop-file', str(stop),
                '--run-seconds', '120'], cwd=BACKEND, stdout=log, stderr=subprocess.STDOUT)
            log.close()
            for _ in range(200):
                if child.poll() is not None: raise RuntimeError('DEMO_UAT_STARTUP_FAILED')
                try:
                    if all(client.get(f'http://127.0.0.1:{p}/').status_code == 200 for p in (simulator,admin)):
                        return child, stop
                except httpx.HTTPError: pass
                time.sleep(.1)
            raise RuntimeError('DEMO_UAT_STARTUP_TIMEOUT')
        def stop(child, marker):
            marker.write_text('UAT graceful shutdown', encoding='ascii')
            assert child.wait(timeout=40) == 0
            for p in ports:
                with socket.socket() as probe: assert probe.connect_ex(('127.0.0.1',p)) != 0
        try:
            process, marker = start(1)
            op = {'Authorization': 'Bearer ' + operator}
            base = f'http://127.0.0.1:{simulator}/api/bot'
            assert client.get(f'http://127.0.0.1:{backend}/health').status_code == 200
            assert client.get(f'http://127.0.0.1:{admin}/api/admin/orders').status_code == 401
            auth = (username,password)
            created = client.post(base+'/voucher-sessions', headers=op, json={'label':'Persistent DEMO UAT'}).json()
            session_path = base+'/sessions/'+created['id']
            headers = {**op, 'X-Bot-Session':created['token']}
            for text in ('Halo','Paket','6','konfirmasi'):
                body = {'text':text,'message_id':uuid.uuid4().hex}
                assert client.post(session_path+'/messages', headers=headers,json=body).status_code == 200
                assert client.post(session_path+'/messages', headers=headers,json=body).status_code == 200
            state = client.get(session_path,headers=headers).json()
            order = state['order']['order_id']
            assert state['order']['amount_idr'] == 6000
            assert 'username' not in state
            for _ in range(2):
                assert client.post(session_path+'/simulate-payment',headers=headers,
                    json={'status':'SUCCESS','event_id':'demo-uat-paid'}).status_code == 200
            for _ in range(100):
                state = client.get(session_path,headers=headers).json()
                if state['order']['stage'] == 'MOCK_DELIVERED': break
                time.sleep(.2)
            assert state['order']['stage'] == 'MOCK_DELIVERED'
            revealed=client.get(session_path+'/vouchers/'+state['order']['voucher_id']+'/mock-code',headers=headers)
            assert revealed.status_code==200 and is_valid_hotspot_password(revealed.json()['code'])
            assert revealed.headers['cache-control']=='no-store'
            detail = client.get(f'http://127.0.0.1:{admin}/api/admin/orders/{order}',auth=auth)
            assert detail.status_code == 200
            assert detail.json()['payments'][0]['verified'] is True
            overview = client.get(f'http://127.0.0.1:{admin}/api/admin/overview',auth=auth).json()
            assert overview['real_revenue_idr'] == 0 and overview['simulation_revenue_idr'] == 6000
            assert len(PACKAGES)==8
            catalog=client.get(base+'/packages',headers=op).json()
            assert {p['code'] for p in catalog}=={p.code for p in PACKAGES}
            examples=[{'package_code':'8JAM_2GB','order_id':order,'voucher_id':state['order']['voucher_id']}]
            for package in PACKAGES:
                if package.code=='8JAM_2GB':continue
                actor=client.post(base+'/voucher-sessions',headers=op,json={'label':'M9 '+package.code}).json()
                other_path=base+'/sessions/'+actor['id'];other_headers={**op,'X-Bot-Session':actor['token']}
                for text in ('Halo min','Paket',package.code,'Beli','konfirmasi'):
                    response=client.post(other_path+'/messages',headers=other_headers,json={'text':text,'message_id':uuid.uuid4().hex})
                    assert response.status_code==200
                pending=client.get(other_path,headers=other_headers).json()['order']
                assert pending['amount_idr']==package.price_idr
                assert client.post(other_path+'/simulate-payment',headers=other_headers,json={'status':'SUCCESS','event_id':'m9-'+package.code}).status_code==200
                for _ in range(100):
                    delivered=client.get(other_path,headers=other_headers).json()['order']
                    if delivered['stage']=='MOCK_DELIVERED':break
                    time.sleep(.2)
                assert delivered['stage']=='MOCK_DELIVERED'
                revealed=client.get(other_path+'/vouchers/'+delivered['voucher_id']+'/mock-code',headers=other_headers)
                assert revealed.status_code==200 and is_valid_hotspot_password(revealed.json()['code'])
                assert revealed.headers['cache-control']=='no-store'
                for text in ('Status','Riwayat 1'):
                    response=client.post(other_path+'/messages',headers=other_headers,json={'text':text,'message_id':uuid.uuid4().hex})
                    assert response.status_code==200 and package.code in response.json()['reply']
                examples.append({'package_code':package.code,'order_id':delivered['order_id'],'voucher_id':delivered['voucher_id']})
            assert client.get(f'http://127.0.0.1:{admin}/api/admin/overview',auth=auth).json()['simulation_revenue_idr']==sum(p.price_idr for p in PACKAGES)
            stop(process, marker); process = None
            process, marker = start(2)
            assert client.get(session_path,headers=headers).json()['order']['stage'] == 'MOCK_DELIVERED'
            assert client.post(session_path+'/simulate-payment',headers=headers,
                json={'status':'SUCCESS','event_id':'demo-uat-paid'}).status_code==200
            time.sleep(2.2)  # allow the actual restarted worker to observe any replay
            engine = create_engine(config.database_url.get_secret_value(),hide_parameters=True)
            try:
                with Session(engine) as db:
                    for model in (Order,Payment,VoucherInventory,MockHotspotVoucher,MockCredentialDelivery):
                        assert db.scalar(select(func.count()).select_from(model)) == 8
            finally: engine.dispose()
            stop(process, marker); process = None
            report = {'status':'HANDS_ON_READY','mode':'BICONNECT_DEMO','database':'POSTGRESQL_ISOLATED_SCHEMA',
                'menu':'PASS','numeric_selection':'PASS','order':'PASS','payment':'MOCK_SUCCESS',
                'voucher':'MOCK_DELIVERED','admin':'PASS','duplicate_messages':'PASS','duplicate_payment':'PASS',
                'restart_persistence':'PASS','single_voucher_per_order':'PASS','eight_package_journeys':examples,'graceful_stop_ports_closed':'PASS',
                'real_provider_calls':0}
            (profile/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(json.dumps(report)); print('Private UAT evidence: '+str(profile/'result.json'))
            return 0
        finally:
            if process and process.poll() is None:
                marker.write_text('UAT cleanup',encoding='ascii')
                try: process.wait(timeout=40)
                except subprocess.TimeoutExpired: process.terminate(); process.wait(timeout=10)


if __name__ == '__main__':
    try: raise SystemExit(main())
    except Exception as error:
        import traceback
        frame = traceback.extract_tb(error.__traceback__)[-1]
        print('DEMO_UAT_FAILURE_CODE='+type(error).__name__+'; function='+frame.name+'; line='+str(frame.lineno))
        raise SystemExit('DEMO_UAT_FAILED: private runtime logs retained; values suppressed.') from None
