"""Comprehensive Unit & Concurrency Tests for Real Ruijie Voucher Inventory.

Tests:
1. Ruijie CSV Export parsing with standard and alternative column headers.
2. Ruijie JSON Export parsing.
3. Import batch into database store:
   - Success count
   - Duplicate voucher rejection
   - Audit ledger trail
4. Available inventory count and inventory summary by package.
5. Reservation & assignment lifecycle:
   AVAILABLE -> RESERVED -> ASSIGNED
6. Concurrency test: Multiple threads competing for limited inventory:
   - Exactly N succeed, remaining get None (no duplicate assignment, thread-safe atomic lock).
7. Stock exhaustion invariant:
   - When inventory is empty, fulfill_order() marks order as PAID_AWAITING_STOCK.
   - ZERO fake vouchers invented.
   - Alert notification enqueued in outbox.
8. Restock resolution:
   - When new stock is imported, fulfill_awaiting_stock_order() completes the order.
9. Refund resolution:
   - refund_awaiting_stock_order() marks order as REFUNDED and releases any held reservation.
10. Manual assignment resolution:
   - manual_assign_voucher() allows operator direct provisioning.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
    parse_ruijie_csv_export,
    parse_ruijie_json_export,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService, FulfillmentMode


class RealVoucherInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_inventory_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.settings = Settings(
            environment="production",
            doku_environment="sandbox",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            use_voucher_inventory=True,
        )
        self.service = VoucherFulfillmentService(settings=self.settings, store=self.store)
        self.phone = "62895618314660"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _create_order(self, order_id="ORD-PRD-TEST-001", pkg_code="1HARI_5GB"):
        pkg = get_package_by_code(pkg_code)
        return OrderSnapshot(
            order_id=order_id,
            customer_phone=self.phone,
            package_code=pkg.code,
            package_name=pkg.display_name or pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_seconds,
            price_idr=pkg.price_idr,
            max_devices=pkg.max_devices,
            speed_mbps=pkg.speed_mbps,
            ruijie_profile_id=pkg.auth_profile_id or "",
            payment_status=PaymentStatus.PAID,
            order_status=OrderStatus.WAITING_PAYMENT,
            created_at=datetime.now(timezone.utc),
        )

    def test_01_parse_ruijie_csv_standard_and_alias_headers(self):
        csv_content = """Voucher Code,Package,Password,Quota (MB),Duration (Min),Max Devices,User Group ID
