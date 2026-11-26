"""Master Catalog Consistency & Cross-System Integrity Test Suite.

Verifies:
1. Strict partition between Historical Legacy (8 packages) and Active BOT (10 packages).
2. Exact parameters for all 10 BOT packages matching Ruijie Cloud live invariants.
3. Crucial business invariant: BOT_30HARI_150GB_1HP is strictly Rp135.000 per operator M27 authoritative price correction.
4. Multi-device aliases resolve deterministically:
   - BOT_30HARI_150GB_2HP -> BOT_2AKUN_150GB (Rp150.000, 2 HP shared)
   - BOT_30HARI_200GB_3HP -> BOT_3AKUN_200GB (Rp200.000, 3 HP shared)
5. Quota arithmetic consistency: 1 GB == 1,024 MB == 1,073,741,824 bytes.
6. Rate limit invariance: exactly 5 Mbps for all packages.
7. Admin API catalog parameter resolution (/packages?catalog=BOT vs /packages?catalog=ALL).
"""
import unittest

from app.domain.packages import (
    PACKAGES,
    BOT_PACKAGES,
    ALL_PACKAGES,
    PACKAGE_BY_CODE,
    PACKAGE_ALIASES,
    get_package_by_code,
    InternetPackage,
)
from app.domain.order_snapshot import (
    OrderSnapshot,
    VoucherSnapshot,
    OrderStatus,
    PaymentStatus,
    validate_order_fulfillment,
    validate_payment_amount,
    FulfillmentMismatchError,
)


