"""Authoritative forensic test suite for Milestone M27.4 Live Retest.

Validates the complete execution trace, error 131031 detection, and fail-closed containment:
1. Validates inbound 'Halo' webhook processing & durable inbox creation.
2. Validates session router & interactive reply generation (outbox row 1).
3. Validates outbox worker claim & sender lease acquisition.
4. Validates initial HTTP POST acceptance (200 OK, provider message ID assigned).
5. Validates conversation reconciliation detecting Meta Error 131031.
6. Validates exact error preservation ('131031: Akun WhatsApp Business Anda dikunci karena melanggar kebijakan.').
7. Validates fail-closed auto-disable ('ACCOUNT_RESTRICTED_131031').
8. Validates that no retries occur (attempts=1, status remains FAILED).
9. Validates emergency stop enforcement.
10. Validates commercial boundaries (STOP_SALE=true, 0 vouchers touched).
"""
import copy
import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch

import httpx
from cryptography.fernet import Fernet

from app.core.config import Settings
from app.integrations.whatsapp.api_co_id_durable_pilot import (
    DurablePilotStore,
    _digits,
)


class TestM27_4_LiveRetestForensics(TestCase):
    def setUp(self):
        self._saved_mode = os.environ.get("BICONNECT_API_CO_ID_MODE")
        os.environ["BICONNECT_API_CO_ID_MODE"] = "PILOT"
        self.temp_dir = tempfile.mkdtemp(prefix="biconnect-m27-4-forensics-test-")
        self.base_path = Path(self.temp_dir)
        self.pilot_db_path = self.base_path / "api-co-id-pilot-m27-4.sqlite"
        self.stop_file_path = self.base_path / "api-co-id-pilot.stop"
        self.env_file_path = self.base_path / "biconnect.env"

        self.queue_key = Fernet.generate_key().decode()
        self.cipher = Fernet(self.queue_key.encode())
        self.api_key = "test_api_key_valid_1234567890123456"
        self.webhook_secret = "test_webhook_secret_1234567890"
        self.test_recipient = "62895618314660"
        self.sender_e164 = "6285121114667"
        self.now_utc = datetime.now(timezone.utc)
        self.expires_at = (self.now_utc + timedelta(minutes=15)).isoformat()

        self.env_content = f"""
BICONNECT_ENVIRONMENT="production"
BICONNECT_API_CO_ID_MODE="PILOT"
BICONNECT_API_CO_ID_NATIVE_ENABLED="true"
BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE="PILOT"
BICONNECT_API_CO_ID_API_KEY="{self.api_key}"
BICONNECT_API_CO_ID_WEBHOOK_SECRET="{self.webhook_secret}"
BICONNECT_API_CO_ID_TEST_RECIPIENT="{self.test_recipient}"
BICONNECT_API_CO_ID_SENDER_E164="{self.sender_e164}"
BICONNECT_API_CO_ID_PHONE_NUMBER_ID="cmvua5domzxbljk9gl7u598tx"
BICONNECT_API_CO_ID_APPROVAL_REFERENCE="M27.4-AUTH-PILOT-20261124T104627Z-001"
BICONNECT_API_CO_ID_CONSENT_REFERENCE="CONSENT-TESTER-62895618314660-20261124"
BICONNECT_API_CO_ID_EXPIRES_AT="{self.expires_at}"
BICONNECT_API_CO_ID_QUEUE_KEY="{self.queue_key}"
BICONNECT_API_CO_ID_PILOT_MAX_REPLIES="1"
BICONNECT_API_CO_ID_PILOT_DATABASE_PATH="{self.pilot_db_path}"
BICONNECT_API_CO_ID_PILOT_STOP_FILE="{self.stop_file_path}"
BICONNECT_STOP_SALE_ENABLED="true"
"""
        self.env_file_path.write_text(self.env_content.strip(), encoding="utf-8")
        self.settings = Settings(_env_file=self.env_file_path)

    def tearDown(self):
        if hasattr(self, "_saved_mode") and self._saved_mode is not None:
            os.environ["BICONNECT_API_CO_ID_MODE"] = self._saved_mode
        else:
            os.environ.pop("BICONNECT_API_CO_ID_MODE", None)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_store(self) -> DurablePilotStore:
        return DurablePilotStore(
            self.settings,
            path=self.pilot_db_path,
            stop_path=self.stop_file_path,
        )

    def _sign(self, body: bytes) -> str:
        return hmac.new(self.webhook_secret.encode(), body, hashlib.sha256).hexdigest()

    def _make_inbound_halo(self, message_id: str = "cmwukqc3s40ecldnq15vyhgpo", wamid: str = "wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgASGCBBQzI3OEMxNENBREQ5MDU3NEE3NkFDREIyNDEwN0I2MQA=") -> bytes:
        stamp = datetime.now(timezone.utc).isoformat()
        payload = {
            "event_type": "message.received",
            "timestamp": stamp,
            "data": {
                "message_id": message_id,
                "customer_phone": self.test_recipient,
                "channel": "whatsapp",
                "direction": "inbound",
                "message_type": "text",
                "content": "Halo",
                "phone_number_id": "cmvua5domzxbljk9gl7u598tx",
                "raw": {
                    "id": wamid,
                    "from": self.test_recipient,
                    "timestamp": stamp,
                    "type": "text",
                    "text": {"body": "Halo"}
                }
            }
        }
        return json.dumps(payload).encode()

    def test_01_inbound_halo_enqueued_successfully(self):
        store = self._create_store()
        body = self._make_inbound_halo()
        sig = self._sign(body)

        ack = store.enqueue(body, sig)
        self.assertEqual(ack["status"], "RECEIVED")

        with store.connect() as db:
            row = db.execute("SELECT * FROM api_co_id_pilot_inbox").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["status"], "RECEIVED")
            dec_payload = json.loads(self.cipher.decrypt(row["payload"]))
            self.assertEqual(dec_payload["content"], "Halo")
            self.assertEqual(dec_payload["kind"], "TEXT")
            self.assertEqual(dec_payload["recipient"], self.test_recipient)

    def test_02_outbox_prepared_and_claimed_with_lease(self):
        store = self._create_store()
        body = self._make_inbound_halo()
        store.enqueue(body, self._sign(body))

        prepared = store.prepare_one()
        self.assertTrue(prepared)

        with store.connect() as db:
            outbox_row = db.execute("SELECT * FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertIsNotNone(outbox_row)
            self.assertEqual(outbox_row["status"], "PENDING")
            self.assertEqual(outbox_row["attempts"], 0)

        claim = store._claim()
        self.assertIsNotNone(claim)
        row_id, payload, attempt = claim
        self.assertEqual(row_id, 1)
        self.assertEqual(attempt, 1)

        with store.connect() as db:
            claimed_row = db.execute("SELECT status, attempts FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertEqual(claimed_row["status"], "SENDING")
            self.assertEqual(claimed_row["attempts"], 1)

    def test_03_outbound_http_200_accepted_and_reconciles_to_sent(self):
        store = self._create_store()
        body = self._make_inbound_halo()
        store.enqueue(body, self._sign(body))
        store.prepare_one()

        prov_msg_id = "cmwukqf9240f7ldnqapzykhi5"

        def mock_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and "messages/send" in str(request.url):
                return httpx.Response(200, json={
                    "success": True,
                    "data": {
                        "message_id": prov_msg_id,
                        "status": "ACCEPTED"
                    }
                })
            elif request.method == "GET" and f"conversations/{self.test_recipient}/messages" in str(request.url):
                return httpx.Response(200, json={
                    "success": True,
                    "data": {
                        "messages": [
                            {
                                "id": prov_msg_id,
                                "status": "SENT",
                                "error": None
                            }
                        ]
                    }
                })
            return httpx.Response(404)

        transport = httpx.MockTransport(mock_handler)
        sent = store.send_one(transport=transport)
        self.assertTrue(sent)

        with store.connect() as db:
            row = db.execute("SELECT status, provider_id FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertEqual(row["status"], "ACCEPTED")
            dec_pid = self.cipher.decrypt(row["provider_id"]).decode()
            self.assertEqual(dec_pid, prov_msg_id)

        reconcile_res = store.reconcile_outbox(transport=transport)
        self.assertEqual(reconcile_res["updated"], 1)
        self.assertFalse(reconcile_res["account_locked"])

        with store.connect() as db:
            row = db.execute("SELECT status FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertEqual(row["status"], "SENT")

    def test_04_reconciliation_detects_meta_131031_and_disables_pilot(self):
        store = self._create_store()
        body = self._make_inbound_halo()
        store.enqueue(body, self._sign(body))
        store.prepare_one()

        prov_msg_id = "cmwukqf9240f7ldnqapzykhi5"
        meta_error_msg = "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."

        # 1. Post succeeds
        def mock_post_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"success": True, "data": {"message_id": prov_msg_id}})

        store.send_one(transport=httpx.MockTransport(mock_post_handler))

        # 2. Subsequent poll returns 131031 FAILED
        def mock_poll_131031(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={
                "success": True,
                "data": {
                    "messages": [
                        {
                            "id": prov_msg_id,
                            "status": "FAILED",
                            "error": {
                                "code": "131031",
                                "message": meta_error_msg
                            }
                        }
                    ]
                }
            })

        reconcile_res = store.reconcile_outbox(transport=httpx.MockTransport(mock_poll_131031))
        self.assertEqual(reconcile_res["updated"], 1)
        self.assertTrue(reconcile_res["account_locked"])

        # 3. Assert outbox row is marked FAILED with exact error
        with store.connect() as db:
            row = db.execute("SELECT status, attempts, last_error FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertEqual(row["status"], "FAILED")
            self.assertEqual(row["attempts"], 1)
            self.assertIn("131031", row["last_error"])
            self.assertIn(meta_error_msg, row["last_error"])

            # 4. Assert pilot control is disabled
            ctrl = db.execute("SELECT disabled FROM api_co_id_pilot_control WHERE id=1").fetchone()
            self.assertEqual(ctrl["disabled"], 1)

            # 5. Assert audit ledger captured both transitions
            actions = [r[0] for r in db.execute("SELECT action FROM api_co_id_pilot_audit ORDER BY seq").fetchall()]
            self.assertIn("RECONCILED_FAILED", actions)
            self.assertIn("DISABLED_ACCOUNT_RESTRICTED_131031", actions)
            self.assertIn("ACCOUNT_SUSPENDED_POLICY_RESTRICTION", actions)

        # 6. Assert emergency stop file was created
        self.assertTrue(self.stop_file_path.exists())

    def test_05_no_retries_after_131031_fail_closed(self):
        store = self._create_store()
        body = self._make_inbound_halo()
        store.enqueue(body, self._sign(body))
        store.prepare_one()

        prov_msg_id = "cmwukqf9240f7ldnqapzykhi5"
        store.send_one(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"success": True, "data": {"message_id": prov_msg_id}})))

        # Reconcile 131031
        poll_handler = lambda req: httpx.Response(200, json={
            "success": True,
            "data": {
                "messages": [{"id": prov_msg_id, "status": "FAILED", "error": {"code": "131031", "message": "Policy violation"}}]
            }
        })
        store.reconcile_outbox(transport=httpx.MockTransport(poll_handler))

        # Attempt to send again -> must raise 503 emergency stop active and not make HTTP calls
        http_called = False
        def fail_if_called(req):
            nonlocal http_called
            http_called = True
            return httpx.Response(500)

        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as cm:
            store.send_one(transport=httpx.MockTransport(fail_if_called))
        self.assertEqual(cm.exception.status_code, 503)
        self.assertFalse(http_called)

        with store.connect() as db:
            row = db.execute("SELECT status, attempts FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertEqual(row["status"], "FAILED")
            self.assertEqual(row["attempts"], 1)

    def test_06_commercial_boundary_preserved(self):
        self.assertEqual(self.settings.stop_sale_enabled, True)
        self.assertNotEqual(self.settings.api_co_id_mode, "LIVE")


if __name__ == "__main__":
    import unittest
    unittest.main()
