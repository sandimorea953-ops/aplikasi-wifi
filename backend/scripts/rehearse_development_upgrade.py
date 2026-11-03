"""Explicit local Compose backup/restore/rehearsal; opt-in additive development upgrade.

Never called by startup. No credentials in CLI/output. Backups are retained privately.
Requires Windows, the project's postgres:17 Compose service and mock-only records.
"""
import argparse,datetime,hashlib,json,os,re,subprocess,sys,uuid
from pathlib import Path
BACKEND=Path(__file__).resolve().parents[1];ROOT=BACKEND.parent
sys.path.insert(0,str(BACKEND))
from sqlalchemy import create_engine,inspect,text
from alembic import command
from alembic.config import Config
from app.core.config import Settings
from app.core.local_runtime import validate_database,LocalProblem,required_revision
from app.integrations.ruijie_open_api.operational_offline import verify_audit_integrity

DOCKER=Path('C:/Program Files/Docker/Docker/resources/bin/docker.exe')
CONTAINER='biconnect-postgres-1'


def docker(*args,stdin=None,stdout=None):
    result=subprocess.run([str(DOCKER),*args],stdin=stdin,stdout=stdout or subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
    if result.returncode:raise LocalProblem('Local Docker backup/restore command failed; secret-bearing stderr suppressed.')
    return result.stdout


def snapshot(c):
    result={}
    for table in inspect(c).get_table_names(schema='public'):
        # Only row counts/digests leave PostgreSQL; no customer values are printed.
        name=c.dialect.identifier_preparer.quote_identifier(table)
        row=c.execute(text(f"SELECT count(*),md5(coalesce(string_agg(h,'' ORDER BY h),'')) FROM (SELECT md5(row_to_json(t)::text) h FROM public.{name} t) x")).one()
        result[table]=dict(rows=row[0],digest=row[1])
    return result


def assert_mock_database(c):
    checks=["SELECT count(*) FROM payments WHERE provider <> 'doku_mock'",
        "SELECT count(*) FROM hotspot_credentials",
        "SELECT count(*) FROM orders o WHERE status='PAID' AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.order_id=o.id AND p.provider='doku_mock' AND p.status='SUCCESS')",
        "SELECT count(*) FROM mock_credential_deliveries WHERE status NOT LIKE 'MOCK_%'",
        "SELECT count(*) FROM meta_disabled_inbox",
        "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND (state <> 'idle' OR xact_start IS NOT NULL)"]
    if any(c.execute(text(q)).scalar_one()!=0 for q in checks):
        raise LocalProblem('Non-mock records or concurrent transaction detected; main upgrade denied.')
    if c.execute(text('SELECT version_num FROM public.alembic_version')).scalar_one()!='0013':
        raise LocalProblem('This explicit rehearsal applies only to0013; do not repeat after completion.')


def schema_valid(c):
    for q in ["SELECT count(*) FROM pg_constraint WHERE connamespace='public'::regnamespace AND NOT convalidated",
              "SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid WHERE c.relnamespace='public'::regnamespace AND (NOT indisvalid OR NOT indisready)"]:
        if c.execute(text(q)).scalar_one():raise LocalProblem('Invalid constraint/index; stop and inspect.')


def migrate(e):
    cfg=Config(str(BACKEND/'alembic.ini'))
    with e.begin() as c:
        c.execute(text("SET LOCAL lock_timeout='3s'"));c.execute(text("SET LOCAL statement_timeout='30s'"))
        cfg.attributes['connection']=c;command.upgrade(cfg,'0014')


def protect(directory):
    if os.name!='nt':raise LocalProblem('This local Compose workflow requires Windows ACL protection.')
    result=subprocess.run(['whoami','/user','/fo','csv','/nh'],capture_output=True,text=True,check=True)
    sid=re.search(r'S-1-\d+(?:-\d+)+',result.stdout)
    if not sid:raise LocalProblem('Cannot validate local backup ACL owner.')
    result=subprocess.run(['icacls',str(directory),'/inheritance:r','/grant:r','*'+sid[0]+':(OI)(CI)F'],capture_output=True)
    if result.returncode:raise LocalProblem('Cannot restrict backup directory ACL.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upgrade-development',action='store_true',help='Conditional authorization: after successful rehearsal, apply0014 to proven local mock-only Compose database')
    args=parser.parse_args();config=Settings();url=validate_database(config)
    if config.environment!='development' or config.ruijie_production_enabled or config.ruijie_open_api_transport_mode!='MOCK' or config.midtrans_enabled:
        raise LocalProblem('Unsafe provider/environment configuration; denied.')
    if required_revision()!='0014' or not DOCKER.exists():raise LocalProblem('Expected head0014 and Docker Desktop tooling required.')
    info=json.loads(docker('inspect',CONTAINER))[0];labels=info['Config'].get('Labels',{})
    if (info['Config']['Image']!='postgres:17' or labels.get('com.docker.compose.service')!='postgres'
        or Path(labels.get('com.docker.compose.project.working_dir','')).resolve()!=ROOT.resolve()
        or info['HostConfig']['PortBindings'].get('5432/tcp')!=[{'HostIp':'127.0.0.1','HostPort':str(url.port or 5432)}]):
        raise LocalProblem('Compose ownership/loopback binding not proven.')
    env=dict(item.split('=',1) for item in info['Config']['Env'] if '=' in item)
    if env.get('POSTGRES_DB')!=url.database or env.get('POSTGRES_USER')!=url.username:raise LocalProblem('Container/backend identity mismatch.')
    engine=create_engine(url,hide_parameters=True,connect_args={'connect_timeout':3})
    isolated='biconnect_rehearsal_'+uuid.uuid4().hex
    target=create_engine(url.set(database=isolated),hide_parameters=True,connect_args={'connect_timeout':3})
    directory=ROOT/'.private'/'backups'/('completion-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
    directory.mkdir(parents=True,exist_ok=False);protect(directory)
    manifest={'mode':'DEVELOPMENT_MOCK_ONLY','main_upgrade':'NOT_ATTEMPTED','backup':'PENDING','restore':'PENDING','migration_rehearsal':'PENDING'}
    created=False
    try:
        with engine.connect() as c:
            c.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
            assert_mock_database(c);schema_valid(c)
            cluster=str(c.execute(text('SELECT system_identifier FROM pg_control_system()')).scalar_one())
            actual=docker('exec',CONTAINER,'psql','-At','-U',url.username,'-d',url.database,'-c','SELECT system_identifier FROM pg_control_system()').decode().strip()
            if actual!=cluster:raise LocalProblem('Container/backend cluster mismatch.')
            before=snapshot(c);snapshot_id=c.execute(text('SELECT pg_export_snapshot()')).scalar_one()
            archive=directory/'development-0013.dump'
            with archive.open('xb') as output:
                docker('exec',CONTAINER,'pg_dump','-U',url.username,'-d',url.database,'--format=custom','--snapshot='+snapshot_id,stdout=output)
            manifest.update(backup='PASS',backup_bytes=archive.stat().st_size,backup_sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
        verify_audit_integrity(engine)
        with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as c:c.execute(text('CREATE DATABASE '+isolated+' TEMPLATE template0'));created=True
        with archive.open('rb') as data:
            docker('exec','-i',CONTAINER,'pg_restore','-U',url.username,'-d',isolated,'--exit-on-error','--no-owner','--no-privileges',stdin=data)
        with target.connect() as c:
            if snapshot(c)!=before:raise LocalProblem('Restore row counts/digests differ from consistent backup.')
            schema_valid(c)
        manifest['restored_audit']=verify_audit_integrity(target);manifest['restore']='PASS'
        migrate(target)
        with target.connect() as c:
            after=snapshot(c);schema_valid(c)
            if any(after.get(k)!=v for k,v in before.items() if k!='alembic_version'):raise LocalProblem('Existing data changed during rehearsal.')
            if c.execute(text('SELECT version_num FROM alembic_version')).scalar_one()!='0014':raise LocalProblem('Rehearsal revision mismatch.')
            from sqlalchemy.orm import Session
            from app.core.local_runtime import database_readiness
            database_readiness(Session(c))
            manifest['new_tables']=sorted(set(after)-set(before))
        manifest.update(migration_rehearsal='PASS',existing_tables_preserved=len(before)-1)
        if args.upgrade_development:
            # Serialize the final no-change check and additive DDL. No network call is made while locked.
            cfg=Config(str(BACKEND/'alembic.ini'))
            with engine.begin() as c:
                c.execute(text("SET LOCAL lock_timeout='3s'"));c.execute(text("SET LOCAL statement_timeout='30s'"))
                tables=','.join('public.'+c.dialect.identifier_preparer.quote_identifier(t) for t in sorted(before))
                c.execute(text('LOCK TABLE '+tables+' IN SHARE MODE NOWAIT'))
                assert_mock_database(c)
                if snapshot(c)!=before:raise LocalProblem('Database changed since backup; main upgrade denied.')
                cfg.attributes['connection']=c;command.upgrade(cfg,'0014')
            manifest['main_upgrade']='COMMITTED_VERIFICATION_PENDING'
            with engine.connect() as c:
                after=snapshot(c);schema_valid(c)
                if any(after.get(k)!=v for k,v in before.items() if k!='alembic_version'):raise LocalProblem('Main existing-data verification failed; preserve backup, reconcile manually.')
                if c.execute(text('SELECT version_num FROM alembic_version')).scalar_one()!='0014':raise LocalProblem('Main revision verification failed.')
            manifest['main_audit']=verify_audit_integrity(engine);manifest['main_upgrade']='PASS'
        manifest['status']='PASS'
        print('Backup PASS; isolated restore PASS;0013->0014 rehearsal PASS; main upgrade '+manifest['main_upgrade']+'. Private artifacts retained; no secrets printed.')
    finally:
        (directory/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
        target.dispose()
        if created:
            # Only our fresh, randomly named rehearsal DB. Never terminate other sessions or drop a pre-existing database.
            with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as c:c.execute(text('DROP DATABASE '+isolated))
        engine.dispose()


if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('Database workflow BLOCKED/FAILED. Backup retained if created; inspect private manifest. No credential/error payload printed; do not blindly retry a possibly committed upgrade.') from None
