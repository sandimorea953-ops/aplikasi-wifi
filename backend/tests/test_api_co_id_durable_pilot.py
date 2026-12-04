"""SQLite-only tests for the integrated API.CO.ID informational pilot path."""
import hashlib
import hmac
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
Settings.model_config["env_file"] = None
from app.main import create_app
from app.integrations.whatsapp.api_co_id_durable_pilot import DurablePilotStore
from app.services.outbox_worker import BiConnectOutboxWorker


class DurableApiCoIdPilotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="biconnect-api-co-pilot-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.db = root / "pilot.sqlite"
        self.stop = root / "pilot.stop"
        self.secret = "offline-webhook-secret"
        self.key = Fernet.generate_key().decode()
        self.settings = Settings(
            _env_file=None, environment="test", stop_sale_enabled=True,
            ruijie_mode="mock", ruijie_production_enabled=False, doku_mode="sandbox",
            api_co_id_mode="PILOT", api_co_id_native_enabled=True,
            api_co_id_native_webhook_mode="PILOT",
            api_co_id_api_key=SecretStr("offline-api-key"),
            api_co_id_webhook_secret=SecretStr(self.secret),
            api_co_id_queue_key=SecretStr(self.key),
            api_co_id_test_recipient=SecretStr("6280000000000"),
            api_co_id_sender_e164=SecretStr("6280000000001"),
            api_co_id_phone_number_id="offline-phone-id",
            api_co_id_approval_reference="offline-approval",
            api_co_id_consent_reference="offline-consent",
            api_co_id_expires_at=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat(),
            api_co_id_pilot_database_path=str(self.db),
            api_co_id_pilot_stop_file=str(self.stop),
        )
        self.store = DurablePilotStore(self.settings)

    def event(self, message_id="msg-1", text="Halo", *, recipient="6280000000000",
              message_type="text", selected_id="ni.test.menu_support",
              reply_kind="list_reply", context_sender="6280000000001",
              raw_id=None, timestamp=None, context_id="provider-parent-id"):
        timestamp = timestamp or datetime.now(timezone.utc).isoformat()
        raw_id = raw_id or f"wamid.{message_id}"
        data = {"message_id": message_id, "customer_phone": recipient, "channel": "whatsapp",
                "direction": "inbound", "message_type": message_type,
                "phone_number_id": "offline-phone-id",
                "raw": {"id": raw_id, "from": recipient, "timestamp": timestamp,
                        "type": message_type}}
        if message_type == "text":
            data["content"] = text
            data["raw"]["text"] = {"body": text}
        elif message_type == "interactive":
            data["content"] = text
            data["raw"]["interactive"] = {
                reply_kind: {"id": selected_id, "title": text},
            }
            data["raw"]["context"] = {"from": context_sender, "id": context_id}
        return json.dumps({"event_type": "message.received", "event_id": "wrapper-event-id",
                           "timestamp": timestamp, "data": data}).encode()

    def current_state(self):
        recipient_key = self.store._digest("recipient:6280000000000")
        with self.store.connect() as db:
            row = db.execute("SELECT state FROM api_co_id_pilot_sessions WHERE recipient=?", (recipient_key,)).fetchone()
        return json.loads(self.store.cipher.decrypt(row["state"])) if row else None

    def sign(self, body):
        return hmac.new(self.secret.encode(), body, hashlib.sha256).hexdigest()

    def transport(self, handler):
        return httpx.MockTransport(handler)

    def test_webhook_auth_allowlist_and_duplicate_are_atomic(self):
        body = self.event()
        with self.assertRaises(Exception) as raised:
            self.store.enqueue(body, "0" * 64)
        self.assertEqual(getattr(raised.exception, "status_code", None), 403)
        outsider = self.event(recipient="6281111111111")
        self.assertEqual(self.store.enqueue(outsider, self.sign(outsider))["status"], "IGNORED_OUTSIDE_ALLOWLIST")
        self.assertEqual(self.store.enqueue(body, self.sign(body))["status"], "RECEIVED")
        self.assertTrue(self.store.enqueue(body, self.sign(body))["duplicate"])
        conflict = self.event(text="Paket")
        with self.assertRaises(Exception) as raised:
            self.store.enqueue(conflict, self.sign(conflict))
        self.assertEqual(getattr(raised.exception, "status_code", None), 409)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM api_co_id_pilot_inbox").fetchone()[0], 1)

    def test_public_route_acknowledges_only_after_durable_enqueue(self):
        app = create_app(self.settings)
        body = self.event()
        with TestClient(app) as client:
            good = client.post("/webhooks/api-co-id/native", content=body,
                               headers={"X-Webhook-Signature": self.sign(body)})
            self.assertEqual(good.status_code, 200)
            self.assertEqual(good.json()["status"], "RECEIVED")
            bad = client.post("/webhooks/api-co-id/native", content=self.event("bad"),
                              headers={"X-Webhook-Signature": "0" * 64})
            self.assertEqual(bad.status_code, 403)
        no_key = self.settings.model_copy(update={"api_co_id_api_key": None})
        with TestClient(create_app(no_key)) as client:
            no_key_body = self.event("no-key")
            failed = client.post("/webhooks/api-co-id/native", content=no_key_body,
                                 headers={"X-Webhook-Signature": self.sign(no_key_body)})
            self.assertEqual(failed.status_code, 503)

    def test_queue_storage_failure_never_returns_success_ack(self):
        blocked = self.settings.model_copy(update={"api_co_id_pilot_database_path": str(Path(self.temp.name))})
        app = create_app(blocked)
        body = self.event()
        with TestClient(app) as client:
            response = client.post("/webhooks/api-co-id/native", content=body,
                                   headers={"X-Webhook-Signature": self.sign(body)})
        self.assertEqual(response.status_code, 503)

    def test_atomic_prepare_emits_native_list_and_survives_restart(self):
        body = self.event(text="Paket")
        self.store.enqueue(body, self.sign(body))
        self.assertTrue(self.store.prepare_one())
        restarted = DurablePilotStore(self.settings)
        body2 = self.event("msg-2", "2")
        restarted.enqueue(body2, self.sign(body2))
        self.assertTrue(restarted.prepare_one())
        with restarted.connect() as db:
            rows = db.execute("SELECT payload FROM api_co_id_pilot_outbox ORDER BY id").fetchall()
        values = [json.loads(restarted.cipher.decrypt(row[0])) for row in rows]
        self.assertEqual(values[0]["wire"]["type"], "list")
        self.assertEqual(values[1]["wire"]["type"], "button")
        self.assertIn("14HARI_50GB", values[1]["fallback"])
        self.assertNotIn(b"6280000000000", self.db.read_bytes())

    def test_unsupported_text_event_is_ignored_without_holding_queue(self):
        body_unknown = self.event("msg-unknown", text="random xyz")
        self.store.enqueue(body_unknown, self.sign(body_unknown))
        body_good = self.event("msg-good", text="Halo")
        self.store.enqueue(body_good, self.sign(body_good))
        # First prepare should catch ProviderProblem and mark IGNORED_UNSUPPORTED
        self.assertTrue(self.store.prepare_one())
        with self.store.connect() as db:
            row = db.execute("SELECT status FROM api_co_id_pilot_inbox WHERE id=?",
                             (self.store._digest("message:msg-unknown"),)).fetchone()
            self.assertEqual(row["status"], "IGNORED_UNSUPPORTED")
        # Second prepare should immediately process "Halo"
        self.assertTrue(self.store.prepare_one())
        with self.store.connect() as db:
            row_good = db.execute("SELECT status FROM api_co_id_pilot_inbox WHERE id=?",
                                  (self.store._digest("message:msg-good"),)).fetchone()
            self.assertEqual(row_good["status"], "PREPARED")
            outbox = db.execute("SELECT COUNT(*) FROM api_co_id_pilot_outbox WHERE status='PENDING'").fetchone()
            self.assertEqual(outbox[0], 1)

    def test_outbound_native_button_and_text_fallback_use_documented_payload(self):
        body = self.event(text="Halo")
        self.store.enqueue(body, self.sign(body)); self.store.prepare_one()
        calls = []
        def handler(req):
            calls.append(json.loads(req.content))
            status = 400 if len(calls) == 1 else 200
            return httpx.Response(status, json={"success": status == 200,
                "data": {"message_id": "offline-provider-id"} if status == 200 else {}})
        self.assertTrue(self.store.send_one(transport=self.transport(handler)))
        self.assertEqual(calls[0]["message_type"], "interactive")
        self.assertEqual(calls[1]["message_type"], "text")
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM api_co_id_pilot_outbox").fetchone()[0], "ACCEPTED")

    def test_429_backoff_survives_restart_and_retries_only_explicit_rejection(self):
        body = self.event(); self.store.enqueue(body, self.sign(body)); self.store.prepare_one()
        first = self.transport(lambda req: httpx.Response(429, headers={"Retry-After": "30"}))
        self.assertTrue(self.store.send_one(transport=first))
        with DurablePilotStore(self.settings).connect() as db:
            row = db.execute("SELECT status,attempts,next_attempt FROM api_co_id_pilot_outbox").fetchone()
            self.assertEqual((row["status"], row["attempts"]), ("RETRY", 1))
            self.assertGreater(row["next_attempt"], datetime.now(timezone.utc).timestamp()+20)
            db.execute("UPDATE api_co_id_pilot_outbox SET next_attempt=0")
        restarted = DurablePilotStore(self.settings)
        success = self.transport(lambda req: httpx.Response(200, json={"success": True, "data": {"message_id": "retry-id"}}))
        self.assertTrue(restarted.send_one(transport=success))
        with restarted.connect() as db:
            self.assertEqual(tuple(db.execute("SELECT status,attempts FROM api_co_id_pilot_outbox").fetchone()), ("ACCEPTED", 2))

    def test_ambiguous_timeout_and_crash_after_claim_are_never_resent(self):
        body = self.event(); self.store.enqueue(body, self.sign(body)); self.store.prepare_one()
        count = [0]
        def timeout(_request):
            count[0] += 1
            raise httpx.ReadTimeout("offline timeout")
        self.assertTrue(self.store.send_one(transport=self.transport(timeout)))
        self.assertFalse(DurablePilotStore(self.settings).send_one(transport=self.transport(timeout)))
        self.assertEqual(count[0], 1)
        body2 = self.event("msg-2", "Paket"); self.store.enqueue(body2, self.sign(body2)); self.store.prepare_one()
        with self.store.connect() as db:
            db.execute("UPDATE api_co_id_pilot_outbox SET status='SENDING' WHERE inbound_id=?", (self.store._digest("message:msg-2"),))
        self.assertFalse(DurablePilotStore(self.settings).send_one(transport=self.transport(timeout)))
        self.assertEqual(count[0], 1)

    def test_provider_captured_list_and_button_replies_follow_persistent_session(self):
        fixture = json.loads((Path(__file__).parent / "fixtures" / "api_co_id_interactive_reply_shape.json").read_text())
        list_shape = fixture["list_reply_capture"]["data"]["raw"]
        button_shape = fixture["button_reply_capture"]["data"]["raw"]
        self.assertEqual(list_shape["type"], "interactive")
        self.assertIn("list_reply", list_shape["interactive"])
        self.assertNotIn("button_reply", list_shape["interactive"])
        self.assertIn("button_reply", button_shape["interactive"])
        self.assertNotIn("list_reply", button_shape["interactive"])

        hello = self.event("hello-1", "Halo")
        self.store.enqueue(hello, self.sign(hello))
        self.assertTrue(self.store.prepare_one())
        menu_state = self.current_state()
        list_id = "ni." + menu_state["context"] + ".menu_support"
        list_reply = self.event("list-reply-1", "Bantuan", message_type="interactive",
                                selected_id=list_id, reply_kind="list_reply")
        self.assertEqual(self.store.enqueue(list_reply, self.sign(list_reply))["status"], "RECEIVED")
        self.assertTrue(DurablePilotStore(self.settings).prepare_one())

        button_state = self.current_state()
        self.assertEqual(button_state["reply_kind"], "BUTTON_REPLY")
        button_id = "ni." + button_state["context"] + ".back"
        button_reply = self.event("button-reply-1", "Kembali", message_type="interactive",
                                  selected_id=button_id, reply_kind="button_reply")
        self.assertEqual(self.store.enqueue(button_reply, self.sign(button_reply))["status"], "RECEIVED")
        self.assertTrue(self.store.prepare_one())
        with self.store.connect() as db:
            statuses = [row[0] for row in db.execute("SELECT status FROM api_co_id_pilot_inbox ORDER BY created")]
            self.assertEqual(statuses, ["PREPARED", "PREPARED", "PREPARED"])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM api_co_id_pilot_outbox").fetchone()[0], 3)

    def test_forged_and_stale_selections_are_rejected_before_queueing(self):
        hello = self.event("hello-1", "Halo")
        self.store.enqueue(hello, self.sign(hello)); self.store.prepare_one()
        original_state = self.current_state()
        original_id = "ni." + original_state["context"] + "." + original_state["actions"][0]
        forged = self.event("forged-1", "Pilihan", message_type="interactive", selected_id="ni.forged.action")
        self.assertEqual(self.store.enqueue(forged, self.sign(forged))["status"], "REJECTED_SELECTION")

        new_text = self.event("hello-2", "Halo")
        self.store.enqueue(new_text, self.sign(new_text)); self.store.prepare_one()
        stale = self.event("stale-1", "Pilihan", message_type="interactive", selected_id=original_id)
        self.assertEqual(self.store.enqueue(stale, self.sign(stale))["status"], "REJECTED_SELECTION")
        self.assertFalse(self.store.prepare_one())
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM api_co_id_pilot_outbox").fetchone()[0], 2)

    def test_expired_session_and_wrong_interactive_context_are_rejected(self):
        hello = self.event("hello-1", "Halo")
        self.store.enqueue(hello, self.sign(hello)); self.store.prepare_one()
        state = self.current_state()
        selected = "ni." + state["context"] + "." + state["actions"][0]
        state["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        recipient_key = self.store._digest("recipient:6280000000000")
        with self.store.connect() as db:
            db.execute("UPDATE api_co_id_pilot_sessions SET state=? WHERE recipient=?",
                       (self.store.cipher.encrypt(json.dumps(state).encode()), recipient_key))
        expired = self.event("expired-1", "Pilihan", message_type="interactive", selected_id=selected)
        self.assertEqual(self.store.enqueue(expired, self.sign(expired))["status"], "REJECTED_SELECTION")

        wrong_context = self.event("wrong-context-1", "Pilihan", message_type="interactive",
                                   selected_id=selected, context_sender="6280000000009")
        with self.assertRaises(Exception) as raised:
            self.store.enqueue(wrong_context, self.sign(wrong_context))
        self.assertEqual(getattr(raised.exception, "status_code", None), 422)
        confused_ids = self.event("confused-context-1", "Pilihan", message_type="interactive",
                                  selected_id=selected, context_id="confused-context-1")
        with self.assertRaises(Exception) as raised:
            self.store.enqueue(confused_ids, self.sign(confused_ids))
        self.assertEqual(getattr(raised.exception, "status_code", None), 422)

    def test_raw_provider_id_alias_deduplicates_across_wrapper_ids(self):
        stamp = datetime.now(timezone.utc).isoformat()
        first = self.event("wrapper-1", "Halo", timestamp=stamp, raw_id="wamid.same-provider-message")
        second_data = json.loads(first)
        second_data["data"]["message_id"] = "wrapper-2"
        second_data["event_id"] = "different-wrapper-event"
        second = json.dumps(second_data).encode()
        self.assertEqual(self.store.enqueue(first, self.sign(first))["status"], "RECEIVED")
        duplicate = self.store.enqueue(second, self.sign(second))
        self.assertTrue(duplicate["duplicate"])
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM api_co_id_pilot_inbox").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM api_co_id_pilot_inbox_aliases").fetchone()[0], 1)

    def test_additive_schema_upgrade_preserves_existing_rows_and_is_idempotent(self):
        old_db = Path(self.temp.name) / "old-pilot.sqlite"
        db = sqlite3.connect(old_db)
        try:
            db.execute("CREATE TABLE api_co_id_pilot_inbox(id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,status TEXT NOT NULL,created REAL NOT NULL,payload BLOB NOT NULL)")
            db.execute("INSERT INTO api_co_id_pilot_inbox VALUES('old-id','old-fingerprint','RECEIVED',1.0,X'00')")
            db.commit()
        finally:
            db.close()
        settings = self.settings.model_copy(update={"api_co_id_pilot_database_path": str(old_db)})
        migrated = DurablePilotStore(settings)
        DurablePilotStore(settings)
        db = sqlite3.connect(old_db)
        try:
            self.assertEqual(db.execute("SELECT id,status FROM api_co_id_pilot_inbox").fetchone(), ("old-id", "RECEIVED"))
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_co_id_pilot_inbox_aliases'").fetchone())
        finally:
            db.close()
        self.assertTrue(migrated.path.exists())

    def test_persistent_budget_rate_limit_and_emergency_disable(self):
        with self.store.connect() as db:
            db.execute("UPDATE api_co_id_pilot_control SET sends=3,window_at=?,window_count=3 WHERE id=1",
                       (datetime.now(timezone.utc).timestamp(),))
        body = self.event(); self.store.enqueue(body, self.sign(body)); self.store.prepare_one()
        self.assertFalse(self.store.send_one(transport=self.transport(lambda req: httpx.Response(200))))
        self.store.disable("test")
        after_stop = self.event("after-stop")
        with self.assertRaises(Exception) as raised:
            self.store.enqueue(after_stop, self.sign(after_stop))
        self.assertEqual(getattr(raised.exception, "status_code", None), 503)

    def test_emergency_stop_file_is_written_before_sqlite_update(self):
        self.store.path = Path(self.temp.name)
        with self.assertRaises(Exception):
            self.store.disable("disk_error")
        self.assertTrue(self.stop.exists())

    def test_business_outbox_is_held_in_informational_pilot_mode(self):
        store = Mock()
        worker = BiConnectOutboxWorker(settings=self.settings, store=store)
        result = worker.process_once()
        self.assertEqual(result["scanned"], 0)
        store.get_pending_notifications.assert_not_called()
        store.claim_pending_notification.assert_not_called()
        store.record_worker_heartbeat.assert_called_once()

    def test_business_outbox_is_held_when_pilot_flags_are_incomplete(self):
        settings = self.settings.model_copy(update={"api_co_id_native_enabled": False})
        store = Mock()
        worker = BiConnectOutboxWorker(settings=settings, store=store)
        worker.process_once()
        store.get_pending_notifications.assert_not_called()
        self.assertEqual(store.record_worker_heartbeat.call_args.kwargs["wa_mode"], "PILOT_BLOCKED")

    def test_http_200_records_accepted_not_delivered(self):
        body = self.event(text="Halo")
        self.store.enqueue(body, self.sign(body))
        self.store.prepare_one()
        handler = lambda req: httpx.Response(200, json={"success": True, "data": {"message_id": "test-prov-101"}})
        self.assertTrue(self.store.send_one(transport=self.transport(handler)))
        with self.store.connect() as db:
            row = db.execute("SELECT status, last_error, provider_id FROM api_co_id_pilot_outbox").fetchone()
            self.assertEqual(row["status"], "ACCEPTED")
            self.assertIsNone(row["last_error"])
            self.assertEqual(self.store.cipher.decrypt(row["provider_id"]).decode(), "test-prov-101")

    def test_delivery_receipt_transitions_to_delivered_and_read(self):
        body = self.event(text="Halo")
        self.store.enqueue(body, self.sign(body))
        self.store.prepare_one()
        self.store.send_one(transport=self.transport(lambda req: httpx.Response(200, json={"success": True, "data": {"message_id": "prov-msg-rec-1"}})))
        # Webhook receives message.delivered receipt
        deliv_event = {
            "event_type": "message.delivered",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": {"message_id": "prov-msg-rec-1", "channel": "whatsapp", "status": "DELIVERED"}
        }
        deliv_body = json.dumps(deliv_event).encode()
        ack = self.store.enqueue(deliv_body, self.sign(deliv_body))
        self.assertEqual(ack["status"], "RECEIPT_DELIVERED")
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM api_co_id_pilot_outbox").fetchone()[0], "DELIVERED")
        # Webhook receives message.read receipt
        read_event = {
            "event_type": "message.read",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": {"message_id": "prov-msg-rec-1", "channel": "whatsapp", "status": "READ"}
        }
        read_body = json.dumps(read_event).encode()
        ack_read = self.store.enqueue(read_body, self.sign(read_body))
        self.assertEqual(ack_read["status"], "RECEIPT_READ")
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM api_co_id_pilot_outbox").fetchone()[0], "READ")

    def test_account_restriction_131031_receipt_suspends_pilot_fail_closed(self):
        body = self.event(text="Halo")
        self.store.enqueue(body, self.sign(body))
        self.store.prepare_one()
        self.store.send_one(transport=self.transport(lambda req: httpx.Response(200, json={"success": True, "data": {"message_id": "prov-msg-131031"}})))
        failed_event = {
            "event_type": "message.failed",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": {
                "message_id": "prov-msg-131031",
                "channel": "whatsapp",
                "error": {"code": "131031", "message": "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."}
            }
        }
        failed_body = json.dumps(failed_event).encode()
        ack = self.store.enqueue(failed_body, self.sign(failed_body))
        self.assertEqual(ack["status"], "RECEIPT_FAILED")
        with self.store.connect() as db:
            row = db.execute("SELECT status, last_error FROM api_co_id_pilot_outbox").fetchone()
            self.assertEqual(row["status"], "FAILED")
            self.assertIn("131031", row["last_error"])
            ctrl = db.execute("SELECT disabled FROM api_co_id_pilot_control WHERE id=1").fetchone()
            self.assertEqual(ctrl["disabled"], 1)
        self.assertTrue(self.stop.exists())

    def test_conversation_reconciliation_detects_131031_and_suspends(self):
        body = self.event(text="Halo")
        self.store.enqueue(body, self.sign(body))
        self.store.prepare_one()
        self.store.send_one(transport=self.transport(lambda req: httpx.Response(200, json={"success": True, "data": {"message_id": "reconcile-131031"}})))
        # Mock conversation GET endpoint returning FAILED with 131031
        conv_response = {
            "success": True,
            "data": {
                "messages": [
                    {
                        "id": "reconcile-131031",
                        "status": "FAILED",
                        "error": {"code": "131031", "message": "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."}
                    }
                ]
            }
        }
        handler = lambda req: httpx.Response(200, json=conv_response)
        res = self.store.reconcile_outbox(transport=self.transport(handler))
        self.assertEqual(res["updated"], 1)
        self.assertTrue(res["account_locked"])
        with self.store.connect() as db:
            row = db.execute("SELECT status, last_error FROM api_co_id_pilot_outbox").fetchone()
            self.assertEqual(row["status"], "FAILED")
            ctrl = db.execute("SELECT disabled FROM api_co_id_pilot_control WHERE id=1").fetchone()
            self.assertEqual(ctrl["disabled"], 1)
        self.assertTrue(self.stop.exists())

    def test_terminal_and_ambiguous_states_never_resent(self):
        with self.store.connect() as db:
            db.execute("INSERT INTO api_co_id_pilot_outbox(inbound_id, recipient, payload, status, attempts, next_attempt) "
                       "VALUES('inb-1', 'rec-1', ?, 'FAILED', 1, 0), "
                       "('inb-2', 'rec-2', ?, 'UNKNOWN', 1, 0), "
                       "('inb-3', 'rec-3', ?, 'ACCEPTED', 1, 0), "
                       "('inb-4', 'rec-4', ?, 'DELIVERED', 1, 0)",
                       (self.store.cipher.encrypt(b"{}"), self.store.cipher.encrypt(b"{}"),
                        self.store.cipher.encrypt(b"{}"), self.store.cipher.encrypt(b"{}")))
        # Claim should return None because none of these are PENDING or RETRY
        claim = self.store._claim()
        self.assertIsNone(claim)

    def test_selection_mismatch_classified_as_rejected_selection(self):
        # Enqueue list reply without active session -> should be REJECTED_SELECTION
        event_raw = self.event("msg-stale", message_type="interactive", selected_id="ni.badcontext.menu_buy")
        ack = self.store.enqueue(event_raw, self.sign(event_raw))
        self.assertEqual(ack["status"], "REJECTED_SELECTION")
        with self.store.connect() as db:
            row = db.execute("SELECT status FROM api_co_id_pilot_inbox WHERE id=?",
                             (self.store._digest("message:msg-stale"),)).fetchone()
            self.assertEqual(row["status"], "REJECTED_SELECTION")


if __name__ == "__main__":
    unittest.main()
