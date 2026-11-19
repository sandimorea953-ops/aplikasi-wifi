"""Comprehensive Test Suite for BICONNECT M16.1 — DUAL-PATH VOUCHER READINESS.

Covers the 15 requirements:
1. Audit existing pre-provisioned encrypted voucher inventory workflow.
2. Secure import of Ruijie voucher exports (CSV, TSV, JSON).
3. Canonical eight-package mapping.
4. Duplicate voucher prevention.
5. Atomic stock reservation.
6. Exactly-once fulfillment (one payment cannot issue multiple vouchers).
7. Stock availability check before checkout.
8. Stock release after payment expiry and cancellation.
9. Low-stock alerts.
10. Voucher ownership binding.
11. Encrypted credential delivery preparation.
12. Admin inventory management and reporting.
13. Existing voucher expiry and activation limitations.
14. Safe reconciliation for unknown voucher validity.
15. Truthful display of unavailable live quota/devices (never fabricated).
"""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

from app.core.config import Settings
from app.core.voucher_crypto import (
    VoucherCryptoError,
    VoucherKeyring,
    derive_environment_key,
    mask_voucher_code,
)
from app.domain.customer_store import CustomerDataStore, decrypt_secret
from app.domain.order_snapshot import (
    FulfillmentMismatchError,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    validate_order_voucher_match,
)
from app.domain.packages import PACKAGES, get_package_by_code
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
    compute_code_hash,
    normalize_import_dict,
    parse_ruijie_csv_export,
    parse_ruijie_json_export,
    preflight_ruijie_export,
)
from app.domain.voucher_lifecycle import VoucherLifecycleState, VALID_TRANSITIONS
from app.services.customer_router import CustomerSessionRouter
from app.services.ruijie_stock_monitor import RuijieStockMonitor
from app.services.ruijie_stock_service import RuijieStockService
from app.services.voucher_fulfillment import VoucherFulfillmentService, FulfillmentMode


