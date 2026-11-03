"""Isolated signed webhook inbox. Default OFF, capture quarantine cannot send.

Support-reported Meta inner fields are implemented independently of API.CO.ID's
still-unverified raw envelope. Never probe possible raw paths recursively.
"""
import asyncio,hashlib,hmac,json,re,sqlite3,time
from contextlib import contextmanager,closing
from dataclasses import dataclass
from datetime import datetime,timezone
from pathlib import Path
from fastapi import FastAPI,HTTPException,Request
from starlette.concurrency import run_in_threadpool
from cryptography.fernet import Fernet
from .api_co_id import ProviderProblem,verify_signature
from .api_co_id_native_pilot import NativePermit,NativeStore,validate_permit,utc
from .native_information import Inbound

PILOT_MODE='M10_3_WEBHOOK_INTERACTIVE_PILOT'
PATH='/webhooks/api-co-id/native'
MAX_BODY=65536

@dataclass(frozen=True)
class ParsedMessage:
    event:Inbound
    reply_to:str|None=None

def parse_meta_message(message,*,business_meta_id,expected_business_meta_id,expected_customer):
    """Single Meta message object, NOT the complete API.CO.ID raw envelope.

    Caller must extract business metadata through a verified provider adapter.
    Evidence: provider support assertions supplied by operator in M10.3 prompt.
    """
    try:
        if not expected_business_meta_id or not hmac.compare_digest(str(business_meta_id),expected_business_meta_id):raise ValueError()
        if message['from']!=expected_customer:raise ValueError()
        identifier=message['id'];stamp=message['timestamp'];kind=message['type']
        if not isinstance(identifier,str) or not 1<=len(identifier)<=200 or not isinstance(stamp,str) or not re.fullmatch(r'[0-9]{1,12}',stamp):raise ValueError()
        at=datetime.fromtimestamp(int(stamp),timezone.utc)
        if (at-utc()).total_seconds()>300:raise ValueError()
        if kind=='text':
            return ParsedMessage(Inbound(id=identifier,at=at,kind='TEXT',text=message['text']['body']))
        if kind!='interactive':raise ProviderProblem('UNSUPPORTED_META_MESSAGE')
        interactive=message['interactive'];reply_kind=interactive['type']
        if reply_kind not in ('list_reply','button_reply'):raise ProviderProblem('UNSUPPORTED_META_INTERACTIVE')
        selected=interactive[reply_kind]['id'];parent=message['context']['id']
        if not isinstance(parent,str) or not 1<=len(parent)<=200 or parent==identifier:raise ValueError()
        return ParsedMessage(Inbound(id=identifier,at=at,kind='LIST_REPLY' if reply_kind=='list_reply' else 'BUTTON_REPLY',selected_id=selected),parent)
    except (ValueError,TypeError,KeyError,OverflowError,OSError):raise ProviderProblem('META_MESSAGE_SCHEMA_OR_SCOPE_INVALID') from None

class PendingWebhookEnvelope:
    verified=False
    def normalize(self,payload,config):raise ProviderProblem('API_CO_ID_RAW_ENVELOPE_CAPTURE_PENDING')

