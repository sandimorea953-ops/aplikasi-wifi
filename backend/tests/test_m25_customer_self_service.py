"""Milestone M25 - Customer Self-Service & Voucher Lifecycle Hardening Test Suite.

Proves that:
1. Customer Voucher Overview delivers complete status (package, quota, expiry, devices, status).
2. Multiple voucher management lists owned vouchers, enables voucher selection, and enforces cross-customer isolation.
3. Device management displays masked MACs, handles device selection, confirms unbind, executes software unbind in simulator mode, and rejects forged MACs / expired vouchers.
4. Voucher renewals are queued without overwriting active vouchers, preserve active quota, and auto-activate upon expiry/depletion.
5. Customer communication templates provide clear, natural Indonesian messaging for all lifecycle events.
6. Admin simulator operations expose customer vouchers, renewal queues, device bindings, simulated reminders, and provider health.
7. Strict security boundaries prevent cross-customer access, forged MAC unbind, duplicate renewals, and enforce fail-closed safety.
"""
from __future__ import annotations

import base64
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gc
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.core.admin_auth import hash_admin_password, require_admin
from app.domain.customer_store import (
    CustomerDataStore,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    UnbindTicketStatus,
    VoucherSnapshot,
)
from app.domain.packages import BOT_PACKAGES, PACKAGES, get_package_by_code
from app.domain.whatsapp_contract import (
    CustomerInboundMessage,
    CustomerOutboundMessage,
)
from app.services.customer_router import (
    CustomerSessionRouter,
    mask_mac,
    mask_phone,
    mask_voucher_code,
)
from app.main import create_app
from app.services.voucher_fulfillment import VoucherFulfillmentService
from app.services.whatsapp_simulator_service import (
    STANDARD_SIMULATOR_CUSTOMERS,
    WhatsAppSimulatorService,
)


