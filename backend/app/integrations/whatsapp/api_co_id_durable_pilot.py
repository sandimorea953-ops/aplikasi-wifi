"""Durable, single-recipient, information-only API.CO.ID pilot.

Inbound text and interactive list/button reply envelopes are normalized using
the observed authenticated provider captures and schema-only fixtures. Selected
actions are accepted only against the active persisted session. Ambiguous
outbound POST outcomes are never retried automatically.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.integrations.whatsapp.api_co_id import verify_signature, ProviderProblem
from app.integrations.whatsapp.channel_registry import sender_lease
from app.integrations.whatsapp.native_information import Inbound, compose

MAX_BODY = 65536
PILOT_BUDGET = 30
PILOT_WINDOW_SECONDS = 60
MAX_ATTEMPTS = 4
_ROOT = Path(__file__).resolve().parents[4]
_DEFAULT_DB = _ROOT / ".private" / "api-co-id-pilot.sqlite"
_DEFAULT_STOP = _ROOT / ".private" / "api-co-id-pilot.stop"
_SEND_URL = "https://chat.api.co.id/api/v1/public/messages/send"


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _expiry(config) -> datetime:
    try:
        value = datetime.fromisoformat(config.api_co_id_expires_at.replace("Z", "+00:00"))
        now = _now()
        if value.tzinfo is None or not now < value <= now + timedelta(hours=1):
            raise ValueError()
        return value.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError):
        raise HTTPException(503, "Time-bounded pilot authorization is incomplete") from None


def normalize_api_co_id_event(envelope: dict, config, *, now: datetime | None = None) -> dict:
    """Normalize the provider's observed public envelope without trusting labels.

    API.CO.ID interactive replies were captured as data.raw.interactive.list_reply
    or button_reply, with the selected ID under the respective object's `id`.
    The raw body must already have passed HMAC verification before this parser is used.
    """
    if not isinstance(envelope, dict):
        raise ValueError("invalid envelope")
    event_values = [envelope[k] for k in ("event", "event_type") if k in envelope]
    if not event_values or any(v != "message.received" for v in event_values):
        if event_values and all(v in {"message.sent", "message.delivered", "message.read", "message.failed"} for v in event_values):
            return {"status_receipt": True, "event": event_values[0]}
        raise ValueError("invalid event type")
    data = envelope.get("data")
    if not isinstance(data, dict) or data.get("channel") != "whatsapp" or data.get("direction") != "inbound":
        raise ValueError("invalid direction or channel")
    recipient = data.get("customer_phone")
    allowed = config.api_co_id_test_recipient.get_secret_value() if config.api_co_id_test_recipient else ""
    if not isinstance(recipient, str) or not re.fullmatch(r"628[0-9]{7,12}", _digits(recipient)):
        raise ValueError("invalid recipient")
    if not hmac.compare_digest(_digits(recipient), _digits(allowed)):
        return {"ignored_allowlist": True}

    message_id = data.get("message_id")
    if not isinstance(message_id, str) or not 1 <= len(message_id) <= 200:
        raise ValueError("invalid provider message ID")
    if data.get("phone_number_id") is not None and data.get("phone_number_id") != config.api_co_id_phone_number_id:
        raise ValueError("wrong phone number ID")
    try:
        stamp = datetime.fromisoformat(str(envelope["timestamp"]).replace("Z", "+00:00"))
    except (TypeError, ValueError, KeyError):
        raise ValueError("invalid timestamp") from None
    now = now or _now()
    if stamp.tzinfo is None or abs((now - stamp.astimezone(timezone.utc)).total_seconds()) > 300:
        raise ValueError("timestamp outside replay window")

    raw = data.get("raw")
    if raw is not None and not isinstance(raw, dict):
        raise ValueError("invalid raw event")
    if isinstance(raw, dict) and raw.get("from") is not None:
        if not isinstance(raw["from"], str) or not hmac.compare_digest(_digits(raw["from"]), _digits(recipient)):
            raise ValueError("outer and raw sender mismatch")
    raw_id = raw.get("id") if isinstance(raw, dict) else None
    if raw_id is not None and (not isinstance(raw_id, str) or not 1 <= len(raw_id) <= 200):
        raise ValueError("invalid raw provider ID")

    message_type = data.get("message_type")
    content = data.get("content")
    kind = "unsupported"
    selected_id = None
    context_id = None
    if message_type == "text":
        if not isinstance(content, str) or not 1 <= len(content) <= 4096:
            raise ValueError("invalid text")
        if isinstance(raw, dict) and raw.get("type") not in (None, "text"):
            raise ValueError("text/raw type mismatch")
        kind = "TEXT"
    elif message_type == "interactive":
        if not isinstance(raw, dict) or raw.get("type") != "interactive":
            raise ValueError("interactive raw type missing")
        interactive = raw.get("interactive")
        context = raw.get("context")
        if not isinstance(interactive, dict) or not isinstance(context, dict):
            raise ValueError("interactive selection/context missing")
        sender = config.api_co_id_sender_e164.get_secret_value() if config.api_co_id_sender_e164 else ""
        context_sender = context.get("from")
        context_id = context.get("id")
        if (not isinstance(context_sender, str) or not hmac.compare_digest(_digits(context_sender), _digits(sender))
                or not isinstance(context_id, str) or not 1 <= len(context_id) <= 200):
            raise ValueError("interactive context invalid")
        if context_id in {message_id, raw_id}:
            raise ValueError("interactive parent and inbound IDs must be distinct")
        selections = [("list_reply", "LIST_REPLY"), ("button_reply", "BUTTON_REPLY")]
        present = [(name, normalized_kind) for name, normalized_kind in selections if name in interactive]
        if len(present) != 1:
            raise ValueError("interactive reply must have exactly one selection")
        name, kind = present[0]
        selected = interactive.get(name)
        if not isinstance(selected, dict):
            raise ValueError("selection must be an object")
        selected_id = selected.get("id")
        title = selected.get("title")
        if (not isinstance(selected_id, str) or not 1 <= len(selected_id) <= 200
                or selected_id.strip() != selected_id or not isinstance(title, str) or not 1 <= len(title) <= 256):
            raise ValueError("selection fields invalid")
        content = None

    return {
        "id": message_id,
        "raw_id": raw_id,
        "recipient": _digits(recipient),
        "kind": kind,
        "content": content,
        "selected_id": selected_id,
        "context_id": context_id,
        "at": stamp.astimezone(timezone.utc).isoformat(),
    }


def _selection_status(state, kind: str, selected_id: str, *, now: datetime) -> str | None:
    """Return a fail-closed reason unless this selection matches a live session."""
    if not isinstance(state, dict):
        return "STALE_SESSION"
    try:
        expiry = datetime.fromisoformat(state["expires_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return "STALE_SESSION"
    expected_kind = state.get("reply_kind")
    if expiry.tzinfo is None or expiry <= now:
        return "STALE_SESSION"
    if expected_kind != kind:
        return "REPLY_KIND_MISMATCH"
    context = state.get("context")
    prefix = "ni." + context + "." if isinstance(context, str) and context else None
    if not prefix or not selected_id.startswith(prefix):
        return "FORGED_SELECTION"
    action = selected_id[len(prefix):]
    if not isinstance(state.get("actions"), list) or action not in state["actions"]:
        return "FORGED_SELECTION"
    return None


def authorize_runtime(config, *, sending: bool = False, stop_path: Path | None = None) -> None:
    """Fail closed; API.CO.ID pilot is informational and bounded to one recipient."""
    if (config.api_co_id_mode != "PILOT" or not config.api_co_id_native_enabled
            or config.api_co_id_native_webhook_mode != "PILOT"):
        raise HTTPException(503, "API.CO.ID pilot is disabled")
    if (not config.stop_sale_enabled or config.ruijie_mode != "mock"
            or config.ruijie_production_enabled or config.doku_mode != "sandbox"):
        raise HTTPException(503, "Safety configuration blocks API.CO.ID pilot")
    recipient = config.api_co_id_test_recipient.get_secret_value() if config.api_co_id_test_recipient else ""
    sender = config.api_co_id_sender_e164.get_secret_value() if config.api_co_id_sender_e164 else ""
    if not re.fullmatch(r"628[0-9]{7,12}", _digits(recipient)) or not re.fullmatch(r"628[0-9]{7,12}", _digits(sender)):
        raise HTTPException(503, "Single-recipient pilot scope is incomplete")
    if not config.api_co_id_approval_reference or not config.api_co_id_consent_reference:
        raise HTTPException(503, "Pilot approval and recipient consent are required")
    _expiry(config)
    if (not config.api_co_id_phone_number_id or not config.api_co_id_webhook_secret
            or not config.api_co_id_queue_key or not config.api_co_id_api_key):
        raise HTTPException(503, "API.CO.ID pilot credentials are incomplete")
    try:
        Fernet(config.api_co_id_queue_key.get_secret_value().encode())
    except (ValueError, TypeError):
        raise HTTPException(503, "API.CO.ID pilot storage key is invalid") from None
    kill = stop_path or Path(config.api_co_id_pilot_stop_file) if config.api_co_id_pilot_stop_file else (stop_path or _DEFAULT_STOP)
    if kill.exists():
        raise HTTPException(503, "API.CO.ID pilot emergency stop is active")


class DurablePilotStore:
    """Encrypted SQLite inbox, FSM sessions, outbox, limits, and audit ledger."""

    def __init__(self, config, path: str | Path | None = None, *, stop_path: str | Path | None = None):
        self.config = config
        self.path = Path(path or config.api_co_id_pilot_database_path or _DEFAULT_DB)
        self.stop_path = Path(stop_path or config.api_co_id_pilot_stop_file or _DEFAULT_STOP)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        key = config.api_co_id_queue_key.get_secret_value().encode() if config.api_co_id_queue_key else b""
        try:
            self.cipher = Fernet(key)
        except (ValueError, TypeError):
            raise HTTPException(503, "API.CO.ID pilot storage key is invalid") from None
        self.key = key
        self._init_schema()

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=1)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=1000")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _init_schema(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_inbox(
                    id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, status TEXT NOT NULL,
                    created REAL NOT NULL, payload BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_inbox_aliases(
                    alias_hash TEXT PRIMARY KEY, inbox_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_sessions(
                    recipient TEXT PRIMARY KEY, state BLOB NOT NULL, updated REAL NOT NULL,
                    opted_out INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_outbox(
                    id INTEGER PRIMARY KEY, inbound_id TEXT NOT NULL UNIQUE,
                    recipient TEXT NOT NULL, payload BLOB NOT NULL, status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL,
                    provider_id BLOB, last_error TEXT);
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_control(
                    id INTEGER PRIMARY KEY CHECK(id=1), disabled INTEGER NOT NULL DEFAULT 0,
                    sends INTEGER NOT NULL DEFAULT 0, window_at REAL NOT NULL DEFAULT 0,
                    window_count INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS api_co_id_pilot_audit(
                    seq INTEGER PRIMARY KEY, at REAL NOT NULL, action TEXT NOT NULL,
                    message_hash TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS api_co_id_pilot_audit_no_update
                    BEFORE UPDATE ON api_co_id_pilot_audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
                CREATE TRIGGER IF NOT EXISTS api_co_id_pilot_audit_no_delete
                    BEFORE DELETE ON api_co_id_pilot_audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
            """)
            binding = hmac.new(self.key, json.dumps([
                _digits(self.config.api_co_id_test_recipient.get_secret_value()) if self.config.api_co_id_test_recipient else "",
                self.config.api_co_id_phone_number_id,
                self.config.api_co_id_approval_reference,
                self.config.api_co_id_consent_reference,
            ], separators=(",", ":")).encode(), hashlib.sha256).hexdigest()
            old = db.execute("SELECT v FROM api_co_id_pilot_meta WHERE k='binding'").fetchone()
            if old and not hmac.compare_digest(old[0], binding):
                raise HTTPException(503, "Pilot database binding changed; operator review is required")
            db.execute("INSERT OR IGNORE INTO api_co_id_pilot_meta VALUES('binding',?)", (binding,))
            db.execute("INSERT OR IGNORE INTO api_co_id_pilot_control(id) VALUES(1)")

    def _digest(self, value: str) -> str:
        return hmac.new(self.key, value.encode(), hashlib.sha256).hexdigest()

    def disable(self, reason: str = "OPERATOR", *, db=None) -> None:
        # The filesystem stop is the first and independently effective gate.
        # If SQLite is damaged/full, the runtime still fails closed immediately.
        self.stop_path.parent.mkdir(parents=True, exist_ok=True)
        self.stop_path.touch(mode=0o600, exist_ok=True)
        if db is not None:
            db.execute("UPDATE api_co_id_pilot_control SET disabled=1 WHERE id=1")
            self._audit(db, "DISABLED_" + re.sub(r"[^A-Z0-9_]", "_", reason.upper())[:32], self._digest("pilot-control"))
        else:
            with self.connect() as conn:
                conn.execute("UPDATE api_co_id_pilot_control SET disabled=1 WHERE id=1")
                self._audit(conn, "DISABLED_" + re.sub(r"[^A-Z0-9_]", "_", reason.upper())[:32], self._digest("pilot-control"))

    def _audit(self, db, action: str, event_id: str):
        db.execute("INSERT INTO api_co_id_pilot_audit(at,action,message_hash) VALUES(?,?,?)",
                   (time.time(), action, event_id))

    def enqueue(self, body: bytes, signature: str) -> dict:
        authorize_runtime(self.config, stop_path=self.stop_path)
        secret = self.config.api_co_id_webhook_secret.get_secret_value()
        if len(body) > MAX_BODY or not verify_signature(body, signature, secret):
            raise HTTPException(403, "Invalid webhook signature")
        try:
            envelope = json.loads(body)
            normalized = normalize_api_co_id_event(envelope, self.config)
            if normalized.get("status_receipt"):
                receipt_res = self.handle_receipt(envelope)
                return {"accepted": True, "status": f"RECEIPT_{receipt_res.get('status', 'PROCESSED')}", "duplicate": False}
            if normalized.get("ignored_allowlist"):
                return {"accepted": True, "status": "IGNORED_OUTSIDE_ALLOWLIST", "duplicate": False}
            message_id = normalized["id"]
            raw_id = normalized.get("raw_id")
            event_id = self._digest("message:" + message_id)
            # Semantic fingerprint deliberately excludes the provider's wrapper
            # ID so the same raw event alias cannot be processed twice.
            semantic = {k: v for k, v in normalized.items() if k != "id"}
            fingerprint = self._digest(json.dumps(semantic, sort_keys=True, separators=(",", ":")))
            alias_hash = self._digest("raw-message:" + raw_id) if raw_id else None
        except HTTPException:
            raise
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise HTTPException(422, "Invalid documented API.CO.ID webhook payload") from None

        recipient_key = self._digest("recipient:" + normalized["recipient"])
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT disabled FROM api_co_id_pilot_control WHERE id=1").fetchone()[0]:
                raise HTTPException(503, "API.CO.ID pilot emergency disable is active")
            old = db.execute("SELECT fingerprint,status FROM api_co_id_pilot_inbox WHERE id=?", (event_id,)).fetchone()
            if old:
                if not hmac.compare_digest(old[0], fingerprint):
                    raise HTTPException(409, "Conflicting provider message ID")
                return {"accepted": True, "status": old[1], "duplicate": True}
            if alias_hash:
                alias = db.execute(
                    "SELECT i.fingerprint,i.status FROM api_co_id_pilot_inbox_aliases a "
                    "JOIN api_co_id_pilot_inbox i ON i.id=a.inbox_id WHERE a.alias_hash=?",
                    (alias_hash,),
                ).fetchone()
                if alias:
                    if not hmac.compare_digest(alias["fingerprint"], fingerprint):
                        raise HTTPException(409, "Conflicting raw provider message ID")
                    return {"accepted": True, "status": alias["status"], "duplicate": True}

            kind = normalized["kind"]
            row_status = "RECEIVED" if kind == "TEXT" else "IGNORED_UNSUPPORTED"
            if kind in ("LIST_REPLY", "BUTTON_REPLY"):
                recipient_key = self._digest("recipient:" + normalized["recipient"])
                session = db.execute(
                    "SELECT state,opted_out FROM api_co_id_pilot_sessions WHERE recipient=?",
                    (recipient_key,),
                ).fetchone()
                rejection = "RECIPIENT_OPTOUT" if session and session["opted_out"] else None
                if session and not session["opted_out"]:
                    try:
                        state = json.loads(self.cipher.decrypt(session["state"]))
                    except (InvalidToken, ValueError, TypeError):
                        state = None
                    rejection = _selection_status(
                        state, kind, normalized["selected_id"], now=_now())
                if not session:
                    rejection = "STALE_SESSION"
                row_status = "REJECTED_SELECTION" if rejection else "RECEIVED"
            db.execute("INSERT INTO api_co_id_pilot_inbox VALUES(?,?,?,?,?)",
                       (event_id, fingerprint, row_status, time.time(), self.cipher.encrypt(json.dumps(normalized).encode())))
            if alias_hash:
                db.execute("INSERT INTO api_co_id_pilot_inbox_aliases VALUES(?,?)", (alias_hash, event_id))
            self._audit(db, row_status, event_id)
        return {"accepted": True, "status": row_status, "duplicate": False}

    def prepare_one(self) -> bool:
        authorize_runtime(self.config, stop_path=self.stop_path)
        now = _now()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM api_co_id_pilot_outbox WHERE status IN ('SENDING','UNKNOWN') LIMIT 1").fetchone():
                return False
            row = db.execute("SELECT id,payload FROM api_co_id_pilot_inbox WHERE status='RECEIVED' ORDER BY created,rowid LIMIT 1").fetchone()
            if row is None:
                return False
            event_id = row["id"]
            try:
                event = json.loads(self.cipher.decrypt(row["payload"]))
            except (InvalidToken, ValueError, TypeError):
                db.execute("UPDATE api_co_id_pilot_inbox SET status='HELD_CORRUPT' WHERE id=?", (event_id,))
                self._audit(db, "HELD_CORRUPT", event_id)
                return True
            recipient_key = self._digest("recipient:" + event["recipient"])
            session = db.execute("SELECT state,opted_out FROM api_co_id_pilot_sessions WHERE recipient=?", (recipient_key,)).fetchone()
            if session and session["opted_out"]:
                db.execute("UPDATE api_co_id_pilot_inbox SET status='IGNORED_OPTOUT' WHERE id=?", (event_id,))
                self._audit(db, "IGNORED_OPTOUT", event_id)
                return True
            state = json.loads(self.cipher.decrypt(session["state"])) if session else None
            if event["kind"] == "TEXT":
                inbound = Inbound(id=event["id"], at=datetime.fromisoformat(event["at"]), kind="TEXT", text=event["content"])
            else:
                reason = _selection_status(state, event["kind"], event.get("selected_id", ""), now=now)
                if reason:
                    db.execute("UPDATE api_co_id_pilot_inbox SET status='REJECTED_SELECTION' WHERE id=?", (event_id,))
                    self._audit(db, reason, event_id)
                    return True
                if not state or state.get("reply_kind") != event["kind"] or event.get("context_id") is None:
                    db.execute("UPDATE api_co_id_pilot_inbox SET status='REJECTED_SELECTION' WHERE id=?", (event_id,))
                    self._audit(db, "SELECTION_CONTEXT_UNVERIFIED", event_id)
                    return True
                inbound = Inbound(id=event["id"], at=datetime.fromisoformat(event["at"]),
                                  kind=event["kind"], selected_id=event["selected_id"])
            if event["kind"] == "TEXT" and event["content"].strip().lower() in ("stop", "berhenti", "unsubscribe", "nonaktif"):
                db.execute("INSERT INTO api_co_id_pilot_sessions(recipient,state,updated,opted_out) VALUES(?,?,?,1) ON CONFLICT(recipient) DO UPDATE SET opted_out=1,updated=excluded.updated",
                           (recipient_key, self.cipher.encrypt(b"{}"), time.time()))
                db.execute("UPDATE api_co_id_pilot_inbox SET status='OPTED_OUT' WHERE id=?", (event_id,))
                db.execute("UPDATE api_co_id_pilot_outbox SET status='CANCELLED',last_error='RECIPIENT_OPTED_OUT' WHERE status IN ('PENDING','RETRY')")
                self._audit(db, "OPTED_OUT", event_id)
                return True
            try:
                wire, next_state = compose(inbound, state, at=now)
            except ProviderProblem as pp:
                code = str(pp)
                if code == "RECIPIENT_OPTED_OUT":
                    db.execute("INSERT INTO api_co_id_pilot_sessions(recipient,state,updated,opted_out) VALUES(?,?,?,1) ON CONFLICT(recipient) DO UPDATE SET opted_out=1,updated=excluded.updated",
                               (recipient_key, self.cipher.encrypt(b"{}"), time.time()))
                    db.execute("UPDATE api_co_id_pilot_inbox SET status='OPTED_OUT' WHERE id=?", (event_id,))
                    db.execute("UPDATE api_co_id_pilot_outbox SET status='CANCELLED',last_error='RECIPIENT_OPTED_OUT' WHERE status IN ('PENDING','RETRY')")
                    self._audit(db, "OPTED_OUT", event_id)
                    return True
                elif code in ("SESSION_EXPIRED", "STALE_OR_FORGED_SELECTION", "SELECTION_TYPE_MISMATCH"):
                    db.execute("UPDATE api_co_id_pilot_inbox SET status='REJECTED_SELECTION' WHERE id=?", (event_id,))
                    self._audit(db, code, event_id)
                    return True
                else:
                    db.execute("UPDATE api_co_id_pilot_inbox SET status='IGNORED_UNSUPPORTED' WHERE id=?", (event_id,))
                    self._audit(db, code, event_id)
                    return True
            except ValidationError:
                db.execute("UPDATE api_co_id_pilot_inbox SET status='IGNORED_UNSUPPORTED' WHERE id=?", (event_id,))
                self._audit(db, "INPUT_VALIDATION_ERROR", event_id)
                return True
            packed = self.cipher.encrypt(json.dumps(next_state, separators=(",", ":")).encode())
            db.execute("INSERT INTO api_co_id_pilot_sessions VALUES(?,?,?,0) ON CONFLICT(recipient) DO UPDATE SET state=excluded.state,updated=excluded.updated",
                       (recipient_key, packed, time.time()))
            payload = {"recipient": event["recipient"], "wire": wire, "fallback": wire["body"]["text"],
                       "inbound_at": event["at"], "inbound_id": event["id"]}
            db.execute("INSERT OR IGNORE INTO api_co_id_pilot_outbox(inbound_id,recipient,payload,status,attempts,next_attempt) VALUES(?,?,?,'PENDING',0,?)",
                       (event_id, recipient_key, self.cipher.encrypt(json.dumps(payload).encode()), time.time()))
            db.execute("UPDATE api_co_id_pilot_inbox SET status='PREPARED' WHERE id=?", (event_id,))
            self._audit(db, "PREPARED", event_id)
        return True

    def _claim(self):
        authorize_runtime(self.config, sending=True, stop_path=self.stop_path)
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            control = db.execute("SELECT disabled,sends,window_at,window_count FROM api_co_id_pilot_control WHERE id=1").fetchone()
            configured_budget = min(PILOT_BUDGET, int(getattr(self.config, "api_co_id_pilot_max_replies", PILOT_BUDGET)))
            if control["disabled"] or control["sends"] >= configured_budget:
                return None
            if now - control["window_at"] < PILOT_WINDOW_SECONDS and control["window_count"] >= 3:
                return None
            row = db.execute("SELECT * FROM api_co_id_pilot_outbox WHERE status IN ('PENDING','RETRY') AND next_attempt<=? ORDER BY id LIMIT 1", (now,)).fetchone()
            if row is None:
                return None
            if db.execute("SELECT 1 FROM api_co_id_pilot_outbox WHERE status IN ('SENDING','UNKNOWN') LIMIT 1").fetchone():
                return None
            if row["attempts"] >= MAX_ATTEMPTS:
                db.execute("UPDATE api_co_id_pilot_outbox SET status='FAILED',last_error='ATTEMPT_LIMIT' WHERE id=?", (row["id"],))
                self._audit(db, "FAILED_ATTEMPT_LIMIT", str(row["id"]))
                return None
            payload = json.loads(self.cipher.decrypt(row["payload"]))
            if control["window_at"] == 0 or now - control["window_at"] >= PILOT_WINDOW_SECONDS:
                window_at, window_count = now, 1
            else:
                window_at, window_count = control["window_at"], control["window_count"] + 1
            db.execute("UPDATE api_co_id_pilot_control SET sends=sends+1,window_at=?,window_count=? WHERE id=1", (window_at, window_count))
            db.execute("UPDATE api_co_id_pilot_outbox SET status='SENDING',attempts=attempts+1 WHERE id=?", (row["id"],))
            self._audit(db, "SENDING", self._digest(str(row["id"])))
            return row["id"], payload, row["attempts"] + 1

    def send_one(self, *, transport=None) -> bool:
        claim = self._claim()
        if claim is None:
            return False
        row_id, payload, attempt = claim
        key = self.config.api_co_id_api_key.get_secret_value()
        base = {"phone_number": payload["recipient"], "channel": "whatsapp",
                "whatsapp_phone_number_id": self.config.api_co_id_phone_number_id}
        sender = _digits(self.config.api_co_id_sender_e164.get_secret_value())
        from contextlib import nullcontext
        try:
            lease = (nullcontext() if transport is not None or self.config.environment == "test"
                     else sender_lease(sender, exclusive_host=True, provider="API_CO_ID"))
        except (sqlite3.Error, OSError, RuntimeError) as lease_init_err:
            self._finish(row_id, "FAILED", f"LEASE_ACQUISITION_FAILED_{type(lease_init_err).__name__}")
            return True

        http_started = False
        try:
            with lease:
                if self.stop_path.exists():
                    self._finish(row_id, "CANCELLED", "EMERGENCY_STOP_BEFORE_SEND")
                    return True
                http_started = True
                with httpx.Client(transport=transport, timeout=5, follow_redirects=False, trust_env=False) as client:
                    response = client.post(_SEND_URL, headers={"Authorization": "Bearer " + key},
                                           json={**base, "message_type": "interactive", "interactive": payload["wire"]})
                    if response.status_code == 429:
                        self._retry_later(row_id, attempt, response.headers.get("Retry-After"))
                        return True
                    if response.status_code in (400, 422):
                        # Explicit provider rejection only; never fallback after timeout/5xx.
                        response = client.post(_SEND_URL, headers={"Authorization": "Bearer " + key},
                                               json={**base, "message_type": "text", "content": payload["fallback"]})
                        sent_as = "SENT_TEXT_FALLBACK"
                    else:
                        sent_as = "SENT_INTERACTIVE"
                    if response.status_code == 429:
                        self._retry_later(row_id, attempt, response.headers.get("Retry-After"))
                        return True
            value = response.json() if response.status_code == 200 else {}
            provider_id = value.get("data", {}).get("message_id") if value.get("success") is True else None
            if not isinstance(provider_id, str) or not 1 <= len(provider_id) <= 200:
                try:
                    err_data = response.json() if response.status_code >= 400 else {}
                except Exception:
                    err_data = {}
                err_dict = err_data.get("error") if isinstance(err_data.get("error"), dict) else {}
                err_code = str(err_dict.get("code") or err_data.get("error_code") or "")
                err_msg = str(err_dict.get("message") or err_data.get("error_message") or "")
                if err_code == "131031" or "dikunci" in err_msg.lower() or "policy" in err_msg.lower():
                    self.disable("ACCOUNT_RESTRICTED_131031")
                    self._finish(row_id, "FAILED", f"131031: {err_msg}".strip())
                    return True
                if response.status_code in (401, 403):
                    self.disable("PROVIDER_AUTHORIZATION")
                    self._finish(row_id, "FAILED", "PROVIDER_AUTHORIZATION")
                    return True
                if 400 <= response.status_code < 500:
                    self._finish(row_id, "FAILED", f"PROVIDER_REJECTED_{response.status_code}")
                    return True
                raise RuntimeError("AMBIGUOUS_PROVIDER_RESPONSE")
        except (sqlite3.Error, OSError) as pre_send_err:
            if not http_started:
                self._finish(row_id, "FAILED", f"SENDER_LEASE_FAILED_{type(pre_send_err).__name__}")
                return True
            self._finish(row_id, "UNKNOWN", "AMBIGUOUS_OUTBOUND_NO_RETRY")
            return True
        except (httpx.TransportError, ValueError, TypeError, KeyError, RuntimeError):
            self._finish(row_id, "UNKNOWN", "AMBIGUOUS_OUTBOUND_NO_RETRY")
            return True
        except Exception as unhandled_err:
            self._finish(row_id, "UNKNOWN", f"UNHANDLED_{type(unhandled_err).__name__}")
            return True
        else:
            self._finish(row_id, "ACCEPTED", None, provider_id=provider_id)
            return True

    def _retry_later(self, row_id: int, attempt: int, retry_after: str | None):
        try:
            delay = min(300, max(1, int(retry_after))) if retry_after else min(300, 2 ** attempt)
        except (TypeError, ValueError):
            delay = min(300, 2 ** attempt)
        status = "RETRY" if attempt < MAX_ATTEMPTS else "FAILED"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE api_co_id_pilot_outbox SET status=?,next_attempt=?,last_error=? WHERE id=? AND status='SENDING'",
                       (status, time.time() + delay, "PROVIDER_RATE_LIMITED", row_id))
            self._audit(db, status, self._digest(str(row_id)))

    def _finish(self, row_id: int, status: str, error: str | None, *, provider_id: str | None = None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT attempts FROM api_co_id_pilot_outbox WHERE id=? AND status='SENDING'", (row_id,)).fetchone()
            if row is None:
                raise HTTPException(503, "Pilot outbox state conflict")
            db.execute("UPDATE api_co_id_pilot_outbox SET status=?,last_error=?,provider_id=? WHERE id=?",
                       (status, error, self.cipher.encrypt(provider_id.encode()) if provider_id else None, row_id))
            self._audit(db, status, self._digest(str(row_id)))

    def handle_receipt(self, envelope: dict) -> dict:
        """Process official message status receipt events from API.CO.ID webhook."""
        if not isinstance(envelope, dict):
            return {"accepted": False, "reason": "invalid_envelope"}
        event = envelope.get("event") or envelope.get("event_type")
        if event not in ("message.sent", "message.delivered", "message.read", "message.failed"):
            return {"accepted": False, "reason": "not_receipt"}
        data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
        provider_id = data.get("message_id") or data.get("id")
        raw = data.get("raw") if isinstance(data.get("raw"), dict) else {}
        provider_id = provider_id or raw.get("id")
        if not provider_id:
            return {"accepted": False, "reason": "missing_provider_id"}

        status_map = {
            "message.sent": "SENT",
            "message.delivered": "DELIVERED",
            "message.read": "READ",
            "message.failed": "FAILED",
        }
        target_status = status_map[event]

        error_info = data.get("error") if isinstance(data.get("error"), dict) else {}
        error_code = str(error_info.get("code") or data.get("error_code") or "")
        error_msg = str(error_info.get("message") or data.get("error_message") or "")

        is_account_lock = (
            error_code == "131031"
            or "dikunci" in error_msg.lower()
            or "restricted" in error_msg.lower()
            or "policy" in error_msg.lower()
        )

        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT id, status, provider_id FROM api_co_id_pilot_outbox WHERE provider_id IS NOT NULL").fetchall()
            matched_id = None
            current_status = None
            for r in rows:
                try:
                    dec_pid = self.cipher.decrypt(r["provider_id"]).decode()
                    if dec_pid == provider_id:
                        matched_id = r["id"]
                        current_status = r["status"]
                        break
                except Exception:
                    continue

            if matched_id is not None:
                precedence = {"PENDING": 0, "SENDING": 1, "ACCEPTED": 2, "SENT": 3, "DELIVERED": 4, "READ": 5, "FAILED": 6}
                if target_status == "FAILED" or precedence.get(target_status, 0) > precedence.get(current_status, 0):
                    err_str = f"{error_code}: {error_msg}".strip(": ") if error_code or error_msg else None
                    db.execute("UPDATE api_co_id_pilot_outbox SET status=?, last_error=? WHERE id=?",
                               (target_status, err_str, matched_id))
                    self._audit(db, f"RECEIPT_{target_status}", self._digest(str(matched_id)))

            if is_account_lock:
                self.disable("ACCOUNT_RESTRICTED_131031", db=db)
                self._audit(db, "ACCOUNT_SUSPENDED_POLICY_RESTRICTION", self._digest("account-policy-lock"))

        return {"accepted": True, "status": target_status, "provider_id": provider_id, "account_locked": is_account_lock}

    def reconcile_outbox(self, *, transport=None) -> dict:
        """Bounded read-only reconciliation of pending outbox messages via official conversation history."""
        with self.connect() as db:
            rows = db.execute("SELECT id, status, provider_id FROM api_co_id_pilot_outbox WHERE status IN ('ACCEPTED', 'SENT') AND provider_id IS NOT NULL").fetchall()
        if not rows:
            return {"scanned": 0, "updated": 0}

        recipient = _digits(self.config.api_co_id_test_recipient.get_secret_value()) if self.config.api_co_id_test_recipient else ""
        if not recipient:
            return {"scanned": 0, "updated": 0}

        key = self.config.api_co_id_api_key.get_secret_value() if self.config.api_co_id_api_key else ""
        url = f"https://chat.api.co.id/api/v1/public/conversations/{recipient}/messages"
        headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}

        try:
            with httpx.Client(transport=transport, timeout=5, follow_redirects=False, trust_env=False) as client:
                resp = client.get(url, headers=headers, params={"limit": 10})
                if resp.status_code != 200:
                    return {"scanned": len(rows), "updated": 0, "error": f"HTTP_{resp.status_code}"}
                data = resp.json()
        except Exception as exc:
            return {"scanned": len(rows), "updated": 0, "error": type(exc).__name__}

        messages = data.get("data", {}).get("messages", []) if isinstance(data, dict) else []
        if not isinstance(messages, list):
            return {"scanned": len(rows), "updated": 0}

        updated_count = 0
        account_locked = False

        prov_map = {}
        for m in messages:
            if isinstance(m, dict) and m.get("id"):
                prov_map[m["id"]] = m

        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for r in rows:
                try:
                    dec_pid = self.cipher.decrypt(r["provider_id"]).decode()
                except Exception:
                    continue
                if dec_pid in prov_map:
                    m = prov_map[dec_pid]
                    remote_status = (m.get("status") or "").upper()
                    err_info = m.get("error") if isinstance(m.get("error"), dict) else {}
                    err_code = str(err_info.get("code") or "")
                    err_msg = str(err_info.get("message") or "")

                    is_lock = (err_code == "131031" or "dikunci" in err_msg.lower() or "policy" in err_msg.lower())
                    if is_lock:
                        account_locked = True

                    target_status = None
                    if remote_status == "READ":
                        target_status = "READ"
                    elif remote_status == "DELIVERED":
                        target_status = "DELIVERED"
                    elif remote_status == "SENT" and r["status"] == "ACCEPTED":
                        target_status = "SENT"
                    elif remote_status == "FAILED":
                        target_status = "FAILED"

                    if target_status and target_status != r["status"]:
                        err_str = f"{err_code}: {err_msg}".strip(": ") if err_code or err_msg else None
                        db.execute("UPDATE api_co_id_pilot_outbox SET status=?, last_error=? WHERE id=?",
                                   (target_status, err_str, r["id"]))
                        self._audit(db, f"RECONCILED_{target_status}", self._digest(str(r["id"])))
                        updated_count += 1

            if account_locked:
                self.disable("ACCOUNT_RESTRICTED_131031", db=db)
                self._audit(db, "ACCOUNT_SUSPENDED_POLICY_RESTRICTION", self._digest("account-policy-lock"))

        return {"scanned": len(rows), "updated": updated_count, "account_locked": account_locked}

    def pending_stats(self) -> dict[str, int]:
        with self.connect() as db:
            return {row[0]: int(row[1]) for row in db.execute("SELECT status,COUNT(*) FROM api_co_id_pilot_outbox GROUP BY status")}


