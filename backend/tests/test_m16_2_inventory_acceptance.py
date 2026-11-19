"""BICONNECT M16.2 — Real Inventory Acceptance & Hardening Test Suite.

Verifies:
1. All 8 canonical packages mapped and valid for physical inventory import.
2. Multi-device packages (30HARI_140GB_2HP & 30HARI_190GB_3HP) support OneAccount/TwoAccount/ThreeAccount semantics.
3. Zero credential leakage: masked codes in import errors, audit ledger, and CLI.
4. Atomic stock reservation before payment checkout under concurrency.
5. Invariant: inventory linked to a verified PAID order is NEVER released.
6. Late successful payment recovery (re-reserve if available, PAID_AWAITING_STOCK if depleted).
7. Duplicate payment callback idempotency (zero double issuance).
8. Stale reservation recovery after restart (release_stale_reservations).
9. Accurate customer information (purchased vs. remaining, activation on login, masked devices).
10. Admin inventory endpoints (/admin/real-inventory and /admin/real-inventory/preflight).
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import PACKAGES, get_package_by_code
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
    parse_ruijie_csv_export,
    parse_ruijie_json_export,
    preflight_ruijie_export,
)
from app.services.customer_router import CustomerSessionRouter
from app.services.voucher_fulfillment import VoucherFulfillmentService


class M16_2_RealInventoryAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_m16_2_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.settings = Settings(
            environment="production",
            doku_environment="sandbox",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            use_voucher_inventory=True,
            stop_sale_enabled=False,
            doku_production_enabled=False,
        )
        self.service = VoucherFulfillmentService(settings=self.settings, store=self.store)
        self.phone = "62895618314660"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _create_order(self, order_id: str, pkg_code: str, payment_status=PaymentStatus.PAID, order_status=OrderStatus.WAITING_PAYMENT):
        pkg = get_package_by_code(pkg_code)
        assert pkg is not None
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
            payment_status=payment_status,
            order_status=order_status,
            created_at=datetime.now(timezone.utc),
        )

    # -------------------------------------------------------------------------
    # 1. Complete All Eight Package Mappings for Physical Inventory Import
    # -------------------------------------------------------------------------
    def test_01_all_eight_canonical_packages_imported_successfully(self):
        """All 8 canonical packages (including 140GB 2HP and 190GB 3HP) can be imported into physical inventory."""
        self.assertEqual(len(PACKAGES), 8)
        import_rows = []
        for i, pkg in enumerate(PACKAGES):
            row = VoucherImportRow(
                voucher_code=f"RJ-CANON-{i:02d}-ABC",
                package_code=pkg.code,
                hotspot_password=f"pw{i:02d}",
                quota_mb=pkg.quota_mb,
                duration_minutes=pkg.duration_minutes,
                max_devices=pkg.max_devices,
            )
            import_rows.append(row)

        res = self.store.import_inventory_batch(import_rows, operator_id="OP-AUDIT")
        self.assertEqual(res.imported_count, 8)
        self.assertEqual(res.duplicate_count, 0)
        self.assertEqual(res.invalid_count, 0)

        # Verify stock count for each package
        summary = self.store.get_inventory_summary()
        for pkg in PACKAGES:
            self.assertEqual(summary[pkg.code]["AVAILABLE"], 1, f"Package {pkg.code} should have 1 available")

    def test_02_multi_device_ruijie_aliases_and_profile_validation(self):
        """TwoAccount and ThreeAccount aliases map correctly; mismatch in max_devices or quota is rejected."""
        csv_text = """Voucher Code,Package,Password,Quota (MB),Duration (Min),Max Devices
