"""Restricted official Meta transport. Configuration is not vendor approval evidence."""
import hashlib,hmac,json,re
from datetime import datetime,timezone
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url
import httpx
from sqlite3 import Error as RegistryError
from contextlib import nullcontext
from .channel_registry import sender_lease
from .cloud import CloudProblem

class PilotBlocked(Exception):pass

def stamp(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

def validate_database(config):
    try:
        url=make_url(config.meta_pilot_database_url.get_secret_value())
        main=make_url(config.database_url.get_secret_value()) if config.database_url else None
        if (url.drivername!='postgresql+psycopg' or url.host not in ('127.0.0.1','localhost','::1')
            or not (url.database or '').endswith(('_dev','_test')) and not (url.database or '').startswith('test_')
            or main and main.database==url.database or config.environment not in ('development','test')):raise ValueError()
        return url
    except Exception:raise PilotBlocked('Separate loopback development/test pilot database required') from None

def authorize(config,at=None):
    at=at or datetime.now(timezone.utc)
    try:
        if config.meta_provider_mode!='PILOT' or not config.meta_pilot_enabled or config.environment not in ('development','test'):raise ValueError()
        if config.meta_sender_kind!='META_TEST_NUMBER' or config.meta_eligibility_status!='VERIFIED_INDEPENDENT':raise ValueError()
        if config.environment!='test' and (not re.fullmatch(r'[1-9][0-9]{7,14}',config.meta_test_sender_e164 or '') or config.meta_test_sender_e164=='6285121114667'):raise ValueError()
        if any(not ref or not re.fullmatch(r'[A-Za-z0-9_.:/-]{3,128}',ref) for ref in (config.meta_eligibility_reference,config.meta_pilot_approval_reference,config.meta_pilot_consent_reference)):raise ValueError()
        expiry=datetime.fromisoformat(config.meta_pilot_expires_at)
        if expiry.tzinfo is None or not 0<(expiry-at).total_seconds()<=3600:raise ValueError()
        if any(not re.fullmatch(r'[0-9]{5,32}',v or '') for v in (config.meta_app_id,config.meta_waba_id,config.meta_phone_number_id)):raise ValueError()
        if not re.fullmatch(r'v[1-9][0-9]{0,2}\.0',config.meta_graph_api_version or ''):raise ValueError()
        if len(config.meta_test_recipient_allowlist)!=1 or not re.fullmatch(r'[1-9][0-9]{7,14}',config.meta_test_recipient_allowlist[0]):raise ValueError()
        secrets=[config.meta_app_secret,config.meta_verify_token,config.meta_access_token,config.meta_pilot_encryption_key,config.meta_pilot_identity_key]
        values=[v.get_secret_value() for v in secrets]
        if len(set(values))!=5 or any(len(v)<32 or v.lower().startswith(('your','replace','placeholder','example')) for v in values):raise ValueError()
        if (config.bot_encryption_key and values[3]==config.bot_encryption_key.get_secret_value()) or (config.bot_ownership_secret and values[4]==config.bot_ownership_secret.get_secret_value()):raise ValueError()
        Fernet(values[3].encode());validate_database(config)
        return expiry
    except Exception:raise PilotBlocked('Pilot disabled or prerequisites/eligibility/authorization incomplete') from None

def digest(config,value):return hmac.new(config.meta_pilot_identity_key.get_secret_value().encode(),value.encode(),hashlib.sha256).hexdigest()
def encrypt(config,value):return Fernet(config.meta_pilot_encryption_key.get_secret_value().encode()).encrypt(value.encode()).decode()
def decrypt(config,value):return Fernet(config.meta_pilot_encryption_key.get_secret_value().encode()).decrypt(value.encode()).decode()
def scope(config):return digest(config,json.dumps([config.meta_app_id,config.meta_waba_id,config.meta_phone_number_id,config.meta_graph_api_version,config.meta_test_recipient_allowlist,config.meta_pilot_approval_reference,config.meta_pilot_consent_reference,config.meta_pilot_expires_at,config.environment]))

class MetaPilotAdapter:
    """Only text/interactive replies; no templates, media, token refresh or commerce."""
    def __init__(self,config,transport=None):
        authorize(config)
        if transport is not None and type(transport) is not httpx.MockTransport:raise PilotBlocked('Unsupported transport')
        if (config.environment=='test') != (type(transport) is httpx.MockTransport):raise PilotBlocked('Fake transports are test-only; tests cannot construct LIVE sockets')
        self.config=config;self.transport=transport

    def send_template(self,*args,**kwargs):
        raise PilotBlocked('Real templates and H-1 are disabled for initial pilot')

    def send(self,recipient,text,buttons=None):
        config=self.config;authorize(config)
        if (config.environment=='test') != (type(self.transport) is httpx.MockTransport):raise PilotBlocked('Transport environment changed')
        if recipient not in config.meta_test_recipient_allowlist or not isinstance(text,str) or not 1<=len(text)<=4096:raise PilotBlocked('Restricted recipient or invalid reply')
        payload={'messaging_product':'whatsapp','recipient_type':'individual','to':recipient,'type':'text','text':{'body':text,'preview_url':False}}
        if buttons:
            if len(text)>1024 or len(buttons)>3 or any(k not in ('MENU','PACKAGES','HELP') or not 1<=len(label)<=20 for k,label in buttons):raise PilotBlocked('Invalid pilot buttons')
            payload.pop('text');payload.update(type='interactive',interactive={'type':'button','body':{'text':text},'action':{'buttons':[{'type':'reply','reply':{'id':k,'title':label}} for k,label in buttons]}})
        # Fixed official host/path, bearer header only; no redirects, environment proxies or POST retries.
        try:
            with (sender_lease(config.meta_test_sender_e164,exclusive_host=True) if config.environment!='test' else nullcontext()), httpx.Client(transport=self.transport,timeout=config.meta_pilot_timeout_seconds,trust_env=False,follow_redirects=False) as client:
                response=client.post(f'https://graph.facebook.com/{config.meta_graph_api_version}/{config.meta_phone_number_id}/messages',headers={'Authorization':'Bearer '+config.meta_access_token.get_secret_value()},json=payload)
        except httpx.TransportError:raise CloudProblem('AMBIGUOUS_SEND_NO_AUTOMATIC_RETRY') from None
        except (RuntimeError, OSError, RegistryError):raise PilotBlocked('Sender coordination unavailable or already active') from None
        if response.status_code==429:
            value=response.headers.get('Retry-After','60')
            if not value.isdigit() or int(value)>86400:raise CloudProblem('RATE_LIMIT_REVIEW_REQUIRED')
            raise CloudProblem('RATE_LIMITED',max(1,int(value)))
        if response.status_code in (401,403):raise CloudProblem('AUTHORIZATION_FAILED')
        if response.status_code>=500:raise CloudProblem('AMBIGUOUS_SEND_NO_AUTOMATIC_RETRY')
        if response.status_code!=200:raise CloudProblem('MESSAGE_REJECTED')
        try:
            value=response.json();identifier=value['messages'][0]['id']
            if not isinstance(identifier,str) or not 1<=len(identifier)<=200:raise ValueError()
            for contact in value.get('contacts',[]):
                if contact.get('wa_id')!=recipient:raise ValueError()
            return identifier
        except (ValueError,KeyError,IndexError,TypeError):raise CloudProblem('AMBIGUOUS_PROVIDER_RESPONSE') from None
