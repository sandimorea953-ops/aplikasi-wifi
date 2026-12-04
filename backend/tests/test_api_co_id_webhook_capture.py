"""Local-only contract-capture tests; no provider or production connection."""
import hashlib
import hmac
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scripts import api_co_id_webhook_capture as capture_module
from scripts.api_co_id_webhook_capture import CaptureCapacityError, MAX_CAPTURE_COUNT, _persist_sanitized, app


class ApiCoIdWebhookCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="api-co-id-capture-test-")
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "captures.json"
        self.secret = "synthetic-capture-secret-at-least-16"
        self.env = {
            "BICONNECT_CAPTURE_ENABLED": "true",
            "BICONNECT_CAPTURE_WEBHOOK_SECRET": self.secret,
            "BICONNECT_CAPTURE_ALLOWED_RECIPIENT": "6280000000000",
            "BICONNECT_CAPTURE_STORAGE_PATH": str(self.path),
            "BICONNECT_CAPTURE_TTL_SECONDS": "120",
        }

    def payload(self, recipient="6280000000000", message_id="capture-id-1"):
        return json.dumps({
            "event": "message.received", "timestamp": "2026-11-12T00:00:00Z",
            "data": {"message_id": message_id, "customer_phone": recipient,
                     "channel": "whatsapp", "direction": "inbound",
                     "message_type": "interactive", "content": "private customer text",
                     "raw": {"context": {"id": "selected-row-private"}}},
        }).encode()

    def sign(self, body):
        return hmac.new(self.secret.encode(), body, hashlib.sha256).hexdigest()

    def post(self, body, signature=None):
        return TestClient(app).post("/capture/api-co-id", content=body,
                                    headers={"X-Webhook-Signature": signature or self.sign(body)})

    def test_signed_allowlisted_event_is_acknowledged_and_sanitized(self):
        body = self.payload()
        with patch.dict(os.environ, self.env, clear=True):
            response = self.post(body)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("private customer text", self.path.read_text(encoding="utf-8"))
        self.assertNotIn("6280000000000", self.path.read_text(encoding="utf-8"))
        self.assertNotIn("selected-row-private", self.path.read_text(encoding="utf-8"))
        saved = json.loads(self.path.read_text(encoding="utf-8"))[0]
        self.assertEqual(saved["schema"]["data"]["raw"]["context"]["id"], "<STRING_5>")

    def test_bad_signature_and_non_allowlisted_sender_are_rejected_without_capture(self):
        body = self.payload()
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(self.post(body, "0" * 64).status_code, 403)
            ignored = self.post(self.payload("6281111111111"))
            self.assertEqual(ignored.status_code, 200)
            self.assertEqual(ignored.json(), {"accepted": False, "ignored": True})
        self.assertFalse(self.path.exists())

    def test_alternate_signed_sender_path_is_captured_without_wamid(self):
        body = json.dumps({
            "event": "message.received",
            "data": {"from": "+6280000000000", "type": "interactive",
                     "list_reply": {"id": "synthetic-row-id"}},
        }).encode()
        with patch.dict(os.environ, self.env, clear=True):
            response = self.post(body)
        self.assertEqual(response.status_code, 200)
        saved = json.loads(self.path.read_text(encoding="utf-8"))[0]
        self.assertIn("<STRING_", saved["schema"]["data"]["list_reply"]["id"])

    def test_nested_numeric_sender_metadata_matches_allowlist(self):
        body = json.dumps({
            "event": "message.received",
            "data": {"sender": {"number": 6280000000000}, "message": {"type": "text"}},
        }).encode()
        with patch.dict(os.environ, self.env, clear=True):
            response = self.post(body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("accepted"), True)

    def test_provider_observed_event_type_envelope_is_captured(self):
        body = json.dumps({
            "event_type": "message.received",
            "event_id": "synthetic-event-id",
            "timestamp": "synthetic-time",
            "data": {
                "message_id": "synthetic-message-id",
                "customer_id": "synthetic-customer-id",
                "customer_phone": "+6280000000000",
                "direction": "inbound",
                "message_type": "text",
                "content": "synthetic Halo",
                "channel": "whatsapp",
                "phone_number_id": "synthetic-phone-record",
                "business_phone": "synthetic-business-number",
                "raw": {
                    "id": "synthetic-raw-id",
                    "from": "+6280000000000",
                    "timestamp": "synthetic-time",
                    "type": "text",
                    "text": {"body": "synthetic Halo"},
                },
            },
        }).encode()
        with patch.dict(os.environ, self.env, clear=True):
            response = self.post(body)
        self.assertEqual(response.status_code, 200)
        saved = json.loads(self.path.read_text(encoding="utf-8"))[0]
        schema = saved["schema"]
        self.assertEqual(schema["event_type"], "message.received")
        self.assertEqual(schema["data"]["channel"], "whatsapp")
        self.assertEqual(schema["data"]["direction"], "inbound")
        self.assertNotIn("synthetic Halo", self.path.read_text(encoding="utf-8"))
        self.assertNotIn("6280000000000", self.path.read_text(encoding="utf-8"))

    def test_safe_shape_contains_paths_and_types_but_not_values(self):
        shape = capture_module._safe_shape({"data": {"customer_phone": "private-number", "content": "private text"}})
        joined = " ".join(shape)
        self.assertIn("data.customer_phone:str", joined)
        self.assertNotIn("private-number", joined)
        self.assertNotIn("private text", joined)

    def test_signed_unknown_event_is_acknowledged_without_storage(self):
        body = json.dumps({"event": "message.delivered", "data": {}}).encode()
        with patch.dict(os.environ, self.env, clear=True):
            response = self.post(body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"accepted": False, "ignored": True})
        self.assertFalse(self.path.exists())

    def test_disabled_by_default_and_storage_bounded(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.post(self.payload()).status_code, 503)
        for index in range(MAX_CAPTURE_COUNT):
            _persist_sanitized(self.path, {"capture_id": str(index), "schema": {}}, 120)
        with self.assertRaises(CaptureCapacityError):
            _persist_sanitized(self.path, {"capture_id": "overflow", "schema": {}}, 120)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(len(saved), MAX_CAPTURE_COUNT)
        self.assertEqual(saved[-1]["capture_id"], str(MAX_CAPTURE_COUNT - 1))

    def test_duplicate_capture_is_idempotent(self):
        body = self.payload()
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(self.post(body).status_code, 200)
            self.assertEqual(self.post(body).status_code, 200)
        self.assertEqual(len(json.loads(self.path.read_text(encoding="utf-8"))), 1)

    def test_secret_can_be_loaded_from_systemd_credential_file(self):
        secret_path = Path(self.tmp.name) / "webhook_secret"
        secret_path.write_text(self.secret, encoding="utf-8")
        env = {**self.env, "BICONNECT_CAPTURE_WEBHOOK_SECRET_FILE": str(secret_path)}
        env.pop("BICONNECT_CAPTURE_WEBHOOK_SECRET")
        body = self.payload()
        signature = self.sign(body)
        with patch.dict(os.environ, env, clear=True):
            response = self.post(body, signature)
        self.assertEqual(response.status_code, 200)

    def test_secret_credential_symlink_is_rejected(self):
        target = Path(self.tmp.name) / "real_secret"
        target.write_text(self.secret, encoding="utf-8")
        link = Path(self.tmp.name) / "webhook_secret_link"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is unavailable in this Windows environment")
        env = {**self.env, "BICONNECT_CAPTURE_WEBHOOK_SECRET_FILE": str(link)}
        env.pop("BICONNECT_CAPTURE_WEBHOOK_SECRET")
        with patch.dict(os.environ, env, clear=True):
            response = self.post(self.payload())
        self.assertEqual(response.status_code, 503)

    def test_expired_capture_is_removed_on_next_write(self):
        _persist_sanitized(self.path, {"capture_id": "old", "schema": {}}, 60)
        real_time = capture_module.time.time
        with patch.object(capture_module.time, "time", return_value=real_time() + 61):
            _persist_sanitized(self.path, {"capture_id": "new", "schema": {}}, 60)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual([row["capture_id"] for row in saved], ["new"])


if __name__ == "__main__":
    unittest.main()
