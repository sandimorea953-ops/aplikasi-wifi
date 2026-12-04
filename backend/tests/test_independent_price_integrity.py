"""Independent Price Integrity and Payment Safety Verification Suite.

Guarantees:
- Expected values are completely decoupled from application constants.
- Exact price consistency across Catalog, WhatsApp Detail, Confirmation,
  DOKU Invoice, Payment Callback, Order Snapshot, and History.
- Negative tests for underpayment/drift (Rp90.000, Rp145.000, Rp185.000).
- Zero voucher issuance upon payment mismatch.
"""
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.order_snapshot import (
    FulfillmentMismatchError,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    VoucherSnapshot,
    validate_order_voucher_match,
    validate_payment_amount,
)
from app.domain.packages import get_package_by_code
from app.domain.customer_store import CustomerDataStore
from app.services.customer_router import CustomerSessionRouter

# Hardcoded independent truth table - NEVER import prices from application constants!
INDEPENDENT_OFFICIAL_CATALOG = {
    "8JAM_2GB": {
        "quota_gb": 2,
        "quota_mb": 2048,
        "duration_minutes": 480,
        "price_idr": 6000,
        "price_str": "Rp6.000",
        "max_devices": 1,
    },
    "1HARI_5GB": {
        "quota_gb": 5,
        "quota_mb": 5120,
        "duration_minutes": 1440,
        "price_idr": 11000,
        "price_str": "Rp11.000",
        "max_devices": 1,
    },
    "3HARI_12GB": {
        "quota_gb": 12,
        "quota_mb": 12288,
        "duration_minutes": 4320,
        "price_idr": 22000,
        "price_str": "Rp22.000",
        "max_devices": 1,
    },
    "7HARI_25GB": {
        "quota_gb": 25,
        "quota_mb": 25600,
        "duration_minutes": 10080,
        "price_idr": 40000,
        "price_str": "Rp40.000",
        "max_devices": 1,
    },
    "14HARI_50GB": {
        "quota_gb": 50,
        "quota_mb": 51200,
        "duration_minutes": 20160,
        "price_idr": 65000,
        "price_str": "Rp65.000",
        "max_devices": 1,
    },
    "30HARI_80GB": {
        "quota_gb": 80,
        "quota_mb": 81920,
        "duration_minutes": 43200,
        "price_idr": 100000,
        "price_str": "Rp100.000",
        "max_devices": 1,
    },
    "30HARI_140GB_2HP": {
        "quota_gb": 140,
        "quota_mb": 143360,
        "duration_minutes": 43200,
        "price_idr": 150000,
        "price_str": "Rp150.000",
        "max_devices": 2,
    },
    "30HARI_190GB_3HP": {
        "quota_gb": 190,
        "quota_mb": 194560,
        "duration_minutes": 43200,
        "price_idr": 200000,
        "price_str": "Rp200.000",
        "max_devices": 3,
    },
}


class TestIndependentPriceIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db_file = BACKEND / "tests" / "test_independent_prices.sqlite"
        cls.store = CustomerDataStore(db_path=cls.db_file)
        cls.phone = "62895618314660"

    @classmethod
    def tearDownClass(cls):
        try:
            import gc
            gc.collect()
            if cls.db_file.exists():
                cls.db_file.unlink()
        except OSError:
            pass

    def setUp(self):
        from app.core.config import Settings
        self.store.clear_all()
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)
        self.router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)

    def test_01_all_8_packages_independent_catalog_pricing(self):
        """Verify packages.py domain models match independent truth values."""
        for code, expected in INDEPENDENT_OFFICIAL_CATALOG.items():
            pkg = get_package_by_code(code)
            self.assertIsNotNone(pkg, f"Package {code} missing from domain")
            self.assertEqual(pkg.price_idr, expected["price_idr"], f"Price mismatch for {code}")
            self.assertEqual(pkg.quota_mb, expected["quota_mb"], f"Quota MB mismatch for {code}")
            self.assertEqual(pkg.duration_minutes, expected["duration_minutes"], f"Duration mismatch for {code}")
            self.assertEqual(pkg.max_devices, expected["max_devices"], f"Max devices mismatch for {code}")

    def test_02_all_8_packages_whatsapp_detail_and_confirmation_pricing(self):
        """Verify WhatsApp text outputs display exact independent price strings."""
        for code, expected in INDEPENDENT_OFFICIAL_CATALOG.items():
            pkg = get_package_by_code(code)
            self.router.state = "MENU"
            self.router.stage_package(pkg)

            # Check detail text
            detail_text = self.router.get_detail_text(pkg)
            self.assertIn(expected["price_str"], detail_text, f"Detail text missing {expected['price_str']} for {code}")

            # Check buy confirmation text
            confirm_text = self.router.get_buy_simulation_text()
            self.assertIn(expected["price_str"], confirm_text, f"Confirm text missing {expected['price_str']} for {code}")

    def test_03_all_8_packages_order_snapshot_pricing(self):
        """Verify OrderSnapshot binds strictly to independent official price."""
        for code, expected in INDEPENDENT_OFFICIAL_CATALOG.items():
            pkg = get_package_by_code(code)
            snapshot = OrderSnapshot.from_package(pkg, self.phone)
            self.assertEqual(snapshot.price_idr, expected["price_idr"])
            self.assertEqual(snapshot.max_devices, expected["max_devices"])
            self.assertEqual(snapshot.package_code, code)

    def test_04_all_8_packages_doku_invoice_and_callback_pricing(self):
        """Verify valid payment amount strictly passes validate_payment_amount."""
        for code, expected in INDEPENDENT_OFFICIAL_CATALOG.items():
            pkg = get_package_by_code(code)
            snapshot = OrderSnapshot.from_package(pkg, self.phone)
            # Must succeed for exact amount
            self.assertTrue(validate_payment_amount(snapshot, expected["price_idr"]))

    def test_05_negative_payment_mismatch_80gb_rejection(self):
        """Verify underpayment of Rp90.000 on 80 GB (Rp100.000) is strictly rejected."""
        pkg = get_package_by_code("30HARI_80GB")
        self.assertEqual(pkg.price_idr, 100000)
        order = OrderSnapshot.from_package(pkg, self.phone)

        # 1. Direct payment validation must raise FulfillmentMismatchError
        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order, 90000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))

        # 2. Tampered order in router must be rejected and set to FULFILLMENT_MISMATCH
        tampered_order = OrderSnapshot(
            order_id=order.order_id,
            customer_phone=order.customer_phone,
            package_code=order.package_code,
            package_name=order.package_name,
            quota_mb=order.quota_mb,
            quota_bytes=order.quota_bytes,
            duration_minutes=order.duration_minutes,
            duration_seconds=order.duration_seconds,
            price_idr=90000,  # Forged underpayment
            max_devices=order.max_devices,
        )
        self.router.current_order = tampered_order
        voucher = VoucherSnapshot.from_order(tampered_order)

        with self.assertRaises(FulfillmentMismatchError):
            validate_order_voucher_match(tampered_order, voucher)

        # Confirm router handles mismatch safely
        res = self.router.get_payment_confirmed_interactive()
        self.assertEqual(self.router.current_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(self.router.current_order.payment_status, PaymentStatus.FAILED)
        self.assertIn("KETIDAKSESUAIAN PESANAN", res["body"]["text"])

        # Ensure no voucher was saved
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 0)

    def test_06_negative_payment_mismatch_140gb_rejection(self):
        """Verify underpayment of Rp145.000 on 140 GB (Rp150.000) is strictly rejected."""
        pkg = get_package_by_code("30HARI_140GB_2HP")
        self.assertEqual(pkg.price_idr, 150000)
        order = OrderSnapshot.from_package(pkg, self.phone)

        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order, 145000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))

        tampered_order = OrderSnapshot(
            order_id=order.order_id,
            customer_phone=order.customer_phone,
            package_code=order.package_code,
            package_name=order.package_name,
            quota_mb=order.quota_mb,
            quota_bytes=order.quota_bytes,
            duration_minutes=order.duration_minutes,
            duration_seconds=order.duration_seconds,
            price_idr=145000,
            max_devices=order.max_devices,
        )
        self.router.current_order = tampered_order
        res = self.router.get_payment_confirmed_interactive()
        self.assertEqual(self.router.current_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    def test_07_negative_payment_mismatch_190gb_rejection(self):
        """Verify underpayment of Rp185.000 on 190 GB (Rp200.000) is strictly rejected."""
        pkg = get_package_by_code("30HARI_190GB_3HP")
        self.assertEqual(pkg.price_idr, 200000)
        order = OrderSnapshot.from_package(pkg, self.phone)

        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order, 185000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))

        tampered_order = OrderSnapshot(
            order_id=order.order_id,
            customer_phone=order.customer_phone,
            package_code=order.package_code,
            package_name=order.package_name,
            quota_mb=order.quota_mb,
            quota_bytes=order.quota_bytes,
            duration_minutes=order.duration_minutes,
            duration_seconds=order.duration_seconds,
            price_idr=185000,
            max_devices=order.max_devices,
        )
        self.router.current_order = tampered_order
        res = self.router.get_payment_confirmed_interactive()
        self.assertEqual(self.router.current_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    def test_08_repurchase_pricing_integrity(self):
        """Verify Repurchase flow quotes official price (100k, 150k, 200k), never outdated drift."""
        tiers = [
            ("30HARI_80GB", "Rp100.000"),
            ("30HARI_140GB_2HP", "Rp150.000"),
            ("30HARI_190GB_3HP", "Rp200.000"),
        ]
        for code, expected_price_str in tiers:
            self.store.clear_all()
            pkg = get_package_by_code(code)
            order = OrderSnapshot.from_package(pkg, self.phone).with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
            self.store.save_order(order)
            self.router.current_order = order

            repurchase_text = self.router.get_repurchase_text()
            self.assertIn(expected_price_str, repurchase_text)

    def test_09_customer_history_pricing_and_provenance(self):
        """Verify customer purchase history reflects exact price, provenance tag, and zero demo leak."""
        pkg = get_package_by_code("30HARI_190GB_3HP")
        
        # 1. Test Sandbox Order Provenance
        sandbox_order = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SIM-20261104-998877").with_status(
            OrderStatus.FULFILLED, PaymentStatus.PAID
        )
        self.store.save_order(sandbox_order)
        self.router.current_order = sandbox_order

        history_text = self.router.get_history_text()
        self.assertIn("Rp200.000", history_text)
        self.assertIn("[SANDBOX]", history_text)
        self.assertNotIn("ORD-SIM-01", history_text)  # Zero dummy leak!

        # 2. Test Real Order Provenance
        self.store.clear_all()
        real_order = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-20261104-112233").with_status(
            OrderStatus.FULFILLED, PaymentStatus.PAID
        )
        self.store.save_order(real_order)
        self.router.current_order = real_order

        history_real = self.router.get_history_text()
        self.assertIn("Rp200.000", history_real)
        self.assertIn("[REAL]", history_real)
        self.assertNotIn("ORD-SIM-01", history_real)

        # 3. Different customer with zero orders gets empty prompt, never another customer's data
        other_router = CustomerSessionRouter(recipient="628123456789", store=self.store, settings=self._test_settings)
        other_history = other_router.get_history_text()
        self.assertIn("Belum ada riwayat transaksi", other_history)
        self.assertNotIn(real_order.order_id, other_history)

    def test_10_package_selection_invoice_doku_and_fulfillment_chain(self):
        """P0-01: Verify complete 5-link integrity chain for 1HARI_5GB (Rp11.000) and 8JAM_2GB (Rp6.000)."""
        # --- LINK 1 & 2: 1HARI_5GB Selection and Order Snapshot ---
        pkg_1d = get_package_by_code("1HARI_5GB")
        self.assertEqual(pkg_1d.code, "1HARI_5GB")
        self.assertEqual(pkg_1d.price_idr, 11000)  # Must be Rp11.000, NOT Rp6.000!
        self.assertEqual(pkg_1d.quota_mb, 5120)
        self.assertEqual(pkg_1d.duration_minutes, 1440)

        order_1d = OrderSnapshot.from_package(pkg_1d, self.phone, order_id="ORD-TEST-1HARI5GB-01")
        self.assertEqual(order_1d.package_code, "1HARI_5GB")
        self.assertEqual(order_1d.price_idr, 11000)

        # --- LINK 3: Detail & Invoice Presentation ---
        detail_text = self.router.get_detail_text(pkg_1d)
        self.assertIn("1HARI_5GB", detail_text)
        self.assertIn("Rp11.000", detail_text)
        self.assertNotIn("Rp6.000", detail_text)

        self.router.current_order = order_1d
        waiting_text = self.router.get_waiting_payment_text()
        self.assertIn("Rp11.000", waiting_text)
        self.assertNotIn("Rp6.000", waiting_text)

        # --- LINK 4: DOKU Notification Amount Verification ---
        # Valid payment of Rp11.000 succeeds
        validate_payment_amount(order_1d, 11000)

        # Underpayment of Rp6.000 (the 8JAM_2GB price) is strictly REJECTED
        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order_1d, 6000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))

        # --- LINK 5: Voucher Fulfillment Matching ---
        matching_voucher = VoucherSnapshot.from_order(order_1d, voucher_code="RJ-5GB-1D-1234")
        validate_order_voucher_match(order_1d, matching_voucher)

        # Tampered voucher from 8-hour package (Rp6.000, 2048MB) is strictly REJECTED
        pkg_8h = get_package_by_code("8JAM_2GB")
        order_8h = OrderSnapshot.from_package(pkg_8h, self.phone, order_id="ORD-TEST-8JAM2GB-01")
        tampered_voucher = VoucherSnapshot.from_order(order_8h, voucher_code="RJ-2GB-8H-1234")
        with self.assertRaises(FulfillmentMismatchError) as ctx2:
            validate_order_voucher_match(order_1d, tampered_voucher)
        self.assertIn("Fulfillment mismatch", str(ctx2.exception))

        # --- 8JAM_2GB Companion Test ---
        self.assertEqual(pkg_8h.code, "8JAM_2GB")
        self.assertEqual(pkg_8h.price_idr, 6000)
        validate_payment_amount(order_8h, 6000)
        with self.assertRaises(FulfillmentMismatchError):
            validate_payment_amount(order_8h, 11000)  # Overpayment/mismatch rejected


if __name__ == "__main__":
    unittest.main()