class TestM25CustomerSelfService(unittest.TestCase):
    """Authoritative test suite for Milestone M25 customer self-service and voucher lifecycle."""

    def setUp(self):
        for k in ["BICONNECT_STOP_SALE_ENABLED", "STOP_SALE", "BICONNECT_STOP_SALE"]:
            if k in os.environ:
                del os.environ[k]
        os.environ["BICONNECT_ENVIRONMENT"] = "development"
        get_settings.cache_clear()
        WhatsAppSimulatorService.reset_instance()

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_m25_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.sim = WhatsAppSimulatorService(store=self.store)

        self.phone_a = "62895618314660"
        self.phone_b = "6281234567890"

        self.admin_hash = hash_admin_password("isolated-admin-test-only!")
        self.admin_headers = {
            "Authorization": "Basic " + base64.b64encode(b"isolated-admin:isolated-admin-test-only!").decode()
        }

        self.settings = Settings(
            _env_file=None,
            environment="test",
            stop_sale_enabled=False,
            admin_enabled=True,
            admin_username="isolated-admin",
            admin_password_hash=SecretStr(self.admin_hash),
            admin_simulator_enabled=True,
            doku_mock_enabled=True,
            ruijie_mode="mock",
        )

    def tearDown(self):
        WhatsAppSimulatorService.reset_instance()
        os.environ["BICONNECT_ENVIRONMENT"] = "development"
        get_settings.cache_clear()
        gc.collect()
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # PHASE 1: CUSTOMER VOUCHER OVERVIEW
    # -------------------------------------------------------------------------
    def test_01_customer_voucher_overview_comprehensive(self):
        """Phase 1: Customer queries quota and receives complete voucher status."""
        # Create active voucher for customer A
        now_wib = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%d-%m-%Y %H:%M WIB")
        exp_wib = (datetime.now(timezone.utc) + timedelta(days=1, hours=7)).strftime("%d-%m-%Y %H:%M WIB")
        voucher_a = VoucherSnapshot(
            code="VC-5GB-A1B2",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5368709120,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=2,
            expires_at_iso=exp_wib,
            quota_remaining_mb=4200,
            bound_devices=["BC:A1:B2:C3:D4:E5"],
            status="ACTIVE",
            hotspot_password="pass123",
            created_at=datetime.now(timezone.utc),
        )
        self.store.save_voucher(voucher_a, self.phone_a, "ORD-TEST-001")

        router = CustomerSessionRouter(
            recipient=self.phone_a,
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=True,
            packages=BOT_PACKAGES,
            auto_unbind_simulated=True,
        )

        # Customer sends 'cek kuota'
        reply, phase, state = router.process(text="cek kuota")
        self.assertEqual(phase, "QUOTA_REPLY")
        self.assertEqual(state, "QUOTA")

        # Verify comprehensive content
        self.assertIn("VC-5GB-A1B2", reply)
        self.assertIn("1HARI_5GB", reply)
        self.assertIn("5 GB", reply)
        self.assertIn("4.10 GB", reply)  # 4200 / 1024
        self.assertIn(exp_wib, reply)
        self.assertIn("AKTIF", reply)
        self.assertIn("2 HP", reply)
        self.assertIn("BC:A1:***:D4:E5", reply)

        # Phone-level isolation: Customer B queries quota, receives zero active vouchers
        router_b = CustomerSessionRouter(
            recipient=self.phone_b,
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=True,
            packages=BOT_PACKAGES,
        )
        reply_b, _, _ = router_b.process(text="cek kuota")
        self.assertNotIn("VC-5GB-A1B2", reply_b)
        self.assertIn("Belum ada voucher aktif", reply_b)

    # -------------------------------------------------------------------------
    # PHASE 2: MULTIPLE VOUCHER MANAGEMENT
    # -------------------------------------------------------------------------
    def test_02_multiple_voucher_management_and_isolation(self):
        """Phase 2: Customer with multiple vouchers can list and inspect each."""
        # Save 3 vouchers for customer A: 1 active, 1 expired, 1 queued
        exp_wib = (datetime.now(timezone.utc) + timedelta(days=7, hours=7)).strftime("%d-%m-%Y %H:%M WIB")
        v_active = VoucherSnapshot(
            code="VC-ACT-0001",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5368709120,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso=exp_wib,
            quota_remaining_mb=5000,
            bound_devices=["00:11:22:33:44:55"],
            status="ACTIVE",
            hotspot_password="pw1",
        )
        v_expired = VoucherSnapshot(
            code="VC-EXP-0002",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2147483648,
            duration_minutes=480,
            duration_seconds=28800,
            max_devices=1,
            expires_at_iso="10-11-2026 12:00 WIB",
            quota_remaining_mb=0,
            bound_devices=[],
            status="EXPIRED",
            hotspot_password="pw2",
        )
        self.store.save_voucher(v_active, self.phone_a, "ORD-A1")
        self.store.save_voucher(v_expired, self.phone_a, "ORD-A2")
        self.store.queue_voucher_renewal("RNW-Q1", "ORD-A3", self.phone_a, "7HARI_10GB", "VC-RNW-0003")

        # Save 1 voucher for customer B
        v_other = VoucherSnapshot(
            code="VC-OTH-9999",
            package_code="30HARI_50GB",
            quota_mb=51200,
            quota_bytes=53687091200,
            duration_minutes=43200,
            duration_seconds=2592000,
            max_devices=1,
            expires_at_iso=exp_wib,
            quota_remaining_mb=51200,
            bound_devices=[],
            status="ACTIVE",
            hotspot_password="pw3",
        )
        self.store.save_voucher(v_other, self.phone_b, "ORD-B1")

        router_a = CustomerSessionRouter(
            recipient=self.phone_a,
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=True,
            packages=BOT_PACKAGES,
        )

        # 1. Customer A requests 'daftar voucher'
        reply_list, phase_list, state_list = router_a.process(text="daftar voucher")
        self.assertEqual(phase_list, "VOUCHER_LIST_REPLY")
        self.assertEqual(state_list, "VOUCHER_LIST")

        # Verify list shows both active and expired and queued vouchers
        self.assertIn("VC-ACT-0001", reply_list)
        self.assertIn("VC-EXP-0002", reply_list)
        self.assertIn("RNW-Q1", reply_list)
        # Verify Customer B's voucher is NOT present
        self.assertNotIn("VC-OTH-9999", reply_list)

        # 2. Select voucher 1 for detail
        reply_det1, phase_det1, state_det1 = router_a.process(text="1")
        self.assertEqual(phase_det1, "VOUCHER_DETAIL_REPLY")
        self.assertEqual(state_det1, "VOUCHER_DETAIL")
        self.assertIn("VC-ACT-0001", reply_det1)
        self.assertIn("AKTIF", reply_det1)

        # 3. Direct query for Customer B's voucher by Customer A MUST BE REJECTED
        reply_forbidden, phase_forbidden, _ = router_a.process(text="VC-OTH-9999")
        self.assertEqual(phase_forbidden, "VOUCHER_NOT_FOUND_REPLY")
        self.assertIn("TIDAK DITEMUKAN", reply_forbidden)

    # -------------------------------------------------------------------------
    # PHASE 3: DEVICE MANAGEMENT & UNBIND
    # -------------------------------------------------------------------------
    def test_03_device_management_masked_macs_and_software_unbind(self):
        """Phase 3: Customer manages connected devices, sees masked MACs, and unbinds."""
        exp_wib = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%d-%m-%Y %H:%M WIB")
        # Voucher with 2 bound devices
        voucher = VoucherSnapshot(
            code="VC-DEV-0010",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5368709120,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=2,
            expires_at_iso=exp_wib,
            quota_remaining_mb=4000,
            bound_devices=["BC:A1:B2:C3:D4:E5", "00:1A:2B:3C:4D:5E"],
            status="ACTIVE",
            hotspot_password="pwdev",
        )
        self.store.save_voucher(voucher, self.phone_a, "ORD-DEV-1")

        router = CustomerSessionRouter(
            recipient=self.phone_a,
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=True,
            packages=BOT_PACKAGES,
            auto_unbind_simulated=True,
        )

        # 1. View devices
        reply_dev, phase_dev, state_dev = router.process(text="kelola perangkat")
        self.assertEqual(phase_dev, "DEVICES_REPLY")
        self.assertEqual(state_dev, "DEVICES")
        self.assertIn("BC:A1:***:D4:E5", reply_dev)
        self.assertIn("00:1A:***:4D:5E", reply_dev)
        self.assertIn("2 HP", reply_dev)

        # 2. Select dev_unbind
        reply_unb, phase_unb, state_unb = router.process(selected_id="dev_unbind")
        self.assertEqual(phase_unb, "UNBIND_REPLY")

        # 3. Customer provides voucher code
        reply_sel, phase_sel, state_sel = router.process(text="VC-DEV-0010")
        self.assertEqual(phase_sel, "UNBIND_SELECT_DEVICE_REPLY")
        self.assertEqual(state_sel, "UNBIND_SELECT_DEVICE")

        # 4. Select Device #1
        reply_conf, phase_conf, state_conf = router.process(text="1")
        self.assertEqual(phase_conf, "UNBIND_CONFIRM_REPLY")
        self.assertEqual(state_conf, "UNBIND_CONFIRM")
        self.assertIn("BC:A1:***:D4:E5", reply_conf)

        # 5. Confirm unbind
        reply_done, phase_done, state_done = router.process(selected_id="btn_confirm_unbind")
        self.assertEqual(phase_done, "UNBIND_CONFIRMED_REPLY")
        self.assertEqual(state_done, "DEVICES")
        self.assertIn("TERVERIFIKASI LEPAS", reply_done)

        # Verify voucher in database now has only 1 bound device remaining
        updated_v = self.store.get_voucher("VC-DEV-0010")
        self.assertEqual(len(updated_v.bound_devices), 1)
        self.assertEqual(updated_v.bound_devices[0], "00:1A:2B:3C:4D:5E")

        # Verify unbind ticket was completed and audited
        tickets = self.store.get_unbind_requests(self.phone_a)
        self.assertGreaterEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["status"], UnbindTicketStatus.COMPLETED_VERIFIED)

    def test_04_device_unbind_forged_mac_and_expired_rejection(self):
        """Phase 3 Security: Forged MAC and expired vouchers are rejected in unbind."""
        # Voucher with specific MAC
        voucher = VoucherSnapshot(
            code="VC-SEC-0020",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5368709120,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso="26-11-2026 12:00 WIB",
            quota_remaining_mb=4000,
            bound_devices=["AA:BB:CC:DD:EE:FF"],
            status="ACTIVE",
            hotspot_password="pwsec",
        )
        self.store.save_voucher(voucher, self.phone_a, "ORD-SEC-1")

        router = CustomerSessionRouter(
            recipient=self.phone_a,
            store=self.store,
            settings=self.settings,
            allow_simulated_payment=True,
            packages=BOT_PACKAGES,
            auto_unbind_simulated=True,
        )

        # Forged MAC injection test: manually stage an invalid MAC
        router.state = "UNBIND_CONFIRM"
        router.pending_unbind_voucher = "VC-SEC-0020"
        router.pending_unbind_mac = "11:22:33:44:55:66"  # Not bound to voucher!

        reply_forged, phase_forged, _ = router.process(selected_id="btn_confirm_unbind")
        self.assertEqual(phase_forged, "UNBIND_MAC_NOT_BOUND")
        self.assertIn("TIDAK TERIKAT", reply_forged)

        # Expired voucher unbind test
        voucher_exp = VoucherSnapshot(
            code="VC-EXP-0030",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5368709120,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso="20-11-2026 12:00 WIB",
            quota_remaining_mb=0,
            bound_devices=["AA:BB:CC:DD:EE:00"],
            status="EXPIRED",
            hotspot_password="pwsec",
        )
        self.store.save_voucher(voucher_exp, self.phone_a, "ORD-SEC-2")
        router.pending_unbind_voucher = "VC-EXP-0030"
        router.pending_unbind_mac = "AA:BB:CC:DD:EE:00"
        router.state = "UNBIND_CONFIRM"

        reply_exp, phase_exp, _ = router.process(selected_id="btn_confirm_unbind")
        self.assertEqual(phase_exp, "UNBIND_EXPIRED_VOUCHER")
        self.assertIn("KADALUWARSA", reply_exp)

    # -------------------------------------------------------------------------
    # PHASE 4: VOUCHER RENEWAL & QUEUING
    # -------------------------------------------------------------------------
    def test_05_voucher_renewal_queuing_and_auto_activation(self):
        """Phase 4: New purchases while active voucher running are safely queued."""
        # Active voucher
        now_utc = datetime.now(timezone.utc)
        exp_wib = (now_utc + timedelta(hours=8)).astimezone(timezone(timedelta(hours=7))).strftime("%d-%m-%Y %H:%M WIB")
        v_primary = VoucherSnapshot(
            code="VC-PRIM-001",
            package_code="8JAM_2GB",
            quota_mb=2048,
            quota_bytes=2147483648,
            duration_minutes=480,
            duration_seconds=28800,
            max_devices=1,
            expires_at_iso=exp_wib,
            quota_remaining_mb=1500,
            bound_devices=["11:22:33:44:55:66"],
            status="ACTIVE",
            created_at=now_utc,
        )
        self.store.save_voucher(v_primary, self.phone_a, "ORD-PRIM-1")

        # Customer buys renewal package: 1HARI_5GB
        pkg_renew = get_package_by_code("1HARI_5GB")
        order_renew = OrderSnapshot.from_package(
            pkg=pkg_renew,
            customer_phone=self.phone_a,
            order_id="ORD-RNW-002",
        )
        self.store.save_order(order_renew)

        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        voucher_renew, fulfill_res = fulfiller.fulfill_order(order_renew)

        # 1. Fulfillment must detect active voucher and QUEUE the renewal
        self.assertTrue(fulfill_res.get("queued"))
        self.assertTrue(fulfill_res.get("queue_id", "").startswith("RNW-"))
        self.assertEqual(voucher_renew.status, "QUEUED")

        # 2. Primary voucher remains ACTIVE
        v_check = self.store.get_voucher("VC-PRIM-001")
        self.assertEqual(v_check.status, "ACTIVE")
        self.assertEqual(v_check.quota_remaining_mb, 1500)

        # 3. Queued renewal is recorded in repository
        queued_list = self.store.get_queued_renewals(self.phone_a)
        self.assertEqual(len(queued_list), 1)
        self.assertEqual(queued_list[0]["voucher_code"], voucher_renew.code)

        # 4. Simulate primary voucher expiry -> promotion of queued renewal
        future_time = now_utc + timedelta(hours=10)
        activation_res = self.store.activate_next_queued_renewal(self.phone_a, now_utc=future_time)
        self.assertIsNotNone(activation_res)
        self.assertEqual(activation_res["voucher_code"], voucher_renew.code)

        # Primary voucher is now EXPIRED, queued voucher is now ACTIVE
        self.assertEqual(self.store.get_voucher("VC-PRIM-001").status, "EXPIRED")
        self.assertEqual(self.store.get_voucher(voucher_renew.code).status, "ACTIVE")

    # -------------------------------------------------------------------------
    # PHASE 5: INDONESIAN MESSAGING TEMPLATES
    # -------------------------------------------------------------------------
    def test_06_customer_communication_templates(self):
        """Phase 5: Indonesian messaging templates for reminders and lifecycle events."""
        v = VoucherSnapshot(
            code="VC-TMPL-001",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5368709120,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso="25-11-2026 12:00 WIB",
            quota_remaining_mb=500,
            bound_devices=["BC:A1:B2:C3:D4:E5"],
            status="ACTIVE",
        )

        low_quota_msg = CustomerSessionRouter.get_low_quota_reminder_text(v)
        self.assertIn("SISA KUOTA MENIPIS", low_quota_msg)
        self.assertIn("VC-TMPL-***", low_quota_msg)
        self.assertIn("0.49 GB", low_quota_msg)

        exp_msg = CustomerSessionRouter.get_expiring_soon_reminder_text(v)
        self.assertIn("MASA AKTIF AKAN BERAKHIR", exp_msg)
        self.assertIn("25-11-2026 12:00 WIB", exp_msg)

        expired_msg = CustomerSessionRouter.get_expired_reminder_text(v)
        self.assertIn("MASA AKTIF VOUCHER TELAH BERAKHIR", expired_msg)
        self.assertIn("KADALUWARSA", expired_msg)

        rnw_msg = CustomerSessionRouter.get_renewal_activated_text({
            "queue_id": "RNW-ABCDEF",
            "voucher_code": "VC-RNW-999",
            "package_code": "7HARI_10GB",
            "expires_at_iso": "02-12-2026 12:00 WIB",
        })
        self.assertIn("PAKET PERPANJANGAN ANDA TELAH AKTIF", rnw_msg)
        self.assertIn("RNW-ABCDEF", rnw_msg)
        self.assertIn("VC-RNW-999", rnw_msg)

    # -------------------------------------------------------------------------
    # PHASE 6: ADMIN OPERATIONS EXTENSION
    # -------------------------------------------------------------------------
    def test_07_admin_simulator_endpoints(self):
        """Phase 6: Admin simulator endpoints for vouchers, renewals, reminders, health."""
        app = create_app(self.settings)
        app.state.session_factory = None
        client = TestClient(app)

        # 1. Test provider-health
        r_health = client.get("/admin/simulator/provider-health", headers=self.admin_headers)
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json()["status"], "HEALTHY")
        self.assertIn("ruijie", r_health.json()["providers"])
        self.assertIn("whatsapp", r_health.json()["providers"])

        # 2. Test customer vouchers & devices
        r_vouchers = client.get(f"/admin/simulator/customer/{self.phone_a}/vouchers", headers=self.admin_headers)
        self.assertEqual(r_vouchers.status_code, 200)
        self.assertIn("vouchers", r_vouchers.json())

        r_devices = client.get(f"/admin/simulator/customer/{self.phone_a}/devices", headers=self.admin_headers)
        self.assertEqual(r_devices.status_code, 200)
        self.assertIn("devices", r_devices.json())

        # 3. Test customer renewals
        r_renewals = client.get(f"/admin/simulator/customer/{self.phone_a}/renewals", headers=self.admin_headers)
        self.assertEqual(r_renewals.status_code, 200)
        self.assertIn("queued_renewals", r_renewals.json())

        # 4. Test simulate-reminder
        r_remind = client.post(
            "/admin/simulator/simulate-reminder",
            json={"phone": self.phone_a, "reminder_type": "LOW_QUOTA"},
            headers=self.admin_headers,
        )
        self.assertEqual(r_remind.status_code, 200)
        self.assertEqual(r_remind.json()["status"], "REMINDER_SENT")
        self.assertIn("SISA KUOTA MENIPIS", r_remind.json()["body"])

    # -------------------------------------------------------------------------
    # PHASE 7: SECURITY & PRODUCTION ISOLATION
    # -------------------------------------------------------------------------
    def test_08_production_fail_closed_and_stop_sale_boundary(self):
        """Phase 7 Security: Production environment disables simulator routes and simulated payment."""
        prod_settings = Settings(
            _env_file=None,
            environment="production",
            stop_sale_enabled=True,
            admin_enabled=True,
            admin_username="isolated-admin",
            admin_password_hash=SecretStr(self.admin_hash),
            admin_simulator_enabled=False,
            doku_mock_enabled=False,
            ruijie_mode="production",
        )
        app = create_app(prod_settings)
        client = TestClient(app, base_url="https://testserver")

        # In production, simulator routes return 403 Forbidden
        with patch.dict(os.environ, {"BICONNECT_ENVIRONMENT": "production"}):
            r = client.get(f"/admin/simulator/customer/{self.phone_a}/vouchers", headers=self.admin_headers)
            self.assertEqual(r.status_code, 403)

            # CustomerSessionRouter forcibly disables allow_simulated_payment
            router = CustomerSessionRouter(
                recipient=self.phone_a,
                store=self.store,
                settings=prod_settings,
                allow_simulated_payment=True,  # Caller attempts bypass
                packages=BOT_PACKAGES,
            )
            self.assertFalse(router.allow_simulated_payment)
            self.assertTrue(router._is_stop_sale_active)


if __name__ == "__main__":
    unittest.main()
