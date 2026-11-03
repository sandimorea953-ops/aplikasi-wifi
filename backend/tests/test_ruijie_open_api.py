import io,logging,unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest.mock import patch
import httpx
from pydantic import SecretStr,ValidationError
from app.core.config import Settings
from app.domain.packages import PACKAGES
from app.integrations.ruijie_open_api.client import (RuijieOpenApiClient,RuijieTokenManager,RuijieApiError,
    RuijieLiveDisabled,RuijieReadOnlyProductionDisabled,RuijieVoucherCreatorProductionDisabled)
from app.integrations.ruijie_open_api.fixtures import fixture_client,MockGenerateVoucherAdapter
from app.integrations.ruijie_open_api.models import GenerateVoucherRequest,RemoteVoucher
from app.integrations.ruijie_open_api.readers import RuijieNetworkGroupReader,RuijieUserGroupReader,RuijieVoucherReader,RuijieSessionReader
from app.services.ruijie_readiness import readiness
from app.services.ruijie_reconciliation import LocalVoucherReference,reconcile,fulfillment_plan

class OpenApiTests(unittest.TestCase):
    def request(self,quantity=1):return GenerateVoucherRequest(profile='fixture-profile-not-live',userGroupId=436676,quantity=quantity)
    def test_live_and_mutation_hard_disabled_even_flags_enabled(self):
        with self.assertRaises(RuijieLiveDisabled):RuijieOpenApiClient(None)
        for adapter in [RuijieReadOnlyProductionDisabled(),RuijieVoucherCreatorProductionDisabled()]:
            with self.assertRaises(RuijieLiveDisabled):getattr(adapter,'request',getattr(adapter,'create',None))('anything')
        d=readiness(Settings.model_construct(ruijie_open_api_readonly_enabled=True,ruijie_production_enabled=True))
        self.assertFalse(d['flags']['live_transport_enabled']);self.assertFalse(d['flags']['production_create_enabled'])
    def test_https_region_and_documented_path_allowlist(self):
        for url in ['http://cloud-as.ruijienetworks.com','https://evil.invalid','https://cloud-as.ruijienetworks.com@evil.invalid','https://cloud-as.ruijienetworks.com?access_token=bad']:
            with self.assertRaises(RuijieApiError):RuijieOpenApiClient(httpx.MockTransport(lambda r:httpx.Response(200)),base_url=url)
        c,_=fixture_client()
        for path in ['/undocumented','/service/api/open/auth/voucher/getList/1']:
            with self.assertRaises(RuijieApiError):c.get(path)
    def test_token_cache_concurrency_refresh_clock(self):
        c,f=fixture_client();clock=[0]
        manager=RuijieTokenManager(c,SecretStr('fixture-app'),SecretStr('fixture-secret'),SecretStr('fixture-marker'),ttl=60,clock=lambda:clock[0])
        with ThreadPoolExecutor(max_workers=8) as pool:values=list(pool.map(lambda _:manager.get(),range(8)))
        self.assertEqual(len(f.calls),1);self.assertTrue(all(v==values[0] for v in values))
        clock[0]=31;manager.get();self.assertEqual(len(f.calls),2)
    def test_token_invalidated_only_once_for_same_expired_value(self):
        c,f=fixture_client();old=c.tokens.get();c.tokens.invalidate(old);new=c.tokens.get()
        # Token text can stay the same in fixtures; race does not create concurrent refreshes.
        self.assertIsInstance(new,SecretStr);self.assertEqual(len(f.calls),2)
    def test_auth_rejected(self):
        c,_=fixture_client('auth_rejected')
        with self.assertRaisesRegex(RuijieApiError,'AUTH_REJECTED'):c.tokens.get()
    def test_expired_token_refresh_is_bounded(self):
        c,f=fixture_client('token_expired')
        with self.assertRaisesRegex(RuijieApiError,'AUTH_REJECTED'):RuijieNetworkGroupReader(c).tree()
        self.assertEqual(sum(path.endswith('/access_token') for _,path in f.calls),2)
        self.assertEqual(len(f.calls),4)
    def test_rate_limit_no_retry_storm(self):
        c,f=fixture_client('rate_limit')
        with self.assertRaisesRegex(RuijieApiError,'RATE_LIMITED'):RuijieNetworkGroupReader(c).tree()
        self.assertEqual(len(f.calls),2)
    def test_read_timeout_retry_bounded(self):
        c,f=fixture_client('timeout')
        with self.assertRaisesRegex(RuijieApiError,'TRANSPORT_FAILED'):RuijieNetworkGroupReader(c).tree()
        self.assertEqual(len(f.calls),3)
    def test_network_tenant_permission_validation(self):
        for scenario,kind in [('wrong_network','NETWORK_SCOPE_MISMATCH'),('wrong_tenant','TENANT_SCOPE_MISMATCH'),('permission_denied','PERMISSION_DENIED')]:
            c,_=fixture_client(scenario);reader=RuijieNetworkGroupReader(c)
            with self.assertRaisesRegex(RuijieApiError,kind):reader.verify_tenant('fixture-tenant') if scenario=='wrong_tenant' else reader.verify()
    def test_group_usergroup_paging_and_profile_distinction(self):
        c,_=fixture_client();RuijieNetworkGroupReader(c).verify();reader=RuijieUserGroupReader(c)
        groups,total=reader.page(0,2);next_groups,_=reader.page(2,2)
        self.assertEqual(total,6);self.assertEqual(len(groups),2);self.assertNotEqual(groups[0].id,next_groups[0].id)
        self.assertNotEqual(str(groups[0].id),groups[0].authProfileId)
        self.assertEqual(groups[0].quota,Decimal(81920))
    def test_voucher_pages_status_missing_fields_and_redaction(self):
        c,_=fixture_client();values=RuijieVoucherReader(c).all(page_size=1)
        self.assertEqual([v.normalized_status for v in values],['UNUSED','IN_USE','EXPIRED'])
        self.assertIsNone(values[0].profileId);self.assertIsNone(values[0].userGroupId)
        self.assertNotIn('voucherCode',values[0].model_dump());self.assertNotIn('codeNo',values[0].model_dump())
        self.assertTrue(values[0].voucherCode.get_secret_value() not in repr(values[0]),'Code must not appear in repr')
    def test_pagination_bounds_and_duplicate_uuid_across_pages(self):
        c,f=fixture_client();reader=RuijieVoucherReader(c)
        for args in [(-1,1),(0,201)]:
            with self.assertRaises(RuijieApiError):reader.page(*args)
        f.generated=[f.voucher('duplicate','1'),f.voucher('duplicate','1')]
        with self.assertRaisesRegex(RuijieApiError,'DUPLICATE_VOUCHER_UUID'):reader.all(page_size=1)
    def test_session_presence_does_not_claim_voucher_identity(self):
        c,_=fixture_client();value=RuijieSessionReader(c).current()[0]
        self.assertNotIn('mac',value.model_dump());self.assertFalse(hasattr(value,'voucher_id'))
    def test_generate_success_idempotent_concurrent_fake(self):
        c,f=fixture_client();adapter=MockGenerateVoucherAdapter(c)
        with ThreadPoolExecutor(max_workers=4) as pool:values=list(pool.map(lambda _:adapter.create('request-one',self.request()),range(4)))
        self.assertEqual(len(f.generated),1);self.assertEqual(len({v.items[0].uuid for v in values}),1)
        with self.assertRaisesRegex(RuijieApiError,'REQUEST_KEY_CONFLICT'):adapter.create('request-one',self.request(2))
    def test_create_quantity_boundaries(self):
        self.assertEqual(self.request().quantity,1);self.assertEqual(self.request(500).quantity,500)
        for q in [0,501,True,1.0]:
            with self.assertRaises(ValidationError):self.request(q)
    def test_create_profile_usergroup_rejection(self):
        for scenario in ['wrong_profile','wrong_user_group']:
            c,f=fixture_client(scenario)
            with self.assertRaisesRegex(RuijieApiError,'API_REJECTED'):MockGenerateVoucherAdapter(c).create('key',self.request())
            self.assertEqual(len(f.generated),0)
    def test_create_incomplete_and_duplicate_response_fail_closed(self):
        for scenario in ['incomplete','duplicate_uuid']:
            c,f=fixture_client(scenario)
            with self.assertRaises(RuijieApiError):MockGenerateVoucherAdapter(c).create('key',self.request())
    def test_create_timeout_unknown_never_reposts_reconciles_list(self):
        c,f=fixture_client('post_timeout');adapter=MockGenerateVoucherAdapter(c)
        with self.assertRaisesRegex(RuijieApiError,'TRANSPORT_UNCERTAIN'):adapter.create('key',self.request())
        with self.assertRaisesRegex(RuijieApiError,'RECONCILIATION_REQUIRED'):adapter.create('key',self.request())
        self.assertEqual(len(f.generated),1);self.assertEqual(sum('/voucher/create/' in p for _,p in f.calls),1)
        self.assertEqual(len(RuijieVoucherReader(c).all()),1)
    def test_credential_values_never_enter_http_logs(self):
        c,f=fixture_client();stream=io.StringIO();handler=logging.StreamHandler(stream)
        logger=logging.getLogger('httpx');old=logger.level;logger.setLevel(logging.DEBUG);logger.addHandler(handler)
        try:RuijieNetworkGroupReader(c).tree()
        finally:logger.removeHandler(handler);logger.setLevel(old)
        self.assertTrue(f.token not in stream.getvalue(),'Access token must not reach logs')
    def test_dry_run_new_used_expired_wrong_group_missing_unverified_sold(self):
        c,f=fixture_client();base={'status':'1','uuid':'fixture-one'}
        remote=[RemoteVoucher(**base),RemoteVoucher(uuid='used',status='2'),RemoteVoucher(uuid='expired',status='3'),RemoteVoucher(uuid='wrong',status='1',userGroupId=999)]
        refs=[LocalVoucherReference('local-'+str(i),'1HARI_5GB',identifier) for i,identifier in enumerate(['fixture-one','used','expired','wrong','missing'])]
        refs+=[LocalVoucherReference('sold','1HARI_5GB','fixture-one',sold=True),LocalVoucherReference('no-id','1HARI_5GB')]
        result=reconcile(refs,remote,{'1HARI_5GB':{'user_group_id':436676}},pages_complete=True)
        states={v['result'] for v in result['items']}
        for expected in ['UNVERIFIED_DO_NOT_IMPORT','IN_USE','EXPIRED','WRONG_USER_GROUP','NOT_FOUND','ALREADY_SOLD_NEVER_RESTOCK','UNVERIFIED_REMOTE_IDENTITY']:self.assertIn(expected,states)
        self.assertEqual(result['writes'],0);self.assertFalse(result['automatic_import'])
    def test_duplicate_reconciliation_uuid_rejected(self):
        v=RemoteVoucher(uuid='one',status='1')
        with self.assertRaisesRegex(RuijieApiError,'DUPLICATE_VOUCHER_UUID'):reconcile([], [v,v],{})
    def test_incomplete_scan_does_not_prove_missing(self):
        r=reconcile([LocalVoucherReference('local','1HARI_5GB','remote')],[],{})
        self.assertEqual(r['items'][0]['result'],'UNVERIFIED_INCOMPLETE_SCAN')
    def test_no_network_readiness_and_all_six_profiles_remain_unverified(self):
        with patch('socket.socket.connect',side_effect=AssertionError('Network forbidden')):d=readiness(Settings.model_construct())
        self.assertEqual(len(d['profiles']),8)
        self.assertEqual([p['user_group_id'] for p in d['profiles']],[p.user_group_id for p in PACKAGES])
        self.assertTrue(all(p['auth_profile_id'] is None and p['live_status']=='UNKNOWN' for p in d['profiles']))
        self.assertEqual(d['recovery']['documentation_status'],'NOT_DOCUMENTED')
        self.assertFalse(d['fixture_result']['live_evidence'])
    def test_stock_or_uncertainty_never_calls_creator(self):
        self.assertEqual(fulfillment_plan(available=1),'USE_LOCAL_STOCK_NO_CREATE')
        self.assertEqual(fulfillment_plan(available=0),'DEFERRED_PRODUCTION_CREATE_DISABLED')
        self.assertEqual(fulfillment_plan(available=1,locked=True),'DEFERRED_NO_CREATE')
        self.assertEqual(fulfillment_plan(available=0,check_failed=True),'DEFERRED_NO_CREATE')

    def test_two_distinct_fixture_orders_have_distinct_vouchers(self):
        c,f=fixture_client();adapter=MockGenerateVoucherAdapter(c)
        with ThreadPoolExecutor(max_workers=2) as pool:values=list(pool.map(lambda key:adapter.create(key,self.request()),['first-order','second-order']))
        self.assertEqual(len({p.items[0].uuid for p in values}),2);self.assertEqual(len(f.generated),2)

    def test_unknown_mapping_or_disabled_local_never_eligible(self):
        v=RemoteVoucher(uuid='fixture',status='1',profileId='unknown-profile',userGroupId=999)
        result=reconcile([LocalVoucherReference('local','unknown-package','fixture')],[v],{},pages_complete=True)
        self.assertEqual(result['items'][0]['result'],'UNVERIFIED_DO_NOT_IMPORT')
        result=reconcile([LocalVoucherReference('local','unknown-package','fixture',local_status='DISABLED')],[v],{})
        self.assertEqual(result['items'][0]['result'],'LOCAL_NOT_AVAILABLE_DO_NOT_IMPORT')

    def test_complete_fixture_is_review_only_and_expiry_usage_must_pass(self):
        from datetime import datetime,timezone,timedelta
        expiry=int((datetime.now(timezone.utc)+timedelta(hours=1)).timestamp()*1000)
        v=RemoteVoucher(uuid='fixture',status='1',profileId='fixture-profile',userGroupId=436676,expiryTime=expiry,
            usedQuota=0,usedTime=0,currentClients=0,bindMac=0,quota=5120,timePeriod=1440,maxClients=1)
        ref=LocalVoucherReference('local','1HARI_5GB','fixture',ownership_verified=True)
        profiles={'1HARI_5GB':{'user_group_id':436676,'auth_profile_id':'fixture-profile','quota_mb':5120,'duration_minutes':1440,'device_limit_semantics_verified':True,'device_limit_field':'maxClients','max_devices':1}}
        result=reconcile([ref],[v],profiles,scope_verified=True,pages_complete=True,units_verified=True)
        self.assertEqual(result['items'][0]['result'],'REVIEW_CANDIDATE_ONLY');self.assertFalse(result['automatic_import'])
        for change in [{'expiryTime':0},{'usedQuota':1},{'currentClients':1},{'bindMac':1}]:
            result=reconcile([ref],[v.model_copy(update=change)],profiles,scope_verified=True,pages_complete=True,units_verified=True)
            self.assertEqual(result['items'][0]['result'],'UNVERIFIED_DO_NOT_IMPORT')

    def test_duplicate_create_uuid_is_reported_not_accepted(self):
        c,f=fixture_client('duplicate_uuid')
        with self.assertRaisesRegex(RuijieApiError,'DUPLICATE_VOUCHER_UUID'):MockGenerateVoucherAdapter(c).create('key',self.request(2))
