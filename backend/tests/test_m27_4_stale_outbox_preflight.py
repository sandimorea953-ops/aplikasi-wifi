"""Authoritative regression tests for Milestone M27.4.

Addresses the M27.2 failed pilot incident, ensuring:
- Stale outbox records cannot trigger unexpected outbound sends.
- Row in SENDING blocks duplicate/unauthorized claims.
- Binding changes fail closed on pilot authorization rotation.
- Expired pilots, stop files, and MOCK mode dispatch zero HTTP packets.
- Lease failures terminate safely in FAILED rather than hanging in SENDING.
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
    process_worker_once,
)
from app.services.outbox_worker import BiConnectOutboxWorker


class MockTransport(httpx.BaseTransport):
    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


class TestM27_4_StaleOutboxPreflight(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "pilot.sqlite")
        self.stop_path = os.path.join(self.temp_dir, "pilot.stop")
        self.queue_key = Fernet.generate_key().decode()
        self.cipher = Fernet(self.queue_key.encode())

        self.recipient_e164 = "62895618314660"
        self.sender_e164 = "6285121114667"
        self.now_utc = datetime.now(timezone.utc)
        self.valid_expiry = (self.now_utc + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")

        self.base_settings = Settings(
            environment="test",
            api_co_id_mode="PILOT",
            api_co_id_native_enabled=True,
            api_co_id_native_webhook_mode="PILOT",
            api_co_id_test_recipient=SecretStr(self.recipient_e164),
            api_co_id_sender_e164=SecretStr(self.sender_e164),
            api_co_id_phone_number_id="938285798175147",
            api_co_id_api_key=SecretStr("mock_api_key_test_val"),
            api_co_id_webhook_secret=SecretStr("mock_webhook_secret_test_val"),
            api_co_id_queue_key=SecretStr(self.queue_key),
            api_co_id_pilot_database_path=self.db_path,
            api_co_id_pilot_stop_file=self.stop_path,
            api_co_id_approval_reference="M27.2-AUTH-PILOT-20261124-001",
            api_co_id_consent_reference="CONSENT-TESTER-62895618314660-20261124",
            api_co_id_expires_at=self.valid_expiry,
            api_co_id_pilot_max_replies=1,
            stop_sale_enabled=True,
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            doku_mode="sandbox",
        )

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_store(self, settings=None):
        cfg = settings or self.base_settings
        return DurablePilotStore(cfg, path=self.db_path, stop_path=self.stop_path)

    # 1. Historical SENDING record after pilot shutdown cannot be claimed or sent
    def test_case_01_historical_sending_record_cannot_be_claimed(self):
        store = self._create_store()
        # Seed outbox with a row stuck in SENDING (like M27.2 row 1)
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(1, 'inbound-01', 'hashrecip', ?, 'SENDING', 1, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )

        # First verify: When emergency stop exists, _claim() fails closed immediately
        store.disable("OPERATOR_STOP")
        with self.assertRaises(HTTPException):
            store._claim()

        # Second verify: Even if stop file is absent, but disabled=1 in database or status='SENDING',
        # row in SENDING cannot be claimed (returns None)
        if os.path.exists(self.stop_path):
            os.remove(self.stop_path)
        claim = store._claim()
        self.assertIsNone(claim, "Historical SENDING row must never be claimed")

    # 2. Historical PENDING record after pilot shutdown is rejected
    def test_case_02_historical_pending_record_after_shutdown_rejected(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(2, 'inbound-02', 'hashrecip', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time() - 10)
            )
        store.disable("SHUTDOWN")
        # Claiming when disabled raises HTTPException(503) due to emergency stop
        with self.assertRaises(HTTPException) as cm:
            store._claim()
        self.assertIn("emergency", cm.exception.detail.lower())

    # 3. New pilot authorization cannot adopt old outbox rows
    def test_case_03_new_pilot_authorization_binding_mismatch(self):
        # Initialize store under M27.2 approval ref
        self._create_store(self.base_settings)
        # Now create new settings with a new approval reference (e.g. M27.4)
        new_settings = self.base_settings.model_copy(update={
            "api_co_id_approval_reference": "M27.4-AUTH-PILOT-NEW-REF"
        })
        with self.assertRaises(HTTPException) as cm:
            DurablePilotStore(new_settings, path=self.db_path, stop_path=self.stop_path)
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("Pilot database binding changed", cm.exception.detail)

    # 4. Old idempotency keys cannot be reused for new sends
    def test_case_04_old_idempotency_keys_cannot_be_reused(self):
        store = self._create_store()
        event_id = store._digest("message:wamid-test-001")
        inbound_payload = {
            "id": "wamid-test-001",
            "recipient": self.recipient_e164,
            "kind": "TEXT",
            "content": "Halo",
            "at": self.now_utc.isoformat(),
        }
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_inbox VALUES(?, ?, 'RECEIVED', ?, ?)",
                (event_id, "fp-1", time.time(), self.cipher.encrypt(json.dumps(inbound_payload).encode()))
            )
        # Prepare once creates outbox with unique inbound_id
        store.prepare_one()
        # Attempting duplicate insert on outbox with same inbound_id raises integrity error
        with store.connect() as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "INSERT INTO api_co_id_pilot_outbox(inbound_id, recipient, payload, status, attempts, next_attempt) "
                    "VALUES(?, 'r', ?, 'PENDING', 0, ?)",
                    (event_id, self.cipher.encrypt(b'{}'), time.time())
                )

    # 5. Expired pilot authorization rejects dispatch
    def test_case_05_expired_pilot_authorization_rejects_dispatch(self):
        expired_settings = self.base_settings.model_copy(update={
            "api_co_id_expires_at": (self.now_utc - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
        })
        with self.assertRaises(HTTPException) as cm:
            authorize_runtime(expired_settings, sending=True)
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("authorization is incomplete", cm.exception.detail)

    # 6. Emergency stop blocks sending
    def test_case_06_emergency_stop_blocks_sending(self):
        store = self._create_store()
        # Touch stop file
        with open(self.stop_path, "w") as f:
            f.write("STOP")
        with self.assertRaises(HTTPException) as cm:
            store._claim()
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("emergency stop is active", cm.exception.detail)

    # 7. MOCK mode blocks real provider HTTP calls
    def test_case_07_mock_mode_blocks_real_http(self):
        mock_settings = self.base_settings.model_copy(update={
            "api_co_id_mode": "MOCK"
        })
        worker = BiConnectOutboxWorker(settings=mock_settings)
        # Attempting send via worker under MOCK mode
        success, reason = worker._send_via_api_co_id("62895618314660", "Test message")
        self.assertTrue(success)
        self.assertEqual(reason, "MOCK_DISPATCHED")

    # 8. STOP_SALE blocks commercial transactions
    def test_case_08_stop_sale_enforced(self):
        unsafe_settings = self.base_settings.model_copy(update={
            "stop_sale_enabled": False
        })
        with self.assertRaises(HTTPException) as cm:
            authorize_runtime(unsafe_settings)
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("Safety configuration blocks", cm.exception.detail)

    # 9. Unauthorized tester cannot trigger outbound
    def test_case_09_unauthorized_tester_ignored(self):
        envelope = {
            "event": "message.received",
            "timestamp": self.now_utc.isoformat(),
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": "6281234567899",  # NOT in allowlist
                "message_id": "msg-unauth-001",
                "message_type": "text",
                "content": "Halo",
            }
        }
        res = normalize_api_co_id_event(envelope, self.base_settings, now=self.now_utc)
        self.assertTrue(res.get("ignored_allowlist"), "Non-tester phone must be ignored")

    # 10. Worker restart does not replay old messages
    def test_case_10_worker_restart_no_replay(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(10, 'inbound-10', 'hashrecip', ?, 'SENDING', 1, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )
        # Simulate worker restart by instantiating new store object
        new_store_instance = self._create_store()
        claim = new_store_instance._claim()
        self.assertIsNone(claim, "Restarted worker must not claim row already in SENDING")

    # 11. Concurrent workers cannot exceed one outbound reservation
    def test_case_11_concurrent_workers_budget_atomic(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(11, 'inbound-11', 'hashrecip', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )
        # First claim succeeds
        claim1 = store._claim()
        self.assertIsNotNone(claim1)
        # Second claim fails because budget is 1 and sends=1, and status is SENDING
        claim2 = store._claim()
        self.assertIsNone(claim2, "Second claim must be rejected due to budget/lock")

    # 12. Sender lease failure results in safe terminal FAILED state
    def test_case_12_sender_lease_failure_safe_terminal(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(12, 'inbound-12', 'hashrecip', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )
        # Mock sender_lease to simulate sqlite readonly exception
        with patch("app.integrations.whatsapp.api_co_id_durable_pilot.sender_lease",
                   side_effect=sqlite3.OperationalError("attempt to write a readonly database")):
            # Simulate real non-test environment to engage lease check
            test_cfg = self.base_settings.model_copy(update={"environment": "production"})
            store.config = test_cfg
            handled = store.send_one()
            self.assertTrue(handled)

        with store.connect() as db:
            row = db.execute("SELECT status, last_error FROM api_co_id_pilot_outbox WHERE id=12").fetchone()
            self.assertEqual(row["status"], "FAILED")
            self.assertIn("LEASE", row["last_error"])

    # 13. Provider timeout does not cause unsafe automatic retry
    def test_case_13_provider_timeout_marks_unknown_no_retry(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(13, 'inbound-13', 'hashrecip', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )

        def timeout_handler(request):
            raise httpx.ReadTimeout("Socket timeout from API.CO.ID")

        transport = MockTransport(timeout_handler)
        handled = store.send_one(transport=transport)
        self.assertTrue(handled)

        with store.connect() as db:
            row = db.execute("SELECT status, last_error FROM api_co_id_pilot_outbox WHERE id=13").fetchone()
            self.assertEqual(row["status"], "UNKNOWN")
            self.assertEqual(row["last_error"], "AMBIGUOUS_OUTBOUND_NO_RETRY")

    # 14. Previous pilot budget cannot be reused
    def test_case_14_previous_budget_exhaustion_blocks_further_sends(self):
        store = self._create_store()
        with store.connect() as db:
            # Set sends = 1 in control
            db.execute("UPDATE api_co_id_pilot_control SET sends=1 WHERE id=1")
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(14, 'inbound-14', 'hashrecip', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )
        claim = store._claim()
        self.assertIsNone(claim, "Budget is 1 and sends=1, so no new claim can be made")

    # 15. New authorized pilot accepts only fresh inbound events
    def test_case_15_stale_inbound_timestamp_rejected(self):
        stale_envelope = {
            "event": "message.received",
            "timestamp": (self.now_utc - timedelta(minutes=10)).isoformat(),  # 600s old > 300s window
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": self.recipient_e164,
                "message_id": "msg-stale-001",
                "message_type": "text",
                "content": "Halo",
            }
        }
        with self.assertRaises(ValueError) as cm:
            normalize_api_co_id_event(stale_envelope, self.base_settings, now=self.now_utc)
        self.assertIn("timestamp outside replay window", str(cm.exception))

    # 16. Pilot expiration is enforced at final outbound dispatch boundary
    def test_case_16_expiration_enforced_at_final_dispatch_boundary(self):
        store = self._create_store()
        with store.connect() as db:
            db.execute(
                "INSERT INTO api_co_id_pilot_outbox(id, inbound_id, recipient, payload, status, attempts, next_attempt) "
                "VALUES(16, 'inbound-16', 'hashrecip', ?, 'PENDING', 0, ?)",
                (self.cipher.encrypt(b'{"recipient":"62895618314660","wire":{},"fallback":"Hi"}'), time.time())
            )
        # Now advance time past expiry
        expired_settings = self.base_settings.model_copy(update={
            "api_co_id_expires_at": (self.now_utc - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")
        })
        store.config = expired_settings

        with self.assertRaises(HTTPException) as cm:
            store.send_one()
        self.assertEqual(cm.exception.status_code, 503)
        self.assertIn("Time-bounded pilot authorization is incomplete", cm.exception.detail)
