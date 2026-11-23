"""Gated HTTP I/O. Default factory does not construct any live socket transport."""
import json
import hmac
import logging
import math
import re
import threading
import time
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote,quote_plus
import httpx
from app.domain.data_contracts import DataSource
from .client import RuijieApiError, RuijieLiveDisabled, resolve_oauth_bootstrap_token
from .read_only_policy import require_authorization,operation_for

class SecretRedactor(logging.Filter):
    def __init__(self):super().__init__();self._values=set();self._lock=threading.Lock();self._users=0;self._loggers=set()
    def register(self,*values):
        with self._lock:
            for value in values:
                if isinstance(value,str) and value:
                    self._values.update((value,quote(value,safe=''),quote_plus(value)))
    def retain(self):
        with self._lock:self._users+=1
    def release(self):
        with self._lock:
            self._users-=1
            if self._users>0:return
            for logger in self._loggers:logger.removeFilter(self)
            self._loggers.clear();self._values.clear()
    def clean(self,value):
        text=str(value)
        with self._lock:
            for secret in sorted(self._values,key=len,reverse=True):text=text.replace(secret,'[REDACTED]')
        text=re.sub(r'([?&][A-Za-z_][A-Za-z0-9_]*=)[^&\s\'"<>]+',r'\1[REDACTED]',text)
        text=re.sub(r'(?i)((?:access_token|accessToken|appid|secret|token)["\']?\s*[:=]\s*)["\']?[^\s,}&"\']+',r'\1[REDACTED]',text)
        return text
    def filter(self,record):
        record.msg=self.clean(record.getMessage());record.args=()
        record.exc_info=None;record.exc_text=None;record.stack_info=None
        return True
    def install(self):
        names={'httpx','httpcore','httpcore.connection','httpcore.http11','httpcore.http2','httpcore.proxy','httpcore.socks_proxy','biconnect.ruijie.transport'}
        names.update(n for n in logging.Logger.manager.loggerDict if n.startswith(('httpcore.','httpx.')))
        for name in names:
            logger=logging.getLogger(name)
            if self not in logger.filters:logger.addFilter(self)
            self._loggers.add(logger)

class RateBudget:
    def __init__(self,clock=time.monotonic):self.clock=clock;self.until=0;self.lock=threading.Lock()
    def check(self):
        with self.lock:
            if self.clock()<self.until:raise RuijieApiError('RATE_LIMIT_COOLDOWN')
    def defer(self,seconds):
        with self.lock:self.until=max(self.until,self.clock()+seconds)


_live_budgets={}
_live_budgets_lock=threading.Lock()
def scoped_live_budget(config):
    # Process-local cooldown survives per-request client construction; never keyed by a secret.
    key=(config.ruijie_open_api_expected_tenant_id,config.ruijie_open_api_group_id)
    with _live_budgets_lock:
        if key not in _live_budgets:
            if len(_live_budgets)>=32:raise RuijieApiError('RATE_SCOPE_CAPACITY')
            _live_budgets[key]=RateBudget()
        return _live_budgets[key]


def retry_after(value,now):
    if value is None:return 1.0
    if value.isdigit():return float(int(value))
    try:
        target=parsedate_to_datetime(value)
        if target.tzinfo is None:raise ValueError()
        return max(0.0,(target-now).total_seconds())
    except (ValueError,TypeError,OverflowError):return None


def remove_secrets(value):
    forbidden={'password','secret','appid','accesstoken','access_token','token','codeno','vouchercode','qrcodeurl','api_key','server_key'}
    if isinstance(value,dict):return {k:remove_secrets(v) for k,v in value.items() if k.lower() not in forbidden}
    if isinstance(value,list):return [remove_secrets(v) for v in value]
    return value

