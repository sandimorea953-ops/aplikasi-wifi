"""No socket transport exists here. Query secrets never reach httpx request logging."""
import hmac
import re
import threading
import time
from urllib.parse import urlparse
import httpx
from pydantic import SecretStr

_TICKET_MARKER_RE = re.compile(r"^CS\d{6}-\d{3,}$", re.IGNORECASE)


def is_support_ticket_reference(value: str | None, approval_reference: str | None = None) -> bool:
    """Returns True when a marker string is a support ticket ID rather than an auth token."""
    if not value:
        return False
    stripped = value.strip()
    if not stripped:
        return False
    if approval_reference and stripped.lower() == approval_reference.strip().lower():
        return True
    return bool(_TICKET_MARKER_RE.fullmatch(stripped))


def resolve_oauth_bootstrap_token(
    bootstrap_marker: SecretStr | None,
    approval_reference: str | None = None,
) -> SecretStr | None:
    """Returns explicit non-ticket bootstrap token if provided, else None (omit query token)."""
    if bootstrap_marker is None:
        return None
    raw = bootstrap_marker.get_secret_value().strip()
    if not raw or is_support_ticket_reference(raw, approval_reference):
        return None
    return SecretStr(raw)


class RuijieApiError(RuntimeError):
    def __init__(self, kind='API_REJECTED', *, vendor_code: int | None = None):
        self.kind = kind
        self.vendor_code = vendor_code
        super().__init__('Ruijie Open API: ' + kind)

class RuijieLiveDisabled(RuijieApiError):
    def __init__(self):super().__init__('LIVE_DISABLED')

class RuijieReadOnlyProductionDisabled:
    def request(self,*args,**kwargs):raise RuijieLiveDisabled()

class RuijieOpenApiClient:
    def __init__(self,transport,*,base_url='https://cloud-as.ruijienetworks.com',timeout=5,sleeper=time.sleep):
        if not isinstance(transport,httpx.MockTransport):raise RuijieLiveDisabled()
        parsed=urlparse(base_url)
        if parsed.scheme!='https' or parsed.netloc!='cloud-as.ruijienetworks.com' or parsed.path not in ('','/') or parsed.query or parsed.fragment:
            raise RuijieApiError('REGION_NOT_APPROVED')
        if not 0<timeout<=15:raise RuijieApiError('INVALID_TIMEOUT')
        self._transport=transport;self._base=base_url.rstrip('/');self._timeout=timeout;self._sleep=sleeper
        self.tokens=None

    def _exchange(self,method,path,*,params=None,body=None,retry=False):
        # Token POST completion may be uncertain; never repeat it automatically.
        attempts=2 if retry and method=='GET' else 1
        for attempt in range(attempts):
            try:
                req_headers = {'Accept': 'application/json'}
                if body is not None:
                    req_headers['Content-Type'] = 'application/json'
                request=httpx.Request(method,self._base+path,params=params,json=body,headers=req_headers,
                    extensions={'timeout':{'connect':self._timeout,'read':self._timeout,'write':self._timeout,'pool':self._timeout}})
                # Direct FAKE transport avoids httpx.Client INFO logs containing query access_token.
                response=self._transport.handle_request(request)
                status=response.status_code
                if status==401:raise RuijieApiError('AUTH_REJECTED')
                if status==403:raise RuijieApiError('PERMISSION_DENIED')
                if status==429:
                    delay=response.headers.get('Retry-After','1')
                    if retry and attempt+1<attempts and delay.isdigit() and int(delay)<=1:
                        self._sleep(int(delay));continue
                    raise RuijieApiError('RATE_LIMITED')
                if status>=500:
                    if retry and attempt+1<attempts:continue
                    raise RuijieApiError('REMOTE_UNAVAILABLE')
                if status<200 or status>=300:raise RuijieApiError('HTTP_REJECTED')
                data=response.json()
                if not isinstance(data,dict) or type(data.get('code')) is not int:raise RuijieApiError('INCOMPLETE_RESPONSE')
                if data['code']!=0:raise RuijieApiError('API_REJECTED', vendor_code=data['code'])
                return data
            except (httpx.TimeoutException,httpx.TransportError):
                if retry and attempt+1<attempts:continue
                raise RuijieApiError('TRANSPORT_UNCERTAIN' if method=='POST' else 'TRANSPORT_FAILED') from None
            except (ValueError,UnicodeError):raise RuijieApiError('INCOMPLETE_RESPONSE') from None
        raise RuijieApiError('REMOTE_UNAVAILABLE')

    def get(self,path,params=None):
        allowed=(r'/service/api/group/single/tree',r'/service/api/org/account/info',
            r'/service/api/intl/usergroup/list/[0-9]+',r'/service/api/open/auth/voucher/getList/[0-9]+',
            r'/service/api/open/v1/dev/user/current-user')
        if not any(re.fullmatch(p,path) for p in allowed):raise RuijieApiError('UNDOCUMENTED_OPERATION')
        match=re.fullmatch(r'/service/api/(?:intl/usergroup/list|open/auth/voucher/getList)/([0-9]+)',path)
        if match and int(match.group(1))!=8141116:raise RuijieApiError('NETWORK_SCOPE_MISMATCH')
        if self.tokens is None:raise RuijieApiError('TOKEN_MANAGER_REQUIRED')
        token=self.tokens.get()
        try:return self._exchange('GET',path,params={**(params or {}),'access_token':token.get_secret_value()},retry=True)
        except RuijieApiError as error:
            # Only refresh token on documented token expiration (Code 4), session timeout (Code 3), or HTTP 401.
            # Never refresh on Parameter Error (Code 2) or Permission Denied (Code 5) to prevent infinite loops.
            if error.kind!='AUTH_REJECTED' and not (error.kind=='API_REJECTED' and error.vendor_code in (3, 4)):raise
            self.tokens.invalidate(token)
            token=self.tokens.get()
            return self._exchange('GET',path,params={**(params or {}),'access_token':token.get_secret_value()},retry=False)

