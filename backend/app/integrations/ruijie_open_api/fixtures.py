"""Synthetic values in documentation-shaped envelopes; never tenant evidence."""
import secrets
import threading
import uuid
import httpx
from pydantic import SecretStr
from app.domain.packages import PACKAGES
from .client import RuijieOpenApiClient,RuijieTokenManager,RuijieApiError
from .models import GenerateVoucherRequest
from .readers import parse

class DocumentationFixtureTransport:
    def __init__(self,scenario='success'):
        self.scenario=scenario;self.calls=[];self.generated=[];self.token=secrets.token_urlsafe(32)
        self.groups=[{'id':p.user_group_id,'userGroupName':p.code,'authProfileId':str(uuid.uuid5(uuid.NAMESPACE_URL,'biconnect-fixture:'+p.code)),
            'quota':p.quota_mb,'timePeriod':p.duration_minutes,'downloadRateLimit':None,'uploadRateLimit':None,'noOfDevice':1,'bindMac':0} for p in PACKAGES if p.user_group_id is not None]
    def handle(self,request):
        path=request.url.path;self.calls.append((request.method,path)) # No query/body retained.
        if path.endswith('/oauth20/client/access_token'):
            if self.scenario=='auth_rejected':return httpx.Response(401)
            return httpx.Response(200,json={'code':0,'accessToken':self.token})
        if self.scenario=='rate_limit':return httpx.Response(429,headers={'Retry-After':'60'})
        if self.scenario=='permission_denied':return httpx.Response(403)
        if self.scenario=='token_expired':return httpx.Response(401)
        if self.scenario=='timeout':raise httpx.ReadTimeout('fixture timeout')
        if path.endswith('/group/single/tree'):
            return httpx.Response(200,json={'code':0,'groups':[{'groupId':8141116 if self.scenario!='wrong_network' else 1,'name':'BiConnect','timezone':'Asia/Jakarta','type':'BUILDING'}]})
        if path.endswith('/org/account/info'):return httpx.Response(200,json={'code':0,'defaultTenant':'fixture-tenant' if self.scenario!='wrong_tenant' else 'other-fixture-tenant'})
        if '/intl/usergroup/list/' in path:
            start=int(request.url.params['pageIndex']);size=int(request.url.params['pageSize'])
            return httpx.Response(200,json={'code':0,'count':len(self.groups),'data':self.groups[start:start+size]})
        if '/voucher/getList/' in path:
            start=int(request.url.params['start']);size=int(request.url.params['pageSize'])
            values=self.generated or [self.voucher('fixture-unused','1'),self.voucher('fixture-used','2'),self.voucher('fixture-expired','3')]
            return httpx.Response(200,json={'code':0,'voucherData':{'code':0,'count':len(values),'list':values[start:start+size]}})
        if path.endswith('/current-user'):return httpx.Response(200,json={'code':0,'list':[{'mac':'02:00:00:00:00:01','activeSec':5}],'totalCount':1})
        if '/voucher/create/' in path:
            if self.scenario in ('wrong_profile','wrong_user_group'):return httpx.Response(200,json={'code':1})
            value=self.voucher(str(uuid.uuid4()),'1');self.generated.append(value)
            if self.scenario=='post_timeout':raise httpx.ReadTimeout('fixture outcome uncertain')
            values=[value]
            if self.scenario=='duplicate_uuid':values=[value,value]
            if self.scenario=='incomplete':values=[{'status':'1'}]
            return httpx.Response(200,json={'code':0,'voucherData':{'code':0,'count':len(values),'list':values}})
        return httpx.Response(404)
    def voucher(self,identifier,status):
        return {'uuid':identifier,'voucherCode':'SIMULATION-'+secrets.token_hex(8),'status':status,
            'timePeriod':1440,'usedTime':0 if status=='1' else 1,'maxClients':1,'currentClients':0,
            'quota':5120,'usedQuota':0,'bindMac':0,'packageName':'1HARI_5GB'}

def fixture_client(scenario='success'):
    fixture=DocumentationFixtureTransport(scenario)
    client=RuijieOpenApiClient(httpx.MockTransport(fixture.handle),sleeper=lambda _:None)
    RuijieTokenManager(client,SecretStr('fixture-app-not-a-credential'),SecretStr('fixture-secret-not-a-credential'),SecretStr('fixture-marker-not-the-protocol-value'))
    return client,fixture

class MockGenerateVoucherAdapter:
    """Fixture-only POST simulation, NOT durable provisioning or production idempotency."""
    def __init__(self,client):
        self.client=client;self._requests={};self._lock=threading.Lock()
    def create(self,request_key,request:GenerateVoucherRequest,*,group_id=8141116):
        from .readers import RuijieVoucherReader
        if group_id!=8141116:raise RuijieApiError('NETWORK_SCOPE_MISMATCH')
        fingerprint=(group_id,request.quantity,request.profile,request.userGroupId)
        with self._lock:
            previous=self._requests.get(request_key)
            if previous:
                if previous[0]!=fingerprint:raise RuijieApiError('REQUEST_KEY_CONFLICT')
                if previous[1] is None:raise RuijieApiError('RECONCILIATION_REQUIRED')
                return previous[1]
            self._requests[request_key]=(fingerprint,None)
            token=self.client.tokens.get()
            # Exactly once dispatch in this simulator. Never auto-retry a create POST.
            data=self.client._exchange('POST',f'/service/api/open/auth/voucher/create/{group_id}',
                params={'access_token':token.get_secret_value()},body=request.model_dump(),retry=False)
            from .models import VoucherPage
            nested=data.get('voucherData',{})
            if not isinstance(nested,dict) or nested.get('code')!=0:raise RuijieApiError('INCOMPLETE_RESPONSE')
            page=parse(VoucherPage,{'count':nested.get('count'),'items':nested.get('list')})
            if len(page.items)!=request.quantity or page.count!=request.quantity:raise RuijieApiError('CREATE_COUNT_MISMATCH')
            if len({v.uuid for v in page.items})!=len(page.items):raise RuijieApiError('DUPLICATE_VOUCHER_UUID')
            if any(v.voucherCode is None and v.codeNo is None for v in page.items):raise RuijieApiError('INCOMPLETE_RESPONSE')
            self._requests[request_key]=(fingerprint,page)
            return page
