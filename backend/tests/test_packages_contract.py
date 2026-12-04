"""Strict Automated Contract Test for BiConnect 8-Package Catalog.

Enforces business rules:
1. 2 GB / 8 jam / Rp6.000 / 1 perangkat.
2. 5 GB / 1 hari / Rp11.000 / 1 perangkat.
3. 12 GB / 3 hari / Rp22.000 / 1 perangkat.
4. 25 GB / 7 hari / Rp40.000 / 1 perangkat.
5. 50 GB / 14 hari / Rp65.000 / 1 perangkat.
6. 80 GB / 30 hari / Rp100.000 / 1 perangkat.
7. 140 GB / 30 hari / Rp150.000 / 2 perangkat.
8. 190 GB / 30 hari / Rp200.000 / 3 perangkat.

FAILS if any package parameter, price, quota, duration, or device limit changes.
"""

import json
from pathlib import Path
import unittest

from app.domain.packages import PACKAGES, InternetPackage


class TestPackagesContract(unittest.TestCase):
    EXPECTED_CANONICAL_PACKAGES = [
        {
            "code": "8JAM_2GB",
            "price_idr": 6000,
            "quota_mb": 2048,
            "duration_minutes": 480,  # 8 jam
            "max_devices": 1,
            "mock_only": False,
            "shared_quota": False,
        },
        {
            "code": "1HARI_5GB",
            "price_idr": 11000,
            "quota_mb": 5120,
            "duration_minutes": 1440,  # 1 hari
            "max_devices": 1,
            "mock_only": False,
            "shared_quota": False,
        },
        {
            "code": "3HARI_12GB",
            "price_idr": 22000,
            "quota_mb": 12288,
            "duration_minutes": 4320,  # 3 hari
            "max_devices": 1,
            "mock_only": False,
            "shared_quota": False,
        },
        {
            "code": "7HARI_25GB",
            "price_idr": 40000,
            "quota_mb": 25600,
            "duration_minutes": 10080,  # 7 hari
            "max_devices": 1,
            "mock_only": False,
            "shared_quota": False,
        },
        {
            "code": "14HARI_50GB",
            "price_idr": 65000,
            "quota_mb": 51200,
            "duration_minutes": 20160,  # 14 hari
            "max_devices": 1,
            "mock_only": False,
            "shared_quota": False,
        },
        {
            "code": "30HARI_80GB",
            "price_idr": 100000,
            "quota_mb": 81920,
            "duration_minutes": 43200,  # 30 hari
            "max_devices": 1,
            "mock_only": False,
            "shared_quota": False,
        },
        {
            "code": "30HARI_140GB_2HP",
            "price_idr": 150000,
            "quota_mb": 143360,
            "duration_minutes": 43200,  # 30 hari
            "max_devices": 2,
            "mock_only": True,
            "shared_quota": True,
        },
        {
            "code": "30HARI_190GB_3HP",
            "price_idr": 200000,
            "quota_mb": 194560,
            "duration_minutes": 43200,  # 30 hari
            "max_devices": 3,
            "mock_only": True,
            "shared_quota": True,
        },
    ]

    def test_package_count_exact(self):
        """Must have exactly 8 packages."""
        self.assertEqual(len(PACKAGES), 8, f"Expected 8 packages, got {len(PACKAGES)}")

    def test_all_packages_match_contract_strictly(self):
        """Every package parameter must strictly match canonical business contracts."""
        packages_by_code = {p.code: p for p in PACKAGES}

        for expected in self.EXPECTED_CANONICAL_PACKAGES:
            code = expected["code"]
            self.assertIn(code, packages_by_code, f"Package {code} missing from PACKAGES")
            pkg: InternetPackage = packages_by_code[code]

            self.assertEqual(
                pkg.price_idr,
                expected["price_idr"],
                f"Price mismatch for {code}: expected {expected['price_idr']}, got {pkg.price_idr}",
            )
            self.assertEqual(
                pkg.quota_mb,
                expected["quota_mb"],
                f"Quota mismatch for {code}: expected {expected['quota_mb']} MB, got {pkg.quota_mb} MB",
            )
            self.assertEqual(
                pkg.duration_minutes,
                expected["duration_minutes"],
                f"Duration mismatch for {code}: expected {expected['duration_minutes']} min, got {pkg.duration_minutes} min",
            )
            self.assertEqual(
                pkg.max_devices,
                expected["max_devices"],
                f"Max devices mismatch for {code}: expected {expected['max_devices']}, got {pkg.max_devices}",
            )
            self.assertEqual(
                pkg.mock_only,
                expected["mock_only"],
                f"Mock-only mismatch for {code}: expected {expected['mock_only']}, got {pkg.mock_only}",
            )
            self.assertEqual(
                pkg.shared_quota,
                expected["shared_quota"],
                f"Shared quota mismatch for {code}: expected {expected['shared_quota']}, got {pkg.shared_quota}",
            )

    def test_frontend_catalog_sync(self):
        """M31.6 Approved Decision D: Frontend public catalog must match canonical 10 active BOT_PACKAGES."""
        from app.domain.packages import BOT_PACKAGES, project_website_catalog

        frontend_catalog_path = Path(__file__).resolve().parents[2] / "public-web" / "src" / "features" / "packages" / "catalog.json"
        if not frontend_catalog_path.exists():
            self.skipTest("Frontend catalog not found at expected path")

        with open(frontend_catalog_path, encoding="utf-8") as f:
            frontend_items = json.load(f)

        self.assertEqual(len(frontend_items), 10, f"Frontend has {len(frontend_items)} packages, expected 10")
        self.assertEqual(frontend_items, project_website_catalog())
        frontend_by_code = {item["code"]: item for item in frontend_items}

        for bot_pkg in BOT_PACKAGES:
            self.assertIn(bot_pkg.code, frontend_by_code, f"Frontend catalog missing approved SKU {bot_pkg.code}")
            fe = frontend_by_code[bot_pkg.code]
            self.assertEqual(fe["price_idr"], bot_pkg.price_idr)
            self.assertEqual(fe["quota_mb"], bot_pkg.quota_mb)
            self.assertEqual(fe["duration_minutes"], bot_pkg.duration_minutes)
            self.assertEqual(fe["max_devices"], bot_pkg.max_devices)
            self.assertFalse(fe["mock_only"])
            self.assertEqual(fe["shared_quota"], bot_pkg.shared_quota)
            self.assertNotIn("user_group_id", fe)
            self.assertNotIn("auth_profile_id", fe)


if __name__ == "__main__":
    unittest.main()