class ReadOnlyHttpTransport:
    """All business calls are GET. Token POST belongs to AuthenticationHttpTransport."""
    authentication=False
    def __init__(self,config,authorization=None,*,wire=None,sleeper=time.sleep,clock=time.monotonic,utc_clock=None,budget=None,redactor=None):
        self.config=config.model_copy(deep=True);self.authorization=authorization;self._sleep=sleeper;self._utc_clock=utc_clock or (lambda:datetime.now(timezone.utc))
        self._budget=budget or RateBudget(clock);self._redactor=redactor or SecretRedactor()
        if wire is not None and not isinstance(wire,httpx.MockTransport):raise RuijieApiError('UNTRUSTED_TRANSPORT_INJECTION')
        if config.ruijie_open_api_transport_mode=='LIVE':require_authorization(config,authorization,self._utc_clock())
        elif config.ruijie_open_api_transport_mode!='MOCK' or wire is None:raise RuijieApiError('MOCK_TRANSPORT_REQUIRED')
        # Production boundary: no socket transport may be constructed in this release,
        # even with a manually forged legacy capability and all environment flags.
        if wire is None:raise RuijieLiveDisabled()
        self._wire=wire
        self._source=DataSource.MOCK if isinstance(self._wire,httpx.MockTransport) else DataSource.RUIJIE_READ_ONLY
        self._redactor.retain();self._redactor.install();self._closed=False
    @property
    def source(self):return self._source
    def close(self):
        if not self._closed:
            self._wire.close();self._redactor.release();self._closed=True
    def _check(self,request):
        if self.source==DataSource.RUIJIE_READ_ONLY or self.config.ruijie_open_api_transport_mode=='LIVE':require_authorization(self.config,self.authorization,self._utc_clock())
        operation=operation_for(request,self.config.ruijie_open_api_group_id,self.authentication)
        if self.config.ruijie_open_api_transport_mode=='LIVE' and not self.authentication and operation not in self.authorization.operations:raise RuijieApiError('OPERATION_NOT_AUTHORIZED')
        if not self.authentication and not request.url.params.get('access_token'):
            raise RuijieApiError('AUTH_PARAMETER_MISSING')
        if not self.authentication and request.content:raise RuijieApiError('GET_BODY_DENIED')
        if self.authentication:
            try:
                body=json.loads(request.content)
                if not isinstance(body,dict) or set(body)!={'appid','secret'} or not all(isinstance(v,str) and v for v in body.values()):raise ValueError()
                req_token = request.url.params.get('token', '')
                if self.config.ruijie_open_api_transport_mode=='LIVE':
                    expected_marker = resolve_oauth_bootstrap_token(
                        self.config.ruijie_open_api_bootstrap_marker,
                        self.config.ruijie_open_api_approval_reference,
                    )
                    if expected_marker is not None and not req_token:
                        raise RuijieApiError('AUTH_PARAMETER_MISSING')
                    if expected_marker is None and req_token:
                        raise RuijieApiError('AUTH_PARAMETER_MISMATCH')
                    expected_pairs = [
                        (body['appid'], self.config.ruijie_open_api_app_id.get_secret_value()),
                        (body['secret'], self.config.ruijie_open_api_secret.get_secret_value()),
                    ]
                    if expected_marker is not None:
                        expected_pairs.append((req_token, expected_marker.get_secret_value()))
                    if not all(hmac.compare_digest(a, b) for a, b in expected_pairs):
                        raise RuijieApiError('AUTH_PARAMETER_MISMATCH')
                self._redactor.register(*body.values())
            except RuijieApiError:
                raise
            except (ValueError,TypeError,UnicodeError):raise RuijieApiError('AUTH_SCHEMA_INVALID') from None
        self._redactor.register(*(v for k,v in request.url.params.multi_items() if k in ('token','access_token','appid','secret')))
        self._redactor.install();self._budget.check()
        return operation
    def send(self,request):
        operation=self._check(request)
        timeout=self.config.ruijie_open_api_timeout_seconds
        if not 0<timeout<=15:raise RuijieApiError('INVALID_TIMEOUT')
        for attempt in range(2):
            self._check(request)
            outgoing=httpx.Request(request.method,request.url,content=request.content,
                headers={'Content-Type':'application/json','Accept':'application/json'},
                extensions={'timeout':{'connect':timeout,'read':timeout,'write':timeout,'pool':timeout}})
            response=None
            try:
                response=self._wire.handle_request(outgoing)
                if response.status_code==401:raise RuijieApiError('AUTH_REJECTED')
                if response.status_code==403:raise RuijieApiError('PERMISSION_DENIED')
                if response.status_code==429:
                    delay=retry_after(response.headers.get('Retry-After'),self._utc_clock())
                    if delay is None:raise RuijieApiError('RATE_LIMITED')
                    self._budget.defer(delay)
                    if attempt==0 and delay<=2:
                        response.close();self._sleep(delay);continue
                    raise RuijieApiError('RATE_LIMITED')
                if response.status_code>=500:
                    if self.authentication:raise RuijieApiError('TOKEN_OUTCOME_UNCERTAIN')
                    if attempt==0:response.close();self._sleep(.25);continue
                    raise RuijieApiError('REMOTE_UNAVAILABLE')
                if not 200<=response.status_code<300:raise RuijieApiError('HTTP_REJECTED')
                chunks=[];size=0
                for chunk in response.iter_bytes():
                    size+=len(chunk)
                    if size>1024*1024:raise RuijieApiError('RESPONSE_TOO_LARGE')
                    chunks.append(chunk)
                data=json.loads(b''.join(chunks))
                if not isinstance(data,dict) or type(data.get('code')) is not int:raise RuijieApiError('INCOMPLETE_RESPONSE')
                if data['code']!=0:raise RuijieApiError('API_REJECTED', vendor_code=data['code'])
                if self.authentication:
                    nested = data.get('data') if isinstance(data.get('data'), dict) else {}
                    token_val = data.get('accessToken') or data.get('access_token') or nested.get('accessToken') or nested.get('access_token')
                    if isinstance(token_val, str) and token_val:
                        self._redactor.register(token_val)
                    result = {'code': 0, 'accessToken': token_val}
                    exp = data.get('expiresIn') if data.get('expiresIn') is not None else data.get('expires_in')
                    if exp is None:
                        exp = nested.get('expiresIn') if nested.get('expiresIn') is not None else nested.get('expires_in')
                    if isinstance(exp, int) and not isinstance(exp, bool) and exp > 0:
                        result['expiresIn'] = exp
                    return result
                return remove_secrets(data)
            except (httpx.TimeoutException,httpx.TransportError):
                if self.authentication:raise RuijieApiError('TOKEN_OUTCOME_UNCERTAIN') from None
                if attempt==0:self._sleep(.25);continue
                raise RuijieApiError('TRANSPORT_FAILED') from None
            except (ValueError,UnicodeError):raise RuijieApiError('INCOMPLETE_RESPONSE') from None
            except RuijieApiError:raise
            except Exception:raise RuijieApiError('TRANSPORT_FAILED') from None
            finally:
                if response is not None:response.close()
        raise RuijieApiError('RETRY_EXHAUSTED')

class AuthenticationHttpTransport(ReadOnlyHttpTransport):
    authentication=True
