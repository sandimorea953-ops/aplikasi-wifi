"""Terminal M4 rehearsal through existing HTTP APIs; isolated DB and fake providers."""
import argparse
import os
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'tests'))


def main():
    parser = argparse.ArgumentParser(description='SIMULASI M4: no live payment/WiFi/WhatsApp.')
    parser.add_argument('--all', action='store_true', help='Run M4-M6 voucher, operations and fake Cloud API scenarios')
    parser.add_argument('--sqlite', action='store_true', help='Use temporary SQLite without local credentials')
    parser.add_argument('--m9', action='store_true', help='Also verify eight-package conversations and multi-customer isolation')
    args = parser.parse_args()
    if not args.sqlite:
        from app.core.config import get_settings
        from sqlalchemy.engine import make_url
        config = get_settings()
        if config.environment == 'production' or config.database_url is None:
            print('Development PostgreSQL is required, or choose --sqlite. Connection details omitted.')
            return 1
        url = config.database_url.get_secret_value()
        if make_url(url).drivername != 'postgresql+psycopg':
            print('A development PostgreSQL psycopg configuration is required.')
            return 1
        os.environ['BICONNECT_TEST_POSTGRES_URL'] = url
    import test_customer_purchase
    case = test_customer_purchase.CustomerPurchaseTests if args.sqlite else test_customer_purchase.PostgreSQLCustomerPurchaseTests
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(case) if args.all else unittest.TestSuite([
        case('test_50gb_voucher_service_chain_and_code_delivery')])
    if args.all:
        import test_voucher_operations as operations
        import test_meta_cloud as meta
        for extra in (operations.VoucherOperationsTests if args.sqlite else operations.PostgreSQLVoucherOperationsTests,
                      meta.MetaFlowTests if args.sqlite else meta.PostgreSQLMetaFlowTests,meta.CloudContractTests):
            suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(extra))
    if args.m9:
        import test_m9_conversation as m9
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(m9.M9ConversationTests if args.sqlite else m9.PostgreSQLM9ConversationTests))
    print('SIMULASI: MENU -> package -> order -> signed DOKU mock -> inventory/fallback -> simulated voucher-code delivery.')
    print('Only owned test schema/temporary database; no operational records or secrets printed.')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == '__main__':
    raise SystemExit(main())
