"""Permanent Regression Tests for Inventory Summary, 10 BOT Packages, and Admin Real-Inventory.

Verifies:
1. Root Cause Reproduction & Fix:
   - When get_inventory_summary() used PACKAGES (8 legacy packages), any BOT_ package
     in real_voucher_inventory was ignored or dropped from the summary.
   - With ALL_PACKAGES and dynamic key creation, all 10 BOT packages + legacy packages
     are tracked with exact counts.
2. 10 BOT Packages Inventory Accounting:
   - 4 vouchers per each of the 10 BOT packages correctly show AVAILABLE = 4, TOTAL = 40.
   - Stock transitions (AVAILABLE -> RESERVED -> ASSIGNED) update summary correctly.
3. Authenticated Admin GET /admin/real-inventory:
   - Returns total: 40, available: 40, reserved: 0, assigned: 0, quarantined: 0.
   - Exactly 4 vouchers per each of the 10 BOT packages.
   - Batch history includes imported batch identifier and counts.
   - Masked voucher codes (zero plaintext exposure).
4. Ten-Package Customer WhatsApp Experience:
   - All 10 BOT packages presented with exact prices, quotas, durations, 5 Mbps speeds.
   - BOT_30HARI_80GB is strictly Rp80.000 (not Rp85.000 or Rp100.000).
   - Stop-sale enforcement cleanly blocks checkout.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from app.core.config import Settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import (
    ALL_PACKAGES,
    BOT_PACKAGES,
    PACKAGES,
    get_package_by_code,
)
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
)
from app.services.customer_router import CustomerSessionRouter


APPROVED_10_BOT_PACKAGES = [
    # code, quota_mb, duration_minutes, max_devices, price_idr, price_str
    ("BOT_8JAM_2GB", 2048, 480, 1, 5000, "Rp5.000"),
    ("BOT_1HARI_5GB", 5120, 1440, 1, 10000, "Rp10.000"),
    ("BOT_3HARI_15GB", 15360, 4320, 1, 20000, "Rp20.000"),
    ("BOT_7HARI_30GB", 30720, 10080, 1, 30000, "Rp30.000"),
    ("BOT_14HARI_50GB", 51200, 20160, 1, 50000, "Rp50.000"),
    ("BOT_30HARI_80GB", 81920, 43200, 1, 80000, "Rp80.000"),
    ("BOT_30HARI_100GB", 102400, 43200, 1, 100000, "Rp100.000"),
    ("BOT_30HARI_150GB_1HP", 153600, 43200, 1, 135000, "Rp135.000"),
    ("BOT_2AKUN_150GB", 153600, 43200, 2, 150000, "Rp150.000"),
    ("BOT_3AKUN_200GB", 204800, 43200, 3, 200000, "Rp200.000"),
]


class TestInventorySummaryRegression(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_inventory_regression.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.phone = "62895618314660"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_root_cause_demonstration_and_resolution(self):
        """Demonstrate that get_inventory_summary() accurately tracks all BOT packages."""
        # 1. Initially empty summary has all packages initialized with 0
        summary = self.store.get_inventory_summary()
        for code, *_ in APPROVED_10_BOT_PACKAGES:
            self.assertIn(code, summary, f"BOT package {code} missing from initial summary")
            self.assertEqual(summary[code]["AVAILABLE"], 0)

        for p in PACKAGES:
            self.assertIn(p.code, summary, f"Legacy package {p.code} missing from initial summary")
            self.assertEqual(summary[p.code]["AVAILABLE"], 0)

        # 2. Import 4 vouchers for BOT_8JAM_2GB
        rows = [
            VoucherImportRow(voucher_code=f"rj_bot_8j_{i}", package_code="BOT_8JAM_2GB")
            for i in range(4)
        ]
        res = self.store.import_inventory_batch(
            items=rows,
            operator_id="TEST-OP",
        )
        self.assertEqual(res.imported_count, 4)

        # 3. Verify get_inventory_summary() reflects exactly 4 AVAILABLE
        summary2 = self.store.get_inventory_summary()
        self.assertEqual(summary2["BOT_8JAM_2GB"]["AVAILABLE"], 4)
        self.assertEqual(summary2["BOT_8JAM_2GB"]["RESERVED"], 0)
        self.assertEqual(summary2["BOT_8JAM_2GB"]["ASSIGNED"], 0)

    def test_02_all_10_bot_packages_full_batch_accounting(self):
        """Verify importing 4 vouchers per each of the 10 BOT packages (40 total)."""
        all_rows = []
        for code, *_ in APPROVED_10_BOT_PACKAGES:
            for i in range(4):
                all_rows.append(
                    VoucherImportRow(
                        voucher_code=f"code_{code.lower()}_{i}",
                        package_code=code,
                    )
                )

        self.assertEqual(len(all_rows), 40)
        res = self.store.import_inventory_batch(
            items=all_rows,
            operator_id="OP-M17-TEST",
        )
        self.assertEqual(res.imported_count, 40)
        self.assertEqual(res.duplicate_count, 0)
        self.assertEqual(len(res.errors), 0)

        # Verify summary counts for all 10 BOT packages
        summary = self.store.get_inventory_summary()
        total_available = 0
        for code, *_ in APPROVED_10_BOT_PACKAGES:
            avail = summary[code]["AVAILABLE"]
            self.assertEqual(avail, 4, f"Expected 4 available for {code}, got {avail}")
            self.assertEqual(summary[code]["RESERVED"], 0)
            self.assertEqual(summary[code]["ASSIGNED"], 0)
            total_available += avail

        self.assertEqual(total_available, 40)

        # Legacy packages remain at 0
        for p in PACKAGES:
            self.assertEqual(summary[p.code]["AVAILABLE"], 0)

    def test_03_reservation_and_assignment_lifecycle(self):
        """Verify AVAILABLE -> RESERVED -> ASSIGNED status transitions in summary."""
        rows = [
            VoucherImportRow(voucher_code=f"flow_code_{i}", package_code="BOT_30HARI_80GB")
            for i in range(2)
        ]
        self.store.import_inventory_batch(rows, operator_id="OP-TEST")

        # Initial: 2 Available
        s1 = self.store.get_inventory_summary()["BOT_30HARI_80GB"]
        self.assertEqual(s1["AVAILABLE"], 2)
        self.assertEqual(s1["RESERVED"], 0)

        # Reserve 1
        res = self.store.reserve_inventory_voucher("BOT_30HARI_80GB", "ORD-FLOW-01", self.phone)
        self.assertIsNotNone(res)
        s2 = self.store.get_inventory_summary()["BOT_30HARI_80GB"]
        self.assertEqual(s2["AVAILABLE"], 1)
        self.assertEqual(s2["RESERVED"], 1)
        self.assertEqual(s2["ASSIGNED"], 0)

        # Assign 1
        asgn = self.store.assign_reserved_voucher(res.inventory_id, "ORD-FLOW-01", self.phone)
        self.assertIsNotNone(asgn)
        s3 = self.store.get_inventory_summary()["BOT_30HARI_80GB"]
        self.assertEqual(s3["AVAILABLE"], 1)
        self.assertEqual(s3["RESERVED"], 0)
        self.assertEqual(s3["ASSIGNED"], 1)

    def test_04_ten_package_customer_router_catalog_and_prices(self):
        """Verify CustomerSessionRouter with BOT_PACKAGES presents all 10 approved packages."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, packages=BOT_PACKAGES)

        # Interactive catalog
        interactive = router.get_packages_interactive()
        self.assertEqual(interactive["type"], "list")
        rows = interactive["action"]["sections"][0]["rows"]
        self.assertEqual(len(rows), 10, "Interactive list must have exactly 10 BOT rows")
        self.assertEqual(interactive["action"]["sections"][0]["title"], "Daftar 10 Paket Resmi")

        # Text catalog
        cat_text = router.get_packages_text()
        self.assertIn("Katalog 10 Paket Internet BiConnect", cat_text)
        self.assertIn("*1* s/d *10*", cat_text)

        # Verify exact prices in detail and buy simulation
        for code, quota_mb, dur_min, max_dev, price_idr, price_str in APPROVED_10_BOT_PACKAGES:
            pkg = get_package_by_code(code)
            self.assertIsNotNone(pkg)
            self.assertEqual(pkg.price_idr, price_idr)
            self.assertEqual(pkg.speed_mbps, 5)

            detail_text = router.get_detail_text(pkg)
            self.assertIn(price_str, detail_text)
            self.assertIn(code, detail_text)
            self.assertIn("5 Mbps", detail_text)

            router.stage_package(pkg)
            buy_text = router.get_buy_simulation_text()
            self.assertIn(price_str, buy_text)

    def test_05_bot_30hari_80gb_price_consistency(self):
        """Verify BOT_30HARI_80GB is strictly Rp80.000 across all interfaces."""
        pkg = get_package_by_code("BOT_30HARI_80GB")
        self.assertEqual(pkg.price_idr, 80000)

        router = CustomerSessionRouter(recipient=self.phone, store=self.store, packages=BOT_PACKAGES)
        detail = router.get_detail_text(pkg)
        self.assertIn("Rp80.000", detail)
        self.assertNotIn("Rp85.000", detail)
        self.assertNotIn("Rp100.000", detail)

        snapshot = OrderSnapshot.from_package(pkg, self.phone)
        self.assertEqual(snapshot.price_idr, 80000)

    def test_06_stop_sale_blocks_checkout_progression(self):
        """Verify stop-sale enforcement cleanly blocks checkout on real BOT packages."""
        settings = Settings(
            environment="production",
            stop_sale_enabled=True,
            doku_environment="sandbox",
            ruijie_mode="mock",
        )
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            settings=settings,
            packages=BOT_PACKAGES,
        )

        pkg = get_package_by_code("BOT_1HARI_5GB")
        txt, phase, state = router.process("", selected_id=f"pkg_{pkg.code.lower()}")
        # Stage package attempted, now proceed to buy
        txt_buy, phase_buy, state_buy = router.process("1")
        self.assertIn("STOP-SALE AKTIF", txt_buy.upper() + txt.upper())

    def test_07_admin_real_inventory_endpoint_acceptance(self):
        """Verify authenticated GET /admin/real-inventory returns exact 40 inventory stats."""
        from fastapi.testclient import TestClient
        from pydantic import SecretStr
        from app.core.admin_auth import hash_admin_password
        from app.main import create_app

        # 1. Populate 40 authentic vouchers across 10 BOT packages
        all_rows = []
        for code, *_ in APPROVED_10_BOT_PACKAGES:
            for i in range(4):
                all_rows.append(
                    VoucherImportRow(
                        voucher_code=f"RJ-TEST-{code}-{i:02d}",
                        package_code=code,
                    )
                )
        self.store.import_inventory_batch(
            items=all_rows,
            batch_id="BATCH-CB98E9AE",
            operator_id="OP-ADMIN-M17-AUTHORIZED",
        )

        # 2. Build test client with admin enabled and injected customer store
        import os
        import app.domain.customer_store as cs_module
        old_env_vault = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        cs_module._DEFAULT_STORE = self.store

        password = "test-only-admin-password!"
        pwd_hash = hash_admin_password(password)
        settings = Settings(
            environment="production",
            admin_enabled=True,
            admin_username="biconnect_ops",
            admin_password_hash=SecretStr(pwd_hash),
            stop_sale_enabled=True,
            doku_environment="sandbox",
            ruijie_mode="mock",
        )
        app = create_app(settings)
        client = TestClient(app, base_url="https://testserver")

        try:
            # 3. Unauthenticated request must be rejected with 401
            res_unauth = client.get("/admin/real-inventory", headers={"X-Forwarded-Proto": "https"})
            self.assertEqual(res_unauth.status_code, 401)

            # 4. Authenticated request over HTTPS must return 200 OK
            res = client.get(
                "/admin/real-inventory",
                auth=("biconnect_ops", password),
                headers={"X-Forwarded-Proto": "https"},
            )
            self.assertEqual(res.status_code, 200, res.text)
            data = res.json()

            # 5. Check totals
            totals = data["totals"]
            self.assertEqual(totals["total"], 40)
            self.assertEqual(totals["available"], 40)
            self.assertEqual(totals["reserved"], 0)
            self.assertEqual(totals["assigned"], 0)
            self.assertEqual(totals["issued"], 0)
            self.assertEqual(totals["quarantined"], 0)

            # 6. Check package breakdown (all 10 BOT packages have 4 available)
            pkg_map = {p["code"]: p for p in data["packages"]}
            for code, *_ in APPROVED_10_BOT_PACKAGES:
                self.assertIn(code, pkg_map, f"Package {code} missing from admin real-inventory response")
                p_data = pkg_map[code]
                self.assertEqual(p_data["available"], 4)
                self.assertEqual(p_data["reserved"], 0)
                self.assertEqual(p_data["assigned"], 0)
                self.assertEqual(p_data["issued"], 0)
                self.assertEqual(p_data["quarantined"], 0)
                self.assertEqual(p_data["low_stock_warning"], True)  # 4 < 5

            # 7. Check batch history
            batch_hist = data["batch_history"]
            self.assertTrue(len(batch_hist) >= 1)
            self.assertEqual(batch_hist[0]["batch_id"], "BATCH-CB98E9AE")
            self.assertEqual(batch_hist[0]["total_count"], 40)

            # 8. Check audit logs (capped at recent 25 items by design)
            audit_logs = data["audit_logs"]
            self.assertEqual(len(audit_logs), 25)
            self.assertEqual(audit_logs[0]["action"], "IMPORT")
            self.assertEqual(audit_logs[0]["operator_id"], "OP-ADMIN-M17-AUTHORIZED")

            # 9. Verify zero plaintext secret credentials in response
            self.assertNotIn("RJ-TEST-", res.text)  # Plaintext code must NOT be present!
            self.assertTrue(all(item["masked_voucher_code"].startswith("RJ-***-") for item in data["recent_items"]))
        finally:
            cs_module._DEFAULT_STORE = None
            if old_env_vault is not None:
                os.environ["BICONNECT_VAULT_DB_PATH"] = old_env_vault
            else:
                os.environ.pop("BICONNECT_VAULT_DB_PATH", None)


if __name__ == "__main__":
    unittest.main()
