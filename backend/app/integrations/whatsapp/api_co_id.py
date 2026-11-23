"""API.CO.ID offline adapter and isolated ingress; pilot socket gate is separate.

Vendor contracts reviewed 2026-10-30: /chat-api/messages/, /chat-api/webhooks/.
This provider does not borrow Meta or bridge signature formats.
"""
import hashlib
import hmac
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from contextlib import contextmanager

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, HTTPException, Request

from app.services.bot import pilot_information


class ProviderProblem(Exception):
    """Safe constant error codes only; never propagate vendor content."""


def verify_signature(body, signature, secret):
    return bool(secret and re.fullmatch(r'[a-fA-F0-9]{64}', signature or '') and
                hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), signature.lower()))


class ApiCoIdAdapter:
    provider = 'API_CO_ID'

    def __init__(self, config, transport):
        self.config, self.transport = config, transport
        self.authorize()
        if not config.api_co_id_api_key or not config.api_co_id_phone_number_id or not config.api_co_id_test_recipient:
            raise ProviderProblem('CONFIGURATION_INCOMPLETE')

    def authorize(self):
        if self.config.api_co_id_mode != 'MOCK' or type(self.transport) is not httpx.MockTransport:
            raise ProviderProblem('LIVE_NOT_AUTHORIZED')

    def send(self, recipient, content):
        self.authorize()
        if recipient != self.config.api_co_id_test_recipient.get_secret_value() or not re.fullmatch(r'628[0-9]{7,12}', recipient):
            raise ProviderProblem('RECIPIENT_DENIED')
        if not isinstance(content, str) or not 1 <= len(content) <= 4096:
            raise ProviderProblem('INVALID_TEXT')
        try:
            with httpx.Client(transport=self.transport, timeout=5, follow_redirects=False, trust_env=False) as client:
                response = client.post('https://chat.api.co.id/api/v1/public/messages/send',
                    headers={'Authorization': 'Bearer '+self.config.api_co_id_api_key.get_secret_value()},
                    json={'phone_number': recipient, 'channel': 'whatsapp', 'message_type': 'text',
                          'content': content, 'whatsapp_phone_number_id': self.config.api_co_id_phone_number_id})
        except httpx.TransportError:
            raise ProviderProblem('SEND_AMBIGUOUS_NO_RETRY') from None
        if response.status_code == 429:
            raise ProviderProblem('RATE_LIMITED_NO_AUTOMATIC_RETRY')
        if response.status_code in (401, 403):
            raise ProviderProblem('AUTHORIZATION_FAILED')
        if response.status_code != 200:
            raise ProviderProblem('SEND_AMBIGUOUS_NO_RETRY')
        try:
            value = response.json()
            identifier = value['data']['message_id']
            if value['success'] is not True or not isinstance(identifier, str) or not 1 <= len(identifier) <= 200:
                raise ValueError()
            return identifier
        except (ValueError, KeyError, TypeError):
            raise ProviderProblem('INVALID_PROVIDER_RESPONSE') from None


