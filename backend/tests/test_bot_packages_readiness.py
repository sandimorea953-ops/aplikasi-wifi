"""Comprehensive Test Suite for M16.6 BOT Packages Readiness and Backward Compatibility.

Verifies:
1. Legacy backward compatibility: len(PACKAGES) == 8.
2. Dedicated BOT catalog: len(BOT_PACKAGES) == 10.
3. Combined catalog: len(ALL_PACKAGES) == 18.
4. Exact parameter matching for all 10 BOT packages verified in Ruijie Cloud:
   - BOT_8JAM_2GB: 2 GB, 8h, 1 dev, 5M/5M, Rp5.000
   - BOT_1HARI_5GB: 5 GB, 24h, 1 dev, 5M/5M, Rp10.000
   - BOT_3HARI_15GB: 15 GB, 3d, 1 dev, 5M/5M, Rp20.000
   - BOT_7HARI_30GB: 30 GB, 7d, 1 dev, 5M/5M, Rp30.000
   - BOT_14HARI_50GB: 50 GB, 14d, 1 dev, 5M/5M, Rp50.000
   - BOT_30HARI_80GB: 80 GB, 30d, 1 dev, 5M/5M, Rp80.000
   - BOT_30HARI_100GB: 100 GB, 30d, 1 dev, 5M/5M, Rp100.000
   - BOT_30HARI_150GB_1HP: 150 GB, 30d, 1 dev, 5M/5M, Rp135.000
   - BOT_2AKUN_150GB: 150 GB, 30d, 2 dev, 5M/5M, Rp150.000 (shared)
   - BOT_3AKUN_200GB: 200 GB, 30d, 3 dev, 5M/5M, Rp200.000 (shared)
5. Multi-device alias resolution:
   - BOT_30HARI_150GB_2HP -> BOT_2AKUN_150GB
   - BOT_30HARI_200GB_3HP -> BOT_3AKUN_200GB
6. Voucher inventory ingestion:
   - VoucherImportRow parses BOT package rows cleanly without validation errors.
"""
import unittest

from app.domain.packages import (
    PACKAGES,
    BOT_PACKAGES,
    ALL_PACKAGES,
    PACKAGE_BY_CODE,
    get_package_by_code,
    InternetPackage,
)
from app.domain.voucher_inventory import VoucherImportRow


