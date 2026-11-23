"""Unit and Integration Tests for Milestone M24: WhatsApp Commerce Engine & Local Simulator.

Uses standard Python unittest framework for authoritative regression execution.
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
import unittest
import uuid

BACKEND = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(BACKEND))
venv_site = BACKEND / ".venv" / "Lib" / "site-packages"
if venv_site.exists():
    sys.path.insert(0, str(venv_site))

from fastapi.testclient import TestClient

from pydantic import SecretStr
from app.core.admin_auth import hash_admin_password
from app.core.config import get_settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import get_customer_store, CustomerDataStore
from app.domain.order_snapshot import OrderStatus, PaymentStatus
from app.domain.packages import BOT_PACKAGES, get_package_by_code
from app.domain.whatsapp_contract import (
    CustomerInboundMessage,
    CustomerMessageType,
    CustomerOutboundMessage,
    normalize_phone,
)
from app.main import app
from app.services.customer_router import CustomerSessionRouter
from app.services.whatsapp_simulator_service import (
    WhatsAppSimulatorService,
    SecurityViolationError,
    is_synthetic_phone,
)


class M24WhatsAppCommerceEngineTests(unittest.TestCase):
    def setUp(self):
        WhatsAppSimulatorService.reset_instance()
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = Path(self.temp_dir) / "test_m24_vault.sqlite"
        self.old_db = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)
        self.store = get_customer_store(str(self.db_path))

        self.sim = WhatsAppSimulatorService(store=self.store)
        self.sim.store = self.store
        self.sim._routers.clear()
        self.sim._threads.clear()

        self.client = TestClient(app, base_url="https://localhost")
        self.admin_user = "administrator"
        self.admin_pass = "M24AdminSecret2026!"
        self.admin_hash = hash_admin_password(self.admin_pass)

        self.orig_hash = app.state.settings.admin_password_hash
        self.orig_user = app.state.settings.admin_username
        self.orig_enabled = app.state.settings.admin_enabled
        self.orig_env = app.state.settings.environment

        app.state.settings.environment = "test"
        app.state.settings.admin_enabled = True
        app.state.settings.admin_username = self.admin_user
        app.state.settings.admin_password_hash = SecretStr(self.admin_hash)
        self.auth = (self.admin_user, self.admin_pass)

    def tearDown(self):
        WhatsAppSimulatorService.reset_instance()
        app.state.settings.admin_password_hash = self.orig_hash
        app.state.settings.admin_username = self.orig_user
        app.state.settings.admin_enabled = self.orig_enabled
        app.state.settings.environment = self.orig_env

        if self.old_db:
            os.environ["BICONNECT_VAULT_DB_PATH"] = self.old_db
        else:
            os.environ.pop("BICONNECT_VAULT_DB_PATH", None)

    # -------------------------------------------------------------------------
    # 1. CONTRACT & WIRE TESTS
    # -------------------------------------------------------------------------
    def test_phone_normalization(self):
        self.assertEqual(normalize_phone("0895618314660"), "62895618314660")
        self.assertEqual(normalize_phone("+62 895-6183-14660"), "62895618314660")
        self.assertEqual(normalize_phone("6281234567890"), "6281234567890")

    def test_inbound_from_simulator(self):
        msg = CustomerInboundMessage.from_simulator(
            phone="0895618314660",
            text="Menu Utama",
            selected_id="menu_buy",
        )
        self.assertEqual(msg.phone, "62895618314660")
        self.assertEqual(msg.message_type, CustomerMessageType.INTERACTIVE_BUTTON_REPLY)
        self.assertEqual(msg.selected_id, "menu_buy")
        self.assertEqual(msg.text, "Menu Utama")

    def test_inbound_from_api_co_id(self):
        payload = {
            "event": "message",
            "data": {
                "from": "62895618314660",
                "message": "pilih paket",
                "button_response": {"id": "pkg_bot_1hari_5gb", "title": "1 Hari 5 GB"},
            },
        }
        msg = CustomerInboundMessage.from_api_co_id(payload)
        self.assertEqual(msg.phone, "62895618314660")
        self.assertEqual(msg.selected_id, "pkg_bot_1hari_5gb")
        self.assertEqual(msg.text, "1 Hari 5 GB")
        self.assertEqual(msg.message_type, CustomerMessageType.INTERACTIVE_BUTTON_REPLY)

    def test_inbound_from_meta(self):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "6281234567890",
                                        "id": "wamid.HBgLM...",
                                        "type": "interactive",
                                        "interactive": {
                                            "type": "button_reply",
                                            "button_reply": {
                                                "id": "btn_confirm_pay",
                                                "title": "Konfirmasi",
                                            },
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
        messages = CustomerInboundMessage.from_meta(payload)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].phone, "6281234567890")
        self.assertEqual(messages[0].selected_id, "btn_confirm_pay")
        self.assertEqual(messages[0].message_type, CustomerMessageType.INTERACTIVE_BUTTON_REPLY)

    def test_outbound_wire_adapters(self):
        outbound = CustomerOutboundMessage(
            recipient_phone="62895618314660",
            body_text="Pilih paket:",
            phase="CATALOG",
            state="CATALOG",
            interactive={
                "type": "button",
                "body": {"text": "Pilih paket:"},
                "action": {
                    "buttons": [
                        {"type": "reply", "reply": {"id": "btn_buy", "title": "Beli"}}
                    ]
                },
            },
        )
        sim_wire = outbound.to_simulator_wire()
        self.assertTrue(sim_wire["has_interactive"])
        self.assertEqual(sim_wire["interactive_type"], "button")
        self.assertEqual(len(sim_wire["actions"]), 1)
        self.assertEqual(sim_wire["actions"][0]["id"], "btn_buy")

        api_wire = outbound.to_api_co_id_wire()
        self.assertEqual(api_wire["type"], "interactive")

        meta_wire = outbound.to_meta_wire()
        self.assertEqual(meta_wire["messaging_product"], "whatsapp")
        self.assertEqual(meta_wire["type"], "interactive")

    # -------------------------------------------------------------------------
    # 2. ALL 10 BOT PACKAGES PURCHASE FLOW
    # -------------------------------------------------------------------------
    def test_all_10_bot_packages_purchase_flow(self):
        self.assertEqual(len(BOT_PACKAGES), 10, "Expected exactly 10 official BOT packages")

        for idx, pkg in enumerate(BOT_PACKAGES, 1):
            phone = f"6289561831{idx:04d}"
            self.sim.reset_session(phone)

            # 1. Select package
            st = self.sim.send_message(phone, selected_id=f"pkg_{pkg.code.lower()}")
            self.assertEqual(st["router_state"], "PACKAGE_DETAIL")
            order = st["current_order"]
            self.assertIsNotNone(order)
            self.assertEqual(order["package_code"], pkg.code)
            self.assertEqual(order["price_idr"], pkg.price_idr)
            self.assertEqual(order["quota_mb"], pkg.quota_mb)
            self.assertEqual(order["max_devices"], pkg.max_devices)

            # 2. Buy now
            st = self.sim.send_message(phone, selected_id="btn_buy_now")
            self.assertEqual(st["router_state"], "PURCHASE")
            self.assertEqual(st["current_order"]["order_status"], OrderStatus.DRAFT.value)

            # 3. Confirm pay
            st = self.sim.send_message(phone, selected_id="btn_confirm_pay")
            self.assertEqual(st["router_state"], "WAITING_PAYMENT")

            # 4. Choose Payment Method
            st = self.sim.send_message(phone, selected_id="btn_pay_qris")
            self.assertEqual(st["router_state"], "WAITING_PAYMENT")

            # 5. Simulate payment
            pay_res = self.sim.simulate_payment(phone)
            self.assertTrue(pay_res["success"])
            self.assertEqual(pay_res["payment_status"], "PAID")
            self.assertIsNotNone(pay_res["voucher"])

            # Verify voucher in database matches package specs
            saved_voucher = self.store.get_voucher_by_order_id(order["order_id"])
            self.assertIsNotNone(saved_voucher)
            self.assertEqual(saved_voucher.package_code, pkg.code)
            self.assertEqual(saved_voucher.quota_mb, pkg.quota_mb)
            self.assertEqual(saved_voucher.max_devices, pkg.max_devices)

    # -------------------------------------------------------------------------
    # 3. AUXILIARY CUSTOMER FLOWS
    # -------------------------------------------------------------------------
    def test_auxiliary_flows(self):
        phone = "62895618314660"
        self.sim.reset_session(phone)

        # Stage and fulfill an initial order
        self.sim.send_message(phone, selected_id="pkg_bot_1hari_5gb")
        self.sim.send_message(phone, selected_id="btn_buy_now")
        self.sim.send_message(phone, selected_id="btn_confirm_pay")
        self.sim.send_message(phone, selected_id="btn_pay_qris")
        self.sim.simulate_payment(phone)

        # 1. Cek Kuota
        st = self.sim.send_message(phone, selected_id="menu_quota")
        self.assertEqual(st["router_state"], "QUOTA")

        # 2. Kelola Perangkat
        st = self.sim.send_message(phone, selected_id="menu_devices")
        self.assertEqual(st["router_state"], "DEVICES")

        # 3. Riwayat Pembelian
        st = self.sim.send_message(phone, selected_id="menu_history")
        self.assertEqual(st["router_state"], "HISTORY")

        # 4. Beli Lagi / Perpanjang
        st = self.sim.send_message(phone, selected_id="menu_repurchase")
        self.assertEqual(st["router_state"], "REPURCHASE")

        # 5. Bantuan Admin
        st = self.sim.send_message(phone, selected_id="menu_support")
        self.assertEqual(st["router_state"], "SUPPORT")

        # 6. Status Jaringan
        st = self.sim.send_message(phone, selected_id="menu_network")
        self.assertEqual(st["router_state"], "SUPPORT")

        # 7. FAQ & Panduan
        st = self.sim.send_message(phone, selected_id="menu_faq")
        self.assertEqual(st["router_state"], "SUPPORT")

    # -------------------------------------------------------------------------
    # 4. MULTI-SESSION ISOLATION
    # -------------------------------------------------------------------------
    def test_multi_session_isolation(self):
        phone_a = "62895618314660"
        phone_b = "6281234567890"

        self.sim.reset_session(phone_a)
        self.sim.reset_session(phone_b)

        # Customer A selects BOT_1HARI_5GB
        self.sim.send_message(phone_a, selected_id="pkg_bot_1hari_5gb")
        # Customer B selects BOT_2AKUN_150GB
        self.sim.send_message(phone_b, selected_id="pkg_bot_2akun_150gb")

        state_a = self.sim.get_simulator_state(phone_a)
        state_b = self.sim.get_simulator_state(phone_b)

        self.assertEqual(state_a["current_order"]["package_code"], "BOT_1HARI_5GB")
        self.assertEqual(state_b["current_order"]["package_code"], "BOT_2AKUN_150GB")
        self.assertNotEqual(state_a["current_order"]["order_id"], state_b["current_order"]["order_id"])

    # -------------------------------------------------------------------------
    # 5. ADMIN SIMULATOR API ENDPOINTS
    # -------------------------------------------------------------------------
    def test_admin_simulator_api_endpoints(self):
        # 1. Unauthenticated request must be denied (401 or 403)
        res = self.client.get("/admin/simulator/state")
        self.assertIn(res.status_code, (401, 403))

        # 2. Authenticated GET state
        res = self.client.get(
            "/admin/simulator/state?phone=62895618314660",
            auth=self.auth,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("router_state", data)
        self.assertIn("packages", data)
        self.assertEqual(len(data["packages"]), 10)

        # 3. Authenticated POST message
        res = self.client.post(
            "/admin/simulator/message",
            json={"phone": "62895618314660", "selected_id": "menu_buy"},
            auth=self.auth,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["router_state"], "CATALOG")

        # 4. Authenticated POST reset
        res = self.client.post(
            "/admin/simulator/reset",
            json={"phone": "62895618314660"},
            auth=self.auth,
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["router_state"], "MENU")

    # -------------------------------------------------------------------------
    # 6. M24.1 SECURITY HARDENING & DATA ISOLATION DRILLS
    # -------------------------------------------------------------------------
    def test_simulator_security_fail_closed_on_production_vault(self):
        """Phase 2: Verify simulator strictly refuses to attach to production customer_vault.sqlite."""
        WhatsAppSimulatorService.reset_instance()
        class MockProductionStore:
            db_path = Path("/var/lib/biconnect/customer_vault.sqlite")

        with self.assertRaises(SecurityViolationError):
            WhatsAppSimulatorService(store=MockProductionStore())

    def test_simulator_database_isolation(self):
        """Phase 2: Verify simulator orders are strictly ORD-SIM- and isolated."""
        phone = "62895618314660"
        self.sim.reset_session(phone)
        self.sim.send_message(phone, selected_id="pkg_bot_1hari_5gb")

        state = self.sim.get_simulator_state(phone)
        order = state["current_order"]
        self.assertIsNotNone(order)
        self.assertTrue(order["order_id"].startswith("ORD-SIM-"), f"Expected ORD-SIM- prefix, got {order['order_id']}")

        # Ensure order exists in simulator store
        db_order = self.store.get_order(order["order_id"])
        self.assertIsNotNone(db_order)

        # Complete payment
        pay_res = self.sim.simulate_payment(phone)
        self.assertTrue(pay_res["success"])
        self.assertIsNotNone(pay_res["voucher"])
        self.assertTrue(pay_res["voucher"].startswith("VC-"))

    def test_admin_api_production_disabled_by_default(self):
        """Phase 3: Verify /admin/simulator/* routes return 403 in production by default."""
        app.state.settings.environment = "production"
        app.state.settings.admin_simulator_enabled = False

        res = self.client.get(
            "/admin/simulator/state?phone=62895618314660",
            auth=self.auth,
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("disabled in production", res.json()["detail"])

        # Enable explicitly
        app.state.settings.admin_simulator_enabled = True
        res2 = self.client.get(
            "/admin/simulator/state?phone=62895618314660",
            auth=self.auth,
        )
        self.assertEqual(res2.status_code, 200)

    def test_admin_api_payload_validation(self):
        """Phase 3: Verify payload schema validation rejects invalid phone numbers."""
        # Invalid phone format
        res = self.client.post(
            "/admin/simulator/message",
            json={"phone": "invalid_phone_123", "text": "halo"},
            auth=self.auth,
        )
        self.assertEqual(res.status_code, 422)

        # Invalid phone length
        res2 = self.client.post(
            "/admin/simulator/reset",
            json={"phone": "628"},
            auth=self.auth,
        )
        self.assertEqual(res2.status_code, 422)

    def test_rapid_successive_messages_and_concurrency(self):
        """Phase 4: Test thread-safe concurrent message execution for simulator."""
        import concurrent.futures
        phone = "62895618314660"
        self.sim.reset_session(phone)

        def send_task(msg_text):
            return self.sim.send_message(phone, text=msg_text)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(send_task, f"Message {i}") for i in range(5)]
            results = [f.result() for f in futures]

        self.assertEqual(len(results), 5)
        final_state = self.sim.get_simulator_state(phone)
        self.assertGreaterEqual(len(final_state["thread"]), 6)

    def test_malformed_interactive_button_and_list_payloads(self):
        """Phase 4: Test handling of unknown/malformed selected_id."""
        phone = "62895618314660"
        self.sim.reset_session(phone)

        # Send malformed selection
        state = self.sim.send_message(phone, selected_id="unknown_gibberish_button_id_12345")
        self.assertEqual(state["router_state"], "MENU")
        last_msg = state["thread"][-1]
        self.assertTrue("Perintah belum dikenali" in last_msg["body"] or "Menu" in last_msg["body"])

    def test_expired_or_cancelled_draft_order_recovery(self):
        """Phase 4: Verify customer recovers cleanly after cancelled draft order."""
        phone = "62895618314660"
        self.sim.reset_session(phone)

        # Create first draft
        self.sim.send_message(phone, selected_id="pkg_bot_1hari_5gb")
        st1 = self.sim.get_simulator_state(phone)
        order1_id = st1["current_order"]["order_id"]

        # Cancel or create new selection
        self.sim.send_message(phone, selected_id="pkg_bot_7hari_30gb")
        st2 = self.sim.get_simulator_state(phone)
        order2_id = st2["current_order"]["order_id"]

        self.assertNotEqual(order1_id, order2_id)
        # Previous order in store should be cancelled
        old_order = self.store.get_order(order1_id)
        self.assertEqual(old_order.order_status, OrderStatus.CANCELLED)

    def test_simulator_reset_while_conversation_active(self):
        """Phase 4: Resetting during active order checkout resets cleanly."""
        phone = "62895618314660"
        self.sim.reset_session(phone)
        self.sim.send_message(phone, selected_id="pkg_bot_30hari_100gb")

        active_st = self.sim.get_simulator_state(phone)
        self.assertIsNotNone(active_st["current_order"])

        # Reset session
        reset_st = self.sim.reset_session(phone)
        self.assertEqual(reset_st["router_state"], "MENU")
        self.assertIsNone(reset_st["current_order"])

    def test_synthetic_phone_validation(self):
        """Verify synthetic phone validator."""
        self.assertTrue(is_synthetic_phone("62895618314660"))
        self.assertTrue(is_synthetic_phone("0895618314660"))
        self.assertTrue(is_synthetic_phone("6281234567890"))
        self.assertFalse(is_synthetic_phone("12345"))
        self.assertFalse(is_synthetic_phone("08111222333444"))


if __name__ == "__main__":
    unittest.main()