class M16DualPathVoucherReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_m16_vault.sqlite"
        self.store = CustomerDataStore(db_path=self.db_path)
        self.settings = Settings(
            environment="test",
            doku_mode="sandbox",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            stop_sale_enabled=False,
            m7_stock_alert_threshold=2,
        )
        self.fulfillment = VoucherFulfillmentService(settings=self.settings, store=self.store)

    def tearDown(self):
        self.temp_dir.cleanup()

    # -------------------------------------------------------------------------
    # 1. Pre-provisioned encrypted voucher inventory workflow
    # -------------------------------------------------------------------------
    def test_01_encrypted_inventory_workflow(self):
        """Verifies AES-256-GCM encryption at rest, HMAC search hashing, and status lifecycle."""
        raw_code = "RJ-1HARI-5GB-TEST01"
        row = VoucherImportRow(
            voucher_code=raw_code,
            package_code="1HARI_5GB",
            hotspot_password="pass12",
        )
        res = self.store.import_inventory_batch([row], operator_id="TEST_OP")
        self.assertEqual(res.imported_count, 1)

        # Inspect directly from SQLite to prove encryption at rest
        with self.store._get_connection() as conn:
            db_row = conn.execute("SELECT * FROM real_voucher_inventory WHERE package_code = '1HARI_5GB'").fetchone()
            self.assertIsNotNone(db_row)
            self.assertTrue(db_row["code_ciphertext"].startswith("enc:v2:"))
            self.assertNotEqual(db_row["code_ciphertext"], raw_code)
            # Verify plaintext code is NOT stored anywhere in the database row
            self.assertNotIn(raw_code, db_row["code_ciphertext"])
            # Verify HMAC-SHA256 fingerprint matches
            expected_hash = compute_code_hash(self.store.store_secret, raw_code)
            self.assertEqual(db_row["code_hash"], expected_hash)
            self.assertEqual(db_row["status"], "AVAILABLE")

    # -------------------------------------------------------------------------
    # 2. Secure import of Ruijie voucher exports (CSV, TSV, JSON)
    # -------------------------------------------------------------------------
    def test_02_secure_import_csv_tsv_json(self):
        """Verifies parsing of CSV, TSV, and JSON exports with flexible column aliases."""
        csv_data = """No Voucher,Paket,Kata Sandi,Kuota (MB),Durasi (menit)
RJ-8JAM-001,8JAM_2GB,abc123,2048,480
RJ-1HARI-002,1HARI_5GB,def456,5120,1440
"""
        rows, errs = parse_ruijie_csv_export(csv_data)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(errs), 0)
        self.assertEqual(rows[0].voucher_code, "RJ-8JAM-001")
        self.assertEqual(rows[0].package_code, "8JAM_2GB")

        tsv_data = "voucher\tpackage\thotspot_password\nRJ-3HARI-003\t3HARI_12GB\tpass3k\n"
        tsv_rows, tsv_errs = parse_ruijie_csv_export(tsv_data)
        self.assertEqual(len(tsv_rows), 1)
        self.assertEqual(tsv_rows[0].voucher_code, "RJ-3HARI-003")

        json_data = json.dumps([
            {"pin": "RJ-7HARI-004", "user_group": "7HARI_25GB", "password": "pass7k"},
            {"code": "RJ-14HARI-005", "profile": "14HARI_50GB", "password": "pass14k"},
        ])
        json_rows, json_errs = parse_ruijie_json_export(json_data)
        self.assertEqual(len(json_rows), 2)
        self.assertEqual(json_rows[0].voucher_code, "RJ-7HARI-004")
        self.assertEqual(json_rows[1].voucher_code, "RJ-14HARI-005")

    # -------------------------------------------------------------------------
    # 3. Canonical eight-package mapping
    # -------------------------------------------------------------------------
    def test_03_canonical_eight_package_mapping(self):
        """Verifies canonical 8 packages and strict rejection of mock-only multi-device packages from real inventory."""
        self.assertEqual(len(PACKAGES), 8)

        # Valid single-device packages should import cleanly
        valid_row = VoucherImportRow(voucher_code="RJ-VALID-8J", package_code="8JAM_2GB")
        self.assertEqual(valid_row.package_code, "8JAM_2GB")

        # M16.2 Resolution: Multi-device packages (2HP & 3HP) are approved for physical inventory import
        row_2hp = VoucherImportRow(voucher_code="RJ-VALID-2HP", package_code="30HARI_140GB_2HP")
        self.assertEqual(row_2hp.package_code, "30HARI_140GB_2HP")
        self.assertEqual(row_2hp.max_devices, 2)

        row_3hp = VoucherImportRow(voucher_code="RJ-VALID-3HP", package_code="30HARI_190GB_3HP")
        self.assertEqual(row_3hp.package_code, "30HARI_190GB_3HP")
        self.assertEqual(row_3hp.max_devices, 3)

        # Mismatch in profile consistency must be rejected
        with self.assertRaises(ValueError) as ctx:
            VoucherImportRow(voucher_code="RJ-MISMATCH-2HP", package_code="30HARI_140GB_2HP", max_devices=1)
        self.assertIn("Max devices mismatch", str(ctx.exception))

        # Unknown package codes must be rejected
        with self.assertRaises(ValueError) as ctx:
            VoucherImportRow(voucher_code="RJ-UNKNOWN-99", package_code="99K_UNOFFICIAL")
        self.assertIn("Unknown package code", str(ctx.exception))

    # -------------------------------------------------------------------------
    # 4. Duplicate voucher prevention
    # -------------------------------------------------------------------------
    def test_04_duplicate_voucher_prevention(self):
        """Verifies batch duplicate detection and vault uniqueness enforcement."""
        code = "RJ-DUP-CHECK-001"
        row1 = VoucherImportRow(voucher_code=code, package_code="8JAM_2GB")
        res1 = self.store.import_inventory_batch([row1])
        self.assertEqual(res1.imported_count, 1)

        # Attempt to import identical code again: must be flagged as duplicate
        row2 = VoucherImportRow(voucher_code=code, package_code="8JAM_2GB")
        res2 = self.store.import_inventory_batch([row2])
        self.assertEqual(res2.imported_count, 0)
        self.assertEqual(res2.duplicate_count, 1)

        # Preflight also detects intra-file duplicates
        csv_dup = f"code,package\n{code},8JAM_2GB\n{code},8JAM_2GB\n"
        preflight = preflight_ruijie_export(csv_dup)
        self.assertEqual(preflight["batch_duplicates"], 1)

    # -------------------------------------------------------------------------
    # 5. Atomic stock reservation
    # -------------------------------------------------------------------------
    def test_05_atomic_stock_reservation(self):
        """Verifies atomic CAS state transition from AVAILABLE to RESERVED with audit ledger."""
        row = VoucherImportRow(voucher_code="RJ-RESERVE-001", package_code="8JAM_2GB")
        self.store.import_inventory_batch([row])

        item = self.store.reserve_inventory_voucher("8JAM_2GB", "ORD-TEST-001", "62895618314660")
        self.assertIsNotNone(item)
        self.assertEqual(item.status, InventoryStatus.RESERVED)
        self.assertEqual(item.assigned_order_id, "ORD-TEST-001")

        # Second reservation attempt must return None (stock exhausted)
        second = self.store.reserve_inventory_voucher("8JAM_2GB", "ORD-TEST-002", "62895618314660")
        self.assertIsNone(second)

        # Verify audit ledger entry
        with self.store._get_connection() as conn:
            ledger = conn.execute("SELECT * FROM inventory_audit_ledger WHERE order_id = 'ORD-TEST-001'").fetchone()
            self.assertIsNotNone(ledger)
            self.assertEqual(ledger["action"], "RESERVE")
            self.assertEqual(ledger["before_status"], "AVAILABLE")
            self.assertEqual(ledger["after_status"], "RESERVED")

    # -------------------------------------------------------------------------
    # 6. One payment cannot issue multiple vouchers (idempotency)
    # -------------------------------------------------------------------------
    def test_06_exactly_once_fulfillment_idempotency(self):
        """Verifies that multiple fulfillment calls for the same order return the existing voucher without extra allocations."""
        row1 = VoucherImportRow(voucher_code="RJ-ONCE-001", package_code="8JAM_2GB")
        row2 = VoucherImportRow(voucher_code="RJ-ONCE-002", package_code="8JAM_2GB")
        self.store.import_inventory_batch([row1, row2])

        pkg = get_package_by_code("8JAM_2GB")
        order = OrderSnapshot.from_package(pkg, "62895618314660", "ORD-PRD-20261119-TEST01")
        self.store.save_order(order)

        # First fulfillment: issues first voucher
        v1, meta1 = self.fulfillment.fulfill_order(order, force_inventory=True)
        self.assertIsNotNone(v1)
        self.assertTrue(meta1["is_new"])

        # Second fulfillment: returns exact same voucher idempotently
        v2, meta2 = self.fulfillment.fulfill_order(order, force_inventory=True)
        self.assertEqual(v1.code, v2.code)
        self.assertFalse(meta2["is_new"])
        self.assertEqual(meta2["status"], "ALREADY_FULFILLED")

        # Prove second inventory item remains AVAILABLE and was NOT allocated
        with self.store._get_connection() as conn:
            avail_count = conn.execute("SELECT COUNT(*) FROM real_voucher_inventory WHERE status = 'AVAILABLE'").fetchone()[0]
            self.assertEqual(avail_count, 1)

    # -------------------------------------------------------------------------
    # 7. Stock availability check before checkout
    # -------------------------------------------------------------------------
    def test_07_stock_availability_check_before_checkout(self):
        """Verifies checkout blocks payment creation when inventory count is 0."""
        router = CustomerSessionRouter(recipient="62895618314660", settings=self.settings, store=self.store)
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, "62895618314660", "ORD-PRD-20261119-STOCK01")
        router.current_order = order
        self.store.save_order(order)

        # Stock is 0: checkout must be rejected
        text, reply_type, state = router._initiate_doku_checkout_payment()
        self.assertEqual(reply_type, "OUT_OF_STOCK_REPLY")
        self.assertIn("sedang habis", text)
        self.assertIsNone(getattr(router.current_order, "payment_url", None))

    # -------------------------------------------------------------------------
    # 8. Stock release after payment expiry and cancellation
    # -------------------------------------------------------------------------
    def test_08_stock_release_after_payment_expiry_and_cancellation(self):
        """Verifies that cancelling or expiring an order immediately releases reserved stock."""
        row = VoucherImportRow(voucher_code="RJ-RELEASE-001", package_code="3HARI_12GB")
        self.store.import_inventory_batch([row])

        item = self.store.reserve_inventory_voucher("3HARI_12GB", "ORD-PRD-RELEASE-01", "62895618314660")
        self.assertIsNotNone(item)
        self.assertEqual(self.store.get_available_inventory_count("3HARI_12GB"), 0)

        # Cancel order: must automatically release reserved voucher back to AVAILABLE
        pkg = get_package_by_code("3HARI_12GB")
        order = OrderSnapshot.from_package(pkg, "62895618314660", "ORD-PRD-RELEASE-01")
        cancelled_order = order.with_status(OrderStatus.CANCELLED, PaymentStatus.FAILED)
        self.store.save_order(cancelled_order)

        self.assertEqual(self.store.get_available_inventory_count("3HARI_12GB"), 1)
        with self.store._get_connection() as conn:
            inv = conn.execute("SELECT status, assigned_order_id FROM real_voucher_inventory WHERE inventory_id = ?", (item.inventory_id,)).fetchone()
            self.assertEqual(inv["status"], "AVAILABLE")
            self.assertIsNone(inv["assigned_order_id"])

        # Also test background stale sweeper
        item2 = self.store.reserve_inventory_voucher("3HARI_12GB", "ORD-PRD-STALE-01", "62895618314660")
        self.assertIsNotNone(item2)
        # Simulate reservation 45 minutes ago
        past_iso = (datetime.now(timezone.utc) - timedelta(minutes=45)).isoformat()
        with self.store._get_connection() as conn:
            conn.execute("UPDATE real_voucher_inventory SET reserved_at = ? WHERE inventory_id = ?", (past_iso, item2.inventory_id))

        swept = self.store.release_stale_reserved_inventory(ttl_seconds=1800.0)
        self.assertEqual(swept, 1)
        self.assertEqual(self.store.get_available_inventory_count("3HARI_12GB"), 1)

    # -------------------------------------------------------------------------
    # 9. Low-stock alerts
    # -------------------------------------------------------------------------
    def test_09_low_stock_and_out_of_stock_alerts(self):
        """Verifies low-stock threshold detection and out-of-stock guards."""
        monitor = RuijieStockMonitor(
            service=RuijieStockService(store=self.store, settings=self.settings),
            low_stock_threshold=2,
        )
        state = monitor.poll_once()
        self.assertIn("ALERT_STOCK_UNAVAILABLE: 8JAM_2GB sellable stock is 0 (CATALOG_READY)", state.active_alerts)

        # Import 1 voucher (below threshold of 2): should raise low inventory alert
        self.store.import_inventory_batch([VoucherImportRow(voucher_code="RJ-LOW-01", package_code="8JAM_2GB")])
        state2 = monitor.poll_once()
        self.assertIn("ALERT_LOW_INVENTORY: 8JAM_2GB sellable stock is low (1 vouchers left)", state2.active_alerts)

    # -------------------------------------------------------------------------
    # 10. Voucher ownership binding
    # -------------------------------------------------------------------------
    def test_10_voucher_ownership_binding(self):
        """Verifies vouchers are strictly isolated per customer phone and order ID."""
        row = VoucherImportRow(voucher_code="RJ-OWNER-001", package_code="8JAM_2GB")
        self.store.import_inventory_batch([row])

        pkg = get_package_by_code("8JAM_2GB")
        order_cust_a = OrderSnapshot.from_package(pkg, "628111111111", "ORD-PRD-CUST-A")
        self.store.save_order(order_cust_a)
        v_a, _ = self.fulfillment.fulfill_order(order_cust_a, force_inventory=True)
        self.store.save_voucher(v_a, "628111111111", order_cust_a.order_id)

        # Customer A sees voucher
        vouchers_a = self.store.get_active_vouchers_for_customer("628111111111")
        self.assertEqual(len(vouchers_a), 1)
        self.assertEqual(vouchers_a[0].code, v_a.code)

        # Customer B has 0 vouchers (cannot see Customer A's voucher)
        vouchers_b = self.store.get_active_vouchers_for_customer("628222222222")
        self.assertEqual(len(vouchers_b), 0)

    # -------------------------------------------------------------------------
    # 11. Encrypted credential delivery preparation
    # -------------------------------------------------------------------------
    def test_11_credential_delivery_masking_and_decryption(self):
        """Verifies voucher code masking in logs and decryption only at delivery."""
        raw_code = "RJ-SECRET-DELIVERY-99"
        self.assertEqual(mask_voucher_code(raw_code), "RJ-***-99")
        self.assertEqual(mask_voucher_code("VC-10GB-ABCD"), "VC-***-ABCD")

        row = VoucherImportRow(voucher_code=raw_code, package_code="14HARI_50GB")
        self.store.import_inventory_batch([row])

        with self.store._get_connection() as conn:
            db_row = conn.execute("SELECT code_ciphertext FROM real_voucher_inventory WHERE package_code = '14HARI_50GB'").fetchone()
            self.assertIsNotNone(db_row)
            decrypted = decrypt_secret(db_row["code_ciphertext"], self.store.store_secret)
            self.assertEqual(decrypted, raw_code)

    # -------------------------------------------------------------------------
    # 12. Admin inventory management and reporting
    # -------------------------------------------------------------------------
    def test_12_admin_inventory_reporting(self):
        """Verifies summary reporting across all 8 packages and inventory lifecycle."""
        summary = self.store.get_inventory_summary()
        self.assertIn("8JAM_2GB", summary)
        self.assertIn("30HARI_80GB", summary)
        for stat in ["AVAILABLE", "RESERVED", "ASSIGNED", "INVALID"]:
            self.assertIn(stat, summary["8JAM_2GB"])

    # -------------------------------------------------------------------------
    # 13. Voucher expiry and activation limitations
    # -------------------------------------------------------------------------
    def test_13_voucher_expiry_and_activation_limitations(self):
        """Verifies that voucher lifecycle transitions follow canonical state machine rules."""
        self.assertIn(VoucherLifecycleState.RESERVED, VALID_TRANSITIONS[VoucherLifecycleState.AVAILABLE])
        self.assertIn(VoucherLifecycleState.AVAILABLE, VALID_TRANSITIONS[VoucherLifecycleState.RESERVED])
        self.assertIn(VoucherLifecycleState.ISSUED, VALID_TRANSITIONS[VoucherLifecycleState.RESERVED])
        # Direct transition from EXPIRED to AVAILABLE is strictly forbidden
        self.assertNotIn(VoucherLifecycleState.AVAILABLE, VALID_TRANSITIONS[VoucherLifecycleState.EXPIRED])

    # -------------------------------------------------------------------------
    # 14. Safe reconciliation for unknown voucher validity
    # -------------------------------------------------------------------------
    def test_14_safe_reconciliation_unknown_state(self):
        """Verifies UNKNOWN status is safely supported without guessing or fabricating state."""
        self.assertIn(VoucherLifecycleState.UNKNOWN, VoucherLifecycleState)
        self.assertIn(VoucherLifecycleState.UNKNOWN, VALID_TRANSITIONS[VoucherLifecycleState.ACTIVE])

    # -------------------------------------------------------------------------
    # 15. Truthful display of live quota and device telemetry (never fabricated)
    # -------------------------------------------------------------------------
    def test_15_no_fabrication_of_live_quota_or_devices(self):
        """Verifies new vouchers do NOT fabricate fake MAC addresses or fabricated quota usage."""
        pkg = get_package_by_code("8JAM_2GB")
        order = OrderSnapshot.from_package(pkg, "62895618314660", "ORD-TEST-FABRICATE")
        v = VoucherSnapshot.from_order(order, voucher_code="RJ-TRUTHFUL-01")

        # Newly issued voucher has 100% full quota remaining
        self.assertEqual(v.quota_remaining_mb, order.quota_mb)
        # Newly issued voucher has 0 bound devices until user connects
        self.assertEqual(v.bound_devices, [])

        router = CustomerSessionRouter(recipient="62895618314660", settings=self.settings, store=self.store)
        router.active_demo_voucher = v
        dev_text = router.get_devices_text()
        self.assertIn("Belum ada perangkat (MAC) yang terikat", dev_text)
        self.assertNotIn("00:1A:2B:3C", dev_text)


if __name__ == "__main__":
    unittest.main()