class RuijieTokenManager:
    def __init__(self,client,appid:SecretStr,secret:SecretStr,bootstrap_marker:SecretStr | None=None,*,ttl=3600,clock=time.monotonic,approval_reference:str | None=None,inactivity_ttl:int=1500):
        if not 60<=ttl<=2592000:raise RuijieApiError('INVALID_TOKEN_TTL')
        if not appid or not appid.get_secret_value().strip() or not secret or not secret.get_secret_value().strip():
            raise RuijieApiError('INCOMPLETE_CONFIGURATION')
        self._client=client;self._appid=appid;self._secret=secret
        self._marker = resolve_oauth_bootstrap_token(bootstrap_marker, approval_reference)
        self._ttl=ttl;self._inactivity_ttl=inactivity_ttl;self._clock=clock;self._expires=0;self._last_accessed=0;self._token=None;self._lock=threading.Lock();client.tokens=self
    def get(self):
        with self._lock:
            now = self._clock()
            if self._token is not None and now < self._expires:
                if (now - self._last_accessed) < self._inactivity_ttl:
                    self._last_accessed = now
                    return self._token
                self._token = None
            body = {
                'appid': self._appid.get_secret_value(),
                'secret': self._secret.get_secret_value(),
            }
            params = {'token': self._marker.get_secret_value()} if self._marker is not None else None
            data = self._client._exchange('POST', '/service/api/oauth20/client/access_token',
                params=params, body=body, retry=False)
            value = data.get('accessToken') or data.get('access_token')
            if not value and isinstance(data.get('data'), dict):
                value = data['data'].get('accessToken') or data['data'].get('access_token')
            if not isinstance(value, str) or not value:
                raise RuijieApiError('INCOMPLETE_TOKEN_RESPONSE')
            expires_in = data.get('expiresIn') if data.get('expiresIn') is not None else data.get('expires_in')
            effective_ttl = self._ttl
            if isinstance(expires_in, int) and not isinstance(expires_in, bool) and 60 <= expires_in <= 2592000:
                effective_ttl = expires_in
            self._token=SecretStr(value);self._expires=now+effective_ttl-30;self._last_accessed=now
            return self._token
    def invalidate(self,previous):
        with self._lock:
            if self._token is not None and hmac.compare_digest(self._token.get_secret_value(),previous.get_secret_value()):
                self._expires=0;self._token=None

class RuijieVoucherCreatorProductionDisabled:
    def create(self,*args,**kwargs):raise RuijieLiveDisabled()
