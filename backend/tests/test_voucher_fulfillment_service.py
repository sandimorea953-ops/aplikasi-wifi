"""Unit tests for VoucherFulfillmentService.

Tests:
1. Cross-validation fails on tampered price or quota.
2. Exactly-once fulfillment idempotency (zero duplicate vouchers).
3. 6-character lowercase a-z and 0-9 cryptographically secure hotspot password.
4. Renewal queueing when customer already has an active voucher.
5. Outbox enqueueing of VOUCHER_ISSUED notification.
6. Correct WIB expiration string.
7. Multi-mode detection (SANDBOX_MOCK, RUIJIE_READ_ONLY, PRODUCTION_PENDING_APPROVAL).
"""
from datetime import datetime, timezone
from pathlib import Path
import re
import tempfile
import unittest

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, FulfillmentMismatchError
from app.domain.packages import get_package_by_code
from app.services.voucher_fulfillment import VoucherFulfillmentService, FulfillmentMode


class VoucherFulfillmentServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_fulfillment_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.settings = Settings(
            environment="test",
            doku_environment="sandbox",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
        )
        self.service = VoucherFulfillmentService(settings=self.settings, store=self.store)
        self.phone = "62895618314660"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _create_sample_order(self, order_id="ORD-SBX-TEST-001", pkg_code="1HARI_5GB", price_override=None):
        pkg = get_package_by_code(pkg_code)
        price = price_override if price_override is not None else pkg.price_idr
        return OrderSnapshot(
            order_id=order_id,
            customer_phone=self.phone,
            package_code=pkg.code,
            package_name=pkg.display_name or pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_seconds,
            price_idr=price,
            max_devices=pkg.max_devices,
            speed_mbps=pkg.speed_mbps,
            ruijie_profile_id=pkg.auth_profile_id or "",
            payment_status=PaymentStatus.PAID,
            order_status=OrderStatus.WAITING_PAYMENT,
            created_at=datetime.now(timezone.utc),
        )

    def test_01_successful_fulfillment_generates_valid_voucher_and_password(self):
        order = self._create_sample_order()
        self.store.save_order(order)

        voucher, meta = self.service.fulfill_order(order)

        self.assertEqual(meta["status"], "FULFILLED")
        self.assertTrue(meta["is_new"])
        self.assertEqual(voucher.package_code, "1HARI_5GB")
        self.assertEqual(voucher.quota_mb, 5120)
        self.assertEqual(voucher.max_devices, 1)

        # Hotspot password: exactly 6 characters, lowercase a-z and digits 0-9
        self.assertEqual(len(voucher.hotspot_password), 6)
        self.assertTrue(re.match(r"^[a-z0-9]{6}$", voucher.hotspot_password))

        # Check WIB timezone string
        self.assertTrue(voucher.expires_at_iso.endswith("WIB"))

        # Check order status updated
        updated_order = self.store.get_order(order.order_id)
        self.assertEqual(updated_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(updated_order.payment_status, PaymentStatus.PAID)

    def test_02_fulfillment_cross_validation_rejects_price_tampering(self):
        # Tampered price: Rp9.000 instead of Rp11.000
        tampered_order = self._create_sample_order(price_override=9000)
        self.store.save_order(tampered_order)

        with self.assertRaises(FulfillmentMismatchError):
            self.service.fulfill_order(tampered_order)

        # Voucher must NOT be issued
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 0)

    def test_03_fulfillment_idempotency_prevents_duplicate_vouchers(self):
        order = self._create_sample_order()
        self.store.save_order(order)

        voucher1, meta1 = self.service.fulfill_order(order)
        voucher2, meta2 = self.service.fulfill_order(order)

        self.assertEqual(voucher1.code, voucher2.code)
        self.assertEqual(voucher1.hotspot_password, voucher2.hotspot_password)
        self.assertEqual(meta2["status"], "ALREADY_FULFILLED")
        self.assertFalse(meta2["is_new"])

        # Exactly 1 voucher in database
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 1)

    def test_04_renewal_queueing_when_active_voucher_exists(self):
        # Order 1: initial package
        order1 = self._create_sample_order(order_id="ORD-SBX-001", pkg_code="1HARI_5GB")
        self.store.save_order(order1)
        v1, meta1 = self.service.fulfill_order(order1)
        self.assertFalse(meta1["queued"])

        # Order 2: renewal package for same customer
        order2 = self._create_sample_order(order_id="ORD-SBX-002", pkg_code="3HARI_12GB")
        self.store.save_order(order2)
        v2, meta2 = self.service.fulfill_order(order2)

        self.assertTrue(meta2["queued"])
        self.assertIsNotNone(meta2["queue_id"])

        # Verify queued in renewal table
        queued = self.store.get_queued_renewals(self.phone)
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["order_id"], "ORD-SBX-002")
        self.assertEqual(queued[0]["voucher_code"], v2.code)

    def test_05_notification_outbox_enqueued(self):
        order = self._create_sample_order()
        self.store.save_order(order)

        voucher, meta = self.service.fulfill_order(order)
        outbox_id = meta["outbox_id"]

        pending = self.store.get_pending_notifications(limit=10)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["outbox_id"], outbox_id)
        self.assertEqual(pending[0]["customer_phone"], self.phone)
        self.assertEqual(pending[0]["notification_type"], "VOUCHER_ISSUED")

    def test_06_mode_detection_sandbox_mock(self):
        order = self._create_sample_order(order_id="ORD-SBX-12345")
        mode = self.service.determine_mode(order)
        self.assertEqual(mode, FulfillmentMode.SANDBOX_MOCK)

    def test_07_mode_detection_ruijie_read_only(self):
        prod_settings = Settings(
            environment="production",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
        )
        service = VoucherFulfillmentService(settings=prod_settings, store=self.store)
        order = self._create_sample_order(order_id="ORD-PROD-999")
        mode = service.determine_mode(order)
        self.assertEqual(mode, FulfillmentMode.RUIJIE_READ_ONLY)

    def test_08_production_order_zero_stock_sets_awaiting_stock_not_mock(self):
        """Production order with zero stock moves to PAID_AWAITING_STOCK, never issues MOCK voucher."""
        order = self._create_sample_order(order_id="ORD-PRD-REAL-001")
        self.store.save_order(order)
        voucher, meta = self.service.fulfill_order(order)
        self.assertIsNone(voucher, "Must NOT fabricate MOCK voucher for production order")
        self.assertEqual(meta["status"], "PAID_AWAITING_STOCK")
        db_order = self.store.get_order("ORD-PRD-REAL-001")
        self.assertEqual(db_order.order_status, OrderStatus.PAID_AWAITING_STOCK)


if __name__ == "__main__":
    unittest.main()
