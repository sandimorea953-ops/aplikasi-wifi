"""One-command M8: safe preflight, isolated tests, frontend/build/browser, JSON report.

No operational migrations, provider requests, process termination or deployment.
"""
import argparse,datetime,importlib.util,json,os,re,shutil,subprocess,sys,time
from pathlib import Path
BACKEND=Path(__file__).resolve().parents[1];ROOT=BACKEND.parent
sys.path.insert(0,str(BACKEND))


def safe_log(value):
    value=re.sub(r'postgres(?:ql)?(?:\+psycopg)?://[^\s]+','[REDACTED_DATABASE_URL]',value)
    value=re.sub(r'gAAAA[A-Za-z0-9_-]+','[REDACTED_ENCRYPTED_VALUE]',value)
    return value


def main():
    parser=argparse.ArgumentParser(description='Complete offline M8 acceptance, isolated DB only; no operational migration.')
    parser.add_argument('--sqlite-only',action='store_true',help='Backend SQLite only; PostgreSQL/runtime/browser prerequisites explicitly blocked')
    args=parser.parse_args()
    from app.core.config import Settings
    from app.core.local_runtime import validate_database,LocalProblem,check_ports
    try:
        settings=Settings()
        if settings.environment=='production' or settings.ruijie_production_enabled or settings.ruijie_open_api_transport_mode!='MOCK':raise LocalProblem('Production/LIVE configuration denied')
        for name in ('fastapi','sqlalchemy','alembic','httpx','pydantic_settings','psycopg','cryptography'):
            if importlib.util.find_spec(name) is None:raise LocalProblem('Missing dependency: '+name)
        node=shutil.which('node')
        if not node:raise LocalProblem('Node unavailable')
        version=subprocess.run([node,'--version'],capture_output=True,text=True,check=True).stdout.strip().lstrip('v').split('.')
        if int(version[0])<24:raise LocalProblem('Node >=24 required for the encrypted SQLite bridge')
        npm=Path(node).parent/'node_modules/npm/bin/npm-cli.js'
        if not npm.exists():raise LocalProblem('npm CLI unavailable; install compatible Node/npm locally')
        for folder in ('admin-dashboard','whatsapp-bot','public-web','whatsapp-bot/bridge'):
            if not (ROOT/folder/'node_modules').is_dir():raise LocalProblem('Run npm ci in '+folder)
        env=dict(os.environ)
        if not args.sqlite_only:
            validate_database(settings)
            env['BICONNECT_TEST_POSTGRES_URL']=settings.database_url.get_secret_value()
            check_ports([4175,4176,4173,8011])
            from sqlalchemy import create_engine,text
            engine=create_engine(settings.database_url.get_secret_value(),hide_parameters=True,connect_args={'connect_timeout':3})
            try:
                with engine.connect() as connection:connection.execute(text('SELECT 1'))
            finally:engine.dispose()
        else:env.pop('BICONNECT_TEST_POSTGRES_URL',None)
    except Exception:
        print('Safety preflight BLOCKED: check development-only loopback DB, dependency installs and free local ports. No secret values or process commands printed.');return 2
    output=BACKEND/'test-output'/('m8-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'));output.mkdir(parents=True,exist_ok=False)
    steps=[]
    def run(name,command,cwd):
        started=time.monotonic();path=output/(name+'.log')
        with path.open('w',encoding='utf-8') as handle:
            result=subprocess.run(command,cwd=cwd,env=env,stdout=handle,stderr=subprocess.STDOUT)
        raw=path.read_text(encoding='utf-8',errors='replace');path.write_text(safe_log(raw),encoding='utf-8')
        ran=re.search(r'Ran (\d+) tests in ([\d.]+)s',raw)
        browser=re.search(r'(\d+) passed \(',raw)
        unit=re.search(r'(?:ℹ |# )tests (\d+)',raw)
        steps.append(dict(name=name,status='PASS' if result.returncode==0 else 'FAIL',exit_code=result.returncode,
            seconds=round(time.monotonic()-started,3),tests=int(ran[1]) if ran else int(browser[1]) if browser else int(unit[1]) if unit else None,
            failures=sum(int(n) for n in re.findall(r'failures=(\d+)',raw)),errors=sum(int(n) for n in re.findall(r'errors=(\d+)',raw)),
            skipped=sum(int(n) for n in re.findall(r'skipped=(\d+)',raw)),log=path.name))
        print(name+': '+steps[-1]['status'],flush=True)
    run('backend',[sys.executable,'scripts/run_postgres_tests.py'] if not args.sqlite_only else [sys.executable,'-m','unittest','discover','-s','tests'],BACKEND)
    run('sqlite-m7',[sys.executable,'scripts/run_m7.py'],BACKEND)
    if not args.sqlite_only:run('postgres-m7',[sys.executable,'scripts/run_m7.py','--postgres'],BACKEND)
    for folder in ('admin-dashboard','whatsapp-bot','public-web'):
        tasks=['typecheck','lint','test:unit','build','check:bundle']+(['check:catalog'] if folder=='public-web' else [])
        if not args.sqlite_only or folder!='whatsapp-bot':tasks.append('test')
        for task in tasks:run(folder+'-'+task.replace(':','-'),[node,str(npm),'run',task],ROOT/folder)
    for task in ('typecheck','lint','test','build'):
        run('whatsapp-bridge-'+task,[node,str(npm),'run',task],ROOT/'whatsapp-bot/bridge')
    if not args.sqlite_only:
        run('actual-runtime-uat',[sys.executable,'scripts/verify_local_runtime.py'],BACKEND)
        run('bridge-runtime-uat',[sys.executable,'scripts/verify_bridge_runtime.py'],BACKEND)
        run('launcher-runtime-uat',[sys.executable,'scripts/verify_launcher_runtime.py'],BACKEND)
    report={'mode':'OFFLINE_MOCK','status':'PASS_OFFLINE' if all(s['status']=='PASS' for s in steps) and not args.sqlite_only else 'PARTIAL',
        'production_readiness':'BLOCKED','external_provider_calls':'NOT_AUTHORIZED_NOT_ATTEMPTED',
        'postgres_runtime':'BLOCKED_BY_SQLITE_ONLY' if args.sqlite_only else 'SEE_STEPS','steps':steps}
    (output/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Report: '+str(output/'summary.json'))
    return 0 if report['status']=='PASS_OFFLINE' else 1

if __name__=='__main__':raise SystemExit(main())