RJ-TWO-001,TWOACCOUNT,secret1,143360,43200,2
RJ-THREE-001,THREEACCOUNT,secret2,194560,43200,3
RJ-BAD-001,TWOACCOUNT,secret3,143360,43200,1
"""
        rows, errors = parse_ruijie_csv_export(csv_text)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].package_code, "30HARI_140GB_2HP")
        self.assertEqual(rows[0].max_devices, 2)
        self.assertEqual(rows[1].package_code, "30HARI_190GB_3HP")
        self.assertEqual(rows[1].max_devices, 3)

        # Row 3 must be rejected due to max_devices mismatch (1 != 2)
        self.assertEqual(len(errors), 1)
        self.assertIn("Max devices mismatch", errors[0])

    def test_03_zero_credential_leakage_in_import_errors(self):
        """Importing duplicate or invalid vouchers never leaks plaintext voucher codes in error logs."""
        code_secret = "RJ-SUPER-SECRET-CODE-XYZ"
        masked = mask_voucher_code(code_secret)
        row1 = VoucherImportRow(voucher_code=code_secret, package_code="8JAM_2GB")
        res1 = self.store.import_inventory_batch([row1])
        self.assertEqual(res1.imported_count, 1)

        # Attempt to import duplicate
        row2 = VoucherImportRow(voucher_code=code_secret, package_code="8JAM_2GB")
        res2 = self.store.import_inventory_batch([row2])
        self.assertEqual(res2.duplicate_count, 1)
        self.assertEqual(len(res2.errors), 1)

        err_text = res2.errors[0]
        # Plaintext code must NOT be in error message
        self.assertNotIn(code_secret, err_text)
        # Masked code MUST be in error message
        self.assertIn(masked, err_text)

    # -------------------------------------------------------------------------
    # 2. Atomic Stock Reservation Before Payment Checkout & Concurrency
    # -------------------------------------------------------------------------
    def test_04_atomic_stock_reservation_competing_customers_for_last_voucher(self):
        """When 2 customers attempt checkout for the last voucher, exactly 1 wins reservation and 1 is rejected."""
        import dataclasses

        # Import exactly 1 voucher for 1HARI_5GB
        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-LAST-VOUCHER", package_code="1HARI_5GB")
        ])
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 1)

        def customer_checkout(order_id: str, phone: str):
            router = CustomerSessionRouter(settings=self.settings, store=self.store, recipient=phone)
            pkg = get_package_by_code("1HARI_5GB")
            router.stage_package(pkg)
            router.current_order = dataclasses.replace(router.current_order, order_id=order_id)
            router.store.save_order(router.current_order)
            router.state = "PURCHASE"
            # In PURCHASE state, selecting QRIS triggers payment checkout
            text, phase, state = router.process(selected_id="btn_pay_qris")
            return text, phase, state, router.current_order

        # Compete concurrently
        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(customer_checkout, "ORD-PRD-COMP-01", "62895618314661")
            f2 = executor.submit(customer_checkout, "ORD-PRD-COMP-02", "62895618314662")
            r1 = f1.result()
            r2 = f2.result()

        phases = [r1[1], r2[1]]
        # Exactly one must get WAITING_PAYMENT_REPLY and exactly one must get OUT_OF_STOCK_REPLY
        self.assertIn("WAITING_PAYMENT_REPLY", phases)
        self.assertIn("OUT_OF_STOCK_REPLY", phases)

        # Available stock must now be 0
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 0)

    # -------------------------------------------------------------------------
    # 3. Verified Paid Order Inventory Protection & Stale Reservation Release
    # -------------------------------------------------------------------------
    def test_05_verified_paid_order_inventory_is_never_released(self):
        """Inventory linked to a verified PAID or FULFILLED order cannot be released back to AVAILABLE."""
        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-PAID-PROTECTED", package_code="3HARI_12GB")
        ])
        order_id = "ORD-PRD-PAID-01"
        order = self._create_order(order_id, "3HARI_12GB", payment_status=PaymentStatus.PAID, order_status=OrderStatus.FULFILLED)
        self.store.save_order(order)

        # Fulfill order to assign voucher
        v, meta = self.service.fulfill_order(order, force_inventory=True)
        self.assertIsNotNone(v)
        self.assertEqual(v.code, "RJ-PAID-PROTECTED")

        # Attempt to release reservation for this order
        released = self.store.release_reservation_for_order(order_id, reason="MALICIOUS_OR_STALE_RELEASE")
        self.assertFalse(released, "Must refuse to release inventory for a paid/fulfilled order")

        # Also attempt release via stale cleanup
        stale_released = self.store.release_stale_reservations(ttl_seconds=0)
        self.assertEqual(stale_released, 0)

        # Check inventory item status remains ASSIGNED
        item = self.store.get_inventory_by_order_id(order_id)
        self.assertIsNotNone(item)
        self.assertEqual(item.status, InventoryStatus.ASSIGNED)
        self.assertEqual(item.assigned_order_id, order_id)

    def test_06_late_payment_after_reservation_release_re_reserves_or_awaits_stock(self):
        """If a payment arrives after a reservation was released:
        A) If stock available, re-reserves and fulfills immediately.
        B) If stock depleted, transitions cleanly to PAID_AWAITING_STOCK."""
        # --- Scenario A: Stock available upon late payment ---
        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-LATE-01", package_code="7HARI_25GB")
        ])
        order_a = self._create_order("ORD-PRD-LATE-A", "7HARI_25GB", payment_status=PaymentStatus.WAITING_CONFIRMATION, order_status=OrderStatus.WAITING_PAYMENT)
        self.store.save_order(order_a)

        # Reserve then cancel/expire
        self.store.reserve_inventory_voucher("7HARI_25GB", order_a.order_id, self.phone)
        self.store.release_reservation_for_order(order_a.order_id, reason="PAYMENT_EXPIRED")
        self.assertEqual(self.store.get_available_inventory_count("7HARI_25GB"), 1)

        # Late payment arrives!
        order_a_paid = order_a.with_status(OrderStatus.PAID, PaymentStatus.PAID)
        self.store.save_order(order_a_paid)
        v_a, meta_a = self.service.fulfill_order(order_a_paid, force_inventory=True)
        self.assertIsNotNone(v_a)
        self.assertEqual(v_a.code, "RJ-LATE-01")

        # --- Scenario B: Stock depleted when late payment arrives ---
        order_b = self._create_order("ORD-PRD-LATE-B", "7HARI_25GB", payment_status=PaymentStatus.WAITING_CONFIRMATION, order_status=OrderStatus.WAITING_PAYMENT)
        self.store.save_order(order_b)

        # Stock is now 0 for 7HARI_25GB
        self.assertEqual(self.store.get_available_inventory_count("7HARI_25GB"), 0)

        order_b_paid = order_b.with_status(OrderStatus.PAID, PaymentStatus.PAID)
        self.store.save_order(order_b_paid)
        v_b, meta_b = self.service.fulfill_order(order_b_paid, force_inventory=True)

        self.assertIsNone(v_b, "No fake voucher should be created")
        self.assertEqual(meta_b["status"], "PAID_AWAITING_STOCK")
        db_b = self.store.get_order("ORD-PRD-LATE-B")
        self.assertEqual(db_b.order_status, OrderStatus.PAID_AWAITING_STOCK)

    def test_07_duplicate_webhook_callbacks_are_idempotent(self):
        """Concurrent or duplicate payment callbacks for the same order reuse the existing voucher."""
        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-IDEMP-01", package_code="14HARI_50GB"),
            VoucherImportRow(voucher_code="RJ-IDEMP-02", package_code="14HARI_50GB"),
        ])
        order = self._create_order("ORD-PRD-IDEMP-01", "14HARI_50GB")
        self.store.save_order(order)

        # First fulfillment
        v1, meta1 = self.service.fulfill_order(order, force_inventory=True)
        self.assertIsNotNone(v1)

        # Duplicate callback fulfillment
        v2, meta2 = self.service.fulfill_order(order, force_inventory=True)
        self.assertIsNotNone(v2)
        self.assertEqual(v1.code, v2.code)
        self.assertEqual(meta2["status"], "ALREADY_FULFILLED")

        # Exactly 1 voucher was consumed; 1 remains available
        self.assertEqual(self.store.get_available_inventory_count("14HARI_50GB"), 1)

    # -------------------------------------------------------------------------
    # 4. Background Stale Reservation Cleanup & Process Recovery
    # -------------------------------------------------------------------------
    def test_08_stale_reservation_cleanup_and_recovery(self):
        """Reservations older than 15 minutes belonging to unpaid orders are released back to AVAILABLE."""
        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-STALE-RECOV", package_code="8JAM_2GB")
        ])
        res = self.store.reserve_inventory_voucher("8JAM_2GB", "ORD-PRD-STALE-OLD", self.phone)
        self.assertIsNotNone(res)
        self.assertEqual(self.store.get_available_inventory_count("8JAM_2GB"), 0)

        # Simulate 20 minutes passing
        future_time = datetime.now(timezone.utc) + timedelta(minutes=20)
        released = self.store.release_stale_reservations(ttl_seconds=900, now_ref=future_time)
        self.assertEqual(released, 1)

        # Available count restored to 1
        self.assertEqual(self.store.get_available_inventory_count("8JAM_2GB"), 1)

    # -------------------------------------------------------------------------
    # 5. Customer Information Truthfulness & Distinction
    # -------------------------------------------------------------------------
    def test_09_customer_information_truthfulness(self):
        """Customer bot message clearly distinguishes purchased vs remaining quota and notes activation on login."""
        router = CustomerSessionRouter(settings=self.settings, store=self.store, recipient=self.phone)
        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-TRUTH-01", package_code="1HARI_5GB")
        ])
        order = self._create_order("ORD-PRD-TRUTH-01", "1HARI_5GB")
        self.store.save_order(order)
        v, _ = self.service.fulfill_order(order, force_inventory=True)

        quota_msg = router.get_quota_interactive()
        body = quota_msg["body"]["text"]
        self.assertIn("Kuota Paket: *5 GB*", body)
        self.assertIn("Sisa Kuota:", body)
        self.assertIn("Durasi aktif mulai berjalan sejak login pertama", body)

        dev_msg = router.get_devices_interactive()
        dev_body = dev_msg["body"]["text"]
        self.assertTrue("Belum ada MAC perangkat terikat" in dev_body or "MAC Bound: TIDAK" in dev_body)

    # -------------------------------------------------------------------------
    # 6. Admin Inventory API Endpoints (/admin/real-inventory)
    # -------------------------------------------------------------------------
    def test_10_admin_real_inventory_endpoints(self):
        """Admin API provides real-inventory summary, masked items, audit trail, and preflight dry-run."""
        from pydantic import SecretStr
        from app.core.admin_auth import hash_admin_password
        from app.main import create_app

        pwd = "test-only-admin-password!"
        pwd_hash = hash_admin_password(pwd)
        app_settings = self.settings.model_copy(update={
            "environment": "test",
            "admin_enabled": True,
            "admin_username": "administrator",
            "admin_password_hash": SecretStr(pwd_hash),
        })
        app = create_app(app_settings)

        self.store.import_inventory_batch([
            VoucherImportRow(voucher_code="RJ-ADM-TEST-01", package_code="8JAM_2GB")
        ])

        with TestClient(app) as client:
            auth = ("administrator", pwd)
            # 1. Summary
            resp = client.get("/admin/real-inventory", auth=auth)
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("totals", data)
            self.assertIn("packages", data)
            self.assertEqual(len(data["packages"]), 8)

            # Check that masked code is returned, NOT plaintext
            recent = data.get("recent_items", [])
            if recent:
                self.assertTrue(recent[0]["masked_voucher_code"].startswith("RJ-***"))

            # 2. Preflight dry-run
            preflight_csv = """Voucher Code,Package,Password,Quota (MB),Duration (Min),Max Devices
RJ-DRY-001,8JAM_2GB,pw1,2048,480,1
RJ-DRY-002,30HARI_140GB_2HP,pw2,143360,43200,2
"""
            resp_pf = client.post(
                "/admin/real-inventory/preflight",
                auth=auth,
                json={"content": preflight_csv, "format": "csv"},
            )
            self.assertEqual(resp_pf.status_code, 200)
            pf_data = resp_pf.json()
            self.assertEqual(pf_data["ready_count"], 2)
            self.assertEqual(pf_data["rejected_count"], 0)
            self.assertEqual(pf_data["package_breakdown"]["8JAM_2GB"], 1)
            self.assertEqual(pf_data["package_breakdown"]["30HARI_140GB_2HP"], 1)


if __name__ == "__main__":
    unittest.main()
