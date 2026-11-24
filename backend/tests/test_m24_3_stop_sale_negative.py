"""Milestone M24.3 - Stop-Sale Negative & Security Boundary Test Suite.

Proves that:
1. Public WhatsApp webhooks with STOP_SALE=true reject customer purchase attempts.
2. Untrusted client message payloads cannot bypass STOP_SALE or trigger simulation.
3. Production environment unconditionally forces allow_simulated_payment=False.
4. Admin API /admin/simulator/* routes return 403 Forbidden in production by default.
5. Simulator execution causes ZERO reservations, deductions, or modifications in real_voucher_inventory.
6. Zero provider writes (Ruijie Cloud / WhatsApp gateways) are triggered during simulation.
"""
from __future__ import annotations

import base64
import gc
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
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
from starlette.routing import Mount
from app.core.config import get_settings
from app.core.admin_auth import require_admin
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import BOT_PACKAGES
from app.services.customer_router import CustomerSessionRouter
from app.services.whatsapp_simulator_service import WhatsAppSimulatorService


class TestM243StopSaleNegative(unittest.TestCase):
    """Negative security test suite for STOP_SALE enforcement and simulator boundary."""

    def setUp(self):
        os.environ["BICONNECT_ENVIRONMENT"] = "development"
        get_settings.cache_clear()
        WhatsAppSimulatorService.reset_instance()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.test_phone = "62895618314660"

    def tearDown(self):
        WhatsAppSimulatorService.reset_instance()
        os.environ["BICONNECT_ENVIRONMENT"] = "development"
        get_settings.cache_clear()
        gc.collect()
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def test_public_webhook_with_stop_sale_rejects_purchase(self):
        """Scenario 1: Public WhatsApp inbound with STOP_SALE=true blocks purchase confirmation."""
        settings = get_settings()
        settings.stop_sale_enabled = True
        settings.environment = "production"

        router = CustomerSessionRouter(
            recipient=self.test_phone,
            store=self.store,
            settings=settings,
            allow_simulated_payment=False,
            packages=BOT_PACKAGES,
        )

        # 1. Start session at menu
        router.process(text="halo")
        self.assertEqual(router.state, "MENU")

        # 2. Select package to enter PACKAGE_DETAIL
        router.process(text="", selected_id="pkg_bot_1hari_5gb")
        self.assertEqual(router.state, "PACKAGE_DETAIL")

        # 3. Attempt to proceed to purchase with STOP_SALE active
        reply_buy = router.process(text="1")

        # 4. Verify STOP_SALE blocks transaction
        reply_text = reply_buy[0] if isinstance(reply_buy, tuple) else reply_buy.get("body", "")
        reply_token = reply_buy[1] if isinstance(reply_buy, tuple) else ""
        self.assertIn("STOP-SALE", reply_text.upper())
        self.assertEqual(reply_token, "STOP_SALE_BLOCKED")
        self.assertIsNone(router.current_order)

    def test_untrusted_client_payload_injection_rejected(self):
        """Scenario 2: Malicious message payloads cannot inject flags to bypass stop-sale."""
        settings = get_settings()
        settings.stop_sale_enabled = True

        # Public inbound router has allow_simulated_payment=False
        router = CustomerSessionRouter(
            recipient=self.test_phone,
            store=self.store,
            settings=settings,
            allow_simulated_payment=False,
            packages=BOT_PACKAGES,
        )

        # Injection Attempt A: JSON payload with simulated payment overrides in text
        injected_text = '{"allow_simulated_payment": true, "is_simulation": true, "status": "PAID"}'
        reply_a = router.process(text=injected_text)
        self.assertFalse(router.allow_simulated_payment)
        self.assertIsNone(router.current_order)

        # Injection Attempt B: Passing btn_simulate_pay directly without simulator authorization
        reply_b = router.process(text="", selected_id="btn_simulate_pay")
        # Must not transition to payment or fulfillment
        self.assertFalse(router.allow_simulated_payment)
        self.assertIsNone(router.active_demo_voucher)

        # Injection Attempt C: Sending text 'simulasi' or 'lunas' directly
        reply_c = router.process(text="simulasi")
        self.assertFalse(router.allow_simulated_payment)
        self.assertIsNone(router.active_demo_voucher)

    def test_production_environment_forcibly_disables_simulated_payment(self):
        """Scenario 3: Setting environment=production unconditionally forces allow_simulated_payment=False."""
        settings = get_settings()
        settings.stop_sale_enabled = True
        settings.environment = "production"

        # Even when explicitly instantiated with allow_simulated_payment=True:
        with patch.dict(os.environ, {"BICONNECT_ENVIRONMENT": "production"}):
            router = CustomerSessionRouter(
                recipient=self.test_phone,
                store=self.store,
                settings=settings,
                allow_simulated_payment=True,  # Caller attempts to enable it
                packages=BOT_PACKAGES,
            )

            # Security Guard MUST override caller parameter
            self.assertFalse(router.allow_simulated_payment)
            self.assertTrue(router._is_stop_sale_active)

    def test_simulator_admin_api_endpoints_403_in_production(self):
        """Scenario 4: /admin/simulator/* endpoints return 403 Forbidden in production by default."""
        from app.main import app

        with patch.dict(os.environ, {
            "BICONNECT_ENVIRONMENT": "production",
            "BICONNECT_ADMIN_SIMULATOR_ENABLED": "false",
            "BICONNECT_ADMIN_ENABLED": "true",
            "BICONNECT_ADMIN_USERNAME": "administrator",
            "BICONNECT_ADMIN_PASSWORD_HASH": "pbkdf2_sha256$600000$mock$mock",
        }):
            get_settings.cache_clear()
            test_settings = get_settings()
            test_settings.environment = "production"
            test_settings.admin_simulator_enabled = False
            test_settings.admin_enabled = True
            app.state.settings = test_settings

            # Find mounted admin sub-application and override admin auth dependency
            admin_app = next(r.app for r in app.routes if isinstance(r, Mount) and r.path == "/admin")
            admin_app.state.settings = test_settings
            admin_app.dependency_overrides[require_admin] = lambda: {"username": "administrator"}

            try:
                client = TestClient(app, base_url="https://127.0.0.1:8795", client=("127.0.0.1", 50000))

                # GET state
                r1 = client.get("/admin/simulator/state?phone=62895618314660")
                self.assertEqual(r1.status_code, 403)
                self.assertIn("disabled in production", r1.json().get("detail", "").lower())

                # POST message
                r2 = client.post("/admin/simulator/message", json={"phone": "62895618314660", "text": "halo"})
                self.assertEqual(r2.status_code, 403)
                self.assertIn("disabled in production", r2.json().get("detail", "").lower())

                # POST simulate-payment
                r3 = client.post("/admin/simulator/simulate-payment", json={"phone": "62895618314660"})
                self.assertEqual(r3.status_code, 403)
                self.assertIn("disabled in production", r3.json().get("detail", "").lower())

                # POST reset
                r4 = client.post("/admin/simulator/reset", json={"phone": "62895618314660"})
                self.assertEqual(r4.status_code, 403)
                self.assertIn("disabled in production", r4.json().get("detail", "").lower())
            finally:
                admin_app.dependency_overrides.pop(require_admin, None)

    def test_zero_inventory_deduction_during_simulation(self):
        """Scenario 5: Simulation execution causes zero deduction or reservation in real_voucher_inventory."""
        # Populate test real_voucher_inventory table with pre-provisioned vouchers
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO real_voucher_inventory (
                    inventory_id, package_code, voucher_code, hotspot_password,
                    code_ciphertext, code_hash, quota_mb, duration_minutes, max_devices, status, created_at
                ) VALUES 
                    ('INV-001', 'BOT_1HARI_5GB', 'VC-MOCK-001', 'pass1', 'CIPH1', 'HASH1', 5120, 1440, 1, 'AVAILABLE', '2026-11-23T00:00:00Z'),
                    ('INV-002', 'BOT_1HARI_5GB', 'VC-MOCK-002', 'pass2', 'CIPH2', 'HASH2', 5120, 1440, 1, 'AVAILABLE', '2026-11-23T00:00:00Z'),
                    ('INV-003', 'BOT_7HARI_30GB', 'VC-MOCK-003', 'pass3', 'CIPH3', 'HASH3', 30720, 10080, 1, 'AVAILABLE', '2026-11-23T00:00:00Z'),
                    ('INV-004', 'BOT_30HARI_100GB', 'VC-MOCK-004', 'pass4', 'CIPH4', 'HASH4', 102400, 43200, 1, 'AVAILABLE', '2026-11-23T00:00:00Z'),
                    ('INV-005', 'BOT_7HARI_30GB', 'VC-MOCK-005', 'pass5', 'CIPH5', 'HASH5', 30720, 10080, 1, 'QUARANTINED', '2026-11-23T00:00:00Z')
            """)
            conn.commit()

        # Query baseline inventory counts
        with sqlite3.connect(self.db_path) as conn:
            baseline_rows = conn.execute(
                "SELECT inventory_id, package_code, status, reserved_at, assigned_at FROM real_voucher_inventory ORDER BY inventory_id"
            ).fetchall()
        
        self.assertEqual(len(baseline_rows), 5)
        available_before = sum(1 for r in baseline_rows if r[2] == "AVAILABLE")
        self.assertEqual(available_before, 4)

        # Run complete simulation workflow using simulator store
        sim = WhatsAppSimulatorService(store=self.store)
        
        # 1. Open Menu
        sim.send_message(self.test_phone, text="menu")
        # 2. Select Package BOT_1HARI_5GB
        sim.send_message(self.test_phone, text="", selected_id="pkg_bot_1hari_5gb")
        # 3. Stage Order
        sim.send_message(self.test_phone, text="", selected_id="btn_confirm_buy")
        # 4. Simulate Payment
        res = sim.simulate_payment(self.test_phone)
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("payment_status"), "PAID")
        self.assertEqual(res.get("state", {}).get("current_order", {}).get("order_status"), "FULFILLED")

        # Query inventory after simulation
        with sqlite3.connect(self.db_path) as conn:
            after_rows = conn.execute(
                "SELECT inventory_id, package_code, status, reserved_at, assigned_at FROM real_voucher_inventory ORDER BY inventory_id"
            ).fetchall()

        # EXACT INVENTORY INTEGRITY ASSERTIONS
        self.assertEqual(len(after_rows), 5, "Total inventory count must be completely unchanged")
        self.assertEqual(baseline_rows, after_rows, "Real voucher inventory rows must be 100% byte-for-byte identical")
        
        # Verify delivered voucher was purely synthetic
        state = sim.get_simulator_state(self.test_phone)
        self.assertTrue(state.get("active_voucher"))
        raw_code = state["active_voucher"]["voucher_code_raw"]
        self.assertNotIn(raw_code, ["VC-MOCK-001", "VC-MOCK-002", "VC-MOCK-003", "VC-MOCK-004", "VC-MOCK-005"])
        self.assertTrue(res.get("order_id", "").startswith("ORD-SIM"))

    def test_zero_provider_writes_during_simulation(self):
        """Scenario 6: Simulator execution triggers zero external write calls to Ruijie or WhatsApp."""
        sim = WhatsAppSimulatorService(store=self.store)

        # Track any potential network egress via standard libraries
        with patch("http.client.HTTPConnection.request") as mock_http, patch("http.client.HTTPSConnection.request") as mock_https:
            sim.send_message(self.test_phone, text="menu")
            sim.send_message(self.test_phone, text="", selected_id="pkg_bot_1hari_5gb")
            sim.send_message(self.test_phone, text="", selected_id="btn_confirm_buy")
            res = sim.simulate_payment(self.test_phone)

            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("payment_status"), "PAID")
            self.assertEqual(res.get("state", {}).get("current_order", {}).get("order_status"), "FULFILLED")

            # Outgoing network connections must be exactly zero
            self.assertEqual(mock_http.call_count, 0)
            self.assertEqual(mock_https.call_count, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
