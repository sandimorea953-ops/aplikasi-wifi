"""Read-only facade; legacy MockTransport client/creators are unchanged."""
import httpx
from pydantic import SecretStr
from .client import RuijieApiError, RuijieTokenManager, resolve_oauth_bootstrap_token
from .http_transport import ReadOnlyHttpTransport,AuthenticationHttpTransport,SecretRedactor,RateBudget,scoped_live_budget
from .read_only_policy import AUTH_PATH,HOST,require_authorization
from .fixtures import DocumentationFixtureTransport

class RuijieReadOnlyHttpClient:
    def __init__(self,config,authorization=None,*,wire=None,sleeper=None,clock=None,utc_clock=None):
        if config.ruijie_open_api_transport_mode=='LIVE':require_authorization(config,authorization,utc_clock() if utc_clock else None)
        origin=config.ruijie_base_url or 'https://'+HOST
        if origin!='https://'+HOST:raise RuijieApiError('REGION_NOT_APPROVED')
        self._origin=origin;self._config=config;self._authorization=authorization;self._last_success=False;self._scope_checked=False;self.tenant_id=None;self.network_id=None;self.account_info=None
        options={'wire':wire,'redactor':SecretRedactor()}
        if sleeper is not None:options['sleeper']=sleeper
        if utc_clock is not None:options['utc_clock']=utc_clock
        options['budget']=RateBudget(clock) if clock else scoped_live_budget(config) if config.ruijie_open_api_transport_mode=='LIVE' and wire is None else RateBudget()
        self.read_transport=ReadOnlyHttpTransport(config,authorization,**options)
        try:self.auth_transport=AuthenticationHttpTransport(config,authorization,**options)
        except Exception:self.read_transport.close();raise
        self.tokens=None
        # In MOCK, never reuse server credential values even if accidentally configured.
        if config.ruijie_open_api_transport_mode=='MOCK':
            marker = SecretStr('fixture-only-marker') if resolve_oauth_bootstrap_token(config.ruijie_open_api_bootstrap_marker, config.ruijie_open_api_approval_reference) is not None else None
            values=[SecretStr('fixture-only-app'),SecretStr('fixture-only-secret'),marker]
        else:
            marker = resolve_oauth_bootstrap_token(config.ruijie_open_api_bootstrap_marker, config.ruijie_open_api_approval_reference)
            values=[config.ruijie_open_api_app_id,config.ruijie_open_api_secret,marker]
        RuijieTokenManager(self,*values,ttl=config.ruijie_open_api_token_ttl_seconds,approval_reference=config.ruijie_open_api_approval_reference)
    @property
    def source(self):return self.read_transport.source
    def close(self):self.read_transport.close();self.auth_transport.close()
    def _exchange(self,method,path,*,params=None,body=None,retry=False):
        if method!='POST' or path!=AUTH_PATH:raise RuijieApiError('READ_ONLY_METHOD_DENIED')
        return self.auth_transport.send(httpx.Request('POST',self._origin+path,params=params,json=body))
    def _ensure_scope(self):
        if self._scope_checked:return
        is_mock = self._config.ruijie_open_api_transport_mode == 'MOCK'
        is_discovery = self._authorization and getattr(self._authorization, 'tenant_id', None) == 'DISCOVERY'
        expected = 'fixture-tenant' if is_mock else self._config.ruijie_open_api_expected_tenant_id
        tenant = self.get('/service/api/org/account/info')
        self.account_info = tenant
        discovered_tenant = str(tenant.get('defaultTenant', ''))
        if is_discovery:
            self.tenant_id = discovered_tenant
        else:
            if not expected or discovered_tenant != expected:
                raise RuijieApiError('TENANT_SCOPE_MISMATCH')
            self.tenant_id = expected
        tree = self.get('/service/api/group/single/tree', {'depth': 'BUILDING'})
        def flatten(groups):
            if not isinstance(groups, list): raise RuijieApiError('INCOMPLETE_GROUPS')
            for g in groups:
                if not isinstance(g, dict): raise RuijieApiError('INCOMPLETE_GROUPS')
                yield g
                yield from flatten(g.get('subGroups', []))
        groups = [g for g in flatten(tree.get('groups')) if g.get('groupId') == 8141116]
        if len(groups) != 1 or groups[0].get('name') != self._config.ruijie_open_api_group_name or groups[0].get('timezone') != self._config.ruijie_open_api_region:
            raise RuijieApiError('NETWORK_SCOPE_MISMATCH')
        self.network_id = 8141116
        self._scope_checked = True
    def get(self,path,params=None):
        # Validate method/path/scope BEFORE token acquisition, so blocked operations cause zero calls.
        from .read_only_policy import operation_for
        operation=operation_for(httpx.Request('GET',self._origin+path,params=params),self._config.ruijie_open_api_group_id)
        if operation not in ('tenant_identity','network_identity'):
            if self._authorization and getattr(self._authorization, 'tenant_id', None) == 'DISCOVERY':
                raise RuijieApiError('TENANT_APPROVAL_REQUIRED')
            self._ensure_scope()
        token=self.tokens.get()
        def send(value):return self.read_transport.send(httpx.Request('GET',self._origin+path,params={**(params or {}),'access_token':value.get_secret_value()}))
        try:data=send(token)
        except RuijieApiError as error:
            if error.kind!='AUTH_REJECTED':raise
            self.tokens.invalidate(token);data=send(self.tokens.get())
        if operation not in ('tenant_identity','network_identity'):
            def scope_check(value):
                if isinstance(value,dict):
                    if value.get('groupId') is not None and str(value['groupId'])!=str(self.network_id):raise RuijieApiError('RESPONSE_NETWORK_MISMATCH')
                    if value.get('tenantId') is not None and str(value['tenantId'])!=self.tenant_id:raise RuijieApiError('RESPONSE_TENANT_UNVERIFIED')
                    for v in value.values():scope_check(v)
                elif isinstance(value,list):
                    for v in value:scope_check(v)
            scope_check(data)
        self._last_success=True
        return data

class NetworkFixtureTransport(DocumentationFixtureTransport):
    """Sanitized response shape from2.6.1.1; values exclusively synthetic."""
    def handle(self,request):
        if request.url.path=='/service/api/maint/devices':
            self.calls.append((request.method,request.url.path))
            category=request.url.params.get('common_type')
            return httpx.Response(200,json={'code':0,'totalCount':1,'deviceList':[{
                'serialNumber':'MOCK-'+category+'-001','productClass':'MOCK-MODEL','commonType':category,
                'onlineStatus':'ON','name':'Fixture '+category,'groupId':8141116,'localIp':'192.168.110.1'}]})
        return super().handle(request)

def build_read_only_client(config,authorization=None):
    if config.ruijie_open_api_transport_mode=='MOCK':
        fixture=NetworkFixtureTransport()
        return RuijieReadOnlyHttpClient(config,wire=httpx.MockTransport(fixture.handle),sleeper=lambda _:None)
    # No permit issuer or HTTP activation endpoint exists in M3A.
    return RuijieReadOnlyHttpClient(config,authorization)