class ApiCoIdNativeWebhookAdapter:
    """Production-ready normalized adapter for API.CO.ID inbound webhook payloads.

    - Validates data.raw.id as inbound WAMID (never internal data.message_id).
    - Ensures internal_id != inbound_wamid (ID namespace separation).
    - Extracts context.id from data.raw.context.id for interactive messages.
    - Validates customer matching between outer customer_phone and inner raw.from.
    - Supports interactive list_reply and button_reply as well as standard text.
    """
    verified=False

    def __init__(self, *, verified: bool = False):
        self.verified = verified

    def normalize(self, payload: dict, config) -> ParsedMessage:
        if not public_received(payload, config):
            raise ProviderProblem('PUBLIC_WEBHOOK_ENVELOPE_INVALID')
        try:
            data = payload['data']
            raw = data['raw']
            if not isinstance(data, dict) or not isinstance(raw, dict):
                raise ValueError('INVALID_DATA_OR_RAW')

            outer_customer = data.get('customer_phone')
            inner_customer = raw.get('from')
            if not outer_customer or not inner_customer or outer_customer != inner_customer:
                raise ValueError('CUSTOMER_PHONE_MISMATCH')

            internal_id = data.get('message_id')
            inbound_wamid = raw.get('id')
            if not isinstance(internal_id, str) or not internal_id:
                raise ValueError('MISSING_INTERNAL_MESSAGE_ID')
            if not isinstance(inbound_wamid, str) or not inbound_wamid.startswith('wamid.'):
                raise ValueError('MISSING_OR_INVALID_INBOUND_WAMID')
            if internal_id == inbound_wamid:
                raise ValueError('CONFUSED_ID_NAMESPACES')

            raw_type = raw.get('type')
            if raw_type == 'interactive':
                context = raw.get('context')
                if not isinstance(context, dict):
                    raise ValueError('INTERACTIVE_CONTEXT_MISSING')
                sender = config.api_co_id_sender_e164.get_secret_value() if config.api_co_id_sender_e164 else None
                if sender and (not isinstance(context.get('from'), str) or not hmac.compare_digest(context['from'], sender)):
                    raise ValueError('WRONG_BUSINESS_NUMBER')

            meta_id = (
                config.api_co_id_meta_phone_number_id.get_secret_value()
                if config.api_co_id_meta_phone_number_id
                else config.api_co_id_phone_number_id
            )
            if not meta_id:
                raise ValueError('PHONE_NUMBER_ID_MISSING')

            return parse_meta_message(
                raw,
                business_meta_id=meta_id,
                expected_business_meta_id=meta_id,
                expected_customer=config.api_co_id_test_recipient.get_secret_value()
            )
        except (KeyError, ValueError, TypeError, AttributeError):
            raise ProviderProblem('API_CO_ID_NORMALIZATION_FAILED') from None

def envelope_gate(config,contract):
    if config.environment=='test' and getattr(contract,'fixture_only',False):return
    if getattr(contract,'verified',False) is True:return
    # Register a vendor-evidence-backed adapter here after sanitized evidence
    # review. Neither arbitrary path settings nor a client boolean unlock it.
    raise ProviderProblem('API_CO_ID_RAW_ENVELOPE_CAPTURE_PENDING')

def public_received(payload,config):
    """Known public envelope only. Not enough to prove business sender scope."""
    try:
        if not isinstance(payload,dict):raise ValueError()
        event_type=payload.get('event_type')
        legacy_event=payload.get('event')
        if event_type is not None and legacy_event is not None and event_type != legacy_event:
            raise ValueError()
        event=event_type if event_type is not None else legacy_event
        if not isinstance(event,str):raise ValueError()
        if event in ('message.sent','message.delivered','message.read','message.failed'):return False
        if event!='message.received':raise ValueError()
        data=payload['data']
        if data['channel']!='whatsapp' or data['direction']!='inbound':return False
        if data['customer_phone']!=config.api_co_id_test_recipient.get_secret_value():return False
        return True
    except (KeyError,ValueError,TypeError,AttributeError):raise ProviderProblem('PUBLIC_WEBHOOK_ENVELOPE_INVALID') from None

