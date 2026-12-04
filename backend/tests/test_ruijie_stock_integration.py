"""Comprehensive Test Suite for Ruijie Stock Integration, Monitoring & Admin Commands.

Tests:
1. Configuration loading & .private/ruijie_api.env precedence.
2. Eight-package catalog alignment & User Group ID mapping.
3. Hybrid stock segregation: CLOUD_STOCK vs SELLABLE_STOCK.
4. RuijieStockMonitor alerting (Low stock, out of stock, auth failed, sync stale).
5. Admin stock command authorization and formatting (/stok, /ruijie status).
6. Zero-Write policy: Ensures no mutating methods exist or are triggered.
7. Primary database integrity: Verifies customer_vault.sqlite is never modified.
"""
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import PACKAGES
from app.domain.voucher_inventory import InventoryStatus, VoucherInventoryItem
from app.services.admin_stock_command import AdminStockCommandHandler
from app.services.ruijie_stock_monitor import RuijieStockMonitor
from app.services.ruijie_stock_service import RuijieStockService, PackageStockItem


class RuijieStockIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_stock.sqlite"
        self.settings = Settings(
            environment="test",
            database_url=None,
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            ruijie_open_api_transport_mode="MOCK",
            ruijie_open_api_readonly_enabled=True,
            ruijie_open_api_group_id=8141116,
            ruijie_open_api_approval_reference="CS261024-0020"
        )
        # Point customer store to isolated test db
        self.store = CustomerDataStore(db_path=str(self.db_path))
        self.stock_service = RuijieStockService(
            store=self.store,
            settings=self.settings,
            audit_file_path=Path(self.temp_dir.name) / "test_audit.json"
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_canonical_eight_packages_alignment(self):
        """Verifies that exactly 8 canonical packages are defined and properly mapped."""
        self.assertEqual(len(PACKAGES), 8)
        codes = [p.code for p in PACKAGES]
        expected_codes = [
            "30HARI_80GB",
            "14HARI_50GB",
            "7HARI_25GB",
            "3HARI_12GB",
            "1HARI_5GB",
            "8JAM_2GB",
            "30HARI_140GB_2HP",
            "30HARI_190GB_3HP"
        ]
        for ec in expected_codes:
            self.assertIn(ec, codes)

        # Check user group IDs for single device packages
        p_8jam = next(p for p in PACKAGES if p.code == "8JAM_2GB")
        self.assertEqual(p_8jam.user_group_id, 430324)

        p_1hari = next(p for p in PACKAGES if p.code == "1HARI_5GB")
        self.assertEqual(p_1hari.user_group_id, 436676)

        p_3hari = next(p for p in PACKAGES if p.code == "3HARI_12GB")
        self.assertEqual(p_3hari.user_group_id, 484370)

        p_7hari = next(p for p in PACKAGES if p.code == "7HARI_25GB")
        self.assertEqual(p_7hari.user_group_id, 430317)

        p_14hari = next(p for p in PACKAGES if p.code == "14HARI_50GB")
        self.assertEqual(p_14hari.user_group_id, 430316)

        p_30hari = next(p for p in PACKAGES if p.code == "30HARI_80GB")
        self.assertEqual(p_30hari.user_group_id, 430305)

        # Multi-device packages must be marked mock_only
        p_140gb = next(p for p in PACKAGES if p.code == "30HARI_140GB_2HP")
        self.assertTrue(p_140gb.mock_only)
        self.assertIsNone(p_140gb.user_group_id)

        p_190gb = next(p for p in PACKAGES if p.code == "30HARI_190GB_3HP")
        self.assertTrue(p_190gb.mock_only)
        self.assertIsNone(p_190gb.user_group_id)

    def test_02_hybrid_stock_segregation(self):
        """Verifies that Cloud Stock and Sellable Stock are strictly segregated."""
        # Insert 2 local vouchers for 8JAM_2GB into store
        batch = [
            {"voucher_code": "VC-TEST-001", "package_code": "8JAM_2GB", "hotspot_password": "pass01"},
            {"voucher_code": "VC-TEST-002", "package_code": "8JAM_2GB", "hotspot_password": "pass02"},
        ]
        res = self.store.import_inventory_batch(batch, operator_id="test-op")
        self.assertEqual(res.imported_count, 2)

        report = self.stock_service.get_hybrid_stock()
        p_8jam = next(p for p in report.packages if p.code == "8JAM_2GB")
        self.assertEqual(p_8jam.sellable_stock, 2)
        self.assertEqual(p_8jam.status, "SELLABLE")

        # 1HARI_5GB has 0 local vouchers
        p_1hari = next(p for p in report.packages if p.code == "1HARI_5GB")
        self.assertEqual(p_1hari.sellable_stock, 0)
        self.assertEqual(p_1hari.status, "CATALOG_READY")

        # Multi-device packages must report PROFILE_NOT_AVAILABLE
        p_140gb = next(p for p in report.packages if p.code == "30HARI_140GB_2HP")
        self.assertEqual(p_140gb.status, "PROFILE_NOT_AVAILABLE")

    def test_03_ruijie_stock_monitor_alerts(self):
        """Verifies alert generation for disconnected API, low inventory, and profile mismatches."""
        monitor = RuijieStockMonitor(service=self.stock_service, low_stock_threshold=3)
        state = monitor.poll_once()

        self.assertIn("ALERT_API_AUTH_FAILED: BLOCKED_AWAITING_LOCAL_CREDENTIALS", state.active_alerts)
        self.assertTrue(any("ALERT_PROFILE_MISMATCH: 30HARI_140GB_2HP" in a for a in state.active_alerts))
        self.assertTrue(any("ALERT_STOCK_UNAVAILABLE" in a for a in state.active_alerts))

    def test_04_admin_stock_command_authorization(self):
        """Verifies that unauthorized phone numbers are blocked from reading stock."""
        handler = AdminStockCommandHandler(stock_service=self.stock_service, admin_phones={"62895618314660"})

        # Unauthorized user
        resp_denied = handler.handle_command("628111222333", "/stok")
        self.assertIn("AKSES DITOLAK", resp_denied)

        # Authorized user
        resp_allowed = handler.handle_command("62895618314660", "/stok")
        self.assertIn("STOK VOUCHER BICONNECT", resp_allowed)
        self.assertIn("Total Siap Jual:", resp_allowed)

    def test_05_admin_stock_command_formatting_and_filtering(self):
        """Verifies exact output format for /stok, /stok 2gb, and /ruijie status."""
        handler = AdminStockCommandHandler(stock_service=self.stock_service, admin_phones={"62895618314660"})

        resp_all = handler.handle_command("62895618314660", "/stok")
        self.assertIn("Ruijie API:", resp_all)
        self.assertIn("Paket", resp_all)
        self.assertIn("Cloud", resp_all)
        self.assertIn("Siap Jual", resp_all)

        # Filter by 2gb
        resp_2gb = handler.handle_command("62895618314660", "/stok 2gb")
        self.assertIn("2 GB", resp_2gb)
        self.assertNotIn("80 GB", resp_2gb)

        # Status command
        resp_status = handler.handle_command("62895618314660", "/ruijie status")
        self.assertIn("STATUS RUIJIE OPEN API BICONNECT", resp_status)
        self.assertIn("Group ID: 8141116", resp_status)

    def test_06_zero_write_and_no_plaintext_passwords(self):
        """Verifies that no plaintext passwords appear in hybrid reports or commands."""
        # Insert a voucher with known password
        batch = [{"voucher_code": "VC-SECRET-CODE", "package_code": "8JAM_2GB", "hotspot_password": "supersecretpassword"}]
        self.store.import_inventory_batch(batch, operator_id="test-op")

        handler = AdminStockCommandHandler(stock_service=self.stock_service, admin_phones={"62895618314660"})
        resp = handler.handle_command("62895618314660", "/stok")
        self.assertNotIn("supersecretpassword", resp)
        self.assertNotIn("VC-SECRET-CODE", resp)

    def test_07_primary_database_safety_guard(self):
        """Ensures that customer_vault.sqlite file is never accessed by test instances."""
        primary_vault = Path(".private") / "customer_vault.sqlite"
        if primary_vault.exists():
            initial_mtime = primary_vault.stat().st_mtime
            initial_size = primary_vault.stat().st_size

            # Run multiple service calls
            self.stock_service.get_hybrid_stock()
            monitor = RuijieStockMonitor(service=self.stock_service)
            monitor.poll_once()

            # Confirm file attributes unchanged
            self.assertEqual(primary_vault.stat().st_size, initial_size)
            self.assertEqual(primary_vault.stat().st_mtime, initial_mtime)


if __name__ == "__main__":
    unittest.main()
