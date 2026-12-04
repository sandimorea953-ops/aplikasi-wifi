"""Exact Safe R2 compatibility on synthetic SQLite only, isolated subprocess imports."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import types
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PINNED = {
 'backend/app/domain/customer_store.py': '475d013526cf945fc423f0809bc43e3c8650dab2148d3822881edf85798f14db',
 'backend/app/domain/order_snapshot.py': '9c96d49457c9fb0b9892cf5fa42bfdc3174872f198e537f48c0c020268ced622',
 'backend/requirements.txt': '0269830e9ec0dab7c18c6681367b76d23f918b9e8fabd60679b321a1d38548fb',
}


def verify_snapshot(snapshot):
    provenance = json.loads((snapshot / 'provenance.json').read_text())
    assert provenance['active'] == '/opt/biconnect/releases/v2026.11.11-m11-m14-safe-r2'
    assert PINNED.items() <= provenance['sha256'].items()
    for relative, digest in provenance['sha256'].items():
        target = snapshot / relative
        assert target.resolve().is_relative_to(snapshot.resolve()) and not target.is_symlink()
        assert hashlib.sha256(target.read_bytes()).hexdigest() == digest, relative
    return provenance


def load_app(backend):
    # Force every app import to this source tree, never mix old and new modules.
    app = types.ModuleType('app')
    app.__path__ = [str(backend / 'app')]
    sys.modules['app'] = app
    from app.core.config import Settings
    Settings.model_config['env_file'] = None
    from app.domain.customer_store import CustomerDataStore
    return Settings, CustomerDataStore


def phase(name, snapshot, db):
    Settings, Store = load_app(ROOT / 'backend' if name == 'migrate' else snapshot / 'backend')
    from app.domain.order_snapshot import OrderSnapshot, VoucherSnapshot, OrderStatus, PaymentStatus
    from app.domain.packages import get_package_by_code
    from datetime import datetime, timezone
    if name == 'seed':
        store = Store(db)
        pkg = get_package_by_code('1HARI_5GB')
        order = OrderSnapshot.from_package(pkg, '620000000001', 'SYNTHETIC-PAID').with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        store.save_order(order)
        voucher = VoucherSnapshot(code='SYNTHETIC-VC', package_code=pkg.code, quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes, duration_minutes=pkg.duration_minutes, duration_seconds=pkg.duration_seconds,
            max_devices=pkg.max_devices, expires_at_iso='2099-01-01T00:00:00+00:00',
            quota_remaining_mb=1000, bound_devices=['AA:BB:CC:DD:EE:FF'], status='ACTIVE',
            created_at=datetime.now(timezone.utc))
        store.save_voucher(voucher, order.customer_phone, order.order_id)
        store.enqueue_notification(order.customer_phone, 'GENERAL', {'order_id': 'SYNTHETIC-PENDING'})
        result = store.import_inventory_batch([{'voucher_code': 'SYNTHETIC-INVENTORY', 'package_code': pkg.code, 'hotspot_password': 'synthetic'}])
        assert result.imported_count == 1
        store.record_refund_audit('SYNTHETIC-REFUND', order.order_id, order.customer_phone,
                                  11000, 'REQUESTED', 'PAID', 'REFUND_REQUESTED')
        store.create_unbind_request(order.customer_phone, voucher.code, 'AA:BB:CC:DD:EE:FF', 'synthetic-token')
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            baseline = {t: [dict(r) for r in conn.execute(f'SELECT * FROM {t} ORDER BY 1')] for t in tables}
        db.with_suffix('.baseline.json').write_text(json.dumps(baseline))
    elif name == 'migrate':
        store = Store(db)
        store = Store(db)
        baseline = json.loads(db.with_suffix('.baseline.json').read_text())
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            for table, rows in baseline.items():
                migrated = [dict(r) for r in conn.execute(f'SELECT * FROM {table} ORDER BY 1')]
                assert len(migrated) == len(rows), table
                for old, new in zip(rows, migrated):
                    assert all(new[k] == v for k, v in old.items()), table
        store.save_customer_session('620000000001', 'WAITING_PAYMENT', current_order_id='SYNTHETIC-PAID')
        store.record_inbound_wamid_if_new('SYNTHETIC-WAMID', '620000000001')
        store.record_worker_heartbeat(wa_mode='MOCK')
        sent = store.enqueue_notification('620000000001', 'GENERAL', {'order_id': 'SYNTHETIC-DONE'})
        store.mark_notification_mock_sent(sent)
        retry = store.enqueue_notification('620000000001', 'GENERAL', {'order_id': 'SYNTHETIC-FUTURE'})
        store.schedule_notification_retry(retry, 'HTTP_503', backoff_seconds=3600)
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    elif name == 'read':
        @contextmanager
        def ro():
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
                conn.row_factory = sqlite3.Row
                conn.execute('PRAGMA query_only=ON')
                yield conn
                assert conn.total_changes == 0
        store = Store.__new__(Store)
        store._get_connection = ro
        assert store.get_order('SYNTHETIC-PAID').payment_status.value == 'PAID'
        assert store.get_order('SYNTHETIC-PAID').price_idr == 11000
        assert store.get_orders_for_customer('620000000001')[0].order_id == 'SYNTHETIC-PAID'
        assert store.get_voucher_by_order_id('SYNTHETIC-PAID').bound_devices == ['AA:BB:CC:DD:EE:FF']
        assert store.get_voucher('synthetic-vc').quota_remaining_mb == 1000
        assert len(store.get_active_vouchers_for_customer('620000000001')) == 1
        assert store.get_unbind_requests('620000000001')[0]['voucher_code'] == 'SYNTHETIC-VC'
        assert store.get_refund_history('SYNTHETIC-PAID')[0]['amount_idr'] == 11000
        assert store.get_inventory_summary()['1HARI_5GB']['AVAILABLE'] == 1
        pending = store.get_pending_notifications()
        assert len(pending) == 1 and pending[0]['payload']['order_id'] == 'SYNTHETIC-PENDING'
        assert store.get_outbox_stats()['MOCK_SENT'] == 1
        with ro() as conn:
            try:
                conn.execute('DELETE FROM customer_orders')
            except sqlite3.OperationalError:
                pass
            else:
                raise AssertionError('Read-only guard failed')
    elif name == 'rollback-worker':
        tables = ('customer_sessions', 'inbound_wamid_dedup', 'worker_heartbeats', 'customer_orders', 'customer_vouchers', 'real_voucher_inventory', 'refund_audit_ledger', 'device_unbind_requests')
        def dump():
            with closing(sqlite3.connect(db)) as conn:
                return {t: conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in tables}
        before = dump()
        store = Store(db)  # Actual old constructor against expanded schema on disposable data.
        from app.services.outbox_worker import BiConnectOutboxWorker
        cfg = Settings(_env_file=None, environment='test', api_co_id_mode='MOCK', stop_sale_enabled=True)
        with patch('httpx.Client.post', side_effect=AssertionError('No outbound network allowed')):
            worker = BiConnectOutboxWorker(settings=cfg, store=store)
            result = worker.process_once()
            assert result['mock_sent'] == 1, result
            assert worker.process_once()['scanned'] == 0
        from app.services.voucher_fulfillment import VoucherFulfillmentService
        voucher, result = VoucherFulfillmentService(settings=cfg, store=store).fulfill_order(store.get_order('SYNTHETIC-PAID'))
        assert voucher.code == 'SYNTHETIC-VC' and result['status'] == 'ALREADY_FULFILLED'
        assert dump() == before, 'Rollback changed legacy/new domain data'
        assert store.get_outbox_stats()['MOCK_SENT'] == 2
        assert store.get_outbox_stats()['PENDING'] == 1  # Future retry still pending.
    else:
        raise AssertionError(name)
    # All imported app code must come from the selected tree.
    expected = ROOT / 'backend' if name == 'migrate' else snapshot / 'backend'
    for module_name, module in list(sys.modules.items()):
        source = getattr(module, '__file__', None)
        if module_name.startswith('app.') and source:
            assert Path(source).resolve().is_relative_to(expected.resolve()), source
    print(name + ': PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--phase')
    parser.add_argument('--db', type=Path)
    args = parser.parse_args()
    verify_snapshot(args.snapshot)
    if args.phase:
        phase(args.phase, args.snapshot, args.db)
        return
    with tempfile.TemporaryDirectory(prefix='biconnect-m151-compat-') as directory:
        db = Path(directory) / 'synthetic.sqlite'
        env = os.environ.copy()
        env.update(BICONNECT_ENVIRONMENT='test', BICONNECT_VAULT_DB_PATH=str(db),
                   BICONNECT_VAULT_SECRET='synthetic-fixture-secret-not-production')
        for name in ('seed', 'migrate', 'read', 'rollback-worker'):
            subprocess.run([sys.executable, str(Path(__file__).resolve()), str(args.snapshot),
                            '--phase', name, '--db', str(db)], env=env, cwd=directory, check=True)
    print('EXACT_SAFE_R2_COMPATIBILITY PASS=4 FAIL=0 ERROR=0 SKIP=0')


if __name__ == '__main__':
    main()
