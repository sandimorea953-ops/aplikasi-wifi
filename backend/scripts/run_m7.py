"""M7 acceptance or explicitly requested local fake-only periodic scheduler."""
import argparse
from pathlib import Path
import sys,time,os,unittest
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND));sys.path.insert(0,str(BACKEND/'tests'))


def main():
    parser=argparse.ArgumentParser(description='M7 OFFLINE only: isolated acceptance by default; no live transports.')
    parser.add_argument('--postgres',action='store_true',help='Use isolated schemas in configured local development PostgreSQL')
    parser.add_argument('--scheduler',action='store_true',help='Explicitly run fake scheduler against your configured MOCK development DB')
    parser.add_argument('--watch',action='store_true',help='With --scheduler, repeat every 15 minutes')
    args=parser.parse_args()
    if args.scheduler or args.postgres:
        from app.core.config import Settings
        from sqlalchemy.engine import make_url
        settings=Settings(_env_file=[BACKEND/'.env',BACKEND/'.env.bot.local'])
        if settings.environment!='development' or not settings.database_url:
            print('Local development PostgreSQL required; connection details omitted.');return 1
        url=settings.database_url.get_secret_value();parsed=make_url(url)
        if parsed.drivername!='postgresql+psycopg' or parsed.host not in ('localhost','127.0.0.1','::1'):
            print('Loopback development PostgreSQL only.');return 1
    if args.scheduler:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.services import bot,notifications,network_intelligence,voucher_purchase
        from app.api.meta_fake import get_cloud_adapter
        from app.db.models import now
        voucher_purchase.ensure_mock(settings)
        if not settings.bot_encryption_key or not settings.bot_ownership_secret:print('Local MOCK bot configuration required.');return 1
        engine=create_engine(url,hide_parameters=True,pool_pre_ping=True);factory=sessionmaker(engine,expire_on_commit=False)
        from app.core.local_runtime import validate_database,validate_mock,database_readiness,LocalProblem
        try:
            validate_database(settings);validate_mock(settings)
            with factory() as session:database_readiness(session)
        except Exception:
            engine.dispose();print('Scheduler BLOCKED: konfigurasi MOCK/database/schema belum siap. Tidak ada tick atau migrasi dijalankan.');return 1
        print('MOCK scheduler only. Existing migrated development DB; no migrations or LIVE calls. Ctrl+C to stop.')
        try:
            while True:
                with factory() as session:
                    with bot.serialize(session):
                        network_intelligence.operational_alerts(session,settings,now())
                        notifications.tick(session,settings,get_cloud_adapter())
                print('MOCK tick complete; no credentials or customer codes printed.')
                if not args.watch:break
                time.sleep(900)
        except KeyboardInterrupt:pass
        except Exception:
            print('Scheduler MOCK berhenti aman: tick gagal; periksa database/audit. Detail sensitif disembunyikan.');return 1
        finally:engine.dispose()
        return 0
    if args.watch:parser.error('--watch requires --scheduler')
    if args.postgres:os.environ['BICONNECT_TEST_POSTGRES_URL']=url
    import test_m7
    case=test_m7.PostgreSQLM7Tests if args.postgres else test_m7.M7Tests
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    return 0 if result.wasSuccessful() and not result.skipped else 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception:raise SystemExit('Scheduler/acceptance configuration unavailable; sensitive validation details suppressed. No LIVE provider enabled.') from None
