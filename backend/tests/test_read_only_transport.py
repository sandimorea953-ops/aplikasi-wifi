import io,json,logging,unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import httpx
from pydantic import SecretStr,ValidationError
from app.core.config import Settings
from app.domain.data_contracts import DataSource
from app.integrations.ruijie_open_api.client import RuijieApiError,RuijieLiveDisabled
from app.integrations.ruijie_open_api.read_only_policy import HOST,AUTH_PATH,LiveReadOnlyAuthorization
from app.integrations.ruijie_open_api.http_transport import ReadOnlyHttpTransport,AuthenticationHttpTransport,SecretRedactor,RateBudget,remove_secrets
from app.integrations.ruijie_open_api.read_only_client import RuijieReadOnlyHttpClient,NetworkFixtureTransport,build_read_only_client
from app.integrations.ruijie_open_api.network_readers import RuijieNetworkInventoryReader,NetworkClientsResponse

class ReadOnlyTransportTests(unittest.TestCase):
    def config(self,**extra):return Settings.model_construct(**extra)
    def live(self,**extra):
        data=dict(ruijie_open_api_transport_mode='LIVE',ruijie_open_api_readonly_enabled=True,ruijie_open_api_approval_reference='fixture-approval',
            ruijie_open_api_expected_tenant_id='fixture-tenant',ruijie_open_api_app_id=SecretStr('fixture-only-app'),
            ruijie_open_api_secret=SecretStr('fixture-only-secret'),ruijie_open_api_bootstrap_marker=SecretStr('fixture-only-marker'))
        data.update(extra);return self.config(**data)
    def permit(self,**extra):
        data=dict(reference='fixture-approval',tenant_id='fixture-tenant',network_id=8141116,expires_at=datetime.now(timezone.utc)+timedelta(hours=1),
            tenant_semantics_confirmed=True,allow_token_acquisition=True,operations=frozenset(['tenant_identity','network_identity','network_devices','network_clients','voucher_metadata','user_groups']))
        data.update(extra);return LiveReadOnlyAuthorization(**data)
    def channel(self,handler,config=None,**extra):
        obj=ReadOnlyHttpTransport(config or self.config(),wire=httpx.MockTransport(handler),sleeper=extra.pop('sleeper',lambda _:None),**extra)
        self.addCleanup(obj.close);return obj
    def request(self,path='/service/api/org/account/info',method='GET',params=None):
        return httpx.Request(method,'https://'+HOST+path,params=params or {'access_token':'fixture-token'})
    def client(self,scenario='success',config=None,authorization=None,handler=None):
        fixture=NetworkFixtureTransport(scenario)
        obj=RuijieReadOnlyHttpClient(config or self.config(),authorization,wire=httpx.MockTransport(handler or fixture.handle),sleeper=lambda _:None)
        self.addCleanup(obj.close);return obj,fixture
    def test_default_mock_without_socket_or_production_credentials(self):
        config=self.config(ruijie_open_api_secret=SecretStr('sentinel-not-to-be-used'))
        with patch('socket.socket.connect',side_effect=AssertionError('Socket forbidden')),patch('httpx.HTTPTransport',side_effect=AssertionError('Live transport forbidden')):
            c=build_read_only_client(config)
            try:self.assertEqual(RuijieNetworkInventoryReader(c).devices().source,DataSource.MOCK)
            finally:c.close()
    def test_live_disabled_before_transport_construction(self):
        for config in [self.config(ruijie_open_api_transport_mode='LIVE'),self.live()]:
            with patch('httpx.HTTPTransport') as wire:
                with self.assertRaises(RuijieLiveDisabled):build_read_only_client(config)
                wire.assert_not_called()
    def test_missing_configuration_fails_closed(self):
        config=self.live(ruijie_open_api_app_id=None)
        with patch('httpx.HTTPTransport') as wire:
            with self.assertRaisesRegex(RuijieApiError,'INCOMPLETE_CONFIGURATION'):RuijieReadOnlyHttpClient(config,self.permit())
            wire.assert_not_called()
    def test_expired_reference_tenant_network_and_auth_permissions(self):
        cases=[self.permit(expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)),self.permit(reference='wrong'),
            self.permit(tenant_id='wrong'),self.permit(network_id=1),self.permit(tenant_semantics_confirmed=False),self.permit(allow_token_acquisition=False)]
        for permit in cases:
            with self.subTest(),patch('httpx.HTTPTransport') as wire:
                with self.assertRaises(RuijieApiError):RuijieReadOnlyHttpClient(self.live(),permit)
                wire.assert_not_called()
    def test_fake_under_live_configuration_never_becomes_live_evidence(self):
        c,_=self.client(config=self.live(),authorization=self.permit())
        d=RuijieNetworkInventoryReader(c).devices();self.assertEqual(d.source,DataSource.MOCK);self.assertFalse(d.live_transport_active)
    def test_only_approved_get_paths_and_parameters(self):
        calls=[];t=self.channel(lambda r:(calls.append(r),httpx.Response(200,json={'code':0}))[1])
        for request in [self.request('/service/api/open/auth/voucher/create/8141116',method='POST'),self.request('/service/api/open/auth/account/reset/8141116'),
            self.request('/service/api/token/refresh'),self.request('/service/api/open/auth/account/getList/8141116'),self.request('/internal/private'),
            self.request(params={'access_token':'fixture','tenantId':'other'})]:
            with self.assertRaises(RuijieApiError):t.send(request)
        self.assertEqual(calls,[])
    def test_all_mutating_methods_are_denied(self):
        t=self.channel(lambda r:self.fail('No wire call expected'))
        for method in ['POST','PUT','PATCH','DELETE']:
            with self.assertRaisesRegex(RuijieApiError,'READ_ONLY_METHOD_DENIED'):t.send(self.request(method=method))
    def test_auth_channel_is_separate_and_only_token_post(self):
        t=AuthenticationHttpTransport(self.config(),wire=httpx.MockTransport(lambda r:httpx.Response(200,json={'code':0,'accessToken':'fixture-token'})),sleeper=lambda _:None);self.addCleanup(t.close)
        with self.assertRaises(RuijieApiError):t.send(self.request())
        with self.assertRaises(RuijieApiError):t.send(self.request('/service/api/open/auth/voucher/create/8141116',method='POST'))
        req=httpx.Request('POST','https://'+HOST+AUTH_PATH,params={'token':'fixture-marker'},json={'appid':'fixture-app','secret':'fixture-secret'})
        self.assertEqual(t.send(req)['code'],0)
        with self.assertRaises(RuijieApiError):self.channel(lambda r:self.fail('No wire')).send(req)
    def test_host_scheme_port_userinfo_redirect_denied(self):
        calls=[];t=self.channel(lambda r:(calls.append(r),httpx.Response(302,headers={'Location':'https://evil.invalid'}))[1])
        for url in ['http://'+HOST,'https://evil.invalid','https://'+HOST+':8443','https://user:password@'+HOST]:
            with self.assertRaises(RuijieApiError):t.send(httpx.Request('GET',url+'/service/api/org/account/info',params={'access_token':'fixture'}))
        self.assertEqual(calls,[])
        with self.assertRaisesRegex(RuijieApiError,'HTTP_REJECTED'):t.send(self.request())
        self.assertEqual(len(calls),1)
    def test_scope_checked_before_auth_and_cross_scope_response_rejected(self):
        c,f=self.client()
        with self.assertRaises(RuijieApiError):c.get('/service/api/maint/devices',{'group_id':1,'common_type':'AP','page':0,'per_page':20})
        self.assertEqual(f.calls,[])
        c,_=self.client('wrong_tenant')
        with self.assertRaisesRegex(RuijieApiError,'TENANT_SCOPE_MISMATCH'):RuijieNetworkInventoryReader(c).devices()
        c,_=self.client('wrong_network')
        with self.assertRaisesRegex(RuijieApiError,'NETWORK_SCOPE_MISMATCH'):RuijieNetworkInventoryReader(c).clients()
    def test_live_operation_permission_is_enforced(self):
        c,f=self.client(config=self.live(),authorization=self.permit(operations=frozenset()))
        with self.assertRaisesRegex(RuijieApiError,'OPERATION_NOT_AUTHORIZED'):c.get('/service/api/org/account/info')
        self.assertFalse(any(path.endswith('/account/info') for _,path in f.calls))
    def test_timeouts_are_bounded_and_extensions_enforced(self):
        calls=[];wait=[]
        def handler(r):calls.append(r);raise httpx.ReadTimeout('private fixture details')
        t=self.channel(handler,sleeper=wait.append)
        with self.assertRaisesRegex(RuijieApiError,'TRANSPORT_FAILED'):t.send(self.request())
        self.assertEqual(len(calls),2);self.assertEqual(wait,[.25]);self.assertEqual(calls[0].extensions['timeout']['read'],5)
        self.assertNotIn('trace',calls[0].extensions)
    def test_invalid_credential_and_permission_errors_no_retry(self):
        for status,kind in [(401,'AUTH_REJECTED'),(403,'PERMISSION_DENIED')]:
            calls=[];t=self.channel(lambda r:(calls.append(r),httpx.Response(status,json={'secret':'fixture-not-public'}))[1])
            with self.assertRaisesRegex(RuijieApiError,kind):t.send(self.request())
            self.assertEqual(len(calls),1)
    def test_401_reacquisition_is_bounded(self):
        c,f=self.client('token_expired')
        with self.assertRaisesRegex(RuijieApiError,'AUTH_REJECTED'):c.get('/service/api/org/account/info')
        self.assertEqual(sum(path==AUTH_PATH for _,path in f.calls),2)
    def test_short_429_wait_and_retry(self):
        clock=[0];calls=[];budget=RateBudget(lambda:clock[0])
        def handler(r):
            calls.append(r)
            return httpx.Response(429,headers={'Retry-After':'1'}) if len(calls)==1 else httpx.Response(200,json={'code':0})
        def sleep(delay):clock[0]+=delay
        t=self.channel(handler,sleeper=sleep,budget=budget)
        self.assertEqual(t.send(self.request())['code'],0);self.assertEqual(len(calls),2);self.assertEqual(clock[0],1)
    def test_long_429_httpdate_and_shared_cooldown_no_storm(self):
        from email.utils import format_datetime
        now=datetime.now(timezone.utc);calls=[];clock=[0];budget=RateBudget(lambda:clock[0])
        t=self.channel(lambda r:(calls.append(r),httpx.Response(429,headers={'Retry-After':format_datetime(now+timedelta(seconds=60))}))[1],budget=budget,utc_clock=lambda:now)
        with self.assertRaisesRegex(RuijieApiError,'RATE_LIMITED'):t.send(self.request())
        with self.assertRaisesRegex(RuijieApiError,'RATE_LIMIT_COOLDOWN'):t.send(self.request())
        self.assertEqual(len(calls),1)
    def test_unknown_429_retry_after_does_not_guess(self):
        calls=[];t=self.channel(lambda r:(calls.append(r),httpx.Response(429,headers={'Retry-After':'invalid'}))[1])
        with self.assertRaisesRegex(RuijieApiError,'RATE_LIMITED'):t.send(self.request())
        self.assertEqual(len(calls),1)
    def test_unexpected_schema_nonzero_and_response_size(self):
        for value in [{'msg':'fixture'}, {'code':True}, {'code':1,'msg':'fixture-token'}]:
            t=self.channel(lambda r,v=value:httpx.Response(200,json=v))
            with self.assertRaises(RuijieApiError):t.send(self.request())
        t=self.channel(lambda r:httpx.Response(200,content=b'x'*(1024*1024+1)))
        with self.assertRaisesRegex(RuijieApiError,'RESPONSE_TOO_LARGE'):t.send(self.request())
    def test_error_and_debug_logs_redact_encoded_and_plain_secrets(self):
        secret='fixture-token+with/slash';stream=io.StringIO();handler=logging.StreamHandler(stream);logger=logging.getLogger('httpcore.http11');old=logger.level
        logger.setLevel(logging.DEBUG);logger.addHandler(handler)
        def wire(r):
            logger.debug('outbound=%s',r.url)
            return httpx.Response(403,json={'msg':secret})
        try:
            t=self.channel(wire)
            with self.assertRaises(RuijieApiError) as error:t.send(self.request(params={'access_token':secret}))
            self.assertTrue(secret not in stream.getvalue(),'Secret must not reach logs');self.assertNotIn('fixture-token',stream.getvalue())
            self.assertNotIn('fixture-token',str(error.exception))
        finally:logger.removeHandler(handler);logger.setLevel(old)
    def test_successful_metadata_discards_secrets(self):
        t=self.channel(lambda r:httpx.Response(200,json={'code':0,'list':[{'uuid':'fixture','password':'fixture-password','voucherCode':'fixture-code','secret':'fixture-secret'}]}))
        data=t.send(self.request());self.assertEqual(data['list'],[{'uuid':'fixture'}])
    def test_redaction_filter_released_on_close(self):
        logger=logging.getLogger('httpcore.http11');before=len(logger.filters)
        t=self.channel(lambda r:httpx.Response(200,json={'code':0}));self.assertGreater(len(logger.filters),before)
        t.close();self.assertEqual(len(logger.filters),before)
    def test_network_client_partial_unknown_and_no_association(self):
        fixture=NetworkFixtureTransport();original=fixture.handle
        def handler(r):
            if r.url.path.endswith('/current-user'):return httpx.Response(200,json={'code':0,'list':[{'ip':'192.168.110.101','mac':'02:00:00:00:12:34','userName':'fixture-host'}],'totalCount':9})
            return original(r)
        c,_=self.client(handler=handler);data=RuijieNetworkInventoryReader(c).clients()
        self.assertEqual(data.pagination.completeness,'PARTIAL');self.assertEqual(data.verification_status,'ASSOCIATION_UNVERIFIED')
        self.assertIsNone(data.observed_at);self.assertIsNone(data.items[0].remote_voucher_uuid);self.assertEqual(data.items[0].mac,'02:**:**:**:12:34')
        self.assertIsNone(data.items[0].observed_at)
    def test_missing_count_is_unknown_not_zero(self):
        fixture=NetworkFixtureTransport();original=fixture.handle
        def handler(r):
            if r.url.path.endswith('/maint/devices'):return httpx.Response(200,json={'code':0,'deviceList':[]})
            return original(r)
        c,_=self.client(handler=handler);data=RuijieNetworkInventoryReader(c).devices()
        self.assertIsNone(data.pagination.total_count);self.assertEqual(data.pagination.completeness,'UNKNOWN')
    def test_network_devices_vendor_status_not_guessed(self):
        c,_=self.client();data=RuijieNetworkInventoryReader(c).devices()
        self.assertEqual(data.items[0].online_status,'UNKNOWN');self.assertEqual(data.items[0].vendor_online_status,'ON')
        self.assertEqual(data.source,DataSource.MOCK);self.assertEqual(data.verification_status,'UNVERIFIED')
    def test_provenance_cannot_claim_live_without_transport(self):
        with self.assertRaises(ValidationError):NetworkClientsResponse(source='RUIJIE_READ_ONLY',pagination={'start':0,'page_size':20,'returned_count':0,'total_count':0},requested_network_id=8141116,items=[])
    def test_voucher_metadata_never_returns_codes_or_association(self):
        c,_=self.client();data=RuijieNetworkInventoryReader(c).vouchers()
        self.assertEqual(len(data.items),3);self.assertEqual(data.association_status,'ASSOCIATION_UNVERIFIED')
        dumped=data.model_dump_json();self.assertNotIn('voucherCode',dumped);self.assertNotIn('codeNo',dumped)
