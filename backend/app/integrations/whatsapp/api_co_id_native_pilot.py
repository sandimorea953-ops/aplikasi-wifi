"""Isolated bounded native pilot infrastructure. No activation/permit issuer.

Real transport code is prepared, but official native inbound contract/entitlement
are pending. The installed production contract deliberately fails closed.
"""
import hashlib,hmac,json,sqlite3,time,uuid
from contextlib import contextmanager,nullcontext
from datetime import datetime,timezone
from pathlib import Path
from typing import Literal
from cryptography.fernet import Fernet
from pydantic import BaseModel,ConfigDict,Field,SecretStr,model_validator
import httpx
from .api_co_id import ProviderProblem,verify_signature
from .api_co_id_interactive import ApiCoIdInteractiveAdapter,normalize_provider_event
from .api_co_id_polling import Reader,read_configuration,timestamp,worker_lock
from .channel_registry import sender_lease
from .native_information import Inbound,compose,SCOPE

def utc():return datetime.now(timezone.utc)

class NativePermit(BaseModel):
    model_config=ConfigDict(extra='forbid',hide_input_in_errors=True,frozen=True)
    id:uuid.UUID
    scope:Literal['NATIVE_INTERACTIVE_INFORMATION_ONLY']
    starts_at:datetime
    expires_at:datetime
    max_outbound:Literal[8]
    sender:SecretStr
    recipient:SecretStr
    phone_id:str=Field(min_length=1,max_length=200)
    approval_reference:str=Field(min_length=1,max_length=200)
    consent_reference:str=Field(min_length=1,max_length=200)
    @model_validator(mode='after')
    def duration(self):
        if self.starts_at.tzinfo is None or self.expires_at.tzinfo is None or not 0<(self.expires_at-self.starts_at).total_seconds()<=1200:
            raise ValueError('Invalid native permit duration')
        return self

def validate_permit(config,permit):
    read_configuration(config)
    if type(permit) is not NativePermit or permit.scope!=SCOPE:raise ProviderProblem('NATIVE_PERMIT_REQUIRED')
    if permit.max_outbound!=8 or not 0<(permit.expires_at-permit.starts_at).total_seconds()<=1200:raise ProviderProblem('NATIVE_PERMIT_LIMIT_INVALID')
    if not permit.starts_at<=utc()<permit.expires_at:raise ProviderProblem('NATIVE_PERMIT_EXPIRED')
    pairs=[(permit.sender.get_secret_value(),config.api_co_id_sender_e164.get_secret_value()),
           (permit.recipient.get_secret_value(),config.api_co_id_test_recipient.get_secret_value()),
           (permit.phone_id,config.api_co_id_phone_number_id),
           (permit.approval_reference,config.api_co_id_approval_reference),
           (permit.consent_reference,config.api_co_id_consent_reference)]
    if any(not b or not hmac.compare_digest(a.encode(),b.encode()) for a,b in pairs):raise ProviderProblem('NATIVE_PERMIT_SCOPE_MISMATCH')
    if config.ruijie_mode!='mock' or config.ruijie_production_enabled:raise ProviderProblem('NATIVE_COMMERCE_CONFIGURATION_DENIED')

def load_permit(path,config):
    """Private operator-signed envelope; no issuer or approval inferred from env."""
    try:
        raw=Path(path).read_bytes()
        if len(raw)>8192:raise ValueError()
        envelope=json.loads(raw)
        if set(envelope)!={'permit','signature'}:raise ValueError()
        canonical=json.dumps(envelope['permit'],sort_keys=True,separators=(',',':')).encode()
        expected=hmac.new(config.api_co_id_queue_key.get_secret_value().encode(),b'native-permit-v1:'+canonical,hashlib.sha256).hexdigest()
        if not hmac.compare_digest(envelope['signature'],expected):raise ValueError()
        permit=NativePermit.model_validate(envelope['permit']);validate_permit(config,permit)
        return permit
    except Exception:raise ProviderProblem('NATIVE_PRIVATE_PERMIT_INVALID') from None

