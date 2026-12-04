"""Comprehensive End-to-End Tests for WhatsApp Native Interactive Messages & Webhook.

Covers all 12 QA requirements:
1. Payload native List Menu Utama.
2. Payload native List 8 paket.
3. Payload native Reply Buttons (Detail & Confirmation).
4. WhatsApp title, description, and button character limits.
5. Inbound list_reply parser.
6. Inbound button_reply parser.
7. FSM transition by row / button ID.
8. Session recovery and stale clicks.
9. Provider HTTP error handling.
10. Controlled text fallback.
11. Single outbound delivery (no duplicate replies).
12. Text fallback compatibility for non-interactive clients.
"""
import hashlib
import hmac
import httpx
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, MagicMock

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from app.core.config import Settings
from app.domain.packages import PACKAGES
from app.domain.interactive_messages import validate_wire
from app.services.customer_router import CustomerSessionRouter, MAIN_MENU_ROWS
from app.api.api_co_id_webhook import reset_webhook_state


class WhatsAppInteractiveEndToEndTests(unittest.TestCase):
    def setUp(self):
        reset_webhook_state()
        self.secret = "test_signing_secret_for_interactive_suite_445566"
        self.test_recipient = "62895618314660"
        self.sender = "6285121114667"
        self.phone_id = "cmvua5domzxbljk9gl7u598tx"
        self.settings = Settings(
            environment="test",
            stop_sale_enabled=False,
            database_url=None,
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_mode="MOCK",
            api_co_id_sender_e164=SecretStr(self.sender),
            api_co_id_test_recipient=SecretStr(self.test_recipient),
            api_co_id_phone_number_id=self.phone_id,
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.router = CustomerSessionRouter(recipient=self.test_recipient, max_outbound=60, settings=self.settings)

    def tearDown(self):
        reset_webhook_state()

    def _sign(self, body_bytes: bytes) -> str:
        return hmac.new(self.secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()

    def _make_inbound_envelope(
        self,
        msg_id: str,
        kind: str = "text",
        text_body: str = "",
        interactive_data: dict | None = None,
    ) -> dict:
        raw_msg: dict = {
            "id": f"wamid.{msg_id}",
            "from": self.test_recipient,
            "timestamp": "1730646000",
            "type": kind,
        }
        if kind == "text":
            raw_msg["text"] = {"body": text_body}
        elif kind == "interactive" and interactive_data:
            raw_msg["interactive"] = interactive_data
            raw_msg["context"] = {
                "from": self.sender,
                "id": "wamid.PARENT_MSG_001",
            }

        return {
            "event": "message.received",
            "timestamp": "2026-11-03T15:00:00Z",
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": self.test_recipient,
                "message_id": f"mid_{msg_id}",
                "message_type": kind,
                "content": text_body or (interactive_data.get(interactive_data.get("type", ""), {}).get("title", "") if interactive_data else ""),
                "raw": raw_msg,
            },
        }

    # -------------------------------------------------------------------------
    # 1. MAIN MENU INTERACTIVE LIST PAYLOAD
    # -------------------------------------------------------------------------
    def test_01_main_menu_interactive_list_payload(self):
        interactive = self.router.get_menu_interactive()
        self.assertEqual(interactive["type"], "list")
        self.assertEqual(interactive["header"]["text"], "BiConnect WiFi")
        self.assertEqual(interactive["body"]["text"], "Selamat datang di BiConnect! Pilih layanan yang ingin digunakan.")
        self.assertEqual(interactive["action"]["button"], "Lihat Menu")

        sections = interactive["action"]["sections"]
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["title"], "Layanan BiConnect")
        rows = sections[0]["rows"]
        self.assertEqual(len(rows), 8)

        expected_row_ids = [
            "menu_buy", "menu_quota", "menu_devices", "menu_history",
            "menu_repurchase", "menu_support", "menu_network", "menu_faq"
        ]
        actual_row_ids = [r["id"] for r in rows]
        self.assertEqual(actual_row_ids, expected_row_ids)

        # Wire validation
        wire = validate_wire(interactive)
        self.assertIsInstance(wire, dict)

    # -------------------------------------------------------------------------
    # 2. PACKAGE CATALOG INTERACTIVE LIST PAYLOAD
    # -------------------------------------------------------------------------
    def test_02_packages_interactive_list_payload(self):
        interactive = self.router.get_packages_interactive()
        self.assertEqual(interactive["type"], "list")
        self.assertEqual(interactive["header"]["text"], "Katalog Paket Internet")
        self.assertEqual(interactive["action"]["button"], "Pilih Paket")

        sections = interactive["action"]["sections"]
        self.assertEqual(len(sections), 1)
        rows = sections[0]["rows"]
        self.assertEqual(len(rows), 8)

        # Verify sorted ascending by quota and prices match official catalog
        self.assertEqual(rows[0]["id"], "pkg_8jam_2gb")
        self.assertIn("6.000", rows[0]["description"])

        self.assertEqual(rows[1]["id"], "pkg_1hari_5gb")
        self.assertIn("11.000", rows[1]["description"])

        self.assertEqual(rows[2]["id"], "pkg_3hari_12gb")
        self.assertIn("22.000", rows[2]["description"])

        self.assertEqual(rows[3]["id"], "pkg_7hari_25gb")
        self.assertIn("40.000", rows[3]["description"])

        self.assertEqual(rows[4]["id"], "pkg_14hari_50gb")
        self.assertIn("65.000", rows[4]["description"])

        self.assertEqual(rows[5]["id"], "pkg_30hari_80gb")
        self.assertIn("100.000", rows[5]["description"])

        self.assertEqual(rows[6]["id"], "pkg_30hari_140gb_2hp")
        self.assertIn("150.000", rows[6]["description"])

        self.assertEqual(rows[7]["id"], "pkg_30hari_190gb_3hp")
        self.assertIn("200.000", rows[7]["description"])

        wire = validate_wire(interactive)
        self.assertIsInstance(wire, dict)

    # -------------------------------------------------------------------------
    # 3. PACKAGE DETAIL REPLY BUTTONS PAYLOAD
    # -------------------------------------------------------------------------
    def test_03_package_detail_reply_buttons_payload(self):
        pkg = next(p for p in PACKAGES if p.code == "1HARI_5GB")
        interactive = self.router.get_detail_interactive(pkg)
        self.assertEqual(interactive["type"], "button")
        self.assertIn("Rincian Paket", interactive["body"]["text"])
        self.assertIn("5 GB", interactive["body"]["text"])
        self.assertIn("Rp11.000", interactive["body"]["text"])

        buttons = interactive["action"]["buttons"]
        self.assertEqual(len(buttons), 3)

        btn_map = {b["reply"]["id"]: b["reply"]["title"] for b in buttons}
        self.assertEqual(btn_map.get("btn_buy_now"), "Beli Sekarang")
        self.assertEqual(btn_map.get("btn_other_pkg"), "Pilih Paket Lain")
        self.assertEqual(btn_map.get("btn_main_menu"), "Menu Utama")

        wire = validate_wire(interactive)
        self.assertIsInstance(wire, dict)

    # -------------------------------------------------------------------------
    # 4. ORDER CONFIRMATION REPLY BUTTONS PAYLOAD
    # -------------------------------------------------------------------------
    def test_04_purchase_confirmation_reply_buttons_payload(self):
        self.router.last_selected_pkg = next(p for p in PACKAGES if p.code == "1HARI_5GB")
        interactive = self.router.get_buy_simulation_interactive()
        self.assertEqual(interactive["type"], "button")
        self.assertIn("Konfirmasi Pesanan", interactive["body"]["text"])
        self.assertIn("DOKU Sandbox", interactive["body"]["text"])

        buttons = interactive["action"]["buttons"]
        self.assertEqual(len(buttons), 3)

        btn_map = {b["reply"]["id"]: b["reply"]["title"] for b in buttons}
        self.assertEqual(btn_map.get("btn_confirm_pay"), "Konfirmasi")
        self.assertEqual(btn_map.get("btn_change_pkg"), "Ubah Paket")
        self.assertEqual(btn_map.get("btn_cancel"), "Batalkan")

        wire = validate_wire(interactive)
        self.assertIsInstance(wire, dict)

    # -------------------------------------------------------------------------
    # 5. WHATSAPP CHARACTER LENGTH LIMITS AUDIT
    # -------------------------------------------------------------------------
    def test_05_whatsapp_character_length_limits(self):
        # 1. Main Menu limits
        menu = self.router.get_menu_interactive()
        self.assertLessEqual(len(menu["header"]["text"]), 60)
        self.assertLessEqual(len(menu["body"]["text"]), 1024)
        self.assertLessEqual(len(menu["action"]["button"]), 20)
        for row in menu["action"]["sections"][0]["rows"]:
            self.assertLessEqual(len(row["id"]), 200)
            self.assertLessEqual(len(row["title"]), 24, f"Row title too long: {row['title']}")
            if row.get("description"):
                self.assertLessEqual(len(row["description"]), 72, f"Row description too long: {row['description']}")

        # 2. Package Catalog limits
        catalog = self.router.get_packages_interactive()
        self.assertLessEqual(len(catalog["header"]["text"]), 60)
        self.assertLessEqual(len(catalog["body"]["text"]), 1024)
        self.assertLessEqual(len(catalog["action"]["button"]), 20)
        for row in catalog["action"]["sections"][0]["rows"]:
            self.assertLessEqual(len(row["id"]), 200)
            self.assertLessEqual(len(row["title"]), 24, f"Package title too long: {row['title']}")
            if row.get("description"):
                self.assertLessEqual(len(row["description"]), 72, f"Package description too long: {row['description']}")

        # 3. Reply Buttons limits across all packages
        for pkg in PACKAGES:
            detail = self.router.get_detail_interactive(pkg)
            self.assertLessEqual(len(detail["body"]["text"]), 1024)
            self.assertLessEqual(len(detail["action"]["buttons"]), 3)
            for btn in detail["action"]["buttons"]:
                self.assertLessEqual(len(btn["reply"]["id"]), 256)
                self.assertLessEqual(len(btn["reply"]["title"]), 20, f"Button title too long: {btn['reply']['title']}")

        # 4. Confirmation buttons limits
        confirm = self.router.get_buy_simulation_interactive()
        self.assertLessEqual(len(confirm["body"]["text"]), 1024)
        self.assertLessEqual(len(confirm["action"]["buttons"]), 3)
        for btn in confirm["action"]["buttons"]:
            self.assertLessEqual(len(btn["reply"]["id"]), 256)
            self.assertLessEqual(len(btn["reply"]["title"]), 20)

    # -------------------------------------------------------------------------
    # 6. INBOUND LIST REPLY PARSING
    # -------------------------------------------------------------------------
    def test_06_inbound_list_reply_parsing(self):
        envelope = self._make_inbound_envelope(
            msg_id="LIST_REPLY_BUY_001",
            kind="interactive",
            interactive_data={
                "type": "list_reply",
                "list_reply": {
                    "id": "menu_buy",
                    "title": "Beli Voucher WiFi",
                    "description": "Katalog 8 paket internet hemat",
                },
            },
        )
        body = json.dumps(envelope).encode("utf-8")
        resp = self.client.post(
            "/webhooks/api-co-id/native",
            content=body,
            headers={"X-Webhook-Signature": self._sign(body)},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["reply_phase"], "PACKAGES_REPLY")
        self.assertEqual(data["interactive_type"], "list")
        self.assertEqual(data["outbound_status"], "MOCK_DISPATCHED")

    # -------------------------------------------------------------------------
    # 7. INBOUND BUTTON REPLY PARSING
    # -------------------------------------------------------------------------
    def test_07_inbound_button_reply_parsing(self):
        # First put user in PACKAGE_DETAIL by selecting pkg_1hari_5gb
        envelope_pkg = self._make_inbound_envelope(
            msg_id="LIST_REPLY_PKG_002",
            kind="interactive",
            interactive_data={
                "type": "list_reply",
                "list_reply": {
                    "id": "pkg_1hari_5gb",
                    "title": "5 GB / 1 Hari",
                },
            },
        )
        body1 = json.dumps(envelope_pkg).encode("utf-8")
        resp1 = self.client.post("/webhooks/api-co-id/native", content=body1, headers={"X-Webhook-Signature": self._sign(body1)})
        self.assertEqual(resp1.json()["reply_phase"], "DETAIL_REPLY")

        # Now send button reply: "btn_buy_now"
        envelope_btn = self._make_inbound_envelope(
            msg_id="BTN_REPLY_BUY_003",
            kind="interactive",
            interactive_data={
                "type": "button_reply",
                "button_reply": {
                    "id": "btn_buy_now",
                    "title": "Beli Sekarang",
                },
            },
        )
        body2 = json.dumps(envelope_btn).encode("utf-8")
        resp2 = self.client.post("/webhooks/api-co-id/native", content=body2, headers={"X-Webhook-Signature": self._sign(body2)})
        self.assertEqual(resp2.status_code, 200)
        data2 = resp2.json()
        self.assertEqual(data2["status"], "ok")
        self.assertEqual(data2["reply_phase"], "BUY_SIMULATION_REPLY")
        self.assertEqual(data2["interactive_type"], "button")

    # -------------------------------------------------------------------------
    # 8. FSM TRANSITIONS AND COMPLETE INTERACTIVE JOURNEY
    # -------------------------------------------------------------------------
    def test_08_fsm_complete_journey_transitions(self):
        r = CustomerSessionRouter(recipient=self.test_recipient, settings=self.settings)

        # 1. Halo -> Main Menu List
        txt, phase, state = r.process("Halo")
        self.assertEqual(phase, "MENU_REPLY")
        self.assertEqual(state, "MENU")
        self.assertEqual(r.get_current_interactive()["type"], "list")

        # 2. Tap menu_buy -> Packages List
        txt, phase, state = r.process("", selected_id="menu_buy")
        self.assertEqual(phase, "PACKAGES_REPLY")
        self.assertEqual(state, "CATALOG")
        self.assertEqual(r.get_current_interactive()["type"], "list")

        # 3. Tap pkg_1hari_5gb -> Package Detail Buttons
        txt, phase, state = r.process("", selected_id="pkg_1hari_5gb")
        self.assertEqual(phase, "DETAIL_REPLY")
        self.assertEqual(state, "PACKAGE_DETAIL")
        self.assertEqual(r.get_current_interactive()["type"], "button")

        # 4. Tap btn_buy_now -> Order Confirmation Buttons
        txt, phase, state = r.process("", selected_id="btn_buy_now")
        self.assertEqual(phase, "BUY_SIMULATION_REPLY")
        self.assertEqual(state, "PURCHASE")
        self.assertEqual(r.get_current_interactive()["type"], "button")

        # 5. Tap btn_confirm_pay -> Waiting Payment with DOKU Checkout / QRIS
        txt, phase, state = r.process("", selected_id="btn_confirm_pay")
        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertEqual(r.get_current_interactive()["type"], "button")

        # Simulate authoritative payment confirmation
        from app.domain.order_snapshot import OrderStatus, PaymentStatus, VoucherSnapshot
        paid_order = r.current_order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        r.store.save_order(paid_order)
        voucher = VoucherSnapshot.from_order(paid_order)
        r.store.save_voucher(voucher, r.recipient, r.current_order.order_id)

        # Tap btn_check_payment -> Payment Confirmed & Voucher Issued
        txt, phase, state = r.process("", selected_id="btn_check_payment")
        self.assertEqual(phase, "PAYMENT_CONFIRMED_REPLY")
        self.assertIn(state, ("PAYMENT_CONFIRMED", "PAYMENT_MOCK"))
        self.assertEqual(r.get_current_interactive()["type"], "button")

        # 6. Tap btn_quota -> Quota Monitor Buttons
        txt, phase, state = r.process("", selected_id="btn_quota")
        self.assertEqual(phase, "QUOTA_REPLY")
        self.assertEqual(state, "QUOTA")
        self.assertEqual(r.get_current_interactive()["type"], "button")

        # 7. Tap btn_main_menu -> Main Menu List
        txt, phase, state = r.process("", selected_id="btn_main_menu")
        self.assertEqual(phase, "MENU_REPLY")
        self.assertEqual(state, "MENU")
        self.assertEqual(r.get_current_interactive()["type"], "list")

    # -------------------------------------------------------------------------
    # 9. STALE CLICKS & SESSION RECOVERY
    # -------------------------------------------------------------------------
    def test_09_stale_clicks_and_session_recovery(self):
        r = CustomerSessionRouter(recipient=self.test_recipient, settings=self.settings)
        self.assertEqual(r.state, "MENU")

        # Customer in MENU state clicks stale "btn_confirm_pay"
        txt, phase, state = r.process("", selected_id="btn_confirm_pay")
        self.assertEqual(state, "MENU")
        self.assertEqual(phase, "MENU_REPLY")
        self.assertEqual(r.get_current_interactive()["type"], "list")

        # Customer sends invalid random selection ID
        txt, phase, state = r.process("random text", selected_id="non_existent_id_999")
        self.assertEqual(phase, "FALLBACK_REPLY")
        self.assertEqual(r.get_current_interactive()["type"], "button")

    # -------------------------------------------------------------------------
    # 10. PROVIDER HTTP ERROR TRIGGERS TEXT FALLBACK
    # -------------------------------------------------------------------------
    def test_10_provider_http_error_triggers_text_fallback(self):
        # Configure PILOT settings to test real outbound branching with mocked httpx
        pilot_settings = Settings(
            environment="test",
            database_url=None,
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_mode="PILOT",
            api_co_id_native_enabled=False,
            api_co_id_sender_e164=SecretStr(self.sender),
            api_co_id_test_recipient=SecretStr(self.test_recipient),
            api_co_id_phone_number_id=self.phone_id,
            api_co_id_api_key=SecretStr("mock_api_key_test_12345"),
        )
        app = create_app(pilot_settings)
        client = TestClient(app)

        envelope = self._make_inbound_envelope(
            msg_id="FALLBACK_TEST_001",
            kind="text",
            text_body="Halo",
        )
        body = json.dumps(envelope).encode("utf-8")

        # Mock httpx.Client to simulate interactive failing with 400, then fallback text succeeding with 200
        mock_interactive_resp = MagicMock()
        mock_interactive_resp.status_code = 400
        mock_interactive_resp.text = '{"error": "Interactive unsupported"}'
        mock_interactive_resp.json.return_value = {"success": False}

        mock_fallback_resp = MagicMock()
        mock_fallback_resp.status_code = 200
        mock_fallback_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_fb_999"}}

        call_records = []
        original_post = httpx.Client.post

        def mock_post(client_self, url, *args, **kwargs):
            if "api.co.id" in str(url):
                payload = kwargs.get("json", {})
                call_records.append(payload)
                if payload.get("message_type") == "interactive":
                    return mock_interactive_resp
                return mock_fallback_resp
            return original_post(client_self, url, *args, **kwargs)

        with patch.object(httpx.Client, "post", new=mock_post):
            resp = client.post(
                "/webhooks/api-co-id/native",
                content=body,
                headers={"X-Webhook-Signature": self._sign(body)},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["outbound_status"], "SENT_TEXT_FALLBACK")

            # Verify that two attempts were made: first interactive, second text fallback
            self.assertEqual(len(call_records), 2)
            self.assertEqual(call_records[0]["message_type"], "interactive")
            self.assertEqual(call_records[1]["message_type"], "text")
            self.assertIn("Menu Utama Layanan WiFi", call_records[1]["content"])

    # -------------------------------------------------------------------------
    # 11. SINGLE OUTBOUND (NO DOUBLE REPLY) WHEN INTERACTIVE SUCCEEDS
    # -------------------------------------------------------------------------
    def test_11_single_outbound_no_double_reply(self):
        pilot_settings = Settings(
            environment="test",
            database_url=None,
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_mode="PILOT",
            api_co_id_native_enabled=False,
            api_co_id_sender_e164=SecretStr(self.sender),
            api_co_id_test_recipient=SecretStr(self.test_recipient),
            api_co_id_phone_number_id=self.phone_id,
            api_co_id_api_key=SecretStr("mock_api_key_test_12345"),
        )
        app = create_app(pilot_settings)
        client = TestClient(app)

        envelope = self._make_inbound_envelope(
            msg_id="SINGLE_OUTBOUND_001",
            kind="text",
            text_body="Halo",
        )
        body = json.dumps(envelope).encode("utf-8")

        mock_success_resp = MagicMock()
        mock_success_resp.status_code = 200
        mock_success_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_interactive_ok"}}

        call_records = []
        original_post = httpx.Client.post

        def mock_post(client_self, url, *args, **kwargs):
            if "api.co.id" in str(url):
                payload = kwargs.get("json", {})
                call_records.append(payload)
                return mock_success_resp
            return original_post(client_self, url, *args, **kwargs)

        with patch.object(httpx.Client, "post", new=mock_post):
            resp = client.post(
                "/webhooks/api-co-id/native",
                content=body,
                headers={"X-Webhook-Signature": self._sign(body)},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["outbound_status"], "SENT_INTERACTIVE")

            # Verify EXACTLY ONE outbound request was sent (NO redundant text message)
            self.assertEqual(len(call_records), 1)
            self.assertEqual(call_records[0]["message_type"], "interactive")

    # -------------------------------------------------------------------------
    # 12. TEXT FALLBACK COMPATIBILITY FOR NON-INTERACTIVE CLIENTS
    # -------------------------------------------------------------------------
    def test_12_text_fallback_compatibility(self):
        r = CustomerSessionRouter(recipient=self.test_recipient, settings=self.settings)
        txt, phase, state = r.process("Halo")
        self.assertIn("Menu Utama Layanan WiFi", txt)
        self.assertIn("Beli Voucher WiFi", txt)
        self.assertIn("Cek Kuota", txt)

        # Non-interactive client sending "1"
        txt_cat, phase_cat, state_cat = r.process("1")
        self.assertEqual(state_cat, "CATALOG")
        self.assertIn("Katalog 8 Paket Internet", txt_cat)
        self.assertIn("1HARI_5GB", txt_cat)

    # -------------------------------------------------------------------------
    # 13. BUTTON NAVIGATION: CANCEL, CHANGE PKG, BACK & BREADCRUMBS
    # -------------------------------------------------------------------------
    def test_13_button_navigation_cancel_change_pkg_back(self):
        r = CustomerSessionRouter(recipient=self.test_recipient, settings=self.settings)

        # 1. Start at Catalog and select 2 GB package
        r.process("", selected_id="pkg_8jam_2gb")
        self.assertEqual(r.state, "PACKAGE_DETAIL")

        # 2. Tap btn_other_pkg -> returns to CATALOG with 8 packages
        txt, phase, state = r.process("", selected_id="btn_other_pkg")
        self.assertEqual(state, "CATALOG")
        self.assertEqual(phase, "PACKAGES_REPLY")
        self.assertEqual(r.get_current_interactive()["type"], "list")
        rows = r.get_current_interactive()["action"]["sections"][0]["rows"]
        self.assertEqual(len(rows), 8)

        # 3. Select package again, then tap btn_buy_now -> PURCHASE
        r.process("", selected_id="pkg_8jam_2gb")
        txt, phase, state = r.process("", selected_id="btn_buy_now")
        self.assertEqual(state, "PURCHASE")
        self.assertEqual(phase, "BUY_SIMULATION_REPLY")

        # 4. In PURCHASE, tap btn_change_pkg -> returns to CATALOG
        txt, phase, state = r.process("", selected_id="btn_change_pkg")
        self.assertEqual(state, "CATALOG")
        self.assertEqual(phase, "PACKAGES_REPLY")

        # 5. Go to PURCHASE again, then tap btn_cancel -> returns to MENU (8 services)
        r.process("", selected_id="pkg_8jam_2gb")
        r.process("", selected_id="btn_buy_now")
        txt, phase, state = r.process("", selected_id="btn_cancel")
        self.assertEqual(state, "MENU")
        self.assertEqual(phase, "MENU_REPLY")
        menu_rows = r.get_current_interactive()["action"]["sections"][0]["rows"]
        self.assertEqual(len(menu_rows), 8)

        # 6. Test Back button breadcrumb: PURCHASE -> PACKAGE_DETAIL -> CATALOG -> MENU
        r.process("", selected_id="pkg_8jam_2gb")
        r.process("", selected_id="btn_buy_now")
        self.assertEqual(r.state, "PURCHASE")

        txt, phase, state = r.process("", selected_id="btn_back")
        self.assertEqual(state, "PACKAGE_DETAIL")
        self.assertEqual(phase, "DETAIL_REPLY")

        txt, phase, state = r.process("", selected_id="btn_back")
        self.assertEqual(state, "CATALOG")
        self.assertEqual(phase, "PACKAGES_REPLY")

        txt, phase, state = r.process("", selected_id="btn_back")
        self.assertEqual(state, "MENU")
        self.assertEqual(phase, "MENU_REPLY")

    # -------------------------------------------------------------------------
    # 14. ORDER CONFIRMATION DOES NOT ISSUE VOUCHER UNTIL EXPLICIT CONFIRM
    # -------------------------------------------------------------------------
    def test_14_order_confirmation_does_not_issue_voucher_until_confirm(self):
        r = CustomerSessionRouter(recipient=self.test_recipient, settings=self.settings)
        self.assertIsNone(r.active_demo_voucher)

        # In PACKAGE_DETAIL, tap Beli Sekarang
        r.process("", selected_id="pkg_1hari_5gb")
        txt, phase, state = r.process("", selected_id="btn_buy_now")
        self.assertEqual(state, "PURCHASE")
        self.assertEqual(phase, "BUY_SIMULATION_REPLY")

        # MUST NOT issue voucher yet
        self.assertIsNone(r.active_demo_voucher)
        interactive = r.get_current_interactive()
        btn_ids = [b["reply"]["id"] for b in interactive["action"]["buttons"]]
        self.assertEqual(btn_ids, ["btn_confirm_pay", "btn_change_pkg", "btn_cancel"])

        # Tapping Konfirmasi sets WAITING_PAYMENT and STILL MUST NOT issue voucher
        txt_pay, phase_pay, state_pay = r.process("", selected_id="btn_confirm_pay")
        self.assertEqual(state_pay, "WAITING_PAYMENT")
        self.assertEqual(phase_pay, "WAITING_PAYMENT_REPLY")
        self.assertIsNone(r.active_demo_voucher)

        # Authoritative payment confirmation in store
        from app.domain.order_snapshot import OrderStatus, PaymentStatus, VoucherSnapshot
        paid_order = r.current_order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        r.store.save_order(paid_order)
        voucher = VoucherSnapshot.from_order(paid_order)
        r.store.save_voucher(voucher, r.recipient, r.current_order.order_id)

        # Checking payment fulfills voucher
        txt_check, phase_check, state_check = r.process("", selected_id="btn_check_payment")
        self.assertIn(state_check, ("PAYMENT_CONFIRMED", "PAYMENT_MOCK"))
        self.assertEqual(phase_check, "PAYMENT_CONFIRMED_REPLY")
        self.assertIsNotNone(r.active_demo_voucher)
        self.assertTrue(r.active_demo_voucher["code"].startswith("VC-"))

        # Verify demo voucher view includes 3 buttons: Cek Kuota, Beli Lagi, Menu Utama
        pay_interactive = r.get_current_interactive()
        pay_btns = [b["reply"]["id"] for b in pay_interactive["action"]["buttons"]]
        self.assertEqual(pay_btns, ["btn_quota", "btn_buy_more", "btn_main_menu"])

    # -------------------------------------------------------------------------
    # 15. PILOT BUDGET EXHAUSTION BEHAVIOR
    # -------------------------------------------------------------------------
    def test_15_pilot_budget_exhaustion_behavior(self):
        # Configure PILOT settings with budget = 2
        pilot_settings = Settings(
            environment="test",
            database_url=None,
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_mode="PILOT",
            api_co_id_native_enabled=False,
            api_co_id_sender_e164=SecretStr(self.sender),
            api_co_id_test_recipient=SecretStr(self.test_recipient),
            api_co_id_phone_number_id=self.phone_id,
            api_co_id_api_key=SecretStr("mock_api_key_test_12345"),
            api_co_id_pilot_max_replies=2,
            api_co_id_outbound_limit_mode="LIMITED_PILOT",
        )
        app = create_app(pilot_settings)
        client = TestClient(app)

        mock_success_resp = MagicMock()
        mock_success_resp.status_code = 200
        mock_success_resp.json.return_value = {"success": True, "data": {"message_id": "outbound_msg_id"}}

        call_records = []
        original_post = httpx.Client.post

        def mock_post(client_self, url, *args, **kwargs):
            if "api.co.id" in str(url):
                payload = kwargs.get("json", {})
                call_records.append(payload)
                return mock_success_resp
            return original_post(client_self, url, *args, **kwargs)

        with patch.object(httpx.Client, "post", new=mock_post):
            # Send message 1 -> SENT
            env1 = self._make_inbound_envelope("BUDGET_TEST_001", "text", "Halo")
            b1 = json.dumps(env1).encode("utf-8")
            resp1 = client.post("/webhooks/api-co-id/native", content=b1, headers={"X-Webhook-Signature": self._sign(b1)})
            self.assertEqual(resp1.status_code, 200)

            # Send message 2 -> SENT
            env2 = self._make_inbound_envelope("BUDGET_TEST_002", "interactive", interactive_data={
                "type": "list_reply",
                "list_reply": {"id": "menu_buy", "title": "Beli Voucher WiFi"},
            })
            b2 = json.dumps(env2).encode("utf-8")
            resp2 = client.post("/webhooks/api-co-id/native", content=b2, headers={"X-Webhook-Signature": self._sign(b2)})
            self.assertEqual(resp2.status_code, 200)

            # Send message 3 (budget was 2, now exhausted) -> BUDGET_EXHAUSTED
            env3 = self._make_inbound_envelope("BUDGET_TEST_003", "interactive", interactive_data={
                "type": "list_reply",
                "list_reply": {"id": "pkg_8jam_2gb", "title": "2 GB / 8 Jam"},
            })
            b3 = json.dumps(env3).encode("utf-8")
            resp3 = client.post("/webhooks/api-co-id/native", content=b3, headers={"X-Webhook-Signature": self._sign(b3)})
            self.assertEqual(resp3.status_code, 200)
            data3 = resp3.json()
            self.assertEqual(data3["status"], "ok")
            self.assertEqual(data3["outbound_status"], "BUDGET_EXHAUSTED")
            self.assertEqual(data3["reply_phase"], "DETAIL_REPLY")


if __name__ == "__main__":
    unittest.main()
