"""Operator commands: default read-only/loopback; never issue approval permits."""
import argparse,hashlib,json,os,re,shutil,sqlite3,subprocess,sys
from contextlib import closing
from pathlib import Path
BACKEND=Path(__file__).resolve().parents[1];ROOT=BACKEND.parent
sys.path.insert(0,str(BACKEND))

def private_path(value):
    result=Path(value).resolve();private=(BACKEND/'.private').resolve()
    if not result.is_relative_to(private):raise ValueError('PRIVATE_WORKSPACE_PATH_REQUIRED')
    return result

def safe_probe(base,*,transport=None):
    """Only approved-session caller may invoke this for an external URL."""
    import httpx
    from urllib.parse import urlsplit
    url=urlsplit(base)
    local=url.scheme=='http' and url.hostname=='127.0.0.1' and url.port==8792
    public=url.scheme=='https' and re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com',url.hostname or '') and url.port is None
    if not (local or public) or url.username or url.password or url.query or url.fragment or url.path not in ('','/'):
        raise ValueError('UNAPPROVED_PROBE_ORIGIN')
    with httpx.Client(base_url=base,timeout=5,follow_redirects=False,trust_env=False,transport=transport) as client:
        response=client.post('/webhooks/api-co-id/native',content=b'{}')
        allowed={503:'Native webhook processing disabled',403:'Invalid webhook signature',429:'Webhook rate limited'}
        if response.status_code not in allowed or response.json()!={'detail':allowed[response.status_code]}:raise ValueError('WEBHOOK_IDENTITY_UNVERIFIED')
        result={'POST /webhooks/api-co-id/native':response.status_code}
        for path in ('/docs','/admin','/orders','/health','/openapi.json','/payments','/doku','/'):
            r=client.get(path)
            if r.status_code!=404 or r.json()!={'detail':'Not Found'}:raise ValueError('PUBLIC_ROUTE_ISOLATION_FAILED')
            result['GET '+path]=404
        return result

