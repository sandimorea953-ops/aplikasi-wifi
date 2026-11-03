"""Explicit isolated Meta pilot launcher. No bootstrap, migration or credential output."""
import argparse,json,sys,time
from pathlib import Path
BACKEND=Path(__file__).resolve().parents[1];sys.path.insert(0,str(BACKEND))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--env-file',type=Path,required=True,help='Private operator-managed pilot configuration; never printed')
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true');mode.add_argument('--ingress',action='store_true');mode.add_argument('--worker',action='store_true')
    mode.add_argument('--report',action='store_true',help='Read-only masked durable outcomes, no token/API call; usable after permit expiry')
    mode.add_argument('--migrate',action='store_true',help='Explicit pilot-only migration on an approved empty/pilot-only local database; never automatic')
    p.add_argument('--watch',action='store_true');p.add_argument('--port',type=int,default=8020)
    a=p.parse_args()
    if not a.env_file.is_file():raise RuntimeError()
    from app.core.config import Settings
    from app.integrations.whatsapp.pilot import authorize,MetaPilotAdapter
    from app.api.meta_pilot import create_ingress,readiness
    config=Settings(_env_file=a.env_file)
    if a.migrate:
        from app.integrations.whatsapp.pilot import validate_database,PilotBlocked
        from sqlalchemy import create_engine,inspect,text
        from alembic.config import Config
        from alembic import command
        engine=create_engine(validate_database(config),hide_parameters=True,connect_args={'connect_timeout':3})
        try:
            with engine.begin() as c:
                c.execute(text("SET LOCAL lock_timeout='3s'"));c.execute(text("SET LOCAL statement_timeout='30s'"))
                tables=set(inspect(c).get_table_names())
                allowed={'meta_pilot_contacts','meta_pilot_events','meta_pilot_outbox','meta_pilot_budget','meta_pilot_alembic_version'}
                schemas=set(inspect(c).get_schema_names())-{'public','information_schema'}
                if tables-allowed or any(not name.startswith('pg_') for name in schemas):raise PilotBlocked('Pilot-only database required')
                cfg=Config(str(BACKEND/'meta_alembic.ini'));cfg.attributes['connection']=c;command.upgrade(cfg,'head')
                if c.execute(text('SELECT version_num FROM meta_pilot_alembic_version')).scalar_one()!='p0001':raise PilotBlocked()
            print('Explicit pilot-only migration p0001 PASS; no main migration or Meta call.')
        finally:engine.dispose()
        return
    if a.report:
        from app.integrations.whatsapp.pilot import validate_database,scope
        from app.integrations.whatsapp.pilot_store import PilotOutbox
        from sqlalchemy import create_engine,select
        engine=create_engine(validate_database(config),hide_parameters=True,connect_args={'connect_timeout':3})
        try:
            with engine.connect() as c:
                c.exec_driver_sql('SET TRANSACTION READ ONLY')
                rows=c.execute(select(PilotOutbox.id,PilotOutbox.status,PilotOutbox.attempts,PilotOutbox.failure,PilotOutbox.delivered_at,PilotOutbox.provider_hash).where(PilotOutbox.scope==scope(config)).limit(50)).mappings().all()
                print(json.dumps({'environment':config.environment,'source':'OFFLINE_FIXTURE' if config.environment=='test' else 'META_PILOT','commerce':False,'jobs':[dict(id=str(r['id']),status=r['status'],attempts=r['attempts'],failure=r['failure'],provider_accepted=bool(r['provider_hash']),delivery_receipt=bool(r['delivered_at']),delivered_at=r['delivered_at'].isoformat() if r['delivered_at'] else None) for r in rows]}))
        finally:engine.dispose()
        return
    authorize(config)
    app=create_ingress(config);factory=app.state.pilot_factory
    readiness(factory,config)
    try:
        if a.check:
            print(json.dumps({'offline_configuration':'PASS','pilot_schema':'p0001','eligibility':'OPERATOR_ATTESTED_REQUIRES_VENDOR_EVIDENCE','sender':'META_TEST_NUMBER','recipient_count':1,'real_delivery':'NOT_TESTED','commerce':False,'real_h1':False}));return
        if a.ingress:
            from app.core.local_runtime import check_ports
            if not 1024<=a.port<=65535:raise RuntimeError()
            check_ports([a.port])
            import uvicorn
            uvicorn.run(app,host='127.0.0.1',port=a.port,access_log=False,proxy_headers=False,log_level='error',limit_concurrency=20,timeout_keep_alive=5)
        else:
            from app.services.meta_pilot import prepare,send_one
            adapter=MetaPilotAdapter(config)
            while True:
                authorize(config);prepare(factory,config);sent=send_one(factory,config,adapter)
                print('Pilot tick: '+('attempt recorded' if sent else 'no eligible send')+'; no credential/recipient/body logged.')
                if not a.watch:break
                time.sleep(5)
    finally:app.state.pilot_engine.dispose()

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except Exception:raise SystemExit('Meta pilot BLOCKED/FAILED. Check private configuration, eligibility, expiry and separate pilot migrations. Sensitive details suppressed; do not blindly retry ambiguous sends.') from None