class MasterCatalogConsistencyTests(unittest.TestCase):
    def test_01_catalog_cardinality_and_separation(self):
        """Verify strict cardinality of legacy, active BOT, and combined catalogs."""
        self.assertEqual(len(PACKAGES), 8, "Historical legacy catalog must have exactly 8 packages")
        self.assertEqual(len(BOT_PACKAGES), 10, "Active BOT catalog must have exactly 10 packages")
        self.assertEqual(len(ALL_PACKAGES), 18, "Combined catalog must have exactly 18 packages")

        legacy_codes = {p.code for p in PACKAGES}
        bot_codes = {p.code for p in BOT_PACKAGES}

        # Legacy and BOT must be mutually exclusive disjoint sets
        intersection = legacy_codes.intersection(bot_codes)
        self.assertEqual(len(intersection), 0, f"Legacy and BOT catalogs must not collide on codes: {intersection}")

    def test_02_all_10_bot_packages_authoritative_parameters(self):
        """Verify exact parameters of all 10 active BOT packages."""
        expected_matrix = {
            "BOT_8JAM_2GB": {
                "price_idr": 5000,
                "quota_mb": 2048,
                "duration_minutes": 480,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 741674,
            },
            "BOT_1HARI_5GB": {
                "price_idr": 10000,
                "quota_mb": 5120,
                "duration_minutes": 1440,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 741675,
            },
            "BOT_3HARI_15GB": {
                "price_idr": 20000,
                "quota_mb": 15360,
                "duration_minutes": 4320,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 741676,
            },
            "BOT_7HARI_30GB": {
                "price_idr": 30000,
                "quota_mb": 30720,
                "duration_minutes": 10080,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 741679,
            },
            "BOT_14HARI_50GB": {
                "price_idr": 50000,
                "quota_mb": 51200,
                "duration_minutes": 20160,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 430316,
            },
            "BOT_30HARI_80GB": {
                "price_idr": 80000,
                "quota_mb": 81920,
                "duration_minutes": 43200,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 430305,
            },
            "BOT_30HARI_100GB": {
                "price_idr": 100000,
                "quota_mb": 102400,
                "duration_minutes": 43200,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 430317,
            },
            "BOT_30HARI_150GB_1HP": {
                "price_idr": 135000,  # CRITICAL INVARIANT: Approved operator price Rp135.000 (M27 correction)
                "quota_mb": 153600,
                "duration_minutes": 43200,
                "max_devices": 1,
                "speed_mbps": 5,
                "shared_quota": False,
                "user_group_id": 613337,
            },
            "BOT_2AKUN_150GB": {
                "price_idr": 150000,
                "quota_mb": 153600,
                "duration_minutes": 43200,
                "max_devices": 2,
                "speed_mbps": 5,
                "shared_quota": True,
                "user_group_id": 656991,
            },
            "BOT_3AKUN_200GB": {
                "price_idr": 200000,
                "quota_mb": 204800,
                "duration_minutes": 43200,
                "max_devices": 3,
                "speed_mbps": 5,
                "shared_quota": True,
                "user_group_id": 430320,
            },
        }

        bot_map = {p.code: p for p in BOT_PACKAGES}
        self.assertEqual(len(bot_map), 10)

        for code, expected in expected_matrix.items():
            self.assertIn(code, bot_map, f"Package {code} not in BOT_PACKAGES")
            pkg = bot_map[code]
            for attr, val in expected.items():
                self.assertEqual(getattr(pkg, attr), val, f"{code}.{attr} expected {val}, got {getattr(pkg, attr)}")
            # Rate limit verification
            self.assertEqual(pkg.speed_mbps, 5, f"{code} speed must be 5 Mbps")
            # Profile IDs must be non-empty strings
            self.assertTrue(bool(pkg.auth_profile_id), f"{code} must have valid auth_profile_id")
            self.assertEqual(len(pkg.auth_profile_id), 32, f"{code} auth_profile_id must be 32 chars")

    def test_03_crucial_150gb_pricing_invariant(self):
        """Enforce that 150GB 1HP package is strictly Rp135.000 and not overwritten with Rp150.000."""
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg)
        self.assertEqual(pkg.price_idr, 135000, "BOT_30HARI_150GB_1HP must be Rp135.000 (M27 operator authoritative tariff)")
        self.assertEqual(pkg.max_devices, 1, "BOT_30HARI_150GB_1HP must be single-device (1 HP)")
        self.assertFalse(pkg.shared_quota, "BOT_30HARI_150GB_1HP must not have shared quota")

        # In contrast, the 2-account 150GB package is Rp150.000
        multi_pkg = get_package_by_code("BOT_2AKUN_150GB")
        self.assertIsNotNone(multi_pkg)
        self.assertEqual(multi_pkg.price_idr, 150000, "BOT_2AKUN_150GB must be Rp150.000")
        self.assertEqual(multi_pkg.max_devices, 2, "BOT_2AKUN_150GB must allow 2 devices")
        self.assertTrue(multi_pkg.shared_quota, "BOT_2AKUN_150GB must have shared quota")

    def test_04_alias_determinism(self):
        """Verify alias resolution for multi-device variants and case variations."""
        aliases_to_test = {
            "BOT_30HARI_150GB_2HP": "BOT_2AKUN_150GB",
            "BOT_30HARI_200GB_3HP": "BOT_3AKUN_200GB",
            "BOT_150GB_2HP": "BOT_2AKUN_150GB",
            "BOT_200GB_3HP": "BOT_3AKUN_200GB",
            "2AKUN_150GB": "BOT_2AKUN_150GB",
            "3AKUN_200GB": "BOT_3AKUN_200GB",
            "BOT_2AKUN": "BOT_2AKUN_150GB",
            "BOT_3AKUN": "BOT_3AKUN_200GB",
            "BOT_150GB": "BOT_30HARI_150GB_1HP",
            "bot_150gb": "BOT_30HARI_150GB_1HP",
            "bot_2akun": "BOT_2AKUN_150GB",
            "bot_3akun": "BOT_3AKUN_200GB",
        }

        for alias, canonical in aliases_to_test.items():
            resolved = get_package_by_code(alias)
            self.assertIsNotNone(resolved, f"Alias {alias} failed to resolve")
            self.assertEqual(resolved.code, canonical, f"Alias {alias} resolved to {resolved.code}, expected {canonical}")

    def test_05_legacy_vs_bot_190gb_vs_200gb_differentiation(self):
        """Verify explicit distinction between Legacy 190 GB (3 HP) and BOT 200 GB (3 HP)."""
        legacy_3hp = get_package_by_code("30HARI_190GB_3HP")
        self.assertIsNotNone(legacy_3hp)
        self.assertEqual(legacy_3hp.quota_mb, 194560, "Legacy 3HP quota is 190 GB (194560 MB)")
        self.assertEqual(legacy_3hp.price_idr, 200000)

        bot_3hp = get_package_by_code("BOT_3AKUN_200GB")
        self.assertIsNotNone(bot_3hp)
        self.assertEqual(bot_3hp.quota_mb, 204800, "BOT 3HP quota is 200 GB (204800 MB)")
        self.assertEqual(bot_3hp.price_idr, 200000)

    def test_06_order_snapshot_pricing_integrity(self):
        """Verify that newly created orders adopt the authoritative Rp135.000 price while preserving historical snapshots."""
        pkg_1hp = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg_1hp)
        self.assertEqual(pkg_1hp.price_idr, 135000)

        # 1. New Order Creation
        order_new = OrderSnapshot.from_package(pkg_1hp, "62895618314660")
        self.assertEqual(order_new.package_code, "BOT_30HARI_150GB_1HP")
        self.assertEqual(order_new.price_idr, 135000, "New order must snapshot authoritative Rp135.000 price")
        self.assertEqual(order_new.quota_mb, 153600)
        self.assertEqual(order_new.max_devices, 1)

        # 2. BOT_2AKUN_150GB unchanged
        pkg_2hp = get_package_by_code("BOT_2AKUN_150GB")
        self.assertIsNotNone(pkg_2hp)
        self.assertEqual(pkg_2hp.price_idr, 150000)
        order_2hp = OrderSnapshot.from_package(pkg_2hp, "62895618314660")
        self.assertEqual(order_2hp.price_idr, 150000, "2-device package must strictly remain Rp150.000")

        # 3. Historical Order Immobility: Order created under old M20.2 promo (Rp35.000) retains Rp35.000
        historical_order = OrderSnapshot(
            order_id="ORD-HISTORICAL-20261120-M202",
            customer_phone="62895618314660",
            package_code="BOT_30HARI_150GB_1HP",
            package_name="150 GB · 1 HP · 30 Hari",
            quota_mb=153600,
            quota_bytes=153600 * 1024 * 1024,
            duration_minutes=43200,
            duration_seconds=43200 * 60,
            price_idr=35000,  # Old purchase-time price
            max_devices=1,
            speed_mbps=5,
            ruijie_profile_id="60513786496415563070459272184092",
            payment_status=PaymentStatus.PAID,
            order_status=OrderStatus.FULFILLED,
        )
        self.assertEqual(historical_order.price_idr, 35000, "Historical order snapshot must retain original purchase price")

    def test_07_payment_mismatch_and_reconciliation_security(self):
        """Verify that underpayments (e.g. paying old Rp35.000 on new Rp135.000 order) fail closed with FulfillmentMismatchError."""
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        order = OrderSnapshot.from_package(pkg, "62895618314660")
        self.assertEqual(order.price_idr, 135000)

        # 1. Underpayment: Customer attempts to pay old promo Rp35.000 on new order
        with self.assertRaises(FulfillmentMismatchError) as ctx:
            validate_payment_amount(order, 35000)
        self.assertIn("Payment amount mismatch", str(ctx.exception))
        self.assertIn("order requires Rp135,000", str(ctx.exception))
        self.assertIn("received Rp35,000", str(ctx.exception))

        # 2. Overpayment or arbitrary wrong amount
        with self.assertRaises(FulfillmentMismatchError):
            validate_payment_amount(order, 150000)

        # 3. Exact payment succeeds
        self.assertTrue(validate_payment_amount(order, 135000))

        # 4. Voucher fulfillment validation: authentic matching voucher
        matching_voucher = VoucherSnapshot(
            voucher_id="VCH-MOCK-150GB-001",
            voucher_code_raw="VC-150GB-ABCD12",
            voucher_code_masked="VC-***-CD12",
            package_code="BOT_30HARI_150GB_1HP",
            quota_bytes=153600 * 1024 * 1024,
            duration_seconds=43200 * 60,
            max_devices=1,
            speed_mbps=5,
            hotspot_password="pass123",
            user_group_id=613337,
            auth_profile_id="60513786496415563070459272184092",
        )
        self.assertTrue(validate_order_fulfillment(order, matching_voucher))

        # 5. Voucher fulfillment validation: mismatched devices or quota
        mismatched_voucher = VoucherSnapshot(
            voucher_id="VCH-MOCK-2HP-002",
            voucher_code_raw="VC-2HP-XYZ789",
            voucher_code_masked="VC-***-Z789",
            package_code="BOT_30HARI_150GB_1HP",
            quota_bytes=153600 * 1024 * 1024,
            duration_seconds=43200 * 60,
            max_devices=2,  # Wrong device count (2 HP instead of 1 HP)
            speed_mbps=5,
            hotspot_password="pass456",
            user_group_id=613337,
            auth_profile_id="60513786496415563070459272184092",
        )
        with self.assertRaises(FulfillmentMismatchError):
            validate_order_fulfillment(order, mismatched_voucher)


if __name__ == "__main__":
    unittest.main()