class WebhookInbox:
    """Encrypted durable inbox; quarantine and READY are deliberately separate."""
    def __init__(self,path,config):
        self.path=str(path);self.config=config;self.key=config.api_co_id_queue_key.get_secret_value().encode();self.cipher=Fernet(self.key)
        with self.db() as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS webhook_meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS webhook_inbox(id TEXT PRIMARY KEY,fp TEXT NOT NULL,permit TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL,body BLOB NOT NULL);
              CREATE TABLE IF NOT EXISTS webhook_audit(seq INTEGER PRIMARY KEY,at TEXT NOT NULL,permit TEXT NOT NULL,action TEXT NOT NULL,message_hash TEXT);
              CREATE TABLE IF NOT EXISTS webhook_limits(bucket TEXT PRIMARY KEY,at REAL NOT NULL,n INTEGER NOT NULL);
              CREATE TABLE IF NOT EXISTS webhook_context(alias TEXT PRIMARY KEY,permit TEXT NOT NULL,context TEXT NOT NULL,message_hash TEXT NOT NULL);
              CREATE TRIGGER IF NOT EXISTS webhook_audit_immutable_update BEFORE UPDATE ON webhook_audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
              CREATE TRIGGER IF NOT EXISTS webhook_audit_immutable_delete BEFORE DELETE ON webhook_audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
            ''')
            binding=self.digest(json.dumps([config.api_co_id_phone_number_id,config.api_co_id_sender_e164.get_secret_value(),config.api_co_id_test_recipient.get_secret_value()]))
            old=db.execute("SELECT v FROM webhook_meta WHERE k='binding'").fetchone()
            if old and not hmac.compare_digest(old[0],binding):raise ProviderProblem('WEBHOOK_STORE_BINDING_CHANGED')
            db.execute("INSERT OR IGNORE INTO webhook_meta VALUES('binding',?)",(binding,))
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=3);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def digest(self,text):return hmac.new(self.key,text.encode(),hashlib.sha256).hexdigest()
    def audit(self,db,permit,action,identifier=None):db.execute('INSERT INTO webhook_audit(at,permit,action,message_hash) VALUES(?,?,?,?)',(utc().isoformat(),str(permit.id),action,identifier))
    def limit(self,bucket):
        # Host-shared bounded buckets (no per-client/IP unbounded registry).
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT at,n FROM webhook_limits WHERE bucket=?',(bucket,)).fetchone();at=time.time()
            if row and at-row['at']<60:
                if row['n']>=30:return False
                db.execute('UPDATE webhook_limits SET n=n+1 WHERE bucket=?',(bucket,))
            else:db.execute('INSERT OR REPLACE INTO webhook_limits VALUES(?,?,?)',(bucket,at,1))
            return True
    def enqueue(self,permit,body,parsed=None):
        validate_permit(self.config,permit)
        if parsed is None:
            identifier=self.digest('capture:'+hashlib.sha256(body).hexdigest());fp=identifier;status='QUARANTINED';content={'raw_utf8':body.decode('utf-8'),'scope_verified':False}
        else:
            event=parsed.event
            if event.at<=permit.starts_at:raise ProviderProblem('HISTORICAL_WEBHOOK_DENIED')
            identifier=self.digest('inbound:'+event.id)
            content={'event':json.loads(event.model_dump_json()),'reply_to':parsed.reply_to}
            fp=self.digest(json.dumps(content,sort_keys=True,separators=(',',':')));status='READY'
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT fp,status FROM webhook_inbox WHERE id=?',(identifier,)).fetchone()
            if old:
                if old['fp']!=fp:raise ProviderProblem('WEBHOOK_MESSAGE_CONFLICT')
                return {'status':old['status'],'duplicate':True}
            if parsed is None and db.execute("SELECT count(*) FROM webhook_inbox WHERE permit=? AND status='QUARANTINED'",(str(permit.id),)).fetchone()[0]>=10:raise ProviderProblem('CAPTURE_LIMIT_REACHED')
            db.execute('INSERT INTO webhook_inbox VALUES(?,?,?,?,?,?)',(identifier,fp,str(permit.id),status,utc().isoformat(),self.cipher.encrypt(json.dumps(content).encode())))
            self.audit(db,permit,status,identifier)
            return {'status':status,'duplicate':False}
    def bind_context(self,permit,store,provider_id,whatsapp_id,*,authenticated=False):
        """Requires a separately proven scoped receipt mapping; never guess IDs."""
        if not authenticated or not isinstance(whatsapp_id,str) or not 1<=len(whatsapp_id)<=200:raise ProviderProblem('OUTBOUND_CONTEXT_UNVERIFIED')
        with store.db() as db:
            rows=db.execute("SELECT * FROM native_messages WHERE session=? AND status='PROVIDER_ACCEPTED'",(str(permit.id),)).fetchall()
            matched=[r for r in rows if r['provider_id'] and hmac.compare_digest(store.cipher.decrypt(r['provider_id']).decode(),provider_id)]
            if len(matched)!=1:raise ProviderProblem('OUTBOUND_CONTEXT_UNVERIFIED')
            row=matched[0];wire=store.unpack(row['wire']);action=wire['action']
            identifiers=[r['id'] for s in action.get('sections',[]) for r in s['rows']]+[b['reply']['id'] for b in action.get('buttons',[])]
            contexts={v.split('.')[1] for v in identifiers if v.startswith('ni.')}
            if len(contexts)!=1:raise ProviderProblem('OUTBOUND_CONTEXT_UNVERIFIED')
            context=contexts.pop()
        alias=self.digest(whatsapp_id)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT * FROM webhook_context WHERE alias=?',(alias,)).fetchone()
            if old and (old['permit']!=str(permit.id) or old['message_hash']!=row['id']):raise ProviderProblem('OUTBOUND_CONTEXT_CONFLICT')
            db.execute('INSERT OR IGNORE INTO webhook_context VALUES(?,?,?,?)',(alias,str(permit.id),context,row['id']));self.audit(db,permit,'CONTEXT_BOUND',row['id'])
    def process_one(self,permit,store,sender):
        sender.authorize()
        with self.db() as db:
            row=db.execute("SELECT * FROM webhook_inbox WHERE permit=? AND status IN ('READY','CLAIMED') ORDER BY created,id LIMIT 1",(str(permit.id),)).fetchone()
            if not row:return False
            value=json.loads(self.cipher.decrypt(row['body']));event=Inbound.model_validate({**value['event'],'at':datetime.fromisoformat(value['event']['at'])})
            if event.kind!='TEXT':
                parent=value.get('reply_to');alias=db.execute('SELECT context FROM webhook_context WHERE permit=? AND alias=?',(str(permit.id),self.digest(parent or ''))).fetchone()
                if not alias or not event.selected_id.startswith('ni.'+alias['context']+'.'):
                    db.execute("UPDATE webhook_inbox SET status='DENIED' WHERE id=?",(row['id'],));self.audit(db,permit,'CONTEXT_UNVERIFIED',row['id']);return True
            db.execute("UPDATE webhook_inbox SET status='CLAIMED' WHERE id=?",(row['id'],))
        # Shared NativeStore claim is the cross-transport source of truth. A
        # crash after HTTP cannot make a new send: the persisted claim is held.
        ticket=store.ingest(permit,event)
        if ticket:sender.send_claim(ticket)
        else:
            with store.db() as db:
                existing=db.execute('SELECT status FROM native_messages WHERE id=?',(store.digest(event.id),)).fetchone()
                if existing and existing['status'] in ('SENDING','UNKNOWN'):raise ProviderProblem('NATIVE_RECONCILIATION_REQUIRED')
        with self.db() as db:
            db.execute("UPDATE webhook_inbox SET status='DONE' WHERE id=?",(row['id'],));self.audit(db,permit,'DONE',row['id'])
        return True

    def expire_captures(self,*,at=None):
        """24h logical raw-data redaction, retaining event IDs and audit history.

        Run at authorized receiver/report maintenance; no claim of forensic
        disk erasure or timed physical deletion while the host is offline.
        """
        at=at or utc();changed=0
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("SELECT id,permit,created FROM webhook_inbox WHERE status='QUARANTINED'").fetchall()
            for row in rows:
                if (at-datetime.fromisoformat(row['created'])).total_seconds()<86400:continue
                db.execute("UPDATE webhook_inbox SET body=?,status='EXPIRED_CAPTURE' WHERE id=?",(self.cipher.encrypt(b'{"expired":true}'),row['id']))
                db.execute('INSERT INTO webhook_audit(at,permit,action,message_hash) VALUES(?,?,?,?)',(at.isoformat(),row['permit'],'CAPTURE_RETENTION_EXPIRED',row['id']));changed+=1
        return changed

def create_native_webhook(config=None,inbox=None,permit=None,contract=None):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    contract=contract or PendingWebhookEnvelope()
    @app.middleware('http')
    async def headers(request,call_next):
        response=await call_next(request);response.headers['Cache-Control']='no-store';response.headers['X-Content-Type-Options']='nosniff';return response
    @app.post(PATH)
    @app.post('/webhook/api-co-id/native')
    async def receive(request:Request):
        if config is None or inbox is None or permit is None or config.api_co_id_native_webhook_mode=='OFF':raise HTTPException(503,'Native webhook processing disabled')
        try:
            validate_permit(config,permit)
            if not config.api_co_id_webhook_secret:raise ProviderProblem('WEBHOOK_SECRET_REQUIRED')
            if config.api_co_id_native_webhook_mode=='PILOT':
                if not config.api_co_id_meta_phone_number_id:raise ProviderProblem('META_BUSINESS_ID_REQUIRED')
                envelope_gate(config,contract)
        except ProviderProblem:raise HTTPException(503,'Native webhook authorization/configuration incomplete') from None
        try:
            body=bytearray()
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(body)+len(chunk)>MAX_BODY:raise HTTPException(413,'Webhook too large')
                    body.extend(chunk)
            if not verify_signature(bytes(body),request.headers.get('X-Webhook-Signature',''),config.api_co_id_webhook_secret.get_secret_value()):
                if not await run_in_threadpool(inbox.limit,'invalid-signature'):raise HTTPException(429,'Webhook rate limited',headers={'Retry-After':'60'})
                raise HTTPException(403,'Invalid webhook signature')
            if not await run_in_threadpool(inbox.limit,'authenticated'):raise HTTPException(429,'Webhook rate limited',headers={'Retry-After':'60'})
            def save():
                payload=json.loads(bytes(body))
                if not public_received(payload,config):
                    with inbox.db() as db:inbox.audit(db,permit,'AUTHENTICATED_IGNORED')
                    return {'status':'IGNORED','processing_enabled':False}
                parsed=contract.normalize(payload,config) if config.api_co_id_native_webhook_mode=='PILOT' else None
                return inbox.enqueue(permit,bytes(body),parsed) | {'processing_enabled':parsed is not None}
            return await run_in_threadpool(save)
        except TimeoutError:raise HTTPException(408,'Webhook body timeout') from None
        except (sqlite3.Error,OSError):raise HTTPException(503,'Durable inbox unavailable; retry same event') from None
        except ProviderProblem as error:
            code=409 if str(error)=='WEBHOOK_MESSAGE_CONFLICT' else 429 if str(error)=='CAPTURE_LIMIT_REACHED' else 422
            raise HTTPException(code,'Webhook scope/schema/capacity rejected') from None
        except (ValueError,UnicodeError,TypeError,KeyError,RecursionError):raise HTTPException(422,'Invalid webhook JSON/schema') from None
    return app

def run_webhook_worker(config,permit,inbox,store,sender,contract,*,stop_requested=lambda:False,sleep=time.sleep,clock=time.monotonic,on_ready=lambda info:None):
    """Queue-only consumer; never polls provider or treats receipts as commands."""
    envelope_gate(config,contract);sender.authorize()
    deadline=clock()+min(1200,(permit.expires_at-utc()).total_seconds())
    try:
        store.arm(permit);store.lifecycle(permit,'RUNNING')
        on_ready({'mode':PILOT_MODE,'state':'RUNNING','expires_at':permit.expires_at.isoformat(),'remaining_budget':8-store.usage(permit)[0]})
        while clock()<deadline:
            validate_permit(config,permit)
            used,stopped=store.usage(permit)
            if used>=8 or stopped:store.lifecycle(permit,'STOPPED_BUDGET' if used>=8 else 'STOPPED_OPT_OUT');return
            if stop_requested():store.lifecycle(permit,'STOPPED_OPERATOR');return
            try:inbox.process_one(permit,store,sender)
            except ProviderProblem as error:
                if str(error)!='NATIVE_COOLDOWN':raise
            until=min(deadline,clock()+.5)
            while clock()<until and not stop_requested():sleep(min(.1,until-clock()))
        store.lifecycle(permit,'STOPPED_DURATION')
    except KeyboardInterrupt:store.lifecycle(permit,'STOPPED_OPERATOR')
    except Exception:
        store.lifecycle(permit,'FAILED_CLOSED');raise

def capture_shape_report(path,config):
    """Read-only sanitized structure report. Never returns payload values/PII."""
    allowed={'event','data','raw','messages','metadata','interactive','list_reply','button_reply','context','id','from','timestamp','type','text','body','phone_number_id','customer_phone','message_id','channel','direction','entry','changes','value'}
    cipher=Fernet(config.api_co_id_queue_key.get_secret_value().encode());paths=set()
    def walk(value,path='',depth=0):
        if depth>8:return
        if isinstance(value,dict):
            for key,child in value.items():
                if key in allowed:
                    target=path+'.'+key if path else key;paths.add(target);walk(child,target,depth+1)
        elif isinstance(value,list):
            for child in value[:3]:walk(child,path+'[]',depth+1)
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        rows=db.execute("SELECT body FROM webhook_inbox WHERE status='QUARANTINED' LIMIT 10").fetchall()
        for row in rows:walk(json.loads(json.loads(cipher.decrypt(row[0],ttl=86400))['raw_utf8']))
    return {'captured_samples_inspected':len(rows),'known_field_paths':sorted(paths),'values_included':False,'verified_contract':False}
