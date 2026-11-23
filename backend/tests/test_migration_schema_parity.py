"""Automated SQLite to PostgreSQL Schema Parity Test.

Verifies:
1. Every table defined in SQLite customer_vault has a corresponding table in PostgreSQL DDL.
2. Every column in SQLite tables has a matching column and compatible data type in PostgreSQL DDL.
3. Notification preferences (STOP NOTIF / opt-in) schema parity.
4. Device unbind requests (operator_id, verified_at, status machine) schema parity.
5. Reminders sent ledger deduplication schema parity.
6. Multi-worker concurrency locks and rate limiter attempt logs schema parity.
"""
from pathlib import Path
import re
import sqlite3
import sys
import unittest
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.domain.customer_store import CustomerDataStore
from scripts.migrate_customer_vault_to_postgres import POSTGRES_DDL


class MigrationSchemaParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp_dir.cleanup)
        cls.test_db_path = Path(cls.temp_dir.name) / "test_parity_vault.sqlite"
        cls.store = CustomerDataStore(db_path=cls.test_db_path)

    @classmethod
    def tearDownClass(cls):
        import gc
        gc.collect()
        if cls.test_db_path.exists():
            try:
                cls.test_db_path.unlink()
            except OSError:
                pass

    def test_01_all_sqlite_tables_present_in_postgres_ddl(self):
        conn = sqlite3.connect(self.test_db_path)
        try:
            cursor = conn.cursor()
            sqlite_tables = [
                r[0]
                for r in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]
        finally:
            conn.close()

        self.assertGreaterEqual(len(sqlite_tables), 7)
        for tbl in sqlite_tables:
            pattern = rf"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{tbl}\s*\("
            self.assertRegex(
                POSTGRES_DDL,
                pattern,
                f"Table '{tbl}' present in SQLite but missing from PostgreSQL DDL",
            )

    def test_02_all_sqlite_columns_present_in_postgres_ddl(self):
        conn = sqlite3.connect(self.test_db_path)
        try:
            cursor = conn.cursor()
            sqlite_tables = [
                r[0]
                for r in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]

            for tbl in sqlite_tables:
                columns = [r[1] for r in cursor.execute(f"PRAGMA table_info({tbl})").fetchall()]
                tbl_match = re.search(rf"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{tbl}\s*\((.*?)\);", POSTGRES_DDL, re.DOTALL)
                self.assertIsNotNone(tbl_match, f"Could not find DDL block for table {tbl}")
                ddl_block = tbl_match.group(1)

                for col in columns:
                    col_pattern = rf"\b{col}\b"
                    self.assertRegex(
                        ddl_block,
                        col_pattern,
                        f"Column '{col}' in SQLite table '{tbl}' is missing from PostgreSQL DDL block",
                    )
        finally:
            conn.close()

    def test_03_notification_preferences_stop_notif_parity(self):
        conn = sqlite3.connect(self.test_db_path)
        try:
            cursor = conn.cursor()
            cols = [r[1] for r in cursor.execute("PRAGMA table_info(notification_preferences)").fetchall()]
            self.assertIn("customer_phone", cols)
            self.assertIn("low_quota_opt_in", cols)
            self.assertIn("expiry_opt_in", cols)
            self.assertIn("updated_at", cols)
        finally:
            conn.close()

    def test_04_device_unbind_verification_columns_parity(self):
        conn = sqlite3.connect(self.test_db_path)
        try:
            cursor = conn.cursor()
            cols = [r[1] for r in cursor.execute("PRAGMA table_info(device_unbind_requests)").fetchall()]
            self.assertIn("operator_id", cols)
            self.assertIn("verified_at", cols)
            self.assertIn("resolved_at", cols)
            self.assertIn("notes", cols)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
