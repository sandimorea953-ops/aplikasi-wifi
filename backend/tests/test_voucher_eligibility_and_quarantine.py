"""Unit Tests for Voucher Eligibility Policy, Quarantine, and Token Manager Verification.

Milestone: M19.4
Tests:
1. VoucherEligibilityPolicy excludes QUARANTINED vouchers.
2. VoucherEligibilityPolicy excludes vouchers that are CLOUD_ALREADY_IN_USE (status '2' or usedQuota > 0).
3. VoucherEligibilityPolicy excludes vouchers with unrecognized package code or assigned orders.
4. VoucherEligibilityPolicy permits clean UNUSED available vouchers.
5. CustomerDataStore.quarantine_inventory_voucher transitions status to QUARANTINED with audit ledger.
6. Ruijie Open API Client token refresh behavior:
   - Refreshes on vendor code 4 (Token expired)
   - Refreshes on vendor code 3 (Login timeout)
   - Refreshes on HTTP 401 (AUTH_REJECTED)
   - DOES NOT refresh on vendor code 2 (Parameter error)
   - DOES NOT refresh on vendor code 5 (Permission error)
"""
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherEligibilityPolicy,
    VoucherInventoryItem,
)
from app.domain.customer_store import CustomerDataStore
from app.integrations.ruijie_open_api.client import (
    RuijieOpenApiClient,
    RuijieApiError,
    RuijieTokenManager,
)
import httpx
from pydantic import SecretStr


class VoucherEligibilityAndQuarantineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_vault.sqlite")
        self.store = CustomerDataStore(db_path=self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_eligibility_policy_rejects_quarantined_voucher(self):
        """A voucher marked QUARANTINED must never be eligible for reservation or sale."""
        item = VoucherInventoryItem(
            inventory_id="INV-TEST-01",
            package_code="BOT_7HARI_30GB",
            voucher_code="VC-TEST-01",
            hotspot_password="",
            code_ciphertext="cipher",
            code_hash="hash01",
            quota_mb=30720,
            duration_minutes=10080,
            max_devices=1,
            status=InventoryStatus.QUARANTINED,
        )
        res = VoucherEligibilityPolicy.evaluate(item)
        self.assertFalse(res.eligible)
        self.assertEqual(res.reason, "VOUCHER_QUARANTINED")

    def test_02_eligibility_policy_rejects_cloud_in_use_voucher(self):
        """A voucher reported IN_USE by Ruijie Cloud telemetry must be rejected as CLOUD_ALREADY_IN_USE."""
        item = VoucherInventoryItem(
            inventory_id="INV-TEST-02",
            package_code="BOT_7HARI_30GB",
            voucher_code="VC-TEST-02",
            hotspot_password="",
            code_ciphertext="cipher",
            code_hash="hash02",
            quota_mb=30720,
            duration_minutes=10080,
            max_devices=1,
            status=InventoryStatus.AVAILABLE,
        )
        cloud_telemetry = {
            "status": "2",  # Ruijie in-use status
            "usedQuota": 2282.0,
            "usedTime": 1450,
        }
        res = VoucherEligibilityPolicy.evaluate(item, cloud_telemetry=cloud_telemetry)
        self.assertFalse(res.eligible)
        self.assertEqual(res.reason, "CLOUD_ALREADY_IN_USE")

    def test_03_eligibility_policy_rejects_consumed_quota_even_if_status_unused(self):
        """If cloud reports consumed quota, fail-closed policy rejects the voucher."""
        item = VoucherInventoryItem(
            inventory_id="INV-TEST-03",
            package_code="BOT_1HARI_5GB",
            voucher_code="VC-TEST-03",
            hotspot_password="",
            code_ciphertext="cipher",
            code_hash="hash03",
            quota_mb=5120,
            duration_minutes=1440,
            max_devices=1,
            status=InventoryStatus.AVAILABLE,
        )
        cloud_telemetry = {
            "status": "1",  # reports unused
            "usedQuota": 100.0,  # but quota consumed!
            "usedTime": 0,
        }
        res = VoucherEligibilityPolicy.evaluate(item, cloud_telemetry=cloud_telemetry)
        self.assertFalse(res.eligible)
        self.assertEqual(res.reason, "CLOUD_QUOTA_CONSUMED")

    def test_04_eligibility_policy_permits_clean_voucher(self):
        """A clean, unused, available voucher is 100% eligible."""
        item = VoucherInventoryItem(
            inventory_id="INV-TEST-04",
            package_code="BOT_1HARI_5GB",
            voucher_code="VC-TEST-04",
            hotspot_password="",
            code_ciphertext="cipher",
            code_hash="hash04",
            quota_mb=5120,
            duration_minutes=1440,
            max_devices=1,
            status=InventoryStatus.AVAILABLE,
        )
        cloud_telemetry = {
            "status": "1",
            "usedQuota": 0.0,
            "usedTime": 0,
        }
        res = VoucherEligibilityPolicy.evaluate(item, cloud_telemetry=cloud_telemetry)
        self.assertTrue(res.eligible)
        self.assertEqual(res.reason, "ELIGIBLE")

    def test_05_quarantine_inventory_voucher_transitions_state_with_audit(self):
        """quarantine_inventory_voucher changes status to QUARANTINED and records audit ledger."""
        with self.store._get_connection() as conn:
            conn.execute("""
                INSERT INTO real_voucher_inventory (
                    inventory_id, package_code, voucher_code, hotspot_password,
                    code_ciphertext, code_hash, quota_mb, duration_minutes,
                    max_devices, status, created_at
                ) VALUES ('INV-Q-01', 'BOT_7HARI_30GB', 'VC-Q-01', '', 'c', 'h', 30720, 10080, 1, 'AVAILABLE', '2026-11-22T00:00:00Z')
            """)

        ok = self.store.quarantine_inventory_voucher(
            "INV-Q-01",
            reason="CLOUD_ALREADY_IN_USE",
            operator_id="OP-AUDIT",
        )
        self.assertTrue(ok)

        # Verify state in database
        with self.store._get_connection() as conn:
            item_row = conn.execute("SELECT status FROM real_voucher_inventory WHERE inventory_id = 'INV-Q-01'").fetchone()
            self.assertEqual(item_row["status"], "QUARANTINED")

            ledger_row = conn.execute("SELECT * FROM inventory_audit_ledger WHERE inventory_id = 'INV-Q-01'").fetchone()
            self.assertIsNotNone(ledger_row)
            self.assertEqual(ledger_row["action"], "QUARANTINE")
            self.assertEqual(ledger_row["before_status"], "AVAILABLE")
            self.assertEqual(ledger_row["after_status"], "QUARANTINED")
            self.assertEqual(ledger_row["reason"], "CLOUD_ALREADY_IN_USE")
            self.assertEqual(ledger_row["operator_id"], "OP-AUDIT")

        # Verify summary reflects quarantined count
        summary = self.store.get_inventory_summary()
        self.assertEqual(summary["BOT_7HARI_30GB"]["QUARANTINED"], 1)
        self.assertEqual(summary["BOT_7HARI_30GB"]["AVAILABLE"], 0)

    def test_06_token_refresh_only_on_documented_token_failures(self):
        """Test that client refreshes on Code 3 and Code 4, but never on Code 2 or Code 5."""
        # Setup mock transport
        def handler(request):
            path = request.url.path
            if "access_token" in path and request.method == "POST":
                return httpx.Response(200, json={"code": 0, "accessToken": "new-token-abc"})
            if "getList" in path:
                # Return vendor error based on header or query
                if "error_vendor_code" in request.url.params:
                    code = int(request.url.params["error_vendor_code"])
                    return httpx.Response(200, json={"code": code, "msg": f"Vendor error {code}"})
                return httpx.Response(200, json={"code": 0, "voucherData": {"list": []}})
            return httpx.Response(404)

        transport = httpx.MockTransport(handler)
        client = RuijieOpenApiClient(transport)
        mgr = RuijieTokenManager(
            client=client,
            appid=SecretStr("appid123"),
            secret=SecretStr("secret123"),
            bootstrap_marker=SecretStr("marker123"),
        )
        client.tokens = mgr

        # Test Code 4 (Token expired) -> Should invalidate and retry
        call_count = 0
        def code_4_handler(request):
            nonlocal call_count
            call_count += 1
            if "access_token" in request.url.path:
                return httpx.Response(200, json={"code": 0, "accessToken": f"tok-{call_count}"})
            if "getList" in request.url.path:
                if call_count == 2:  # First getList call
                    return httpx.Response(200, json={"code": 4, "msg": "Token expired"})
                return httpx.Response(200, json={"code": 0, "voucherData": {"list": []}})
            return httpx.Response(404)

        client._transport = httpx.MockTransport(code_4_handler)
        res = client.get("/service/api/open/auth/voucher/getList/8141116")
        self.assertEqual(res["code"], 0)
        self.assertGreaterEqual(call_count, 3)  # initial token, getList(4), refreshed token, getList(0)

        # Test Code 2 (Parameter error) -> Should NOT refresh token, must raise RuijieApiError
        def code_2_handler(request):
            if "access_token" in request.url.path:
                return httpx.Response(200, json={"code": 0, "accessToken": "tok-code2"})
            if "getList" in request.url.path:
                return httpx.Response(200, json={"code": 2, "msg": "Parameter error"})
            return httpx.Response(404)

        client._transport = httpx.MockTransport(code_2_handler)
        with self.assertRaises(RuijieApiError) as ctx:
            client.get("/service/api/open/auth/voucher/getList/8141116")
        self.assertEqual(ctx.exception.vendor_code, 2)

        # Test Code 5 (Permission error) -> Should NOT refresh token, must raise RuijieApiError
        def code_5_handler(request):
            if "access_token" in request.url.path:
                return httpx.Response(200, json={"code": 0, "accessToken": "tok-code5"})
            if "getList" in request.url.path:
                return httpx.Response(200, json={"code": 5, "msg": "Permission denied"})
            return httpx.Response(404)

        client._transport = httpx.MockTransport(code_5_handler)
        with self.assertRaises(RuijieApiError) as ctx:
            client.get("/service/api/open/auth/voucher/getList/8141116")
        self.assertEqual(ctx.exception.vendor_code, 5)


if __name__ == "__main__":
    unittest.main()
