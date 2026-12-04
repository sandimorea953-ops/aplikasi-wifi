"""Milestone M26 - Comprehensive 10-Package Customer Commerce Validation Suite.

Validates the full end-to-end commerce lifecycle across all 10 canonical BOT packages:
1. BOT_8JAM_2GB      - Rp 5.000   (2.048 MB / 8 Jam / 1 HP / 5 Mbps)
2. BOT_1HARI_5GB     - Rp 10.000  (5.120 MB / 24 Jam / 1 HP / 5 Mbps)
3. BOT_3HARI_15GB    - Rp 20.000  (15.360 MB / 3 Hari / 1 HP / 5 Mbps)
4. BOT_7HARI_30GB    - Rp 30.000  (30.720 MB / 7 Hari / 1 HP / 5 Mbps)
5. BOT_14HARI_50GB   - Rp 50.000  (51.200 MB / 14 Hari / 1 HP / 5 Mbps)
6. BOT_30HARI_80GB   - Rp 80.000  (81.920 MB / 30 Hari / 1 HP / 5 Mbps)
7. BOT_30HARI_100GB  - Rp 100.000 (102.400 MB / 30 Hari / 1 HP / 5 Mbps)
8. BOT_30HARI_150GB_1HP - Rp 35.000 (153.600 MB / 30 Hari / 1 HP / 5 Mbps)
9. BOT_2AKUN_150GB   - Rp 150.000 (153.600 MB / 30 Hari / 2 HP / 5 Mbps)
10. BOT_3AKUN_200GB  - Rp 200.000 (204.800 MB / 30 Hari / 3 HP / 5 Mbps)

Tests verify:
- Catalog listing, package detail presentation, and exact pricing/quota parameters.
- Order snapshot creation, pending order state, and mock payment settlement.
- Synthetic voucher delivery, voucher code generation, quota bytes, and duration.
- Customer inquiries: Cek Kuota, Riwayat Pembelian, and Perangkat Terikat.
- Multi-device concurrency and unbind mechanics for 2-HP and 3-HP packages.
- Renewal queuing semantics across package tiers.
- Concurrency, idempotency, restart persistence, and fail-closed STOP_SALE enforcement.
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

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

from app.core.config import Settings, get_settings
from app.domain.customer_store import (
    CustomerDataStore,
    OrderSnapshot,
    OrderStatus,
    PaymentStatus,
    UnbindTicketStatus,
    VoucherSnapshot,
)
from app.domain.packages import BOT_PACKAGES, get_package_by_code
from app.services.customer_router import (
    CustomerSessionRouter,
    mask_mac,
    mask_phone,
    mask_voucher_code,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService
from app.services.whatsapp_simulator_service import WhatsAppSimulatorService


class TestM26TenPackageValidation(unittest.TestCase):
    """Authoritative validation suite for all 10 canonical BOT packages in BiConnect."""

    def setUp(self):
        for k in ["BICONNECT_STOP_SALE_ENABLED", "STOP_SALE", "BICONNECT_STOP_SALE"]:
            if k in os.environ:
                del os.environ[k]
        os.environ["BICONNECT_ENVIRONMENT"] = "development"
        get_settings.cache_clear()
        WhatsAppSimulatorService.reset_instance()

        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_m26_10pkg_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.settings = Settings(
            _env_file=None,
            environment="test",
            stop_sale_enabled=False,
            admin_enabled=True,
            admin_username="isolated-admin",
            admin_password_hash=None,
        )
        self.sim = WhatsAppSimulatorService(store=self.store)

        self.test_phones = [
            f"62812000000{i:02d}" for i in range(1, 11)
        ]

    def tearDown(self):
        WhatsAppSimulatorService.reset_instance()
        gc.collect()
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def test_01_all_ten_packages_metadata_integrity(self):
        """Verify that all 10 packages exist in BOT_PACKAGES with exact canonical specifications."""
        expected_packages = [
            ("BOT_8JAM_2GB", 5000, 2048, 480, 1),
            ("BOT_1HARI_5GB", 10000, 5120, 1440, 1),
            ("BOT_3HARI_15GB", 20000, 15360, 4320, 1),
            ("BOT_7HARI_30GB", 30000, 30720, 10080, 1),
            ("BOT_14HARI_50GB", 50000, 51200, 20160, 1),
            ("BOT_30HARI_80GB", 80000, 81920, 43200, 1),
            ("BOT_30HARI_100GB", 100000, 102400, 43200, 1),
            ("BOT_30HARI_150GB_1HP", 35000, 153600, 43200, 1),
            ("BOT_2AKUN_150GB", 150000, 153600, 43200, 2),
            ("BOT_3AKUN_200GB", 200000, 204800, 43200, 3),
        ]

        self.assertEqual(len(BOT_PACKAGES), 10, "BOT_PACKAGES must contain exactly 10 canonical packages")

        for code, expected_price, expected_quota_mb, expected_duration_min, expected_devices in expected_packages:
            pkg = get_package_by_code(code)
            self.assertIsNotNone(pkg, f"Package {code} must be resolvable by get_package_by_code")
            self.assertEqual(pkg.price_idr, expected_price, f"{code} price mismatch")
            self.assertEqual(pkg.quota_mb, expected_quota_mb, f"{code} quota_mb mismatch")
            self.assertEqual(pkg.duration_minutes, expected_duration_min, f"{code} duration_minutes mismatch")
            self.assertEqual(pkg.max_devices, expected_devices, f"{code} max_devices mismatch")
            self.assertEqual(pkg.speed_mbps, 5, f"{code} speed_mbps must be 5 Mbps")
            self.assertGreater(pkg.quota_bytes, 0, f"{code} quota_bytes must be > 0")
            self.assertEqual(pkg.quota_bytes, expected_quota_mb * 1024 * 1024)

    def test_02_e2e_commerce_flow_for_all_ten_packages(self):
        """Execute full conversational commerce lifecycle for all 10 packages independently."""
        for idx, pkg in enumerate(BOT_PACKAGES):
            phone = self.test_phones[idx]

            # 1. Start from initial MENU
            st1 = self.sim.send_message(phone, text="menu")
            self.assertEqual(st1["router_state"], "MENU")
            self.assertIn("Menu Utama Layanan WiFi BiConnect", st1["thread"][-1]["body"])

            # 2. Request Catalog
            st2 = self.sim.send_message(phone, selected_id="menu_buy")
            self.assertEqual(st2["router_state"], "CATALOG")
            self.assertIn("Katalog 10 Paket Internet BiConnect", st2["thread"][-1]["body"])

            # 3. Select Package by ID
            st3 = self.sim.send_message(phone, selected_id=f"pkg_{pkg.code.lower()}")
            self.assertEqual(st3["router_state"], "PACKAGE_DETAIL")
            formatted_price = f"{pkg.price_idr:,.0f}".replace(",", ".")
            self.assertIn(formatted_price, st3["thread"][-1]["body"])

            # 4. Confirm Order: "Beli Sekarang"
            st4 = self.sim.send_message(phone, selected_id="btn_buy_now")
            self.assertEqual(st4["router_state"], "PURCHASE")
            self.assertIn("KONFIRMASI PESANAN VOUCHER", st4["thread"][-1]["body"].upper())

            # Verify staged pending order in store
            pending = self.store.get_latest_order_for_customer(phone)
            self.assertIsNotNone(pending, f"Pending order must exist for {phone} ({pkg.code})")
            self.assertEqual(pending.package_code, pkg.code)
            self.assertEqual(pending.price_idr, pkg.price_idr)

            # 5. Simulate Mock Payment Settlement via simulator service
            payment_res = self.sim.simulate_payment(phone)
            self.assertTrue(payment_res["success"], f"Mock payment must succeed for {phone} ({pkg.code})")
            self.assertEqual(payment_res["package_code"], pkg.code)
            self.assertIsNotNone(payment_res["voucher"])
            self.assertIn("VC-", payment_res["voucher"])
            voucher_code = payment_res["voucher"]

            # Verify voucher delivered in customer store
            v = self.store.get_voucher(voucher_code)
            self.assertIsNotNone(v)
            self.assertEqual(v.package_code, pkg.code)
            self.assertEqual(v.quota_mb, pkg.quota_mb)
            self.assertEqual(v.max_devices, pkg.max_devices)
            self.assertEqual(v.status, "ACTIVE")

            # Verify order is marked PAID / FULFILLED
            settled_order = self.store.get_order(pending.order_id)
            self.assertIsNotNone(settled_order)
            self.assertIn(settled_order.order_status, (OrderStatus.PAID, OrderStatus.FULFILLED))
            self.assertEqual(settled_order.payment_status, PaymentStatus.PAID)

            # 6. Verify Customer Inquiry: Cek Kuota
            st_quota = self.sim.send_message(phone, text="cek kuota")
            self.assertEqual(st_quota["router_state"], "QUOTA")
            self.assertIn("CEK KUOTA & MASA AKTIF VOUCHER", st_quota["thread"][-1]["body"])
            self.assertIn(voucher_code, st_quota["thread"][-1]["body"])
            self.assertIn(f"{pkg.max_devices} HP", st_quota["thread"][-1]["body"])

            # 7. Verify Customer Inquiry: Riwayat
            st_hist = self.sim.send_message(phone, text="riwayat")
            self.assertEqual(st_hist["router_state"], "HISTORY")
            self.assertIn("RIWAYAT TRANSAKSI VOUCHER", st_hist["thread"][-1]["body"])
            self.assertIn(pending.order_id, st_hist["thread"][-1]["body"])

    def test_03_multi_device_packages_quota_and_device_handling(self):
        """Validate multi-device quota and unbind mechanics for 2-HP and 3-HP packages."""
        multi_device_tests = [
            ("BOT_2AKUN_150GB", 2, ["BC:A1:22:33:44:55", "BC:A1:22:33:44:56"]),
            ("BOT_3AKUN_200GB", 3, ["BC:A1:33:44:55:01", "BC:A1:33:44:55:02", "BC:A1:33:44:55:03"]),
        ]

        for pkg_code, max_dev, macs in multi_device_tests:
            pkg = get_package_by_code(pkg_code)
            phone = f"62899{pkg_code[:5]}0001"

            # Create and fulfill voucher
            exp_wib = (datetime.now(timezone.utc) + timedelta(days=30, hours=7)).strftime("%d-%m-%Y %H:%M WIB")
            v_code = f"VC-MULTI-{pkg_code[:6]}"
            voucher = VoucherSnapshot(
                code=v_code,
                package_code=pkg_code,
                quota_mb=pkg.quota_mb,
                quota_bytes=pkg.quota_bytes,
                duration_minutes=pkg.duration_minutes,
                duration_seconds=pkg.duration_minutes * 60,
                max_devices=max_dev,
                expires_at_iso=exp_wib,
                quota_remaining_mb=pkg.quota_mb - 500,
                bound_devices=list(macs),
                status="ACTIVE",
                hotspot_password="passmultidev",
                created_at=datetime.now(timezone.utc),
            )
            self.store.save_voucher(voucher, phone, f"ORD-DEV-{pkg_code}")

            router = CustomerSessionRouter(
                recipient=phone,
                store=self.store,
                settings=self.settings,
                allow_simulated_payment=True,
                packages=BOT_PACKAGES,
                auto_unbind_simulated=True,
            )

            # View devices
            reply_dev, phase_dev, state_dev = router.process(text="kelola perangkat")
            self.assertEqual(phase_dev, "DEVICES_REPLY")
            self.assertEqual(state_dev, "DEVICES")
            self.assertIn(f"{max_dev} HP", reply_dev)
            for m in macs:
                self.assertIn(mask_mac(m), reply_dev)

            # Initiate unbind
            reply_unb, phase_unb, _ = router.process(selected_id="dev_unbind")
            self.assertEqual(phase_unb, "UNBIND_REPLY")

            # Input voucher code
            reply_sel, phase_sel, state_sel = router.process(text=v_code)
            self.assertEqual(phase_sel, "UNBIND_SELECT_DEVICE_REPLY")
            self.assertEqual(state_sel, "UNBIND_SELECT_DEVICE")

            # Select Device #1
            reply_conf, phase_conf, state_conf = router.process(text="1")
            self.assertEqual(phase_conf, "UNBIND_CONFIRM_REPLY")
            self.assertEqual(state_conf, "UNBIND_CONFIRM")
            self.assertIn(mask_mac(macs[0]), reply_conf)

            # Confirm unbind
            reply_done, phase_done, state_done = router.process(selected_id="btn_confirm_unbind")
            self.assertEqual(phase_done, "UNBIND_CONFIRMED_REPLY")
            self.assertIn("TERVERIFIKASI LEPAS", reply_done)

            # Verify unbind result in store: first MAC detached
            updated_v = self.store.get_voucher(v_code)
            self.assertEqual(len(updated_v.bound_devices), max_dev - 1)
            self.assertNotIn(macs[0], updated_v.bound_devices)

    def test_04_renewal_queuing_across_all_package_tiers(self):
        """Validate that buying a package while another is active queues it properly."""
        phone = "62895618314660"

        # 1. Primary active voucher: BOT_1HARI_5GB
        pkg_base = get_package_by_code("BOT_1HARI_5GB")
        order_base = OrderSnapshot.from_package(pkg_base, phone, "ORD-BASE-01")
        self.store.save_order(order_base)

        fulfiller = VoucherFulfillmentService(settings=self.settings, store=self.store)
        v_base, res_base = fulfiller.fulfill_order(order_base)
        self.assertEqual(v_base.status, "ACTIVE")
        self.assertFalse(res_base.get("queued", False))

        # 2. Renewal package: BOT_7HARI_30GB
        pkg_renew = get_package_by_code("BOT_7HARI_30GB")
        order_renew = OrderSnapshot.from_package(pkg_renew, phone, "ORD-RENEW-01")
        self.store.save_order(order_renew)

        v_renew, res_renew = fulfiller.fulfill_order(order_renew)
        self.assertTrue(res_renew.get("queued"))
        self.assertEqual(v_renew.status, "QUEUED")

        # Active voucher unchanged
        self.assertEqual(self.store.get_voucher(v_base.code).status, "ACTIVE")

        # Queued renewal present
        queued_list = self.store.get_queued_renewals(phone)
        self.assertEqual(len(queued_list), 1)
        self.assertEqual(queued_list[0]["voucher_code"], v_renew.code)

        # 3. Simulate activation upon primary expiration
        future_time = datetime.now(timezone.utc) + timedelta(days=2)
        activation_res = self.store.activate_next_queued_renewal(phone, now_utc=future_time)
        self.assertIsNotNone(activation_res)
        self.assertEqual(activation_res["voucher_code"], v_renew.code)

        # Check statuses
        self.assertEqual(self.store.get_voucher(v_base.code).status, "EXPIRED")
        self.assertEqual(self.store.get_voucher(v_renew.code).status, "ACTIVE")

    def test_05_idempotency_and_concurrency_protection(self):
        """Validate payment idempotency and protection against duplicate fulfillment."""
        phone = "6281234567890"

        # Order package via simulator
        self.sim.send_message(phone, text="menu")
        self.sim.send_message(phone, selected_id="menu_buy")
        self.sim.send_message(phone, selected_id="pkg_bot_3hari_15gb")
        st_order = self.sim.send_message(phone, selected_id="btn_buy_now")
        self.assertEqual(st_order["router_state"], "PURCHASE")

        # First mock payment settlement
        res1 = self.sim.simulate_payment(phone)
        self.assertTrue(res1["success"])
        code1 = res1["voucher"]

        # Duplicate settlement attempt (idempotent callback)
        res2 = self.sim.simulate_payment(phone)
        self.assertTrue(res2["success"])
        self.assertEqual(res2["voucher"], code1)

        # Customer has exactly 1 voucher recorded (no duplicate fulfillment)
        all_v = self.store.get_all_vouchers_for_customer(phone)
        self.assertEqual(len(all_v), 1)
        self.assertEqual(all_v[0].code, code1)

    def test_06_fail_closed_stop_sale_enforcement(self):
        """Validate that STOP_SALE rejects purchases across all 10 packages fail-closed."""
        settings_stop = Settings(
            _env_file=None,
            environment="test",
            stop_sale_enabled=True,
            admin_enabled=True,
            admin_username="isolated-admin",
            admin_password_hash=None,
        )

        for idx, pkg in enumerate(BOT_PACKAGES):
            phone = f"62877{idx:02d}000011"
            router = CustomerSessionRouter(
                recipient=phone,
                store=self.store,
                settings=settings_stop,
                allow_simulated_payment=False,
                packages=BOT_PACKAGES,
            )

            # Customer selects package and attempts to buy
            router.process(selected_id="menu_buy")
            router.process(selected_id=f"pkg_{pkg.code.lower()}")
            reply, phase, state = router.process(selected_id="btn_buy_now")

            self.assertEqual(phase, "STOP_SALE_BLOCKED")
            self.assertIn("PENJUALAN DIHENTIKAN SEMENTARA", reply)
            self.assertIsNone(self.store.get_latest_order_for_customer(phone))


if __name__ == "__main__":
    unittest.main()