async def receive_webhook(request: Request, config) -> dict:
    """Verify, enforce allowlist, and acknowledge only after durable enqueue."""
    authorize_runtime(config)
    body = bytearray()
    try:
        async with asyncio.timeout(3):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY:
                    raise HTTPException(413, "Webhook too large")
                body.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "Webhook body timeout") from None
    try:
        def persist():
            return DurablePilotStore(config).enqueue(bytes(body), request.headers.get("X-Webhook-Signature", ""))
        async with asyncio.timeout(2):
            return await run_in_threadpool(persist)
    except TimeoutError:
        raise HTTPException(503, "Durable pilot queue is busy; retry same event") from None
    except sqlite3.Error:
        raise HTTPException(503, "Durable pilot queue unavailable; retry same event") from None


def process_worker_once(config, *, transport=None) -> dict[str, Any]:
    """Prepares events, dispatches outbox, and reconciles delivery status."""
    authorize_runtime(config, stop_path=Path(config.api_co_id_pilot_stop_file or _DEFAULT_STOP))
    store = DurablePilotStore(config)
    prepared = store.prepare_one()
    sent = store.send_one(transport=transport)
    reconciled = store.reconcile_outbox(transport=transport)
    return {"prepared": prepared, "sent": sent, "reconciled": reconciled}
