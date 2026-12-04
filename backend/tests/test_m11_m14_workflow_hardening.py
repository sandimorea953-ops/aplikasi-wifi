"""Comprehensive M11-M14 Workflow Hardening & End-to-End Acceptance Tests.

Verifies every hardening guarantee implemented for BiConnect M11-M14:
- M11: WhatsApp native interactive (Meta & API.CO.ID), STOP_SALE & mock_only gating,
       order draft cancellation on switch/cancel, /stok phone fix, idle UNBIND timer,
       real bound MAC rendering (no fake placeholder MAC), phone masking, admin redaction,
       and multi-unbind ticket collision safety.
- M12: DOKU Checkout enable flag, fractional nominal & non-IDR rejection (409),
       terminal order state callback rejection (409), SNAP VA latest lookup,
       reconciliation httpx network error resilience, and zero-double-WhatsApp delivery.
- M13: Production inventory-only boundary, stale reservation TTL reaper, and renewal
       queue deferred activation with fresh WIB expiry calculation.
- M14: Concurrent fulfillment race (strictly 1 voucher & 1 outbox item), outbox retry
       backoff + stale SENDING crash recovery, and fixed /admin/ops-health-panel SQL queries.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore, UnbindTicketStatus
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.integrations.doku.checkout import checkout_signature
from app.integrations.doku.checkout_adapter import CheckoutPaymentAdapter
from app.main import create_app
from app.services.customer_router import CustomerSessionRouter
from app.services.doku_reconciliation import DokuReconciliationService
from app.services.outbox_worker import BiConnectOutboxWorker, format_outbox_message
from app.services.voucher_fulfillment import VoucherFulfillmentService
from app.api.doku_webhook import process_checkout_notification, process_snap_va_notification
from app.api.meta_webhook import process_meta_webhook, _active_sessions as _meta_sessions, _processed_wamids as _meta_wamids
from app.api.api_co_id_webhook import reset_webhook_state


class M11ToM14WorkflowHardeningTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "hardening_vault.sqlite"
        self.store = CustomerDataStore(self.db_path)
        self.phone = "62895618314660"
        self.client_id = "BRN-TEST-M11-M14"
        self.secret_key = "super_secret_doku_checkout_key_for_tests_2026"
        self.webhook_secret = "webhook_secret_m11_m14_32chars_minimum_ok"
        self.meta_secret = "meta_secret_m11_m14_32chars_minimum_ok"
        reset_webhook_state()
        _meta_sessions.clear()
        _meta_wamids.clear()

    def tearDown(self):
        reset_webhook_state()
        _meta_sessions.clear()
        _meta_wamids.clear()
        self.temp_dir.cleanup()

    def _checkout_headers(self, body: bytes, target: str) -> dict[str, str]:
        req_id = f"REQ-{datetime.now(timezone.utc).strftime('%H%M%S%f')}"
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sig = checkout_signature(self.client_id, req_id, ts, target, body, SecretStr(self.secret_key))
        return {
            "Client-Id": self.client_id,
            "Request-Id": req_id,
            "Request-Timestamp": ts,
            "Signature": sig,
            "Content-Type": "application/json",
        }

    # -------------------------------------------------------------------------
    # M11 TESTS
    # -------------------------------------------------------------------------
    def test_m11_stok_command_and_real_devices_rendering_no_fake_placeholders(self):
        router = CustomerSessionRouter(recipient=self.phone, store=self.store)
        reply_stok, phase_stok, _ = router.process(text="/stok")
        self.assertEqual(phase_stok, "ADMIN_STOCK_REPLY")
        self.assertTrue(len(reply_stok) > 0)

        # Without voucher: no fake VC-DEMO-01 and no fake MAC 00:1A:***:3C:EF
        reply_empty, _, _ = router.process(text="kelola perangkat", selected_id="menu_devices")
        self.assertNotIn("VC-DEMO-01", reply_empty)
        self.assertNotIn("00:1A:***:3C:EF", reply_empty)
        inter_empty = router.get_current_interactive()
        self.assertNotIn("00:1A:***:3C:EF", inter_empty["body"]["text"])

        # With real voucher & MAC: renders actual masked MAC
        now = datetime.now(timezone.utc)
        voucher = VoucherSnapshot(
            code="VC-REAL-M11",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5120 * 1024 * 1024,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso=(now + timedelta(days=1)).isoformat(),
            quota_remaining_mb=4096,
            bound_devices=["AA:BB:CC:11:22:33"],
            status="ACTIVE",
            created_at=now,
        )
        self.store.save_voucher(voucher, self.phone, "ORD-M11-DEV")
        reply_bound, _, _ = router.process(selected_id="dev_view")
        self.assertIn("VC-REAL-M11", reply_bound)
        self.assertIn("AA:BB:***:22:33", reply_bound)
        self.assertNotIn("00:1A:***:3C:EF", reply_bound)

    def test_m11_draft_cancelled_on_switch_or_cancel_and_mock_only_and_stop_sale_zero_drafts(self):
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            settings=Settings(_env_file=None, environment="test", stop_sale_enabled=False),
        )
        router.process(selected_id="pkg_8jam_2gb")
        first_oid = router.current_order.order_id
        self.assertEqual(self.store.get_order(first_oid).order_status, OrderStatus.DRAFT)

        # Switch package -> first DRAFT order cancelled cleanly in DB
        router.process(selected_id="pkg_1hari_5gb")
        second_oid = router.current_order.order_id
        self.assertNotEqual(first_oid, second_oid)
        self.assertEqual(self.store.get_order(first_oid).order_status, OrderStatus.CANCELLED)

        # Explicit cancel -> second order also marked CANCELLED in DB
        router.process(selected_id="btn_cancel")
        self.assertIsNone(router.current_order)
        self.assertEqual(self.store.get_order(second_oid).order_status, OrderStatus.CANCELLED)

        # STOP_SALE leaves ZERO DRAFT rows in DB even via webhook controller
        stop_settings = Settings(
            _env_file=None,
            environment="production",
            stop_sale_enabled=True,
            api_co_id_mode="MOCK",
            api_co_id_webhook_secret=SecretStr(self.webhook_secret),
            admin_enabled=True,
            admin_username="ops",
            admin_password_hash=SecretStr(hash_admin_password("StrongPass123!")),
            voucher_encryption_key=SecretStr("prod_enc_key_strong_value_32chars_ok"),
            api_co_id_native_enabled=False,
            doku_checkout_enabled=False,
        )
        isolated_db = Path(self.temp_dir.name) / "stop_sale_zero.sqlite"
        stop_store = CustomerDataStore(isolated_db)
        with patch("app.domain.customer_store.get_customer_store", return_value=stop_store), \
             patch("app.services.customer_router.get_customer_store", return_value=stop_store):
            app = create_app(stop_settings)
            client = TestClient(app)
            for idx, (text, sel) in enumerate([("5gb", "pkg_1hari_5gb"), ("Beli", "btn_buy_now")]):
                payload = {
                    "event": "message.received",
                    "data": {
                        "message_id": f"msg_stop_{idx}",
                        "customer_phone": self.phone,
                        "channel": "whatsapp",
                        "direction": "inbound",
                        "message_type": "interactive",
                        "interactive": {"type": "button_reply", "button_reply": {"id": sel, "title": text}},
                    },
                }
                raw = json.dumps(payload).encode("utf-8")
                sig = hmac.new(self.webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
                resp = client.post("/webhooks/api-co-id/native", content=raw, headers={"X-Webhook-Signature": sig})
                self.assertEqual(resp.status_code, 200)
                if idx == 1:
                    self.assertEqual(resp.json()["reply_phase"], "STOP_SALE_BLOCKED")
        self.assertIsNone(stop_store.get_latest_order_for_customer(self.phone))

        # mock_only packages blocked in production when stop_sale=False
        prod_settings = stop_settings.model_copy(update={"stop_sale_enabled": False})
        prod_router = CustomerSessionRouter(recipient=self.phone, store=stop_store, settings=prod_settings)
        reply_mock, phase_mock, _ = prod_router.process(selected_id="pkg_30hari_140gb_2hp")
        self.assertEqual(phase_mock, "PACKAGE_UNAVAILABLE_MOCK_ONLY")
        self.assertIsNone(stop_store.get_latest_order_for_customer(self.phone))

    def test_m11_unbind_timer_refresh_and_same_day_ticket_and_admin_redaction(self):
        # 1. Idle 1000s in MENU then click UNBIND -> timer refreshes on entry, does NOT immediately expire
        router = CustomerSessionRouter(recipient=self.phone, store=self.store)
        now = datetime.now(timezone.utc)
        voucher = VoucherSnapshot(
            code="VC-UNB-MULTI",
            package_code="1HARI_5GB",
            quota_mb=5120,
            quota_bytes=5120 * 1024 * 1024,
            duration_minutes=1440,
            duration_seconds=86400,
            max_devices=1,
            expires_at_iso=(now + timedelta(days=1)).isoformat(),
            quota_remaining_mb=4096,
            bound_devices=["11:22:33:44:55:66"],
            status="ACTIVE",
            created_at=now,
        )
        self.store.save_voucher(voucher, self.phone, "ORD-UNB-1")
        router.last_activity_time = 1000.0
        with patch("time.time", return_value=2000.0):
            router.process(selected_id="dev_unbind")
            reply, phase, state = router.process(text="VC-UNB-MULTI")
        self.assertEqual(state, "UNBIND_CONFIRM")
        self.assertEqual(phase, "UNBIND_CONFIRM_REPLY")

        # 2. Same-day second unbind ticket after closing the first succeeds without IntegrityError
        req1 = self.store.create_unbind_request(
            customer_phone=self.phone,
            voucher_code="VC-UNB-MULTI",
            mac_address="11:22:33:44:55:66",
            action_token="TOK111",
        )
        # Idempotent while open
        req1_dup = self.store.create_unbind_request(
            customer_phone=self.phone,
            voucher_code="VC-UNB-MULTI",
            mac_address="11:22:33:44:55:66",
            action_token="TOK222",
        )
        self.assertEqual(req1, req1_dup)
        self.store.operator_reject_unbind(req1, operator_id="OP1", reason="Closed for re-test")
        req2 = self.store.create_unbind_request(
            customer_phone=self.phone,
            voucher_code="VC-UNB-MULTI",
            mac_address="11:22:33:44:55:66",
            action_token="SECRET_TOKEN_XYZ",
        )
        self.assertNotEqual(req1, req2)

        # 3. Admin unbind-tickets endpoints redact action_token and mask customer_phone
        pwd = "StrongOpsAdminPassword2026!"
        settings = Settings(
            _env_file=None,
            environment="test",
            admin_enabled=True,
            admin_username="ops_admin",
            admin_password_hash=SecretStr(hash_admin_password(pwd)),
        )
        app = create_app(settings)
        client = TestClient(app)
        with patch("app.domain.customer_store.get_customer_store", return_value=self.store):
            res_list = client.get("/admin/unbind-tickets", auth=("ops_admin", pwd))
            res_det = client.get(f"/admin/unbind-tickets/{req2}", auth=("ops_admin", pwd))
        self.assertEqual(res_list.status_code, 200)
        self.assertEqual(res_det.status_code, 200)
        self.assertNotIn("SECRET_TOKEN_XYZ", res_list.text)
        self.assertNotIn("SECRET_TOKEN_XYZ", res_det.text)
        self.assertNotIn(self.phone, res_list.text)
        self.assertNotIn(self.phone, res_det.text)
        self.assertEqual(res_det.json()["action_token"], "***REDACTED***")

    def test_m11_meta_webhook_native_interactive_and_text_fallback(self):
        dispatched = []
        fail_next_interactive = {"fail": False}

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            dispatched.append(body)
            if fail_next_interactive["fail"] and body.get("type") == "interactive":
                return httpx.Response(400, json={"error": {"code": 131009, "message": "Interactive rejected"}})
            return httpx.Response(200, json={"messages": [{"id": f"wamid.OUT.{len(dispatched)}"}]})

        settings = Settings(
            _env_file=None,
            environment="test",
            meta_provider_mode="PILOT",
            meta_interactive_enabled=True,
            meta_app_secret=SecretStr(self.meta_secret),
            meta_verify_token=SecretStr("verify-tok-test"),
            meta_phone_number_id="109283746",
            meta_access_token=SecretStr("EAAG_test_token_value"),
        )

        def send_msg(text_body: str, wamid: str):
            payload = {
                "object": "whatsapp_business_account",
                "entry": [{"changes": [{"field": "messages", "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {"phone_number_id": "109283746"},
                    "messages": [{"from": self.phone, "id": wamid, "timestamp": "1730560000", "type": "text", "text": {"body": text_body}}],
                }}]}],
            }
            raw = json.dumps(payload).encode("utf-8")
            sig = "sha256=" + hmac.new(self.meta_secret.encode(), raw, hashlib.sha256).hexdigest()
            return process_meta_webhook(raw_body=raw, x_hub_signature_256=sig, settings=settings, transport=httpx.MockTransport(handler))

        # 1. Native list dispatched for MENU
        res1 = send_msg("Halo", "wamid.META.1")
        self.assertEqual(res1["replies_dispatched"], 1)
        self.assertEqual(dispatched[-1]["type"], "interactive")
        self.assertEqual(dispatched[-1]["interactive"]["type"], "list")

        # 2. If Meta interactive fails (400), graceful text fallback dispatches automatically
        fail_next_interactive["fail"] = True
        res2 = send_msg("1", "wamid.META.2")
        self.assertEqual(res2["replies_dispatched"], 1)
        self.assertEqual(dispatched[-2]["type"], "interactive")
        self.assertEqual(dispatched[-1]["type"], "text")

    # -------------------------------------------------------------------------
    # M12 TESTS
    # -------------------------------------------------------------------------
    def test_m12_checkout_flag_decimal_currency_terminal_guards_and_reconcile_dedup(self):
        # 1. CheckoutPaymentAdapter honors doku_checkout_enabled=False
        disabled_cfg = Settings(_env_file=None, environment="test", doku_checkout_enabled=False)
        adapter = CheckoutPaymentAdapter(disabled_cfg)
        self.assertFalse(adapter.is_enabled())
        pkg = get_package_by_code("1HARI_5GB")
        order_disabled = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-DIS-01")
        res_dis = adapter.create_payment(order_disabled, self.phone)
        self.assertFalse(res_dis.success)

        settings = Settings(
            _env_file=None,
            environment="test",
            doku_mode="sandbox",
            doku_checkout_enabled=True,
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=SecretStr(self.secret_key),
            doku_snap_client_id=SecretStr(self.client_id),
            doku_snap_client_secret=SecretStr("snap_secret_test"),
            api_co_id_mode="PILOT",
            api_co_id_sender_e164=SecretStr("6285121114667"),
            api_co_id_test_recipient=SecretStr(self.phone),
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
            api_co_id_api_key=SecretStr("api_co_id_test_key"),
        )

        # 2. Decimal mismatch (11000.50 != 11000) rejected with 409
        ord_dec = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-DEC-01")
        self.store.save_order(ord_dec)
        body_dec = json.dumps({
            "order": {"invoice_number": "INV-ORD-SBX-DEC-01", "amount": 11000.50, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }).encode()
        with self.assertRaises(Exception) as ctx_dec:
            process_checkout_notification(body_dec, self._checkout_headers(body_dec, "/api/v1/payments/doku/notify"), "/api/v1/payments/doku/notify", settings, self.store)
        self.assertEqual(ctx_dec.exception.status_code, 409)

        # 3. Non-IDR currency rejected with 409
        ord_cur = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-CUR-01")
        self.store.save_order(ord_cur)
        body_cur = json.dumps({
            "order": {"invoice_number": "INV-ORD-SBX-CUR-01", "amount": 11000, "currency": "USD"},
            "transaction": {"status": "SUCCESS"},
        }).encode()
        with self.assertRaises(Exception) as ctx_cur:
            process_checkout_notification(body_cur, self._checkout_headers(body_cur, "/api/v1/payments/doku/notify"), "/api/v1/payments/doku/notify", settings, self.store)
        self.assertEqual(ctx_cur.exception.status_code, 409)

        # 4. Cancelled / Terminal order rejected with 409
        ord_canc = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-CANC-01").with_status(OrderStatus.CANCELLED, PaymentStatus.FAILED)
        self.store.save_order(ord_canc)
        body_canc = json.dumps({
            "order": {"invoice_number": "INV-ORD-SBX-CANC-01", "amount": 11000, "currency": "IDR"},
            "transaction": {"status": "SUCCESS"},
        }).encode()
        with self.assertRaises(Exception) as ctx_canc:
            process_checkout_notification(body_canc, self._checkout_headers(body_canc, "/api/v1/payments/doku/notify"), "/api/v1/payments/doku/notify", settings, self.store)
        self.assertEqual(ctx_canc.exception.status_code, 409)

        # 5. SNAP VA duplicate VA number resolves latest order by created_at DESC
        import dataclasses
        older_ord = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-VA-OLD").with_payment("BRI_VA", va_number="888800001")
        older_ord = dataclasses.replace(older_ord, created_at=older_ord.created_at - timedelta(seconds=10))
        newer_ord = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-VA-NEW").with_payment("BRI_VA", va_number="888800001")
        self.store.save_order(older_ord)
        self.store.save_order(newer_ord)
        with patch("app.api.doku_webhook.verify_snap_symmetric_signature", return_value=True):
            res_va = process_snap_va_notification(
                json.dumps({"virtualAccountNo": "888800001", "paidAmount": {"value": "11000.00", "currency": "IDR"}, "paymentFlagStatus": "00"}).encode(),
                {"X-SIGNATURE": "ok", "X-TIMESTAMP": "2026-11-11T00:00:00Z"},
                "/api/v1/payments/doku/snap-va/notify",
                settings,
                self.store,
            )
        self.assertEqual(res_va["responseCode"], "2002500")
        self.assertIsNotNone(self.store.get_voucher_by_order_id("ORD-SBX-VA-NEW"))
        self.assertIsNone(self.store.get_voucher_by_order_id("ORD-SBX-VA-OLD"))

        # 6. Reconcile catches httpx.HTTPError cleanly & notify_whatsapp=True eliminates outbox double send
        failing_client = httpx.Client(transport=httpx.MockTransport(lambda req: (_ for _ in ()).throw(httpx.ConnectTimeout("timeout"))))
        reconciler_fail = DokuReconciliationService(settings=settings, store=self.store, http_client=failing_client)
        self.assertFalse(reconciler_fail.query_status_api("INV-ORD-SBX-ANY")["is_success"])

        # Drain pending notifications from earlier test steps before reconcile test
        BiConnectOutboxWorker(settings=settings, store=self.store, sender_fn=lambda p, t: (True, None)).process_once()

        ord_rec = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-SBX-REC-01").with_payment("QRIS", payment_reference="INV-ORD-SBX-REC-01")
        self.store.save_order(ord_rec)
        ok_status_client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
            "transaction": {"status": "SUCCESS"},
            "order": {"invoice_number": "INV-ORD-SBX-REC-01", "amount": 11000},
        })))
        sent_wa_calls = []
        with patch("app.services.doku_reconciliation.httpx.Client") as mock_httpx:
            mock_httpx.return_value.__enter__.return_value.post.side_effect = (
                lambda *args, **kwargs: (sent_wa_calls.append(kwargs.get("json")), httpx.Response(200, json={"success": True}))[1]
            )
            rec_res = DokuReconciliationService(settings=settings, store=self.store, http_client=ok_status_client).reconcile_order(
                "ORD-SBX-REC-01", notify_whatsapp=True
            )
        self.assertTrue(rec_res["success"])
        self.assertTrue(rec_res["whatsapp_dispatched"])
        # Outbox worker must NOT send a duplicate for the same order!
        worker = BiConnectOutboxWorker(settings=settings, store=self.store, sender_fn=lambda p, t: (sent_wa_calls.append(t) or True, None))
        w_stats = worker.process_once()
        self.assertEqual(len(sent_wa_calls), 1)
        self.assertEqual(w_stats["sent"], 0)

    # -------------------------------------------------------------------------
    # M13 & M14 TESTS
    # -------------------------------------------------------------------------
    def test_m13_m14_concurrent_fulfillment_race_queue_activation_stale_reaper_and_ops_panel(self):
        pkg = get_package_by_code("8JAM_2GB")
        prod_settings = Settings(
            _env_file=None,
            environment="production",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            admin_enabled=True,
            admin_username="ops_admin",
            admin_password_hash=SecretStr(hash_admin_password("StrongOpsAdminPassword2026!")),
            voucher_encryption_key=SecretStr("prod_enc_key_strong_value_32chars_ok"),
            api_co_id_mode="MOCK",
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=SecretStr(self.secret_key),
        )

        # Seed 2 real inventory items
        self.store.import_inventory_batch([
            {"package_code": "8JAM_2GB", "voucher_code": "RJ-RACE-001", "hotspot_password": "abc123"},
            {"package_code": "8JAM_2GB", "voucher_code": "RJ-RACE-002", "hotspot_password": "def456"},
        ], batch_id="B-M14-RACE")

        # 1. Concurrent callbacks on SAME order -> strictly 1 voucher issued, 1 inventory item consumed, 1 outbox row
        race_order = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-PRD-RACE-01")
        self.store.save_order(race_order)
        fulfiller = VoucherFulfillmentService(settings=prod_settings, store=self.store)

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda _: fulfiller.fulfill_order(race_order), range(4)))

        v_codes = {v.code for v, _ in outcomes if v is not None}
        self.assertEqual(v_codes, {"RJ-RACE-001"})
        new_count = sum(1 for _, meta in outcomes if meta.get("is_new"))
        self.assertEqual(new_count, 1)
        summary = self.store.get_inventory_summary()
        self.assertEqual(summary["8JAM_2GB"]["AVAILABLE"], 1)
        self.assertEqual(summary["8JAM_2GB"]["ASSIGNED"], 1)
        with self.store._get_connection() as conn:
            nox_cnt = conn.execute("SELECT COUNT(*) FROM notification_outbox WHERE idempotent_key = 'ORD-PRD-RACE-01:VOUCHER_ISSUED'").fetchone()[0]
            self.assertEqual(nox_cnt, 1)

        # 2. Second order while first is ACTIVE -> stored as QUEUED (not ACTIVE), promoted when first expires
        order2 = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-PRD-QUEUE-02")
        self.store.save_order(order2)
        v2, meta2 = fulfiller.fulfill_order(order2)
        self.assertTrue(meta2["queued"])
        self.assertEqual(self.store.get_voucher(v2.code).status, "QUEUED")
        self.assertEqual([v.code for v in self.store.get_active_vouchers_for_customer(self.phone)], ["RJ-RACE-001"])

        # Mark first voucher expired and trigger renewal activation
        with self.store._get_connection() as conn:
            conn.execute("UPDATE customer_vouchers SET quota_remaining_mb = 0 WHERE code = 'RJ-RACE-001'")
        activated = self.store.activate_next_queued_renewal(self.phone)
        self.assertIsNotNone(activated)
        self.assertEqual(activated["voucher_code"], "RJ-RACE-002")
        self.assertEqual(self.store.get_voucher("RJ-RACE-002").status, "ACTIVE")
        self.assertEqual(self.store.get_voucher("RJ-RACE-001").status, "EXPIRED")
        # Renewal activation notification formats cleanly
        pending = self.store.get_pending_notifications(limit=20)
        rem_items = [p for p in pending if p["notification_type"] == "RENEWAL_ACTIVATED"]
        self.assertEqual(len(rem_items), 1)
        self.assertIn("RJ-RACE-002", format_outbox_message("RENEWAL_ACTIVATED", rem_items[0]["payload"]))

        # 3. Stale RESERVED inventory reaper releases stuck reservation
        self.store.import_inventory_batch([
            {"package_code": "8JAM_2GB", "voucher_code": "RJ-STALE-003", "hotspot_password": "ghi789"},
        ], batch_id="B-M14-STALE")
        ord_stale = OrderSnapshot.from_package(pkg, self.phone, order_id="ORD-PRD-STALE-03")
        self.store.save_order(ord_stale)
        res_item = self.store.reserve_inventory_voucher("8JAM_2GB", "ORD-PRD-STALE-03", self.phone)
        self.assertIsNotNone(res_item)
        old_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        with self.store._get_connection() as conn:
            conn.execute("UPDATE real_voucher_inventory SET reserved_at = ? WHERE inventory_id = ?", (old_iso, res_item.inventory_id))
        released = self.store.release_stale_reserved_inventory(ttl_seconds=1800.0)
        self.assertEqual(released, 1)
        self.assertEqual(self.store.get_inventory_summary()["8JAM_2GB"]["AVAILABLE"], 1)

        # 4. Outbox backoff & stale SENDING recovery
        nox_id = self.store.enqueue_notification(self.phone, "VOUCHER_ISSUED", {"order_id": "ORD-BACKOFF-01", "voucher_code": "VC-BK-01"})
        self.assertTrue(self.store.claim_pending_notification(nox_id))
        # Retry 1 (retry_count 0 -> 1) allows prompt first retry
        self.assertEqual(self.store.schedule_notification_retry(nox_id, "HTTP_502_1", max_retries=5), "PENDING")
        # Retry 2 (retry_count 1 -> 2) applies 15s exponential backoff
        self.assertTrue(self.store.claim_pending_notification(nox_id))
        new_status = self.store.schedule_notification_retry(nox_id, "HTTP_502_2", max_retries=5)
        self.assertEqual(new_status, "PENDING")
        # Not eligible immediately due to backoff next_attempt_at
        immediate = [p for p in self.store.get_pending_notifications(limit=50) if p["outbox_id"] == nox_id]
        self.assertEqual(len(immediate), 0)
        # Eligible after backoff elapses
        later = [p for p in self.store.get_pending_notifications(limit=50, now_utc=datetime.now(timezone.utc) + timedelta(minutes=2)) if p["outbox_id"] == nox_id]
        self.assertEqual(len(later), 1)
        # Simulate crash while SENDING
        self.assertTrue(self.store.claim_pending_notification(nox_id))
        with self.store._get_connection() as conn:
            conn.execute("UPDATE notification_outbox SET locked_at = ? WHERE outbox_id = ?", (old_iso, nox_id))
        recovered = self.store.recover_stale_sending_notifications(stale_after_seconds=300.0)
        self.assertEqual(recovered, 1)

        # 5. Refund audit + OpsHealthPanel SQL fix returns real ledger entries (never silently empty due to ORDER BY id)
        fulfiller.request_order_refund("ORD-PRD-STALE-03", reason="Test refund audit projection", operator_id="OP_TEST")
        with self.store._get_connection() as conn:
            # Also add one FAILED outbox item to confirm alert triggers
            conn.execute("UPDATE notification_outbox SET status = 'FAILED' WHERE outbox_id = ?", (nox_id,))
        app = create_app(prod_settings)
        client = TestClient(app, base_url="https://admin.biconnect.click")
        with patch("app.domain.customer_store.get_customer_store", return_value=self.store):
            panel_resp = client.get("/admin/ops-health-panel", auth=("ops_admin", "StrongOpsAdminPassword2026!"))
        self.assertEqual(panel_resp.status_code, 200)
        panel = panel_resp.json()
        self.assertGreaterEqual(len(panel["audit_logs"]), 1, "Inventory audit ledger entries must load cleanly")
        self.assertGreaterEqual(len(panel["refunds"]), 1, "Refund audit ledger entries must load cleanly")
        alert_codes = {a["code"] for a in panel["incident_alerts"]}
        self.assertIn("OUTBOX_DELIVERY_FAILED", alert_codes)


if __name__ == "__main__":
    unittest.main()