def preflight(config,*,provider=False):
    import importlib.util
    import httpx
    result={'mode':'READ_ONLY','real_outbound':0,'git_repository':(ROOT/'.git').exists(),
        'python_dependencies':all(importlib.util.find_spec(n) for n in ('fastapi','httpx','cryptography','sqlalchemy','psycopg','uvicorn')),
        'frontend_dependencies':{p:(ROOT/p/'node_modules').is_dir() for p in ('admin-dashboard','whatsapp-bot','public-web')},
        'webhook_mode':config.api_co_id_native_webhook_mode,'native_enabled':config.api_co_id_native_enabled,
        'sender_mode':config.api_co_id_mode,'polling_mode':config.api_co_id_polling_mode,
        'api_key_present':bool(config.api_co_id_api_key),'signing_secret_present':bool(config.api_co_id_webhook_secret),
        'queue_key_present':bool(config.api_co_id_queue_key),'meta_id_present':bool(config.api_co_id_meta_phone_number_id),
        'cloudflared_installed':bool(shutil.which('cloudflared') or Path(r'C:\Program Files (x86)\cloudflared\cloudflared.exe').is_file()),
        'cloudflare_certificate_present':(Path.home()/'.cloudflared/cert.pem').is_file(),
        'managed_domain_ownership':'NOT_ESTABLISHED','biconnect_id_ownership':'NOT_ASSUMED'}
    import socket
    with socket.socket() as sock:result['port_8792_listening']=sock.connect_ex(('127.0.0.1',8792))==0
    if config.environment!='production' and config.database_url:
        from sqlalchemy import create_engine,text
        from sqlalchemy.engine import make_url
        url=make_url(config.database_url.get_secret_value())
        if url.host in ('127.0.0.1','localhost'):
            engine=create_engine(config.database_url.get_secret_value(),hide_parameters=True,connect_args={'connect_timeout':3})
            try:
                with engine.connect() as connection:
                    connection.execute(text('SET TRANSACTION READ ONLY'))
                    result['postgresql']=connection.scalar(text('SELECT 1'))==1
                    result['alembic_revision']=connection.scalar(text('SELECT version_num FROM alembic_version'))
            except Exception:result['postgresql']='UNAVAILABLE_OR_SCHEMA_UNVERIFIED'
            finally:engine.dispose()
        else:result['postgresql']='NON_LOOPBACK_NOT_CONTACTED'
    old=BACKEND/'.private/api-co-id-polling.sqlite'
    if old.exists():
        with closing(sqlite3.connect(old.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            def meta(key):
                row=db.execute('SELECT value FROM polling_meta WHERE key=?',(key,)).fetchone();return row[0] if row else None
            result['legacy_checkpoint_prepared']=bool(meta('prepared'))
            result['legacy_attempts']=int(meta('attempts') or 0)
            result['legacy_stop']=meta('stopped')=='1'
            result['legacy_ambiguous']=db.execute("SELECT count(*) FROM polling_events WHERE status IN ('SENDING','UNKNOWN')").fetchone()[0]
            result['legacy_lifecycle']=db.execute('SELECT state,reason FROM polling_lifecycle ORDER BY seq DESC LIMIT 1').fetchone()
    if provider:
        if config.environment!='development' or not config.api_co_id_api_key:raise ValueError('READ_ONLY_PROVIDER_CONFIGURATION_DENIED')
        with httpx.Client(timeout=8,trust_env=False,follow_redirects=False,headers={'Authorization':'Bearer '+config.api_co_id_api_key.get_secret_value()}) as client:
            r=client.get('https://chat.api.co.id/api/v1/public/phone-numbers');result['provider_account_http']=r.status_code
            if r.status_code==200:
                body=r.json();records=body.get('data',[]) if body.get('success') is True else []
                matching=[v for v in records if v.get('id')==config.api_co_id_phone_number_id]
                result['sender_record_match']=len(matching)==1
                result['sender_e164_match']=len(matching)==1 and re.sub(r'\D','',matching[0].get('display_phone_number',''))==config.api_co_id_sender_e164.get_secret_value()
                result['provider_connected']=len(matching)==1 and matching[0].get('connection_status')=='connected'
                result['provider_identity_hash']=hashlib.sha256(matching[0].get('verified_name','').encode()).hexdigest()[:12] if len(matching)==1 else None
                result['sender_mask']='628***4667' if result['sender_e164_match'] and config.api_co_id_sender_e164.get_secret_value().endswith('4667') else 'UNVERIFIED'
                result['tester_mask']='628***4660' if config.api_co_id_test_recipient and config.api_co_id_test_recipient.get_secret_value().endswith('4660') else 'UNVERIFIED'
            r=client.get('https://chat.api.co.id/api/v1/public/webhooks');result['provider_webhooks_http']=r.status_code
            if r.status_code==200:
                values=r.json().get('data',[]);result['provider_webhook_count']=len(values);result['provider_active_webhooks']=sum(v.get('is_active') is True for v in values)
    result['external_actions']='APPROVAL_REQUIRED';return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','test','standby','capture','pilot-ingress','pilot','shape','expire-captures','https-check','verify-provider','stop','emergency-stop','rollback','full-regression'])
    parser.add_argument('--env-file',type=Path,default=BACKEND/'.env')
    parser.add_argument('--permit',type=Path)
    parser.add_argument('--approval',type=Path)
    parser.add_argument('--session-dir',type=Path)
    parser.add_argument('--provider-readonly',action='store_true')
    parser.add_argument('--approve-ingress',action='store_true');parser.add_argument('--approve-send',action='store_true')
    parser.add_argument('--run-seconds',type=int,default=600)
    args=parser.parse_args()
    directory=private_path(args.session_dir) if args.session_dir else BACKEND/'.private/native-webhook-operator'
    stop=directory/'stop.request'
    if args.action in ('stop','emergency-stop','rollback'):
        directory.mkdir(parents=True,exist_ok=True);stop.write_text('Operator requested stop',encoding='utf-8')
        print(json.dumps({'state':'STOP_REQUESTED','scope':'OWNED_SESSION_STOP_MARKER_ONLY','provider_disable':'MANUAL_CRM_REQUIRED','processes_killed':0}));return 0
    if args.action in ('test','full-regression'):
        script=[sys.executable,'scripts/run_full_acceptance.py'] if args.action=='full-regression' else [sys.executable,'-m','unittest','discover','-s','tests','-p','test_native*.py','-v']
        return subprocess.run(script,cwd=BACKEND).returncode
    if args.action=='standby':
        directory.mkdir(parents=True,exist_ok=True)
        return subprocess.run([sys.executable,'scripts/run_api_co_id_native_webhook.py','--standby','--run-seconds',str(args.run_seconds),'--stop-file',str(stop)],cwd=BACKEND).returncode
    from app.core.config import Settings
    config=Settings(_env_file=args.env_file)
    if args.action=='preflight':print(json.dumps(preflight(config,provider=args.provider_readonly)));return 0
    if args.action=='shape':
        from app.integrations.whatsapp.api_co_id_native_webhook import capture_shape_report
        print(json.dumps(capture_shape_report(BACKEND/'.private/api-co-id-native-webhook.sqlite',config)));return 0
    if args.action=='expire-captures':
        from app.integrations.whatsapp.api_co_id_native_webhook import WebhookInbox
        path=BACKEND/'.private/api-co-id-native-webhook.sqlite'
        if not path.exists():print(json.dumps({'expired':0,'database_created':False}));return 0
        print(json.dumps({'expired':WebhookInbox(path,config).expire_captures(),'audit_preserved':True}));return 0
    if args.action in ('https-check','verify-provider'):
        from scripts.run_native_webhook_https import read_public_approval
        if not args.approval or not args.session_dir:raise ValueError('APPROVED_SESSION_REQUIRED')
        approval=read_public_approval(args.approval,config)
        state=json.loads((directory/'status.json').read_text(encoding='utf-8'))
        if state.get('approval_id')!=approval['id'] or state.get('kind')!='BICONNECT_NATIVE_HTTPS':raise ValueError('OWNED_SESSION_REQUIRED')
        if args.action=='https-check':print(json.dumps(safe_probe(state['origin_public'])));return 0
        import httpx
        with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as c:
            r=c.get('https://chat.api.co.id/api/v1/public/webhooks',headers={'Authorization':'Bearer '+config.api_co_id_api_key.get_secret_value()})
            if r.status_code!=200:raise ValueError('PROVIDER_GET_FAILED')
            matches=[v for v in r.json()['data'] if v.get('url')==state['origin_public']+'/webhooks/api-co-id/native']
            print(json.dumps({'matching_endpoints':len(matches),'active':len(matches)==1 and matches[0].get('is_active') is True,'scope_correct':len(matches)==1 and matches[0].get('events')==['message.received'] and matches[0].get('channels')==['whatsapp']}));return 0
    if args.permit is None:raise ValueError('FRESH_PERMIT_REQUIRED')
    directory.mkdir(parents=True,exist_ok=True)
    command=[sys.executable,'scripts/run_api_co_id_native_webhook.py','--env-file',str(args.env_file),'--permit',str(private_path(args.permit)),
        '--run-seconds',str(args.run_seconds),'--stop-file',str(stop),'--'+('worker' if args.action=='pilot' else args.action)]
    if args.approve_ingress:command+=['--approve-ingress']
    if args.approve_send:command+=['--approve-send']
    return subprocess.run(command,cwd=BACKEND).returncode

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception:print(json.dumps({'status':'OPERATOR_ACTION_BLOCKED','detail':'CHECK_PRIVATE_SCOPE_APPROVAL_AND_HEALTH','outbound':None}));raise SystemExit(2)