class LocalQueue:
    """Encrypted local durable inbox/outbox; separate from operational databases.

    Atomic claim is committed before send. An interrupted SENDING row is held
    for reconciliation rather than resent (provider idempotency is unverified).
    SQLite serializes writers across processes. No network during a transaction.
    """

    def __init__(self, path, config):
        self.path, self.config = str(path), config
        if not config.api_co_id_queue_key or not config.api_co_id_webhook_secret or not config.api_co_id_test_recipient:
            raise ProviderProblem('CONFIGURATION_INCOMPLETE')
        self.cipher = Fernet(config.api_co_id_queue_key.get_secret_value().encode())
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS api_co_id_queue (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, ciphertext BLOB NOT NULL, status TEXT NOT NULL, created REAL NOT NULL)')
            # Detect accidental key/sender changes instead of making old rows
            # unreadable or deduplicating under a new signing key silently.
            db.execute('CREATE TABLE IF NOT EXISTS api_co_id_binding (id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL)')
            binding = hashlib.sha256(json.dumps([
                config.api_co_id_queue_key.get_secret_value(), config.api_co_id_webhook_secret.get_secret_value(),
                config.api_co_id_test_recipient.get_secret_value(), config.api_co_id_phone_number_id], separators=(',', ':')).encode()).hexdigest()
            existing = db.execute('SELECT digest FROM api_co_id_binding WHERE id=1').fetchone()
            if existing is None:
                if db.execute('SELECT count(*) FROM api_co_id_queue').fetchone()[0]:
                    raise ProviderProblem('EXISTING_QUEUE_BINDING_REVIEW_REQUIRED')
                db.execute('INSERT INTO api_co_id_binding VALUES(1,?)', (binding,))
            elif not hmac.compare_digest(existing[0], binding):
                raise ProviderProblem('QUEUE_KEY_OR_SCOPE_CHANGED_REVIEW_REQUIRED')
            db.execute('CREATE TABLE IF NOT EXISTS api_co_id_audit (seq INTEGER PRIMARY KEY, message_hash TEXT NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL)')
            db.execute("CREATE TRIGGER IF NOT EXISTS api_co_id_insert_audit AFTER INSERT ON api_co_id_queue BEGIN INSERT INTO api_co_id_audit(message_hash,action,at) VALUES(NEW.id,NEW.status,strftime('%Y-%m-%dT%H:%M:%fZ','now')); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS api_co_id_status_audit AFTER UPDATE OF status ON api_co_id_queue WHEN NEW.status != OLD.status BEGIN INSERT INTO api_co_id_audit(message_hash,action,at) VALUES(NEW.id,NEW.status,strftime('%Y-%m-%dT%H:%M:%fZ','now')); END")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        try:
            with db:
                yield db
        finally:
            db.close()

    def ingest(self, body, signature):
        secret = self.config.api_co_id_webhook_secret.get_secret_value()
        if not verify_signature(body, signature, secret):
            raise HTTPException(403, 'Invalid webhook signature')
        try:
            event = json.loads(body)
            data = event['data']
            if event['event'] != 'message.received' or data['channel'] != 'whatsapp' or data['direction'] != 'inbound' or data['message_type'] != 'text':
                raise ValueError()
            identifier, recipient, content = data['message_id'], data['customer_phone'], data['content']
            if not isinstance(identifier, str) or not 1 <= len(identifier) <= 200 or not isinstance(content, str) or not 1 <= len(content) <= 4096:
                raise ValueError()
            if recipient != self.config.api_co_id_test_recipient.get_secret_value():
                raise HTTPException(403, 'Recipient outside pilot scope')
            observed = datetime.fromisoformat(event['timestamp'].replace('Z', '+00:00'))
            if observed.tzinfo is None or abs((datetime.now(timezone.utc)-observed).total_seconds()) > 300:
                raise HTTPException(403, 'Webhook outside replay window')
            identity = hmac.new(secret.encode(), identifier.encode(), hashlib.sha256).hexdigest()
            fingerprint = hmac.new(secret.encode(), json.dumps(event, sort_keys=True, separators=(',', ':')).encode(), hashlib.sha256).hexdigest()
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise HTTPException(400, 'Invalid webhook payload') from None
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT fingerprint FROM api_co_id_queue WHERE id=?', (identity,)).fetchone()
            if old:
                if old[0] != fingerprint:
                    raise HTTPException(409, 'Conflicting message ID')
                return {'accepted': True, 'duplicate': True, 'simulation': self.config.api_co_id_mode == 'MOCK' or self.config.environment == 'test'}
            db.execute('INSERT INTO api_co_id_queue VALUES (?,?,?,?,?)',
                (identity, fingerprint, self.cipher.encrypt(json.dumps({'recipient': recipient, 'text': content}).encode()), 'QUEUED', time.time()))
        return {'accepted': True, 'duplicate': False, 'simulation': self.config.api_co_id_mode == 'MOCK' or self.config.environment == 'test'}

    def process_one(self, adapter):
        from app.integrations.whatsapp.api_co_id_pilot import PilotAdapter
        if type(adapter) not in (ApiCoIdAdapter, PilotAdapter):
            raise ProviderProblem('LIVE_NOT_AUTHORIZED')
        adapter.authorize()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE api_co_id_queue SET status='EXPIRED' WHERE status='QUEUED' AND created<?", (time.time()-300,))
            row = db.execute("SELECT id,ciphertext FROM api_co_id_queue WHERE status='QUEUED' ORDER BY created LIMIT 1").fetchone()
            if row is None:
                return False
            db.execute("UPDATE api_co_id_queue SET status='SENDING' WHERE id=?", (row[0],))
        try:
            message = json.loads(self.cipher.decrypt(row[1]))
            # Reuse existing chatbot's side-effect-free pilot subset. Commerce
            # stays on the existing local simulator, never real payment/vouchers.
            reply = pilot_information(message['text'])
            if message['text'].strip().lower() in ('stop', 'berhenti', 'unsubscribe'):
                with self.connect() as db:
                    db.execute("UPDATE api_co_id_queue SET status='STOPPED' WHERE id=?", (row[0],))
                return True
            adapter.send(message['recipient'], reply)
        except (ProviderProblem, InvalidToken, ValueError, KeyError):
            with self.connect() as db:
                db.execute("UPDATE api_co_id_queue SET status='UNKNOWN' WHERE id=?", (row[0],))
            raise ProviderProblem('HELD_FOR_RECONCILIATION') from None
        with self.connect() as db:
            status = 'MOCK_SENT' if adapter.config.api_co_id_mode == 'MOCK' or adapter.config.environment == 'test' else 'PROVIDER_ACCEPTED'
            db.execute("UPDATE api_co_id_queue SET status=? WHERE id=?", (status, row[0]))
        return True


def create_ingress(config=None, queue=None, approval=None):
    """Only this app may be exposed by a future approved tunnel, not main app."""
    from app.core.config import Settings
    # Default ingress is denied and must not load workspace credential files at import.
    # Approved callers supply their explicit configuration.
    config = config or Settings(_env_file=None)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware('http')
    async def private_headers(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.post('/webhooks/api-co-id')
    async def receive(request: Request):
        # A supplied local queue is an offline fixture; factory has no default
        # operational DB, token loading, socket or public activation path.
        if queue is None:
            raise HTTPException(503, 'API_CO_ID live ingress not authorized')
        if config.api_co_id_mode != 'MOCK':
            from app.integrations.whatsapp.api_co_id_pilot import authorize_pilot
            try:
                authorize_pilot(config, approval, send=False)
            except ProviderProblem:
                raise HTTPException(503, 'API_CO_ID pilot authorization incomplete') from None
        import asyncio
        body = bytearray()
        try:
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(body)+len(chunk) > 65536:
                        raise HTTPException(413, 'Webhook too large')
                    body.extend(chunk)
        except TimeoutError:
            raise HTTPException(408, 'Body timeout') from None
        from starlette.concurrency import run_in_threadpool
        try:
            return await run_in_threadpool(queue.ingest, bytes(body), request.headers.get('X-Webhook-Signature', ''))
        except sqlite3.Error:
            raise HTTPException(503, 'Queue unavailable; retry same message ID') from None

    return app


app = create_ingress()
