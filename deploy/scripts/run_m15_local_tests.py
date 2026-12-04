"""Run focused M15.1 tests without loading local credentials or using the repo vault."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from app.core.config import Settings
Settings.model_config['env_file'] = None

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--full', action='store_true', help='Run all backend test modules')
    parser.add_argument('--regression', action='store_true', help='Include relevant backend regression modules')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        os.environ['BICONNECT_ENVIRONMENT'] = 'test'
        os.environ['BICONNECT_VAULT_DB_PATH'] = str(Path(directory) / 'runner.sqlite')
        suite = unittest.TestSuite()
        patterns = ['test_m15_1_deployment_safety.py', 'test_m15_1_whatsapp_reliability.py',
                    'test_m11_m14_workflow_hardening.py', 'test_m15_1_historical_read_compatibility.py']
        if args.regression:
            patterns += ['test_production_hardening_e2e.py', 'test_real_voucher_inventory.py',
                         'test_voucher_crypto.py', 'test_voucher_fulfillment_service.py',
                         'test_api_hardening.py', 'test_doku_reconciliation.py',
                         'test_refund_semantics.py', 'test_doku_whatsapp_critical_boundary.py',
                         'test_api_co_id_webhook_endpoint.py', 'test_meta_whatsapp_e2e.py',
                         'test_orders.py']
        if args.full:
            patterns = ['test_*.py']
        for pattern in patterns:
            suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / 'backend/tests'), pattern=pattern))
        previous = os.getcwd()
        try:
            os.chdir(directory)
            from unittest.mock import patch
            import socket
            original_connect = socket.socket.connect
            def local_connect(sock, address):
                if isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1', 'localhost'):
                    return original_connect(sock, address)
                raise RuntimeError('External network disabled by local test runner')
            from app.integrations.whatsapp.channel_registry import sender_lease
            with patch.object(sender_lease.__wrapped__, '__defaults__', (Path(directory) / 'transport_registry.sqlite',)), \
                 patch('socket.socket.connect', local_connect):
                result = unittest.TextTestRunner(verbosity=1 if args.full else 2).run(suite)
        finally:
            os.chdir(previous)
    print(f'PASS={result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped)} '
          f'FAIL={len(result.failures)} ERROR={len(result.errors)} SKIP={len(result.skipped)}')
    raise SystemExit(not result.wasSuccessful())
