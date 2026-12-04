"""Local deployment contracts and additive migration checks; no production access."""
from contextlib import closing, contextmanager
import os
from unittest.mock import patch
import sqlite3
import re
import shutil
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from app.domain.customer_store import CustomerDataStore

ROOT = Path(__file__).resolve().parents[2]

class DeploymentSafetyTests(unittest.TestCase):
    def test_shell_syntax(self):
        bash = Path('C:/Program Files/Git/bin/bash.exe')
        executable = str(bash) if bash.exists() else shutil.which('bash')
        if not executable:
            self.skipTest('bash is not installed in this isolated test environment')
        for name in ('deploy_release.sh', 'rollback.sh', 'release_common.sh', 'test_release_transaction.sh', 'healthcheck.sh'):
            subprocess.run([executable, '-n', str(ROOT / 'deploy/scripts' / name)], check=True)

    def test_no_shared_dependency_mutation(self):
        script = (ROOT / 'deploy/scripts/deploy_release.sh').read_text()
        self.assertNotIn('pip install', script)
        self.assertIn('-m pip check', script)
        self.assertLess(script.index('cmp -s'), script.index('systemctl stop'))

    def test_persistent_private_and_hardening(self):
        for name in ('backend', 'worker'):
            unit = (ROOT / f'deploy/systemd/biconnect-{name}.service').read_text()
            self.assertIn('/opt/biconnect/shared/.private', unit)
            self.assertIn('UMask=0077', unit)
            self.assertIn('User=biconnect', unit)
            self.assertIn('ProtectSystem=strict', unit)

    def test_additive_migration_preserves_legacy_rows_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'legacy.sqlite'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE notification_outbox (outbox_id TEXT PRIMARY KEY, customer_phone TEXT NOT NULL, notification_type TEXT NOT NULL, payload_json TEXT NOT NULL, status TEXT NOT NULL, retry_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, sent_at TEXT, last_error TEXT)")
                db.execute("INSERT INTO notification_outbox (outbox_id,customer_phone,notification_type,payload_json,status,retry_count,created_at) VALUES ('legacy','62000','TEST','{}','PENDING',0,'2026-01-01')")
            CustomerDataStore(path)
            CustomerDataStore(path)
            with closing(sqlite3.connect(path)) as db, db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute("SELECT status,retry_count FROM notification_outbox WHERE outbox_id='legacy'").fetchone(), ('PENDING', 0))
                # Old explicit-column SQL remains usable on the expanded schema.
                db.execute("UPDATE notification_outbox SET status='SENT' WHERE outbox_id='legacy'")
                self.assertEqual(db.execute('SELECT count(*) FROM worker_heartbeats').fetchone()[0], 0)

    def test_healthcheck_parsers_accept_only_expected_status(self):
        script = (ROOT / 'deploy/scripts/healthcheck.sh').read_text()
        parsers = re.findall(r"-c '([^']+)'", script)
        self.assertEqual(len(parsers), 2)
        for parser, expected in zip(parsers, ('ok', 'ready')):
            for payload, success in ((f'{"{"}"status":"{expected}"{"}"}', True),
                                     ('{"status":"degraded"}', False),
                                     ('{"ready":false,"ok":false}', False),
                                     ('invalid', False)):
                result = subprocess.run([sys.executable, '-c', parser], input=payload,
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode == 0, success)

    def test_production_default_path_existing_vault_does_not_skip_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'production_fixture.sqlite'
            with closing(sqlite3.connect(path)) as conn:
                conn.execute('PRAGMA user_version=1')
            with patch('app.domain.customer_store._DB_PATH', path), patch.dict(
                os.environ,
                {
                    'BICONNECT_ENVIRONMENT': 'production',
                    'BICONNECT_VOUCHER_ENCRYPTION_KEY': 'test-only-production-vault-key-m15-1',
                },
            ):
                CustomerDataStore(path)
                CustomerDataStore(path)
            with closing(sqlite3.connect(path)) as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM worker_heartbeats').fetchone()[0], 0)
                self.assertIn('idempotent_key', {r[1] for r in conn.execute('PRAGMA table_info(notification_outbox)')})
                self.assertIn('payment_url', {r[1] for r in conn.execute('PRAGMA table_info(customer_orders)')})

    def test_nonproduction_baseline_guard_preserves_local_vault(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'protected_fixture.sqlite'
            with closing(sqlite3.connect(path)) as conn:
                conn.execute('PRAGMA user_version=17')
            before = path.read_bytes()
            with patch('app.domain.customer_store._DB_PATH', path), patch.dict(os.environ, {'BICONNECT_ENVIRONMENT': 'test'}):
                CustomerDataStore(path)
            self.assertEqual(path.read_bytes(), before)

    def test_schema_permission_failure_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'readonly_fixture.sqlite'
            with closing(sqlite3.connect(path)) as conn:
                conn.execute('PRAGMA user_version=1')
            @contextmanager
            def readonly(_self):
                with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
                    conn.row_factory = sqlite3.Row
                    conn.execute('PRAGMA query_only=ON')
                    yield conn
            with patch.object(CustomerDataStore, '_get_connection', readonly):
                # DDL must fail, rather than report a successfully initialized store.
                with self.assertRaises(sqlite3.OperationalError):
                    CustomerDataStore(path)

    def test_optional_postgres_export_blocks_incomplete_transfer_before_connecting(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('m151_pg_export', ROOT / 'backend/scripts/migrate_customer_vault_to_postgres.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'export_fixture.sqlite'
            store = CustomerDataStore(path)
            store.enqueue_notification('620000000001', 'GENERAL', {'synthetic': True})
            with patch.object(module, 'SQLITE_PATH', path), patch.object(module, 'create_engine') as connect:
                result = module.run_migration(pg_url='postgresql://not-used')
                self.assertEqual(result['status'], 'BLOCKED_UNSUPPORTED_TABLES')
                self.assertEqual(result['unmigrated_counts']['notification_outbox'], 1)
                connect.assert_not_called()

    def test_exact_runtime_dependencies_reject_drift_and_nested_requirements(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('m151_dependencies', ROOT / 'deploy/scripts/verify_runtime_dependencies.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.verify('uvicorn[standard]==1.2.3', lambda name: '1.2.3'), 1)
        for requirement in ('-r other.txt', 'uvicorn>=1', ''):
            with self.assertRaises(ValueError):
                module.verify(requirement, lambda name: '1.2.3')
        with self.assertRaises(ValueError):
            module.verify('uvicorn==1.2.3', lambda name: '1.2.4')

    def test_release_manifest_rejects_tampering_extra_files_and_path_traversal(self):
        import importlib.util
        import hashlib
        import json
        spec = importlib.util.spec_from_file_location('m151_manifest', ROOT / 'deploy/scripts/verify_release_manifest.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'code.py').write_text('pass')
            manifest = {'release_tag': 'test', 'files': {'code.py': {'sha256': hashlib.sha256(b'pass').hexdigest()}}}
            (root / 'MANIFEST.json').write_text(json.dumps(manifest))
            self.assertEqual(module.verify(root, 'test'), 1)
            with self.assertRaises(ValueError):
                module.verify(root, 'wrong-tag')
            (root / 'code.py').write_text('tampered')
            with self.assertRaises(ValueError):
                module.verify(root)
            (root / 'code.py').write_text('pass')
            (root / '.env').write_text('synthetic')
            with self.assertRaises(ValueError):
                module.verify(root)
            (root / '.env').unlink()
            manifest['files']['../outside.py'] = {'sha256': 'invalid'}
            (root / 'MANIFEST.json').write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                module.verify(root)
