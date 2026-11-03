"""Isolated REST polling: authenticated reads, no webhook/signing-secret dependency."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import hmac
import json
import re
import sqlite3
import time

import httpx
from cryptography.fernet import Fernet
from .api_co_id import ApiCoIdAdapter, ProviderProblem
from .channel_registry import sender_lease
from app.services.bot import pilot_information


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if result.tzinfo is None: raise ValueError()
        return result.astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise ProviderProblem('INVALID_TIMESTAMP') from None


def read_configuration(config):
    if config.environment not in ('development', 'test') or not config.api_co_id_api_key:
        raise ProviderProblem('READ_CONFIGURATION_INCOMPLETE')
    for field in ('api_co_id_sender_e164', 'api_co_id_test_recipient'):
        value = getattr(config, field)
        if not value or not re.fullmatch(r'628[0-9]{7,12}', value.get_secret_value()):
            raise ProviderProblem('READ_SCOPE_INCOMPLETE')
    if config.api_co_id_sender_e164.get_secret_value() == config.api_co_id_test_recipient.get_secret_value():
        raise ProviderProblem('TEST_RECIPIENT_EQUALS_BUSINESS_SENDER')
    if not config.api_co_id_phone_number_id or not config.api_co_id_queue_key:
        raise ProviderProblem('READ_SCOPE_INCOMPLETE')
    Fernet(config.api_co_id_queue_key.get_secret_value().encode())


class Reader:
    def __init__(self, config, *, approved=False, transport=None):
        if approved is not True: raise ProviderProblem('READ_APPROVAL_REQUIRED')
        read_configuration(config)
        if config.environment == 'test' and type(transport) is not httpx.MockTransport:
            raise ProviderProblem('TEST_SOCKET_DENIED')
        if config.environment != 'test' and transport is not None:
            raise ProviderProblem('FIXTURE_DENIED')
        self.config, self.transport = config, transport

    def get(self, path, params):
        read_configuration(self.config)
        if self.config.environment == 'test' and type(self.transport) is not httpx.MockTransport:
            raise ProviderProblem('TEST_SOCKET_DENIED')
        if self.config.environment != 'test' and self.transport is not None:
            raise ProviderProblem('FIXTURE_DENIED')
        if path != '/conversations' and path != '/conversations/'+self.config.api_co_id_test_recipient.get_secret_value()+'/messages':
            raise ProviderProblem('READ_PATH_DENIED')
        try:
            with httpx.Client(transport=self.transport, timeout=8, follow_redirects=False, trust_env=False) as client:
                response = client.get('https://chat.api.co.id/api/v1/public'+path,
                    headers={'Authorization': 'Bearer '+self.config.api_co_id_api_key.get_secret_value()}, params=params)
        except httpx.TransportError:
            raise ProviderProblem('READ_TRANSPORT_FAILED') from None
        if response.status_code in (401, 403): raise ProviderProblem('READ_AUTHORIZATION_FAILED')
        if response.status_code == 429: raise ProviderProblem('READ_RATE_LIMITED')
        if response.status_code != 200:
            error = ProviderProblem('READ_HTTP_FAILED')
            error.http_status = response.status_code
            error.operation = 'CONVERSATIONS' if path == '/conversations' else 'INBOUND_MESSAGES'
            lower = response.text.lower()
            error.reason = ('CUSTOMER_NOT_FOUND' if response.status_code == 404 and 'customer' in lower
                and ('not found' in lower or 'not_found' in lower) else 'UNVERIFIED_HTTP_FAILURE')
            raise error
        try:
            body = response.json()
            if body['success'] is not True: raise ValueError()
            return body
        except (ValueError, KeyError, TypeError):
            raise ProviderProblem('READ_SCHEMA_INVALID') from None

    @staticmethod
    def pagination(body):
        try:
            page = body['pagination']
            more, cursor = page['has_more'], page['next_cursor']
            if type(more) is not bool or more and (not isinstance(cursor, str) or not 1 <= len(cursor) <= 200): raise ValueError()
            if not more and cursor is not None: raise ValueError()
            return more, cursor
        except (ValueError, KeyError, TypeError):
            raise ProviderProblem('PAGINATION_SCHEMA_INVALID') from None

    def conversations_check(self, *, with_channel=True):
        params = {'limit': 1}
        if with_channel: params['channel'] = 'whatsapp'
        body = self.get('/conversations', params)
        if not isinstance(body.get('data'), list) or len(body['data']) > 1:
            raise ProviderProblem('CONVERSATIONS_SCHEMA_INVALID')
        self.pagination(body)
        # Do not inspect/store third-party names, messages, identifiers or contacts.
        return True

    def page(self, cursor=None):
        params = {'direction': 'inbound', 'limit': 200}
        if cursor is not None: params['cursor'] = cursor
        body = self.get('/conversations/'+self.config.api_co_id_test_recipient.get_secret_value()+'/messages', params)
        try:
            data = body['data']; customer = data['customer']
            if customer['phone_number'] != self.config.api_co_id_test_recipient.get_secret_value():
                raise ProviderProblem('CUSTOMER_OUTSIDE_ALLOWLIST')
            if not isinstance(data['messages'], list) or len(data['messages']) > 200: raise ValueError()
            result = []
            for item in data['messages']:
                if item['direction'] != 'INBOUND': raise ProviderProblem('OUTBOUND_OR_UNKNOWN_DIRECTION')
                # A phone-number scoped conversation can contain other channels;
                # only explicit matching WhatsApp sender metadata proves scope.
                if item.get('whatsapp_phone_number_id') != self.config.api_co_id_phone_number_id:
                    raise ProviderProblem('MESSAGE_SENDER_SCOPE_UNVERIFIED')
                if not isinstance(item['id'], str) or not 1 <= len(item['id']) <= 200: raise ValueError()
                at = timestamp(item['timestamp'])
                if at > datetime.now(timezone.utc)+timedelta(minutes=5): raise ValueError()
                kind = item['message_type']
                if not isinstance(kind, str): raise ValueError()
                content = item.get('content')
                if kind == 'TEXT' and (not isinstance(content, str) or not 1 <= len(content) <= 4096): raise ValueError()
                result.append({'id': item['id'], 'at': at.isoformat(), 'text': content if kind == 'TEXT' else None})
            if any(timestamp(a['at']) < timestamp(b['at']) for a,b in zip(result, result[1:])): raise ValueError()
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ProviderProblem('MESSAGES_SCHEMA_INVALID') from None
        return result, *self.pagination(body)

    def collect(self, fence):
        """Re-read from head each tick, never continue an obsolete head cursor.

        Bounded full catch-up before checkpoint commit. Timestamp cursor tie
        semantics are undocumented: ambiguous active-page boundaries fail closed.
        History older than fence does not need traversal or persistence.
        """
        cursor = None; cursors = set(); messages = {}; previous_oldest = None
        for _ in range(20):
            page, more, next_cursor = self.page(cursor)
            if previous_oldest is not None and page and timestamp(page[0]['at']) > previous_oldest:
                raise ProviderProblem('PAGINATION_ORDER_INVALID')
            for message in page:
                old = messages.get(message['id'])
                if old is not None and old != message: raise ProviderProblem('CONFLICTING_MESSAGE_ID')
                messages[message['id']] = message
            oldest = timestamp(page[-1]['at']) if page else None
            if not more or oldest is not None and oldest < fence:
                return sorted((m for m in messages.values() if timestamp(m['at']) >= fence), key=lambda m:(m['at'],m['id']))
            if not page or next_cursor in cursors: raise ProviderProblem('PAGINATION_INCOMPLETE')
            timestamp(next_cursor)
            # No vendor evidence for stable same-timestamp keyset pagination.
            # Do not silently skip new messages or claim completeness on live.
            if self.config.environment != 'test': raise ProviderProblem('PAGINATION_TIE_CONTRACT_UNVERIFIED')
            cursors.add(next_cursor); cursor = next_cursor; previous_oldest = oldest
        raise ProviderProblem('PAGINATION_LIMIT_EXCEEDED')


def authorize_send(config, approved):
    read_configuration(config)
    if approved is not True or config.api_co_id_polling_mode != 'PILOT':
        raise ProviderProblem('POLLING_SEND_APPROVAL_REQUIRED')
    if not config.api_co_id_approval_reference or not config.api_co_id_consent_reference:
        raise ProviderProblem('POLLING_CONSENT_REQUIRED')
    if not 0 < (timestamp(config.api_co_id_expires_at)-datetime.now(timezone.utc)).total_seconds() <= 3600:
        raise ProviderProblem('POLLING_APPROVAL_EXPIRED')
    if config.ruijie_mode != 'mock' or config.ruijie_production_enabled:
        raise ProviderProblem('MOCK_COMMERCE_REQUIRED')


class PollingSender(ApiCoIdAdapter):
    """Reuse official text-send payload; never requires webhook signing secret."""
    def __init__(self, config, *, approved=False, transport=None):
        self.approved = approved
        super().__init__(config, transport)

    def authorize(self):
        authorize_send(self.config, self.approved)
        if self.config.environment == 'test' and type(self.transport) is not httpx.MockTransport:
            raise ProviderProblem('TEST_SOCKET_DENIED')
        if self.config.environment != 'test' and self.transport is not None:
            raise ProviderProblem('FIXTURE_DENIED')

    def send(self, recipient, content):
        self.authorize()
        from contextlib import nullcontext
        lease = (nullcontext() if self.config.environment == 'test' else
            sender_lease(self.config.api_co_id_sender_e164.get_secret_value(), exclusive_host=True, provider='API_CO_ID'))
        try:
            with lease: return super().send(recipient, content)
        except (RuntimeError, OSError, sqlite3.Error):
            raise ProviderProblem('SENDER_COORDINATION_UNAVAILABLE') from None


@contextmanager
def worker_lock(path):
    """One local worker; OS releases byte lock automatically after process exit."""
    import os
    file = open(path, 'a+b')
    acquired = False
    try:
        file.seek(0, 2)
        if file.tell() == 0: file.write(b'0'); file.flush()
        file.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError: raise ProviderProblem('POLLING_WORKER_ALREADY_ACTIVE') from None
        yield
    finally:
        if acquired:
            file.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_UN)
        file.close()


COMMANDS = {'halo', 'hai', 'hi', 'katalog', 'paket', 'bantuan', 'help'}
STOP = {'stop', 'berhenti', 'unsubscribe'}


def run_worker(store, reader, sender, *, duration, interval, watch=True,
               stop_requested=lambda: False, sleep=time.sleep, clock=time.monotonic):
    """Retry GET failures only. Never retry a send or ambiguous result."""
    def record(state, reason):
        with store.db() as db:
            db.execute('INSERT INTO polling_lifecycle(at,state,reason) VALUES(?,?,?)',
                (datetime.now(timezone.utc).isoformat(), state, reason))
        print(json.dumps({'state': state, 'reason': reason}), flush=True)
    record('STARTING', 'WORKER_START')
    deadline = clock() + duration
    failures = 0
    try:
        sender.authorize()
        record('RUNNING', 'AUTHORIZED')
        while clock() < deadline:
            if stop_requested():
                record('STOPPING', 'STOP_REQUESTED')
                record('STOPPED', 'STOP_REQUESTED')
                return
            try:
                store.tick(reader, sender)
                failures = 0
                with store.db() as db:
                    stopped = store.meta(db, 'stopped') == '1'
                    exhausted = store.budget_attempts(db) >= 3
                if stopped or exhausted:
                    reason = 'RECIPIENT_OPTED_OUT' if stopped else 'BUDGET_EXHAUSTED'
                    record('STOPPING', reason)
                    record('STOPPED', reason)
                    return
            except ProviderProblem as error:
                if str(error) not in ('READ_TRANSPORT_FAILED', 'READ_RATE_LIMITED') or failures >= 2:
                    raise
                failures += 1
                record('RUNNING', 'READ_RETRY_BACKOFF')
                # 429 waits conservatively; unknown vendor quota remains unverified.
                delay = 60 if str(error) == 'READ_RATE_LIMITED' else 2 ** failures
                until = min(deadline, clock() + delay)
                while clock() < until and not stop_requested(): sleep(min(.1, until-clock()))
                continue
            if not watch:
                record('STOPPING', 'SINGLE_TICK_COMPLETE')
                record('STOPPED', 'SINGLE_TICK_COMPLETE')
                return
            until = min(deadline, clock() + interval)
            while clock() < until and not stop_requested(): sleep(min(.1, until-clock()))
        record('STOPPING', 'DURATION_ELAPSED')
        record('STOPPED', 'DURATION_ELAPSED')
    except KeyboardInterrupt:
        record('STOPPING', 'INTERRUPTED')
        record('STOPPED', 'INTERRUPTED')
    except Exception as error:
        expired = isinstance(error, ProviderProblem) and str(error) == 'POLLING_APPROVAL_EXPIRED'
        safe_codes = {'READ_TRANSPORT_FAILED', 'READ_RATE_LIMITED', 'READ_HTTP_FAILED',
            'READ_AUTHORIZATION_FAILED', 'MESSAGES_SCHEMA_INVALID', 'RECONCILIATION_REQUIRED',
            'OUTBOUND_HELD_NO_AUTOMATIC_RETRY', 'POLLING_NOT_ARMED'}
        reason = str(error) if isinstance(error, ProviderProblem) and str(error) in safe_codes else 'WORKER_FAILED'
        record('EXPIRED' if expired else 'FAILED', 'AUTHORIZATION_EXPIRED' if expired else reason)
        raise


class PollStore:
    """Separate encrypted local checkpoint/outbox; never operational DB tables."""
    def __init__(self, path, config, *, allowed_commands=None, menu_enabled=False):
        self.path, self.config = str(path), config
        self.allowed_commands = set(COMMANDS if allowed_commands is None else allowed_commands)
        self.menu_enabled = menu_enabled
        if not self.allowed_commands or not self.allowed_commands <= COMMANDS:
            raise ProviderProblem('POLLING_COMMAND_SCOPE_INVALID')
        self.key = config.api_co_id_queue_key.get_secret_value().encode()
        self.cipher = Fernet(self.key)
        binding = self.digest(json.dumps([config.api_co_id_phone_number_id,
            config.api_co_id_test_recipient.get_secret_value(), config.api_co_id_sender_e164.get_secret_value()]))
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS polling_meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            old = db.execute("SELECT value FROM polling_meta WHERE key='binding'").fetchone()
            if old is not None and not hmac.compare_digest(old[0], binding):
                raise ProviderProblem('POLLING_KEY_OR_SCOPE_CHANGED')
            db.execute('INSERT OR IGNORE INTO polling_meta VALUES(?,?)', ('binding', binding))
            db.execute('CREATE TABLE IF NOT EXISTS polling_events (id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,at TEXT NOT NULL,body BLOB NOT NULL,status TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS polling_audit (seq INTEGER PRIMARY KEY,message_hash TEXT NOT NULL,action TEXT NOT NULL,at TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS polling_conversation (scope TEXT PRIMARY KEY, body BLOB NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS polling_lifecycle (seq INTEGER PRIMARY KEY, at TEXT NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS polling_receipts (message_hash TEXT PRIMARY KEY, provider_id BLOB NOT NULL)')
            db.execute("CREATE TRIGGER IF NOT EXISTS polling_insert_audit AFTER INSERT ON polling_events BEGIN INSERT INTO polling_audit(message_hash,action,at) VALUES(NEW.id,NEW.status,strftime('%Y-%m-%dT%H:%M:%fZ','now')); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS polling_update_audit AFTER UPDATE OF status ON polling_events WHEN NEW.status!=OLD.status BEGIN INSERT INTO polling_audit(message_hash,action,at) VALUES(NEW.id,NEW.status,strftime('%Y-%m-%dT%H:%M:%fZ','now')); END")

    def digest(self, text): return hmac.new(self.key, text.encode(), hashlib.sha256).hexdigest()

    def menu_reply(self, db, text):
        """One allowlisted customer per bound store; context and catalog encrypted."""
        from app.domain.packages import PACKAGES
        now = datetime.now(timezone.utc)
        scope = self.digest(self.config.api_co_id_test_recipient.get_secret_value())
        row = db.execute('SELECT body FROM polling_conversation WHERE scope=?', (scope,)).fetchone()
        state = json.loads(self.cipher.decrypt(row[0])) if row else {}
        active = bool(state) and timestamp(state['expires_at']) > now
        if not active: state = {}
        text = text.strip().lower()
        menu = 'Menu BiConnect: ketik Paket untuk katalog atau Bantuan. Pembelian otomatis belum tersedia.'
        if text in ('paket', 'katalog'):
            state = {'packages': [p.code for p in PACKAGES]}
            reply = pilot_information('paket')
        elif text.isascii() and text.isdigit():
            codes = state.get('packages', []) if active else []
            index = int(text) - 1 if len(text) <= 3 else -1
            code = codes[index] if 0 <= index < len(codes) else None
            reply = pilot_information(code) if code and any(p.code == code for p in PACKAGES) else 'Pilihan tidak valid atau menu kedaluwarsa. Ketik Paket untuk membuka katalog.'
        elif text in ('halo', 'hai', 'hi', 'menu', 'kembali', 'batal'):
            state = {}
            reply = 'Halo! ' + menu
        else:
            reply = pilot_information(text)
        state['expires_at'] = (now + timedelta(minutes=10)).isoformat()
        db.execute('INSERT INTO polling_conversation VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET body=excluded.body',
            (scope, self.cipher.encrypt(json.dumps(state).encode())))
        return reply

    @contextmanager
    def db(self):
        connection = sqlite3.connect(self.path, timeout=3)
        try:
            with connection: yield connection
        finally: connection.close()

    @staticmethod
    def meta(db, key, default=None):
        row = db.execute('SELECT value FROM polling_meta WHERE key=?', (key,)).fetchone()
        return row[0] if row else default

    @staticmethod
    def put(db, key, value):
        db.execute('INSERT INTO polling_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))

    def prepare(self, reader):
        if reader.config != self.config: raise ProviderProblem('POLLING_SCOPE_MISMATCH')
        # No checkpoint is committed when the live GET fails or schema is invalid.
        reader.page()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if self.meta(db, 'prepared') is None:
                self.put(db, 'prepared', datetime.now(timezone.utc).isoformat())

    def arm(self, reader, *, approved=False):
        authorize_send(self.config, approved)
        self.prepare(reader)
        ref = self.digest(self.config.api_co_id_approval_reference+'|'+self.config.api_co_id_consent_reference+'|'+self.config.api_co_id_expires_at)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if self.meta(db, 'approval') != ref:
                if self.meta(db, 'approval') is not None:
                    # New explicitly authorized session; preserve lifetime attempts,
                    # checkpoint, event IDs, STOP and old per-permit usage.
                    if self.meta(db, 'budget:' + ref) is not None:
                        raise ProviderProblem('POLLING_APPROVAL_REUSED')
                    previous = 'budget:' + self.meta(db, 'approval')
                    if self.meta(db, previous) is None:
                        self.put(db, previous, self.meta(db, 'attempts', '0'))
                    self.put(db, 'budget:' + ref, 0)
                self.put(db, 'approval', ref)
                self.put(db, 'fence', datetime.now(timezone.utc).isoformat())
            return timestamp(self.meta(db, 'fence'))

    def approval_hash(self):
        return self.digest(self.config.api_co_id_approval_reference+'|'+self.config.api_co_id_consent_reference+'|'+self.config.api_co_id_expires_at)

    def budget_attempts(self, db):
        return int(self.meta(db, 'budget:' + self.approval_hash(), self.meta(db, 'attempts', '0')))

    def observe_tick(self, reader):
        """GET/local checkpoint only. Never constructs a sender or queues replies."""
        if reader.config != self.config: raise ProviderProblem('POLLING_SCOPE_MISMATCH')
        with self.db() as db:
            fence = self.meta(db, 'prepared')
            if fence is None: raise ProviderProblem('POLLING_NOT_PREPARED')
            if self.meta(db, 'stopped') == '1': return 0
        messages = reader.collect(timestamp(fence))
        added = 0
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for message in messages:
                identifier = self.digest(message['id'])
                fingerprint = self.digest(json.dumps(message, sort_keys=True))
                old = db.execute('SELECT fingerprint FROM polling_events WHERE id=?', (identifier,)).fetchone()
                if old:
                    if old[0] != fingerprint: raise ProviderProblem('CONFLICTING_MESSAGE_ID')
                    continue
                text = message['text'].strip().lower() if message['text'] is not None else ''
                status = 'OBSERVED_NO_SEND'
                if text in STOP:
                    self.put(db, 'stopped', 1); status = 'STOPPED'
                    db.execute("UPDATE polling_events SET status='CANCELLED_STOP' WHERE status='PENDING'")
                db.execute('INSERT INTO polling_events VALUES(?,?,?,?,?)',
                    (identifier, fingerprint, message['at'], self.cipher.encrypt(json.dumps(message).encode()), status))
                added += 1
            self.put(db, 'last_successful_read', datetime.now(timezone.utc).isoformat())
        return added

    def tick(self, reader, sender):
        if reader.config != self.config or sender.config != self.config:
            raise ProviderProblem('POLLING_SCOPE_MISMATCH')
        sender.authorize()
        with self.db() as db:
            fence = self.meta(db, 'fence')
            if fence is None or self.meta(db, 'approval') != self.approval_hash(): raise ProviderProblem('POLLING_NOT_ARMED')
            if self.meta(db, 'stopped') == '1': return False
        messages = reader.collect(timestamp(fence))  # Errors are never empty success.
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for message in messages:
                identifier = self.digest(message['id'])
                fingerprint = self.digest(json.dumps(message, sort_keys=True))
                old = db.execute('SELECT fingerprint FROM polling_events WHERE id=?', (identifier,)).fetchone()
                if old:
                    if old[0] != fingerprint: raise ProviderProblem('CONFLICTING_MESSAGE_ID')
                    continue
                text = message['text'].strip().lower() if message['text'] is not None else ''
                stopped = self.meta(db, 'stopped') == '1'
                menu_input = self.menu_enabled and (text in ('menu', 'kembali', 'batal') or (text.isascii() and text.isdigit() and len(text) <= 3))
                status = 'PENDING' if (text in self.allowed_commands or menu_input) and not stopped else 'IGNORED'
                if text in STOP:
                    self.put(db, 'stopped', 1); status = 'STOPPED'
                    db.execute("UPDATE polling_events SET status='CANCELLED_STOP' WHERE status='PENDING'")
                db.execute('INSERT INTO polling_events VALUES(?,?,?,?,?)',
                    (identifier, fingerprint, message['at'], self.cipher.encrypt(json.dumps(message).encode()), status))
            self.put(db, 'last_successful_read', datetime.now(timezone.utc).isoformat())
        return self.send_one(sender)

    def send_one(self, sender):
        if sender.config != self.config: raise ProviderProblem('POLLING_SCOPE_MISMATCH')
        sender.authorize()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if self.meta(db, 'approval') != self.approval_hash(): raise ProviderProblem('POLLING_NOT_ARMED')
            if self.meta(db, 'stopped') == '1': return False
            if db.execute("SELECT 1 FROM polling_events WHERE status IN ('SENDING','UNKNOWN') LIMIT 1").fetchone():
                raise ProviderProblem('RECONCILIATION_REQUIRED')
            attempts = self.budget_attempts(db)
            if attempts >= 3 or time.time()-float(self.meta(db, 'last_attempt', '0')) < 10: return False
            db.execute("UPDATE polling_events SET status='EXPIRED' WHERE status='PENDING' AND at<?",
                ((datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat(),))
            row = db.execute("SELECT id,body FROM polling_events WHERE status='PENDING' AND at>=? ORDER BY at,id LIMIT 1",
                (self.meta(db, 'fence', '9999'),)).fetchone()
            if row is None: return False
            message = json.loads(self.cipher.decrypt(row[1]))
            text = message['text'].strip().lower()
            menu_input = self.menu_enabled and (text in ('menu', 'kembali', 'batal') or (text.isascii() and text.isdigit() and len(text) <= 3))
            if text not in self.allowed_commands and not menu_input:
                raise ProviderProblem('POLLING_COMMAND_SCOPE_INVALID')
            reply = self.menu_reply(db, text) if self.menu_enabled else pilot_information(text)
            budget_key = 'budget:' + self.approval_hash()
            if self.meta(db, budget_key) is not None:self.put(db, budget_key, attempts+1)
            self.put(db, 'attempts', int(self.meta(db, 'attempts', '0'))+1); self.put(db, 'last_attempt', time.time())
            db.execute("UPDATE polling_events SET status='SENDING' WHERE id=?", (row[0],))
        try:
            message = json.loads(self.cipher.decrypt(row[1]))
            if not 0 <= (datetime.now(timezone.utc)-timestamp(message['at'])).total_seconds() <= 300:
                raise ProviderProblem('MESSAGE_WINDOW_NOT_FRESH')
            provider_id = sender.send(self.config.api_co_id_test_recipient.get_secret_value(), reply)
        except Exception:
            with self.db() as db: db.execute("UPDATE polling_events SET status='UNKNOWN' WHERE id=?", (row[0],))
            raise ProviderProblem('OUTBOUND_HELD_NO_AUTOMATIC_RETRY') from None
        status = 'MOCK_SENT' if self.config.environment == 'test' else 'PROVIDER_ACCEPTED'
        with self.db() as db:
            db.execute('INSERT INTO polling_receipts VALUES(?,?)', (row[0], self.cipher.encrypt(provider_id.encode())))
            db.execute('UPDATE polling_events SET status=? WHERE id=?', (status, row[0]))
        return True
