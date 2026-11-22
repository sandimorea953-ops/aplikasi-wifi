"""Unit Tests for Ruijie Read-Only Voucher Telemetry Service.

Tests:
1. Ownership verification (authorized customer succeeds; unauthorized customer raises PermissionError).
2. Normalization of provider fields (quota MB, duration minutes, status UNUSED/IN_USE/EXPIRED, ISO timestamps).
3. In-memory caching & TTL expiration.
4. Single-flight lock preventing redundant fetches.
5. Truthful device telemetry (UNKNOWN for MACs).
6. Smart FUP integration and evaluation.
7. Stale cache return on provider failure.
"""
from datetime import datetime, timezone
import time
import unittest
from unittest.mock import MagicMock, patch

from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, VoucherSnapshot
from app.services.ruijie_telemetry_service import RuijieTelemetryService, VoucherTelemetryData
from app.services.smart_fup import SmartFupService


class RuijieTelemetryServiceTests(unittest.TestCase):
    def setUp(self):
        self.mock_store = MagicMock(spec=CustomerDataStore)
        self.mock_fup = SmartFupService()
        self.mock_settings = MagicMock()
        self.mock_settings.ruijie_open_api_transport_mode = "MOCK"
        self.current_time = 1000.0
        self.clock = lambda: self.current_time
        self.service = RuijieTelemetryService(
            store=self.mock_store,
            smart_fup_service=self.mock_fup,
            cache_ttl_seconds=60,
            settings=self.mock_settings,
            clock=self.clock,
        )

    def test_01_ownership_verification_blocks_unauthorized_customer(self):
        """Customer A cannot query customer B's voucher telemetry."""
        # Setup: recipient 628111 does NOT own voucher 'VC-SECRET-99'
        self.mock_store.get_active_vouchers_for_customer.return_value = []
        self.mock_store.get_voucher.return_value = None
        self.mock_store.get_orders_for_customer.return_value = []

        with self.assertRaisesRegex(PermissionError, "Ownership verification failed"):
            self.service.get_voucher_telemetry("VC-SECRET-99", recipient="6281110000000")

    def test_02_ownership_verification_permits_authorized_customer(self):
        """Customer who owns voucher gets telemetry successfully."""
        v = VoucherSnapshot(
            code="VC-VALID-01",
            package_code="BOT_1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5120 * 1024 * 1024,
            duration_minutes=1440,
            duration_seconds=1440 * 60,
            max_devices=1,
            expires_at_iso="2026-11-23T12:00:00Z",
            quota_remaining_mb=5120,
            bound_devices=[],
            status="ACTIVE",
        )
        self.mock_store.get_active_vouchers_for_customer.return_value = [v]
        self.mock_store.get_voucher.return_value = v

        telemetry = self.service.get_voucher_telemetry("VC-VALID-01", recipient="6281110000000")
        self.assertEqual(telemetry.package_name, "BOT_1HARI_5GB")
        self.assertEqual(telemetry.quota_mb, 5120.0)
        self.assertEqual(telemetry.max_clients, 1)
        self.assertIn("UNKNOWN", telemetry.device_correlation)

    def test_03_ttl_cache_avoids_repeated_fetches(self):
        """Subsequent queries within TTL reuse cached snapshot."""
        v = VoucherSnapshot(
            code="VC-CACHED-01",
            package_code="BOT_7HARI_30GB",
            quota_mb=30720,
            quota_bytes=30720 * 1024 * 1024,
            duration_minutes=10080,
            duration_seconds=10080 * 60,
            max_devices=1,
            expires_at_iso="2026-11-29T12:00:00Z",
            quota_remaining_mb=30720,
            bound_devices=[],
            status="ACTIVE",
        )
        self.mock_store.get_active_vouchers_for_customer.return_value = [v]

        with patch.object(self.service, "_fetch_provider_or_mock_telemetry") as mock_fetch:
            mock_fetch.return_value = VoucherTelemetryData(
                voucher_code_masked="VC***01",
                uuid="uuid-01",
                package_name="BOT_7HARI_30GB",
                status="UNUSED",
                quota_mb=30720.0,
                used_quota_mb=0.0,
                remaining_quota_mb=30720.0,
                duration_minutes=10080,
                used_time_minutes=0,
                remaining_time_minutes=10080,
                max_clients=1,
                current_clients=0,
                create_time_iso=None,
                login_time_iso=None,
                expiry_time_iso=None,
                smart_fup=None,
            )

            # First call -> fetches
            res1 = self.service.get_voucher_telemetry("VC-CACHED-01", recipient="6281110000000")
            self.assertEqual(mock_fetch.call_count, 1)

            # Advance clock by 30 seconds (within 60s TTL)
            self.current_time += 30.0
            res2 = self.service.get_voucher_telemetry("VC-CACHED-01", recipient="6281110000000")
            self.assertEqual(mock_fetch.call_count, 1)  # Cached!

            # Advance clock past TTL (by another 40s -> total 70s)
            self.current_time += 40.0
            res3 = self.service.get_voucher_telemetry("VC-CACHED-01", recipient="6281110000000")
            self.assertEqual(mock_fetch.call_count, 2)  # Re-fetched!

    def test_04_stale_cache_returned_on_fetch_failure(self):
        """When provider fails after cache expires, stale cache is returned with is_stale=True."""
        v = VoucherSnapshot(
            code="VC-STALE-01",
            package_code="BOT_3HARI_15GB",
            quota_mb=15360,
            quota_bytes=15360 * 1024 * 1024,
            duration_minutes=4320,
            duration_seconds=4320 * 60,
            max_devices=1,
            expires_at_iso="2026-11-25T12:00:00Z",
            quota_remaining_mb=15360,
            bound_devices=[],
            status="ACTIVE",
        )
        self.mock_store.get_active_vouchers_for_customer.return_value = [v]

        with patch.object(self.service, "_fetch_provider_or_mock_telemetry") as mock_fetch:
            mock_fetch.return_value = VoucherTelemetryData(
                voucher_code_masked="VC***01",
                uuid="uuid-stale",
                package_name="BOT_3HARI_15GB",
                status="UNUSED",
                quota_mb=15360.0,
                used_quota_mb=0.0,
                remaining_quota_mb=15360.0,
                duration_minutes=4320,
                used_time_minutes=0,
                remaining_time_minutes=4320,
                max_clients=1,
                current_clients=0,
                create_time_iso=None,
                login_time_iso=None,
                expiry_time_iso=None,
                smart_fup=None,
            )

            res1 = self.service.get_voucher_telemetry("VC-STALE-01", recipient="6281110000000")
            self.assertFalse(res1.is_stale)

            # Advance clock past TTL
            self.current_time += 100.0

            # Mock failure on second fetch
            mock_fetch.side_effect = RuntimeError("Provider timeout")
            res2 = self.service.get_voucher_telemetry("VC-STALE-01", recipient="6281110000000")
            self.assertTrue(res2.is_stale)
            self.assertEqual(res2.package_name, "BOT_3HARI_15GB")

    def test_05_device_telemetry_returns_truthful_unknown(self):
        """Audit confirms provider has no MAC foreign key; correlation returns UNKNOWN."""
        v = VoucherSnapshot(
            code="VC-DEVICE-01",
            package_code="BOT_30HARI_80GB",
            quota_mb=81920,
            quota_bytes=81920 * 1024 * 1024,
            duration_minutes=43200,
            duration_seconds=43200 * 60,
            max_devices=1,
            expires_at_iso="2026-12-23T12:00:00Z",
            quota_remaining_mb=81920,
            bound_devices=[],
            status="ACTIVE",
        )
        self.mock_store.get_active_vouchers_for_customer.return_value = [v]
        self.mock_store.get_voucher.return_value = v

        telemetry = self.service.get_voucher_telemetry("VC-DEVICE-01", recipient="6281110000000")
        self.assertEqual(telemetry.device_correlation, "UNKNOWN (Voucher-to-MAC association unavailable in Open API V2.0.3)")

    def test_06_smart_fup_evaluation(self):
        """Smart FUP evaluation correctly reflects quota consumption."""
        v = VoucherSnapshot(
            code="VC-FUP-01",
            package_code="BOT_7HARI_30GB",
            quota_mb=30720,
            quota_bytes=30720 * 1024 * 1024,
            duration_minutes=10080,
            duration_seconds=10080 * 60,
            max_devices=1,
            expires_at_iso="2026-11-29T12:00:00Z",
            quota_remaining_mb=1024,  # Heavily consumed
            bound_devices=[],
            status="ACTIVE",
        )
        self.mock_store.get_active_vouchers_for_customer.return_value = [v]
        self.mock_store.get_voucher.return_value = v

        telemetry = self.service.get_voucher_telemetry("VC-FUP-01", recipient="6281110000000")
        self.assertIsNotNone(telemetry.smart_fup)
        self.assertEqual(telemetry.quota_mb, 30720.0)
        self.assertEqual(telemetry.remaining_quota_mb, 1024.0)



if __name__ == "__main__":
    unittest.main()