class TestBotPackagesReadiness(unittest.TestCase):
    def test_01_catalog_counts(self):
        """Verify strict partition between legacy, BOT, and total catalogs."""
        self.assertEqual(len(PACKAGES), 8, "Canonical legacy catalog must remain exactly 8 packages")
        self.assertEqual(len(BOT_PACKAGES), 10, "Dedicated BOT catalog must contain exactly 10 packages")
        self.assertEqual(len(ALL_PACKAGES), 18, "Combined catalog must contain exactly 18 packages")

    def test_02_all_10_bot_packages_parameters(self):
        """Verify exact parameters of each BOT package as audited in Ruijie Cloud."""
        expected_bot_matrix = [
            # code, price_idr, quota_mb, duration_minutes, max_devices, speed_mbps, shared_quota
            ("BOT_8JAM_2GB", 5000, 2048, 480, 1, 5, False),
            ("BOT_1HARI_5GB", 10000, 5120, 1440, 1, 5, False),
            ("BOT_3HARI_15GB", 20000, 15360, 4320, 1, 5, False),
            ("BOT_7HARI_30GB", 30000, 30720, 10080, 1, 5, False),
            ("BOT_14HARI_50GB", 50000, 51200, 20160, 1, 5, False),
            ("BOT_30HARI_80GB", 80000, 81920, 43200, 1, 5, False),
            ("BOT_30HARI_100GB", 100000, 102400, 43200, 1, 5, False),
            ("BOT_30HARI_150GB_1HP", 135000, 153600, 43200, 1, 5, False),
            ("BOT_2AKUN_150GB", 150000, 153600, 43200, 2, 5, True),
            ("BOT_3AKUN_200GB", 200000, 204800, 43200, 3, 5, True),
        ]

        bot_by_code = {p.code: p for p in BOT_PACKAGES}

        for (
            code,
            price_idr,
            quota_mb,
            duration_minutes,
            max_devices,
            speed_mbps,
            shared_quota,
        ) in expected_bot_matrix:
            self.assertIn(code, bot_by_code, f"BOT package {code} missing from BOT_PACKAGES")
            pkg: InternetPackage = bot_by_code[code]

            self.assertEqual(pkg.price_idr, price_idr, f"Price mismatch for {code}")
            self.assertEqual(pkg.quota_mb, quota_mb, f"Quota mismatch for {code}")
            self.assertEqual(pkg.duration_minutes, duration_minutes, f"Duration mismatch for {code}")
            self.assertEqual(pkg.max_devices, max_devices, f"Max devices mismatch for {code}")
            self.assertEqual(pkg.speed_mbps, speed_mbps, f"Speed mismatch for {code}")
            self.assertEqual(pkg.shared_quota, shared_quota, f"Shared quota mismatch for {code}")

    def test_03_alias_resolution(self):
        """Verify alias resolution maps both multi-device variants and case variations."""
        # Multi-device aliases
        p1 = get_package_by_code("BOT_30HARI_150GB_2HP")
        self.assertIsNotNone(p1)
        self.assertEqual(p1.code, "BOT_2AKUN_150GB")
        self.assertEqual(p1.price_idr, 150000)
        self.assertEqual(p1.max_devices, 2)

        p2 = get_package_by_code("BOT_30HARI_200GB_3HP")
        self.assertIsNotNone(p2)
        self.assertEqual(p2.code, "BOT_3AKUN_200GB")
        self.assertEqual(p2.price_idr, 200000)
        self.assertEqual(p2.max_devices, 3)

        p3 = get_package_by_code("bot_2akun")
        self.assertIsNotNone(p3)
        self.assertEqual(p3.code, "BOT_2AKUN_150GB")

        p4 = get_package_by_code("BOT_3AKUN")
        self.assertIsNotNone(p4)
        self.assertEqual(p4.code, "BOT_3AKUN_200GB")

        # Legacy aliases remain unbroken
        p_legacy = get_package_by_code("THREEACCOUNT")
        self.assertIsNotNone(p_legacy)
        self.assertEqual(p_legacy.code, "30HARI_190GB_3HP")

        p_legacy2 = get_package_by_code("8JAM_2GB")
        self.assertIsNotNone(p_legacy2)
        self.assertEqual(p_legacy2.price_idr, 6000)

    def test_04_voucher_import_row_compatibility(self):
        """Verify VoucherImportRow parses new BOT package codes cleanly."""
        row_8jam = VoucherImportRow(
            voucher_code="test_bot_01",
            package_code="BOT_8JAM_2GB",
        )
        self.assertEqual(row_8jam.package_code, "BOT_8JAM_2GB")
        self.assertEqual(row_8jam.quota_mb, 2048)
        self.assertEqual(row_8jam.duration_minutes, 480)
        self.assertEqual(row_8jam.max_devices, 1)

        row_2hp = VoucherImportRow(
            voucher_code="test_bot_02",
            package_code="BOT_30HARI_150GB_2HP",  # Passed as alias
        )
        self.assertEqual(row_2hp.package_code, "BOT_2AKUN_150GB")
        self.assertEqual(row_2hp.max_devices, 2)
        self.assertEqual(row_2hp.quota_mb, 153600)

        row_3hp = VoucherImportRow(
            voucher_code="test_bot_03",
            package_code="BOT_3AKUN_200GB",
        )
        self.assertEqual(row_3hp.package_code, "BOT_3AKUN_200GB")
        self.assertEqual(row_3hp.max_devices, 3)
        self.assertEqual(row_3hp.quota_mb, 204800)


if __name__ == "__main__":
    unittest.main()
