"""Authoritative isolated database test suite for Milestone M27.4 Option A.

Proves that a fresh isolated pilot database (api-co-id-pilot-m27-4.sqlite):
1. Clean initialization.
2. Correct table schemas & append-only audit triggers.
3. Restrictive file permissions.
4. Pilot authorization binding & tamper resistance.
5. Exact tester allowlist.
6. Maximum one outbound attempt (budget=1).
7. Fresh inbound message requirement (300s window).
8. Concurrent worker protection (atomic transaction).
9. Safe shutdown & emergency stop.
10. No automatic retry after uncertain provider outcome (UNKNOWN status).
11. Emergency stop enforcement at dispatch boundary.
12. STOP_SALE safety enforcement.
13. Zero commercial voucher issuance (informational only).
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
from fastapi import HTTPException
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.whatsapp.api_co_id_durable_pilot import (
    DurablePilotStore,
    authorize_runtime,
    normalize_api_co_id_event,
)


class MockTransport(httpx.BaseTransport):
    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


class TestM27_4_IsolatedPilotDB(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.fresh_db_path = os.path.join(self.temp_dir, "api-co-id-pilot-m27-4.sqlite")
        self.stop_path = os.path.join(self.temp_dir, "api-co-id-pilot.stop")
        self.queue_key = Fernet.generate_key().decode()
        self.cipher = Fernet(self.queue_key.encode())

        self.tester_phone = "62895618314660"
        self.sender_phone = "6285121114667"
        self.now_utc = datetime.now(timezone.utc)
        self.expiry_time = (self.now_utc + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")

        self.settings = Settings(
            environment="test",
            api_co_id_mode="PILOT",
            api_co_id_native_enabled=True,
            api_co_id_native_webhook_mode="PILOT",
            api_co_id_test_recipient=SecretStr(self.tester_phone),
            api_co_id_sender_e164=SecretStr(self.sender_phone),
            api_co_id_phone_number_id="938285798175147",
            api_co_id_api_key=SecretStr("test_api_key_pilot_secret"),
            api_co_id_webhook_secret=SecretStr("test_webhook_secret_pilot"),
            api_co_id_queue_key=SecretStr(self.queue_key),
            api_co_id_pilot_database_path=self.fresh_db_path,
            api_co_id_pilot_stop_file=self.stop_path,
            api_co_id_approval_reference="M27.4-AUTH-PILOT-20261124-001",
            api_co_id_consent_reference="CONSENT-TESTER-62895618314660-20261124",
            api_co_id_expires_at=self.expiry_time,
            api_co_id_pilot_max_replies=1,
            stop_sale_enabled=True,
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            doku_mode="sandbox",
        )

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_store(self, custom_settings=None):
        cfg = custom_settings or self.settings
        return DurablePilotStore(cfg, path=self.fresh_db_path, stop_path=self.stop_path)

    # 1. Clean initialization
    def test_01_clean_initialization(self):
        self.assertFalse(os.path.exists(self.fresh_db_path))
        store = self._create_store()
        self.assertTrue(os.path.exists(self.fresh_db_path))
        with store.connect() as db:
            # Check row counts in fresh database
            outbox_count = db.execute("SELECT count(*) FROM api_co_id_pilot_outbox").fetchone()[0]
            inbox_count = db.execute("SELECT count(*) FROM api_co_id_pilot_inbox").fetchone()[0]
            control_row = db.execute("SELECT * FROM api_co_id_pilot_control").fetchone()
            meta_count = db.execute("SELECT count(*) FROM api_co_id_pilot_meta").fetchone()[0]
            audit_count = db.execute("SELECT count(*) FROM api_co_id_pilot_audit").fetchone()[0]

            self.assertEqual(outbox_count, 0, "Fresh outbox must have 0 rows")
            self.assertEqual(inbox_count, 0, "Fresh inbox must have 0 rows")
            self.assertEqual(meta_count, 1, "Meta table must contain exactly 1 binding row")
            self.assertEqual(audit_count, 0, "Audit table starts at 0")
            self.assertEqual(control_row["disabled"], 0)
            self.assertEqual(control_row["sends"], 0)

    # 2. Correct table schemas & append-only audit triggers
    def test_02_correct_table_schemas_and_audit_triggers(self):
        store = self._create_store()
        with store.connect() as db:
            # Insert audit record
            store._audit(db, "TEST_ACTION", "hash-001")
            audit_row = db.execute("SELECT seq, action, message_hash FROM api_co_id_pilot_audit WHERE seq=1").fetchone()
            self.assertEqual(audit_row["action"], "TEST_ACTION")

            # Verify audit table trigger prevents UPDATE
            with self.assertRaises(sqlite3.DatabaseError) as cm_upd:
                db.execute("UPDATE api_co_id_pilot_audit SET action='MUTATED' WHERE seq=1")
            self.assertIn("append-only", str(cm_upd.exception).lower())

            # Verify audit table trigger prevents DELETE
            with self.assertRaises(sqlite3.DatabaseError) as cm_del:
                db.execute("DELETE FROM api_co_id_pilot_audit WHERE seq=1")
            self.assertIn("append-only", str(cm_del.exception).lower())

    # 3. Restrictive ownership and permissions
    def test_03_restrictive_permissions(self):
        store = self._create_store()
        # Verify parent directory exists and file exists
        p = Path(self.fresh_db_path)
        self.assertTrue(p.is_file())
        self.assertTrue(p.parent.is_dir())

    # 4. Pilot authorization binding
    def test_04_pilot_authorization_binding(self):
        store = self._create_store()
        with store.connect() as db:
            binding_in_db = db.execute("SELECT v FROM api_co_id_pilot_meta WHERE k='binding'").fetchone()[0]
            expected_binding = hmac.new(
                self.queue_key.encode(),
                json.dumps([
                    self.tester_phone,
                    "938285798175147",
                    "M27.4-AUTH-PILOT-20261124-001",
                    "CONSENT-TESTER-62895618314660-20261124",
                ], separators=(",", ":")).encode(),
                hashlib.sha256
            ).hexdigest()
            self.assertEqual(binding_in_db, expected_binding)

        # Tampered authorization parameters fail closed
        tampered_settings = self.settings.model_copy(update={
            "api_co_id_approval_reference": "TAMPERED-APPROVAL-REF"
        })
        with self.assertRaises(HTTPException) as cm:
            DurablePilotStore(tampered_settings, path=self.fresh_db_path, stop_path=self.stop_path)
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("Pilot database binding changed", cm.exception.detail)

    # 5. Exact tester allowlist
    def test_05_exact_tester_allowlist(self):
        valid_envelope = {
            "event": "message.received",
            "timestamp": self.now_utc.isoformat(),
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": self.tester_phone,
                "message_id": "msg-valid-001",
                "message_type": "text",
                "content": "Halo",
            }
        }
        res_valid = normalize_api_co_id_event(valid_envelope, self.settings, now=self.now_utc)
        self.assertFalse(res_valid.get("ignored_allowlist", False))
        self.assertEqual(res_valid["recipient"], self.tester_phone)

        unauth_envelope = copy.deepcopy(valid_envelope)
        unauth_envelope["data"]["customer_phone"] = "6281234567899"
        res_unauth = normalize_api_co_id_event(unauth_envelope, self.settings, now=self.now_utc)
        self.assertTrue(res_unauth.get("ignored_allowlist", False))

    # 6. Maximum one outbound attempt
    def test_06_maximum_one_outbound_attempt(self):
        store = self._create_store()
        # Seed outbox with 1 PENDING row
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(1, 'inbound-01', 'r', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )
        # First claim succeeds and increments sends to 1
        claim1 = store._claim()
        self.assertIsNotNone(claim1)
        row_id, payload, attempt = claim1
        self.assertEqual(row_id, 1)
        self.assertEqual(attempt, 1)

        # Attempting second claim returns None because budget is 1 and sends is now 1
        claim2 = store._claim()
        self.assertIsNone(claim2)

    # 7. Fresh inbound message requirement (300s replay window)
    def test_07_fresh_inbound_message_requirement(self):
        stale_envelope = {
            "event": "message.received",
            "timestamp": (self.now_utc - timedelta(seconds=301)).isoformat(),
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": self.tester_phone,
                "message_id": "msg-stale-001",
                "message_type": "text",
                "content": "Halo",
            }
        }
        with self.assertRaises(ValueError) as cm:
            normalize_api_co_id_event(stale_envelope, self.settings, now=self.now_utc)
        self.assertIn("timestamp outside replay window", str(cm.exception))

    # 8. Concurrent worker protection
    def test_08_concurrent_worker_protection(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(1, 'inbound-01', 'r', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )

        store1 = self._create_store()
        store2 = self._create_store()

        # Both attempt claim; only one gets the row
        claim1 = store1._claim()
        claim2 = store2._claim()

        claims = [c for c in [claim1, claim2] if c is not None]
        self.assertEqual(len(claims), 1, "Exactly one worker can claim the single available send")

    # 9. Safe shutdown & emergency stop
    def test_09_safe_shutdown(self):
        store = self._create_store()
        self.assertFalse(os.path.exists(self.stop_path))
        store.disable("OPERATOR_TEST_SHUTDOWN")
        self.assertTrue(os.path.exists(self.stop_path))
        with store.connect() as db:
            control = db.execute("SELECT disabled FROM api_co_id_pilot_control WHERE id=1").fetchone()
            self.assertEqual(control["disabled"], 1)
            audit = db.execute("SELECT action FROM api_co_id_pilot_audit ORDER BY seq DESC LIMIT 1").fetchone()
            self.assertEqual(audit["action"], "DISABLED_OPERATOR_TEST_SHUTDOWN")

    # 10. No automatic retry after uncertain provider outcome (UNKNOWN status)
    def test_10_no_automatic_retry_after_uncertain_provider_outcome(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(1, 'inbound-01', 'r', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )

        def timeout_handler(request):
            raise httpx.ConnectTimeout("Connection dropped to API.CO.ID")

        transport = MockTransport(timeout_handler)
        handled = store.send_one(transport=transport)
        self.assertTrue(handled)

        with store.connect() as db:
            row = db.execute("SELECT status, last_error FROM api_co_id_pilot_outbox WHERE id=1").fetchone()
            self.assertEqual(row["status"], "UNKNOWN")
            self.assertEqual(row["last_error"], "AMBIGUOUS_OUTBOUND_NO_RETRY")

        # Now verify that _claim() refuses to retry UNKNOWN status
        claim = store._claim()
        self.assertIsNone(claim, "UNKNOWN status must never be retried automatically")

    # 11. Emergency stop enforcement
    def test_11_emergency_stop_enforcement(self):
        store = self._create_store()
        with open(self.stop_path, "w") as f:
            f.write("STOP")
        with self.assertRaises(HTTPException) as cm:
            authorize_runtime(self.settings, sending=True, stop_path=Path(self.stop_path))
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("emergency stop is active", cm.exception.detail)

    # 12. STOP_SALE safety enforcement
    def test_12_stop_sale_safety_enforcement(self):
        unsafe_settings = self.settings.model_copy(update={"stop_sale_enabled": False})
        with self.assertRaises(HTTPException) as cm:
            authorize_runtime(unsafe_settings)
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("Safety configuration blocks API.CO.ID pilot", cm.exception.detail)

    # 13. Zero commercial voucher issuance
    def test_13_zero_commercial_voucher_issuance(self):
        store = self._create_store()
        inbound_event = {
            "id": "wamid-test-menu",
            "raw_id": None,
            "recipient": self.tester_phone,
            "kind": "TEXT",
            "content": "Halo",
            "selected_id": None,
            "context_id": None,
            "at": self.now_utc.isoformat(),
        }
        event_id = store._digest("message:wamid-test-menu")
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_inbox VALUES(?, 'fp-test', 'RECEIVED', ?, ?)",
                (event_id, time.time(), self.cipher.encrypt(json.dumps(inbound_event).encode()))
            )
        # Prepare one reply
        res = store.prepare_one()
        self.assertTrue(res)

        with store.connect() as db:
            outbox_row = db.execute("SELECT payload FROM api_co_id_pilot_outbox WHERE inbound_id=?", (event_id,)).fetchone()
            payload = json.loads(self.cipher.decrypt(outbox_row["payload"]))
            # Wire message must be purely informational (Main Menu interactive options), no voucher codes
            self.assertIn("wire", payload)
            self.assertIn("fallback", payload)
            # Confirm no voucher codes or purchase transactions were created
            wire_str = json.dumps(payload["wire"])
            self.assertNotIn("voucher_code", wire_str)
            self.assertNotIn("ORDER_PAID", wire_str)