class PendingProviderContract:
    """Only documented text. No guessed Meta envelope, no LIVE capability flag."""
    verified_native=False
    entitlement_verified=False
    def normalize(self,raw,source,config):
        result=normalize_provider_event(raw,authenticated=True,source=source)
        if result['kind']!='TEXT':raise ProviderProblem('UNSUPPORTED_INBOUND')
        data=raw['data'] if source=='webhook' else raw
        return Inbound(id=result['message_id'],at=timestamp(raw['timestamp'] if source=='webhook' else data['timestamp']),kind='TEXT',text=result['text'])
    def native(self,*args):raise ProviderProblem('INBOUND_CONTRACT_PENDING')

def contract_gate(config,contract,transport):
    if config.environment=='test':
        if type(transport) is not httpx.MockTransport or not getattr(contract,'fixture_only',False):raise ProviderProblem('NATIVE_TEST_SOCKET_DENIED')
    else:
        if not config.api_co_id_native_enabled or config.api_co_id_mode!='PILOT':raise ProviderProblem('NATIVE_RUNTIME_DISABLED')
        # Future vendor-verified implementation must be registered here after
        # evidence review. An injected fake/boolean cannot enable runtime LIVE.
        if type(contract) is not PendingProviderContract or transport is not None:raise ProviderProblem('NATIVE_FIXTURE_RUNTIME_DENIED')
        if not contract.verified_native or not contract.entitlement_verified:raise ProviderProblem('INBOUND_CONTRACT_PENDING')

class NativeReader(Reader):
    def __init__(self,config,contract,*,transport=None):
        super().__init__(config,approved=True,transport=transport);self.contract=contract
    def collect_events(self,fence):
        body=self.get('/conversations/'+self.config.api_co_id_test_recipient.get_secret_value()+'/messages',{'direction':'inbound','limit':200})
        try:
            data=body['data'];messages=data['messages']
            if data['customer']['phone_number']!=self.config.api_co_id_test_recipient.get_secret_value() or not isinstance(messages,list) or len(messages)>200:raise ValueError()
            more,_=self.pagination(body)
            if more:raise ProviderProblem('NATIVE_PAGINATION_INCOMPLETE')
            result=[]
            for item in messages:
                if item.get('whatsapp_phone_number_id')!=self.config.api_co_id_phone_number_id or item.get('direction')!='INBOUND':raise ValueError()
                at=timestamp(item['timestamp'])
                if at>utc() and (at-utc()).total_seconds()>300:raise ValueError()
                if at<=fence:continue
                kind=item.get('message_type')
                if kind!='TEXT':raise ProviderProblem('NATIVE_WEBHOOK_REQUIRED')
                event=self.contract.normalize(item,'polling',self.config)
                result.append(event)
            return sorted(result,key=lambda e:(e.at,e.id))
        except (KeyError,TypeError,ValueError):raise ProviderProblem('NATIVE_INBOUND_SCHEMA_INVALID') from None

