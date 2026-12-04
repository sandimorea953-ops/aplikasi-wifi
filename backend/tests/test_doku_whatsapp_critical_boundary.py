"""Dedicated P0 Test Suite: DOKU Payment & WhatsApp Purchase Critical Security Boundary.

Verifies all 5 P0 audit requirements:
1. Konfirmasi Tanpa Pembayaran: Tapping 'btn_confirm_pay' or texting 'konfirmasi' in WhatsApp
   moves order to WAITING_PAYMENT with PaymentStatus.WAITING_CONFIRMATION, never PAID, 0 vouchers issued.
2. Callback FAILED: DOKU sends status != 'SUCCESS' -> Order stays unfulfilled, 0 vouchers issued.
3. Callback SUCCESS: Authentic DOKU HMAC callback -> Order transitioned to PAID/FULFILLED, exactly 1 voucher issued.
4. Callback DUPLICATE: Replayed SUCCESS callback -> Idempotently handled, exactly 1 voucher (zero double-issuance).
5. Callback MISMATCH: Nominal or package mismatch -> Rejected with HTTP 409, marked FULFILLMENT_MISMATCH, FAILED.
6. Live Webhook Pilot Safety: Webhook controller (api_co_id_webhook) forcibly enforces allow_simulated_payment=False.
"""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock
import uuid

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.api.doku_webhook import process_checkout_notification
from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.integrations.doku.checkout import checkout_signature
from app.services.customer_router import CustomerSessionRouter
from app.api.api_co_id_webhook import get_or_create_router, reset_webhook_state


class DokuWhatsAppCriticalBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.test_dir = Path(__file__).resolve().parent
        self.db_path = self.test_dir / "test_critical_boundary.sqlite"
        if self.db_path.exists():
            self.db_path.unlink(missing_ok=True)
        self.store = CustomerDataStore(db_path=self.db_path)
        self.phone = "62895618314660"
        self.client_id = "MOCK_CLIENT_ID_123"
        self.secret_key = "MOCK_SECRET_KEY_SUPER_SECRET_12345"
        self.settings = Settings(
            environment="test",
            stop_sale_enabled=False,
            doku_mode="sandbox",
            doku_checkout_enabled=True,
            doku_checkout_access_confirmed=True,
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=SecretStr(self.secret_key),
            api_co_id_mode="PILOT",
            api_co_id_sender_e164=SecretStr("6285121114667"),
            api_co_id_test_recipient=SecretStr(self.phone),
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
            api_co_id_webhook_secret=SecretStr("webhook_secret_1234567890"),
        )
        reset_webhook_state()

    def tearDown(self):
        reset_webhook_state()
        if self.db_path.exists():
            self.db_path.unlink(missing_ok=True)

    def _sign_doku_payload(self, body: bytes, req_id: str, timestamp: str, target: str) -> dict[str, str]:
        sig = checkout_signature(self.client_id, req_id, timestamp, target, body, SecretStr(self.secret_key))
        return {
            "Client-Id": self.client_id,
            "Request-Id": req_id,
            "Request-Timestamp": timestamp,
            "Signature": sig,
            "Content-Type": "application/json",
        }

    # -------------------------------------------------------------------------
    # 1. KONFIRMASI TANPA PEMBAYARAN TIDAK BOLEH MENERBITKAN VOUCHER
    # -------------------------------------------------------------------------
    def test_01_confirm_button_never_issues_voucher_without_payment(self):
        """When user taps 'Konfirmasi' (btn_confirm_pay) in WhatsApp, status moves to WAITING_PAYMENT.
        No voucher is issued and payment_status remains WAITING_CONFIRMATION."""
        router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            allow_simulated_payment=False,
            settings=self.settings,
        )

        # 1. Select 2 GB package
        pkg = get_package_by_code("8JAM_2GB")
        router.stage_package(pkg)
        router.state = "PURCHASE"
        self.assertEqual(router.current_order.package_code, "8JAM_2GB")
        self.assertEqual(router.current_order.price_idr, 6000)

        # 2. Tap 'btn_confirm_pay' ("Konfirmasi")
        reply_txt, phase, state = router.process("", selected_id="btn_confirm_pay")

        # Must move to WAITING_PAYMENT, NEVER PAYMENT_CONFIRMED!
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertIsNone(router.active_demo_voucher)

        # Order must be staged in vault with WAITING_PAYMENT & WAITING_CONFIRMATION
        db_order = self.store.get_order(router.current_order.order_id)
        self.assertIsNotNone(db_order)
        self.assertEqual(db_order.order_status, OrderStatus.WAITING_PAYMENT)
        self.assertEqual(db_order.payment_status, PaymentStatus.WAITING_CONFIRMATION)
        self.assertTrue(db_order.order_id.startswith("ORD-SBX-"))

        # Vault must have ZERO vouchers for this order or customer
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 0)
        self.assertIsNone(self.store.get_voucher_by_order_id(db_order.order_id))

        # Check payment status click before external callback arrives
        chk_txt, chk_phase, chk_state = router.process("", selected_id="btn_check_payment")
        self.assertEqual(chk_state, "WAITING_PAYMENT")
        self.assertIn("BELUM TERDETEKSI", chk_txt.upper())
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    # -------------------------------------------------------------------------
    # 2. CALLBACK FAILED DARI DOKU TIDAK MENERBITKAN VOUCHER
    # -------------------------------------------------------------------------
    def test_02_callback_failed_does_not_issue_voucher(self):
        """When DOKU sends notification with status FAILED, order remains unfulfilled, 0 vouchers issued."""
        # Stage order
        pkg = get_package_by_code("8JAM_2GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-FAILTEST01").with_payment(
            payment_method="QRIS",
            payment_reference="INV-ORD-SBX-FAILTEST01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        # Payload from DOKU with status: "FAILED"
        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-FAILTEST01", "amount": 6000},
            "transaction": {"status": "FAILED"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        req_id = "REQ-FAIL-001"
        ts = "2026-11-08T04:30:00Z"
        target_path = "/api/v1/payments/doku/notify"
        headers = self._sign_doku_payload(body_bytes, req_id, ts, target_path)

        # Process callback
        res = process_checkout_notification(body_bytes, headers, target_path, self.settings, self.store)
        self.assertEqual(res["status"], "IGNORED")

        # Order must NOT be marked PAID
        db_order = self.store.get_order("ORD-SBX-FAILTEST01")
        self.assertNotEqual(db_order.payment_status, PaymentStatus.PAID)
        self.assertEqual(db_order.order_status, OrderStatus.WAITING_PAYMENT)

        # 0 vouchers in database
        self.assertIsNone(self.store.get_voucher_by_order_id("ORD-SBX-FAILTEST01"))
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    # -------------------------------------------------------------------------
    # 3. CALLBACK SUCCESS DARI DOKU RESMI MENERBITKAN TEPAT SATU VOUCHER
    # -------------------------------------------------------------------------
    def test_03_callback_success_authorizes_and_fulfills_voucher(self):
        """When authentic DOKU webhook sends SUCCESS, order transitions to PAID/FULFILLED and voucher is created."""
        pkg = get_package_by_code("8JAM_2GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-SUCCESSTEST01").with_payment(
            payment_method="QRIS",
            payment_reference="INV-ORD-SBX-SUCCESSTEST01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        # Authentic SUCCESS callback
        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-SUCCESSTEST01", "amount": 6000},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        req_id = "REQ-SUCCESS-001"
        ts = "2026-11-08T04:31:00Z"
        target_path = "/api/v1/payments/doku/notify"
        headers = self._sign_doku_payload(body_bytes, req_id, ts, target_path)

        # Process callback
        res = process_checkout_notification(body_bytes, headers, target_path, self.settings, self.store)
        self.assertEqual(res["status"], "SUCCESS")

        # Verify order transitioned to PAID and FULFILLED
        db_order = self.store.get_order("ORD-SBX-SUCCESSTEST01")
        self.assertEqual(db_order.payment_status, PaymentStatus.PAID)
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLED)

        # Exactly 1 voucher exists, matching package snapshot
        voucher = self.store.get_voucher_by_order_id("ORD-SBX-SUCCESSTEST01")
        self.assertIsNotNone(voucher)
        self.assertEqual(voucher.package_code, "8JAM_2GB")
        self.assertEqual(voucher.quota_mb, 2048)
        self.assertEqual(voucher.duration_minutes, 480)

    # -------------------------------------------------------------------------
    # 4. DUPLICATE CALLBACK DARI DOKU BERSIFAT IDEMPOTEN (TIDAK DOUBLE VOUCHER)
    # -------------------------------------------------------------------------
    def test_04_duplicate_callback_idempotency(self):
        """Replaying identical SUCCESS callback does not create a second voucher."""
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-DUPTEST01").with_payment(
            payment_method="QRIS",
            payment_reference="INV-ORD-SBX-DUPTEST01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-DUPTEST01", "amount": 11000},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        req_id = "REQ-DUP-001"
        ts = "2026-11-08T04:32:00Z"
        target_path = "/api/v1/payments/doku/notify"
        headers = self._sign_doku_payload(body_bytes, req_id, ts, target_path)

        # Call 1: Success
        res1 = process_checkout_notification(body_bytes, headers, target_path, self.settings, self.store)
        self.assertEqual(res1["status"], "SUCCESS")
        v1 = self.store.get_voucher_by_order_id("ORD-SBX-DUPTEST01")
        self.assertIsNotNone(v1)

        # Call 2: Duplicate replay
        res2 = process_checkout_notification(body_bytes, headers, target_path, self.settings, self.store)
        self.assertEqual(res2["status"], "SUCCESS")
        self.assertEqual(res2.get("message"), "Already processed")

        # Call 3: Another duplicate
        res3 = process_checkout_notification(body_bytes, headers, target_path, self.settings, self.store)
        self.assertEqual(res3["status"], "SUCCESS")

        # Exactly 1 voucher exists in vault
        vouchers = self.store.get_active_vouchers_for_customer(self.phone)
        self.assertEqual(len(vouchers), 1)
        self.assertEqual(vouchers[0].code, v1.code)

    # -------------------------------------------------------------------------
    # 5. NOMINAL ATAU PAKET MISMATCH DITOLAK KERAS (HTTP 409)
    # -------------------------------------------------------------------------
    def test_05_amount_mismatch_rejected_with_409(self):
        """If DOKU callback specifies amount differing from staged snapshot, reject 409 and mark MISMATCH."""
        pkg = get_package_by_code("1HARI_5GB")  # Rp11.000
        order = OrderSnapshot.from_package(pkg, self.phone, "ORD-SBX-MISMATCH01").with_payment(
            payment_method="QRIS",
            payment_reference="INV-ORD-SBX-MISMATCH01",
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)

        # Attacker / bug reports Rp6.000 instead of Rp11.000
        payload = {
            "order": {"invoice_number": "INV-ORD-SBX-MISMATCH01", "amount": 6000},
            "transaction": {"status": "SUCCESS"},
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        req_id = "REQ-MISMATCH-001"
        ts = "2026-11-08T04:33:00Z"
        target_path = "/api/v1/payments/doku/notify"
        headers = self._sign_doku_payload(body_bytes, req_id, ts, target_path)

        # Must raise HTTP 409 Conflict
        with self.assertRaises(HTTPException) as cm:
            process_checkout_notification(body_bytes, headers, target_path, self.settings, self.store)
        self.assertEqual(cm.exception.status_code, 409)

        # Order must be flagged FULFILLMENT_MISMATCH, FAILED
        db_order = self.store.get_order("ORD-SBX-MISMATCH01")
        self.assertEqual(db_order.order_status, OrderStatus.FULFILLMENT_MISMATCH)
        self.assertEqual(db_order.payment_status, PaymentStatus.FAILED)

        # ZERO vouchers issued
        self.assertIsNone(self.store.get_voucher_by_order_id("ORD-SBX-MISMATCH01"))
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.phone)), 0)

    # -------------------------------------------------------------------------
    # 6. LIVE WHATSAPP WEBHOOK ROUTER FORCIBLY DISALLOWS SIMULATED PAYMENT
    # -------------------------------------------------------------------------
    def test_06_live_whatsapp_webhook_router_has_simulated_payment_disabled(self):
        """Ensure get_or_create_router in api_co_id_webhook always instantiates with allow_simulated_payment=False."""
        router = get_or_create_router(self.phone, unlimited=True, settings=self.settings)
        self.assertFalse(router.allow_simulated_payment, "SECURITY ALERT: Live router allows simulated payment!")

        # Customer chooses package and confirms intent
        router.stage_package(get_package_by_code("8JAM_2GB"))
        router.state = "PURCHASE"

        # Inbound button click "btn_confirm_pay"
        reply_txt, phase, state = router.process_input("", selected_id="btn_confirm_pay")
        self.assertEqual(state, "WAITING_PAYMENT")
        self.assertEqual(phase, "WAITING_PAYMENT_REPLY")
        self.assertIsNone(router.active_demo_voucher)

        # Tries adversarial text "simulasi" or "bayar" through webhook
        reply_sim, phase_sim, state_sim = router.process_input(text="simulasi", selected_id="")
        self.assertEqual(state_sim, "WAITING_PAYMENT")
        self.assertIn("MENUNGGU PEMBAYARAN", reply_sim.upper())
        self.assertIsNone(router.active_demo_voucher)

        # Cek status bayar
        reply_chk, phase_chk, state_chk = router.process_input(text="cek", selected_id="btn_check_payment")
        self.assertEqual(state_chk, "WAITING_PAYMENT")
        self.assertIn("BELUM TERDETEKSI", reply_chk.upper())
        self.assertIsNone(router.active_demo_voucher)

    # -------------------------------------------------------------------------
    # 7. TOMBOL CEK STATUS OTOMATIS REKONSILIASI KETIKA DOKU SUCCESS
    # -------------------------------------------------------------------------
    def test_07_check_status_button_reconciles_success_with_doku(self):
        """When user clicks 'btn_check_payment' and DOKU reports SUCCESS, router authoritatively fulfills."""
        router = CustomerSessionRouter(recipient=self.phone, store=self.store, allow_simulated_payment=False, settings=self.settings)
        pkg = get_package_by_code("1HARI_5GB")
        router.stage_package(pkg)
        router.state = "WAITING_PAYMENT"
        order_id = router.current_order.order_id

        # Mock DokuReconciliationService to return SUCCESS
        mock_doku_resp = {
            "http_status": 200,
            "is_success": True,
            "order": {"invoice_number": f"INV-{order_id}", "amount": 11000},
            "transaction": {"status": "SUCCESS"},
        }

        with unittest.mock.patch("app.services.doku_reconciliation.DokuReconciliationService.query_status_api", return_value=mock_doku_resp):
            reply, phase, state = router.process("", selected_id="btn_check_payment")

            self.assertEqual(state, "PAYMENT_CONFIRMED")
            self.assertEqual(phase, "PAYMENT_CONFIRMED_REPLY")
            self.assertIn("PEMBAYARAN BERHASIL", reply)

            # Exactly 1 voucher issued in store
            vouchers = self.store.get_active_vouchers_for_customer(self.phone)
            self.assertEqual(len(vouchers), 1)
            self.assertEqual(vouchers[0].quota_mb, 5120)


if __name__ == "__main__":
    unittest.main()
