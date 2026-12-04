"""Supplemental HEAD-commit reader test. HEAD is NOT the verified Safe R2 artifact."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

from app.domain.customer_store import CustomerDataStore

ROOT = Path(__file__).resolve().parents[2]
# This is the local committed baseline, explicitly not a production release claim.
BASELINE = '083137575a960b18345f394d194fcd929f563c67'


def historical_module(name, relative):
    source = subprocess.check_output(['git', 'show', f'{BASELINE}:{relative}'], cwd=ROOT, text=True)
    module = types.ModuleType(name)
    module.__file__ = str(ROOT / relative)
    sys.modules[name] = module
    try:
        exec(compile(source, f'{BASELINE}:{relative}', 'exec'), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


class HistoricalReadCompatibilityTests(unittest.TestCase):
    @unittest.skipUnless(
        shutil.which("git"),
        "git is unavailable in this isolated test environment",
    )
    def test_committed_baseline_reads_migrated_synthetic_vault_read_only(self):
        models = historical_module('_m151_historical_models', 'backend/app/domain/order_snapshot.py')
        self.addCleanup(sys.modules.pop, models.__name__, None)
        legacy = historical_module('_m151_historical_store', 'backend/app/domain/customer_store.py')
        self.addCleanup(sys.modules.pop, legacy.__name__, None)
        for name in ('OrderSnapshot', 'VoucherSnapshot', 'PaymentStatus', 'OrderStatus'):
            setattr(legacy, name, getattr(models, name))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'synthetic_legacy.sqlite'
            old = legacy.CustomerDataStore(path)
            order = models.OrderSnapshot(
                order_id='LEGACY-ORDER', customer_phone='62000', package_code='TEST',
                package_name='Synthetic', quota_mb=1024, quota_bytes=1073741824,
                duration_minutes=60, duration_seconds=3600, price_idr=11000,
                max_devices=1, payment_status=models.PaymentStatus.PAID,
                order_status=models.OrderStatus.FULFILLED,
            )
            old.save_order(order)
            voucher = models.VoucherSnapshot(
                code='LEGACY-VOUCHER', package_code='TEST', quota_mb=1024,
                quota_bytes=1073741824, duration_minutes=60, duration_seconds=3600,
                max_devices=1, expires_at_iso='2099-01-01T00:00:00+00:00',
                quota_remaining_mb=900, bound_devices=['AA:BB:CC:DD:EE:FF'],
                status='ACTIVE', created_at=datetime.now(timezone.utc),
            )
            old.save_voucher(voucher, '62000', order.order_id)
            with closing(sqlite3.connect(path)) as conn:
                tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
                before = {table: {r[1]: r[2] for r in conn.execute(f'PRAGMA table_info({table})')} for table in tables}
            CustomerDataStore(path)
            CustomerDataStore(path)
            with closing(sqlite3.connect(path)) as conn:
                for table, columns in before.items():
                    after = {r[1]: r[2] for r in conn.execute(f'PRAGMA table_info({table})')}
                    self.assertTrue(columns.items() <= after.items(), table)
                self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

            @contextmanager
            def read_only_connection():
                with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
                    conn.row_factory = sqlite3.Row
                    conn.execute('PRAGMA query_only=ON')
                    yield conn
                    self.assertEqual(conn.total_changes, 0)

            # Bypass the historical constructor during rollback reads: no migration/writes.
            reader = legacy.CustomerDataStore.__new__(legacy.CustomerDataStore)
            reader._get_connection = read_only_connection
            self.assertEqual(reader.get_order('LEGACY-ORDER').price_idr, 11000)
            self.assertEqual(reader.get_order('LEGACY-ORDER').payment_status.value, 'PAID')
            self.assertEqual(reader.get_orders_for_customer('62000')[0].order_id, order.order_id)
            self.assertEqual(reader.get_last_successful_order('62000').order_id, order.order_id)
            self.assertEqual(reader.get_voucher('legacy-voucher').bound_devices, ['AA:BB:CC:DD:EE:FF'])
            self.assertEqual(reader.get_voucher_by_order_id(order.order_id).quota_remaining_mb, 900)
            self.assertEqual(len(reader.get_active_vouchers_for_customer('62000')), 1)
            self.assertEqual(reader.get_unbind_requests('62000'), [])
            self.assertIsNone(reader.get_order('MISSING'))
            with read_only_connection() as conn:
                with self.assertRaises(sqlite3.OperationalError):
                    conn.execute("UPDATE customer_orders SET price_idr=0")