class NativeStore:
    """One SQLite store shared by polling/webhook. Encrypted state/outbound.

    Reservation + state + audit atomic, before HTTP. SENDING/UNKNOWN never retry.
    No operational PostgreSQL connection; separate from historical three-budget.
    """
    def __init__(self,path,config):
        self.path=str(path);self.config=config;self.key=config.api_co_id_queue_key.get_secret_value().encode();self.cipher=Fernet(self.key)
        with self.db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS native_meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS native_sessions(id TEXT PRIMARY KEY,binding TEXT NOT NULL,fence TEXT NOT NULL,expires TEXT NOT NULL,used INTEGER NOT NULL DEFAULT 0,stopped INTEGER NOT NULL DEFAULT 0,state BLOB,last_at REAL NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS native_messages(id TEXT PRIMARY KEY,session TEXT NOT NULL,fp TEXT NOT NULL,status TEXT NOT NULL,at TEXT NOT NULL,wire BLOB,ticket TEXT UNIQUE,provider_id BLOB,delivery TEXT,transport_started INTEGER NOT NULL DEFAULT 0,inbound_meta BLOB);
                CREATE TABLE IF NOT EXISTS native_audit(seq INTEGER PRIMARY KEY,at TEXT NOT NULL,session TEXT NOT NULL,event TEXT NOT NULL,message_hash TEXT);
                CREATE TRIGGER IF NOT EXISTS native_audit_no_update BEFORE UPDATE ON native_audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
                CREATE TRIGGER IF NOT EXISTS native_audit_no_delete BEFORE DELETE ON native_audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
            ''')
            binding=self.digest(json.dumps([config.api_co_id_phone_number_id,config.api_co_id_sender_e164.get_secret_value(),config.api_co_id_test_recipient.get_secret_value()]))
            old=db.execute("SELECT v FROM native_meta WHERE k='binding'").fetchone()
            if old and not hmac.compare_digest(old[0],binding):raise ProviderProblem('NATIVE_STORE_BINDING_CHANGED')
            db.execute("INSERT OR IGNORE INTO native_meta VALUES('binding',?)",(binding,))
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=3);db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()
    def digest(self,text):return hmac.new(self.key,text.encode(),hashlib.sha256).hexdigest()
    def pack(self,data):return self.cipher.encrypt(json.dumps(data).encode())
    def unpack(self,data):return json.loads(self.cipher.decrypt(data)) if data else {}
    def audit(self,db,permit,event,message=None):db.execute('INSERT INTO native_audit(at,session,event,message_hash) VALUES(?,?,?,?)',(utc().isoformat(),str(permit.id),event,message))
    def arm(self,permit):
        validate_permit(self.config,permit)
        binding=self.digest(permit.model_dump_json())
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM native_meta WHERE k='stopped' AND v='1'").fetchone():raise ProviderProblem('RECIPIENT_OPTED_OUT')
            existing=db.execute('SELECT binding,stopped FROM native_sessions WHERE id=?',(str(permit.id),)).fetchone()
            if existing and existing['binding']!=binding:raise ProviderProblem('NATIVE_PERMIT_CHANGED')
            if existing and existing['stopped']:raise ProviderProblem('NATIVE_SESSION_STOPPED')
            if not existing:
                if db.execute('SELECT 1 FROM native_sessions WHERE stopped=0 AND used<8 AND julianday(expires)>julianday(?)',(utc().isoformat(),)).fetchone():raise ProviderProblem('NATIVE_OTHER_SESSION_ACTIVE')
                if db.execute("SELECT 1 FROM native_messages WHERE status IN ('SENDING','UNKNOWN')").fetchone():raise ProviderProblem('NATIVE_RECONCILIATION_REQUIRED')
                db.execute('INSERT INTO native_sessions(id,binding,fence,expires) VALUES(?,?,?,?)',(str(permit.id),binding,utc().isoformat(),permit.expires_at.isoformat()))
                self.audit(db,permit,'ARMED')
    def session(self,db,permit):
        validate_permit(self.config,permit)
        row=db.execute('SELECT * FROM native_sessions WHERE id=?',(str(permit.id),)).fetchone()
        if not row or row['binding']!=self.digest(permit.model_dump_json()):raise ProviderProblem('NATIVE_NOT_ARMED')
        if row['stopped']:raise ProviderProblem('NATIVE_SESSION_STOPPED')
        return row
    def ingest(self,permit,event):
        if type(event) is not Inbound:raise ProviderProblem('NORMALIZED_EVENT_REQUIRED')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');row=self.session(db,permit)
            if event.at<=timestamp(row['fence']):return None
            if (event.at-utc()).total_seconds()>300:raise ProviderProblem('NATIVE_FUTURE_EVENT')
            identifier=self.digest(event.id);fp=self.digest(event.model_dump_json())
            old=db.execute('SELECT fp FROM native_messages WHERE id=?',(identifier,)).fetchone()
            if old:
                if old['fp']!=fp:raise ProviderProblem('NATIVE_DUPLICATE_CONFLICT')
                return None
            if db.execute("SELECT 1 FROM native_messages WHERE status IN ('SENDING','UNKNOWN')").fetchone():raise ProviderProblem('NATIVE_RECONCILIATION_REQUIRED')
            state=self.unpack(row['state'])
            metadata=self.pack({'provider_inbound_id':event.id,'kind':event.kind,'selected_id':event.selected_id})
            if event.kind=='TEXT' and event.text.strip().lower() in ('stop','berhenti','unsubscribe'):
                db.execute('UPDATE native_sessions SET stopped=1 WHERE id=?',(str(permit.id),));db.execute("INSERT OR REPLACE INTO native_meta VALUES('stopped','1')")
                self.audit(db,permit,'RECIPIENT_STOP',identifier);return None
            if db.execute("SELECT 1 FROM native_meta WHERE k='stopped' AND v='1'").fetchone():raise ProviderProblem('RECIPIENT_OPTED_OUT')
            if row['used']>=8:raise ProviderProblem('NATIVE_BUDGET_EXHAUSTED')
            if time.time()-row['last_at']<10:raise ProviderProblem('NATIVE_COOLDOWN')
            try:wire,new_state=compose(event,state)
            except ProviderProblem as error:
                db.execute('INSERT INTO native_messages(id,session,fp,status,at,inbound_meta) VALUES(?,?,?,?,?,?)',(identifier,str(permit.id),fp,'DENIED',event.at.isoformat(),metadata))
                self.audit(db,permit,str(error),identifier);return None
            ticket=uuid.uuid4().hex
            db.execute('INSERT INTO native_messages(id,session,fp,status,at,wire,ticket,inbound_meta) VALUES(?,?,?,?,?,?,?,?)',(identifier,str(permit.id),fp,'SENDING',event.at.isoformat(),self.pack(wire),ticket,metadata))
            db.execute('UPDATE native_sessions SET used=used+1,last_at=?,state=? WHERE id=?',(time.time(),self.pack(new_state),str(permit.id)))
            self.audit(db,permit,'RESERVED',identifier)
            return ticket
    def take(self,permit,ticket):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE');self.session(db,permit)
            row=db.execute("SELECT * FROM native_messages WHERE session=? AND ticket=? AND status='SENDING' AND transport_started=0",(str(permit.id),ticket)).fetchone()
            if not row:raise ProviderProblem('NATIVE_OUTBOUND_RESERVATION_REQUIRED')
            db.execute('UPDATE native_messages SET transport_started=1 WHERE id=?',(row['id'],));self.audit(db,permit,'TRANSPORT_STARTED',row['id'])
            return row['id'],self.unpack(row['wire']),timestamp(row['at'])
    def finish(self,permit,identifier,status,provider_id=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            changed=db.execute('UPDATE native_messages SET status=?,provider_id=? WHERE id=? AND session=? AND status=?',(status,self.cipher.encrypt(provider_id.encode()) if provider_id else None,identifier,str(permit.id),'SENDING')).rowcount
            if changed!=1:raise ProviderProblem('NATIVE_OUTBOUND_STATE_CONFLICT')
            self.audit(db,permit,status,identifier)
    def lifecycle(self,permit,status):
        with self.db() as db:
            if status.startswith('STOPPED_') or status=='FAILED_CLOSED':db.execute('UPDATE native_sessions SET stopped=1 WHERE id=?',(str(permit.id),))
            self.audit(db,permit,status)
    def usage(self,permit):
        with self.db() as db:
            row=db.execute('SELECT used,stopped FROM native_sessions WHERE id=?',(str(permit.id),)).fetchone()
            return (row['used'],bool(row['stopped'])) if row else (0,False)

    def observe_receipt(self,permit,provider_id,status,*,authenticated=False):
        """Internal trusted-reader hook, never infer delivery from send HTTP200."""
        if not authenticated or status not in ('DELIVERED','READ','FAILED'):raise ProviderProblem('NATIVE_RECEIPT_UNVERIFIED')
        with self.db() as db:
            rows=db.execute("SELECT id,provider_id,delivery FROM native_messages WHERE session=? AND status='PROVIDER_ACCEPTED'",(str(permit.id),)).fetchall()
            matches=[r for r in rows if r['provider_id'] and hmac.compare_digest(self.cipher.decrypt(r['provider_id']).decode(),provider_id)]
            if len(matches)!=1:raise ProviderProblem('NATIVE_RECEIPT_SCOPE_INVALID')
            row=matches[0]
            if row['delivery']=='READ' and status=='DELIVERED':return
            db.execute('UPDATE native_messages SET delivery=? WHERE id=?',(status,row['id']));self.audit(db,permit,status,row['id'])

class NativePilotSender(ApiCoIdInteractiveAdapter):
    def __init__(self,config,permit,store,contract,*,transport=None):
        self.permit,self.store,self.contract=permit,store,contract
        super().__init__(config,transport)
    def authorize(self):
        validate_permit(self.config,self.permit);contract_gate(self.config,self.contract,self.transport)
    def send(self,*args):raise ProviderProblem('NATIVE_TEXT_FALLBACK_NOT_APPROVED')
    def send_native(self,*args,**kwargs):
        raise ProviderProblem('NATIVE_OUTBOUND_RESERVATION_REQUIRED')
    def send_claim(self,ticket):
        self.authorize()
        lease=nullcontext() if self.config.environment=='test' else sender_lease(self.config.api_co_id_sender_e164.get_secret_value(),exclusive_host=True,provider='API_CO_ID')
        with lease:
            identifier,wire,at=self.store.take(self.permit,ticket)
            try:
                provider_id=ApiCoIdInteractiveAdapter.send_native(self,self.permit.recipient.get_secret_value(),wire,last_verified_inbound=at,capability_verified=True)
            except Exception:
                self.store.finish(self.permit,identifier,'UNKNOWN');raise ProviderProblem('NATIVE_SEND_HELD_NO_RETRY') from None
            self.store.finish(self.permit,identifier,'PROVIDER_ACCEPTED',provider_id)
            return provider_id

def webhook_event(body,signature,config,contract):
    if len(body)>65536 or not config.api_co_id_webhook_secret or not verify_signature(body,signature,config.api_co_id_webhook_secret.get_secret_value()):raise ProviderProblem('NATIVE_WEBHOOK_AUTHENTICATION_FAILED')
    try:
        value=json.loads(body);data=value['data']
        if value.get('event')!='message.received' or data.get('channel')!='whatsapp' or data.get('direction')!='inbound' or data.get('customer_phone')!=config.api_co_id_test_recipient.get_secret_value():raise ValueError()
        # Public webhook example lacks verified sender phone-ID metadata. Do not
        # guess a header/field; production native contract must prove this scope.
        return contract.native(value,'webhook',config)
    except (ValueError,KeyError,TypeError):raise ProviderProblem('NATIVE_WEBHOOK_SCHEMA_INVALID') from None

def route_webhook(body,signature,config,permit,store,sender,contract):
    """Future ingress hook, NOT a mounted/public webhook. Shares polling dedup."""
    sender.authorize()
    event=webhook_event(body,signature,config,contract)
    ticket=store.ingest(permit,event)
    return sender.send_claim(ticket) if ticket else None

def run_native_worker(config,permit,store,reader,sender,*,stop_requested=lambda:False,interval=15,duration=1200,sleep=time.sleep,clock=time.monotonic,on_ready=lambda info:None):
    if not 1<=duration<=1200 or not 15<=interval<=60:raise ProviderProblem('NATIVE_WORKER_LIMIT_INVALID')
    sender.authorize()  # before GET, arming or transport construction
    deadline=clock()+min(duration,(permit.expires_at-utc()).total_seconds())
    try:
        store.arm(permit);store.lifecycle(permit,'RUNNING')
        on_ready({'state':'NATIVE_WORKER_RUNNING','started_at':utc().isoformat(),'expires_at':permit.expires_at.isoformat(),'remaining_budget':8-store.usage(permit)[0]})
        while clock()<deadline:
            validate_permit(config,permit)
            if stop_requested():store.lifecycle(permit,'STOPPED_OPERATOR');return
            used,stopped=store.usage(permit)
            if used>=8 or stopped:store.lifecycle(permit,'STOPPED_BUDGET' if used>=8 else 'STOPPED_OPT_OUT');return
            with store.db() as db:fence=timestamp(store.session(db,permit)['fence'])
            for event in reader.collect_events(fence):
                if stop_requested():store.lifecycle(permit,'STOPPED_OPERATOR');return
                try:ticket=store.ingest(permit,event)
                except ProviderProblem as error:
                    if str(error)=='NATIVE_COOLDOWN':break  # re-read later; never checkpoint an unreserved event
                    raise
                if ticket:sender.send_claim(ticket)
                if store.usage(permit)[0]>=8:store.lifecycle(permit,'STOPPED_BUDGET');return
            until=min(deadline,clock()+interval)
            while clock()<until and not stop_requested():sleep(min(.1,until-clock()))
        store.lifecycle(permit,'STOPPED_DURATION')
    except KeyboardInterrupt:store.lifecycle(permit,'STOPPED_OPERATOR')
    except Exception:
        store.lifecycle(permit,'FAILED_CLOSED');raise