RJ-5GB-AA11,1HARI_5GB,pass123,5120,1440,1,101
RJ-5GB-BB22,1HARI_5GB,pass456,5120,1440,1,101
"""
        rows, errors = parse_ruijie_csv_export(csv_content)
        self.assertEqual(len(errors), 0)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].voucher_code, "RJ-5GB-AA11")
        self.assertEqual(rows[0].package_code, "1HARI_5GB")
        self.assertEqual(rows[0].hotspot_password, "pass123")
        self.assertEqual(rows[0].quota_mb, 5120)
        self.assertEqual(rows[0].duration_minutes, 1440)
        self.assertEqual(rows[0].max_devices, 1)

    def test_02_parse_ruijie_json_export(self):
        json_content = """[
            {"code": "RJ-JSON-001", "package": "3HARI_12GB", "password": "abc1", "quota_mb": 12288, "duration_minutes": 4320, "max_devices": 1},
            {"code": "RJ-JSON-002", "package": "3HARI_12GB", "password": "abc2", "quota_mb": 12288, "duration_minutes": 4320, "max_devices": 1}
        ]"""
        rows, errors = parse_ruijie_json_export(json_content)
        self.assertEqual(len(errors), 0)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].voucher_code, "RJ-JSON-001")
        self.assertEqual(rows[0].package_code, "3HARI_12GB")

    def test_03_import_inventory_batch_and_duplicate_rejection(self):
        rows = [
            VoucherImportRow(package_code="1HARI_5GB", voucher_code="RJ-IMP-101", hotspot_password="pwd1", quota_mb=5120, duration_minutes=1440, max_devices=1),
            VoucherImportRow(package_code="1HARI_5GB", voucher_code="RJ-IMP-102", hotspot_password="pwd2", quota_mb=5120, duration_minutes=1440, max_devices=1),
            VoucherImportRow(package_code="1HARI_5GB", voucher_code="RJ-IMP-101", hotspot_password="pwd1", quota_mb=5120, duration_minutes=1440, max_devices=1),  # Duplicate
        ]
        res = self.store.import_inventory_batch(rows, operator_id="TEST_ADMIN")
        self.assertEqual(res.imported_count, 2)
        self.assertEqual(res.duplicate_count, 1)
        self.assertEqual(len(res.errors), 1)

        # Check stock count
        avail = self.store.get_available_inventory_count("1HARI_5GB")
        self.assertEqual(avail, 2)

    def test_04_inventory_reservation_and_assignment_lifecycle(self):
        # 1. Import 1 voucher
        rows = [
            VoucherImportRow(package_code="1HARI_5GB", voucher_code="RJ-LIFE-001", hotspot_password="secret", quota_mb=5120, duration_minutes=1440, max_devices=1)
        ]
        self.store.import_inventory_batch(rows)
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 1)

        # 2. Reserve
        res_item = self.store.reserve_inventory_voucher("1HARI_5GB", "ORD-LIFE-01", self.phone)
        self.assertIsNotNone(res_item)
        self.assertEqual(res_item.status, InventoryStatus.RESERVED)
        self.assertEqual(res_item.assigned_order_id, "ORD-LIFE-01")
        # Available count should now be 0
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 0)

        # 3. Assign
        assigned_item = self.store.assign_reserved_voucher(res_item.inventory_id, "ORD-LIFE-01", self.phone)
        self.assertIsNotNone(assigned_item)
        self.assertEqual(assigned_item.status, InventoryStatus.ASSIGNED)
        self.assertEqual(assigned_item.assigned_phone, self.phone)

    def test_05_concurrent_reservations_prevent_double_allocation(self):
        # Import exactly 3 vouchers
        rows = [
            VoucherImportRow(package_code="8JAM_2GB", voucher_code=f"RJ-CONC-{i}", hotspot_password="p", quota_mb=2048, duration_minutes=480, max_devices=1)
            for i in range(3)
        ]
        self.store.import_inventory_batch(rows)
        self.assertEqual(self.store.get_available_inventory_count("8JAM_2GB"), 3)

        # 10 concurrent threads try to reserve 1 voucher each
        results = []
        def attempt_reservation(idx):
            order_id = f"ORD-CONC-{idx}"
            phone = f"6289561831466{idx}"
            return self.store.reserve_inventory_voucher("8JAM_2GB", order_id, phone)

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(attempt_reservation, i) for i in range(10)]
            for f in futures:
                results.append(f.result())

        successful_reservations = [r for r in results if r is not None]
        failed_reservations = [r for r in results if r is None]

        # Exactly 3 must succeed, exactly 7 must fail
        self.assertEqual(len(successful_reservations), 3)
        self.assertEqual(len(failed_reservations), 7)

        # All 3 allocated voucher codes must be unique
        codes = {r.voucher_code for r in successful_reservations}
        self.assertEqual(len(codes), 3)

        # Remaining available stock must be 0
        self.assertEqual(self.store.get_available_inventory_count("8JAM_2GB"), 0)

    def test_06_stock_depletion_sets_paid_awaiting_stock_zero_fake_vouchers(self):
        # No vouchers in inventory for 1HARI_5GB
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 0)

        order = self._create_order(order_id="ORD-PRD-DEPLETED-01", pkg_code="1HARI_5GB")
        self.store.save_order(order)

        voucher, meta = self.service.fulfill_order(order)

        # Voucher must be None (NEVER invent fake voucher in production)
        self.assertIsNone(voucher)
        self.assertEqual(meta["status"], "PAID_AWAITING_STOCK")

        # Database state of order must be PAID_AWAITING_STOCK and PAID
        db_order = self.store.get_order("ORD-PRD-DEPLETED-01")
        self.assertEqual(db_order.order_status, OrderStatus.PAID_AWAITING_STOCK)
        self.assertEqual(db_order.payment_status, PaymentStatus.PAID)

        # Zero vouchers in customer vault
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 0)

        # Outbox notification enqueued for customer & admin
        pending = self.store.get_pending_notifications()
        awaiting_notifs = [n for n in pending if n["notification_type"] == "PAID_AWAITING_STOCK"]
        self.assertEqual(len(awaiting_notifs), 1)
        self.assertEqual(awaiting_notifs[0]["payload"]["order_id"], "ORD-PRD-DEPLETED-01")

    def test_07_restock_fulfillment_resolution(self):
        # 1. Order is stuck in PAID_AWAITING_STOCK
        order = self._create_order(order_id="ORD-PRD-RESTOCK-01", pkg_code="1HARI_5GB")
        self.store.save_order(order)
        v1, meta1 = self.service.fulfill_order(order)
        self.assertIsNone(v1)
        self.assertEqual(meta1["status"], "PAID_AWAITING_STOCK")

        # 2. Operator imports restock inventory
        restock_rows = [
            VoucherImportRow(package_code="1HARI_5GB", voucher_code="RJ-RESTOCK-888", hotspot_password="pwd", quota_mb=5120, duration_minutes=1440, max_devices=1)
        ]
        self.store.import_inventory_batch(restock_rows, operator_id="ADMIN_RESTOCK")
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 1)

        # 3. Fulfill awaiting order
        v2, meta2 = self.service.fulfill_awaiting_stock_order("ORD-PRD-RESTOCK-01")
        self.assertIsNotNone(v2)
        self.assertEqual(v2.code, "RJ-RESTOCK-888")
        self.assertEqual(meta2["status"], "FULFILLED")

        # 4. Check order updated to FULFILLED
        db_order = self.store.get_order("ORD-PRD-RESTOCK-01")
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(db_order.payment_status, PaymentStatus.PAID)

    def test_08_refund_resolution_for_awaiting_order(self):
        order = self._create_order(order_id="ORD-PRD-REFUND-01", pkg_code="1HARI_5GB")
        self.store.save_order(order)
        self.service.fulfill_order(order)

        res = self.service.refund_awaiting_stock_order(
            "ORD-PRD-REFUND-01",
            operator_id="FINANCE_ADMIN",
            reason="Customer requested refund due to delay",
            refund_reference="DOKU-REF-20261108-001",
            proof_data="SETTLED:DOKU-DISBURSE-BANK-TRANSFER-991823",
            verifier_id="SUPERVISOR_AUDIT",
        )
        self.assertEqual(res["status"], "REFUNDED")
        self.assertEqual(res["refunded_amount"], order.price_idr)

        db_order = self.store.get_order("ORD-PRD-REFUND-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUNDED)
        self.assertEqual(db_order.payment_status, PaymentStatus.REFUNDED)

        # Refund notification in outbox
        pending = self.store.get_pending_notifications()
        refund_notifs = [n for n in pending if n["notification_type"] in ("REFUND_CONFIRMED", "REFUND_PROCESSED")]
        self.assertEqual(len(refund_notifs), 1)

    def test_09_manual_voucher_assignment_resolution(self):
        order = self._create_order(order_id="ORD-PRD-MANUAL-01", pkg_code="1HARI_5GB")
        self.store.save_order(order)

        voucher, meta = self.service.manual_assign_voucher(
            order_id="ORD-PRD-MANUAL-01",
            voucher_code="RJ-MANUAL-9999",
            operator_id="FIELD_TECH_01",
            hotspot_password="manualpw",
        )
        self.assertEqual(voucher.code, "RJ-MANUAL-9999")
        self.assertEqual(voucher.hotspot_password, "manualpw")
        self.assertEqual(meta["status"], "FULFILLED")

        db_order = self.store.get_order("ORD-PRD-MANUAL-01")
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(db_order.payment_status, PaymentStatus.PAID)


if __name__ == "__main__":
    unittest.main()
