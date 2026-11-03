import unittest,uuid
from datetime import datetime,timezone,timedelta
from pydantic import ValidationError
import httpx
from app.domain.data_contracts import Provenance,Pagination,DataSource,VerificationStatus
from app.domain.admin_contracts import DatabaseRecord,DatabasePage,OverviewResponse
from app.services.voucher_devices import DeviceSnapshot,Device
from app.integrations.ruijie_open_api.fixtures import fixture_client
from app.integrations.ruijie_open_api.client import RuijieOpenApiClient,RuijieLiveDisabled,RuijieApiError
from app.integrations.ruijie_open_api.readers import RuijieSessionReader
from app.integrations.ruijie_open_api.models import ClientPresence,RemoteVoucher
from app.services.ruijie_reconciliation import reviewable

class DataContractTests(unittest.TestCase):
    def base(self,**extra):
        return dict(voucher_id=uuid.uuid4(),package_code='1HARI_5GB',package_name='fixture',quota_total_mb=5120,
            duration_minutes=1440,max_devices=1,updated_at=datetime.now(timezone.utc),**extra)
    def test_unknown_is_null_not_zero(self):
        d=DeviceSnapshot(**self.base());self.assertIsNone(d.online_count);self.assertIsNone(d.bound_device_count)
        known=DeviceSnapshot(**self.base(collection_status='COMPLETE',online_count=0,network_client_count=0,bound_client_count=0,total_count=0))
        self.assertEqual(known.online_count,0)
    def test_verified_requires_evidence(self):
        with self.assertRaises(ValidationError):Provenance(source='MOCK',verification_status='VERIFIED')
        d=DatabaseRecord();self.assertEqual(d.source,DataSource.DATABASE);self.assertEqual(d.verification_status,VerificationStatus.UNVERIFIED)
    def test_no_fabricated_observation(self):
        d=DeviceSnapshot(**self.base());self.assertIsNone(d.observed_at);self.assertIsNotNone(d.fetched_at);self.assertEqual(d.freshness_status,'UNKNOWN')
    def test_stale_and_future_observations(self):
        now=datetime.now(timezone.utc)
        self.assertEqual(Provenance(source='MOCK',observed_at=now-timedelta(minutes=5),fetched_at=now).freshness_status,'STALE')
        self.assertEqual(Provenance(source='MOCK',observed_at=now+timedelta(minutes=5),fetched_at=now).freshness_status,'UNKNOWN')
        with self.assertRaises(ValidationError):Provenance(source='MOCK',observed_at=datetime(2026,1,1))
    def test_missing_identity_rejected(self):
        with self.assertRaises(ValidationError):DeviceSnapshot(source='MOCK')
    def test_partial_counts_cannot_claim_network_total(self):
        with self.assertRaises(ValidationError):DeviceSnapshot(**self.base(collection_status='PARTIAL',online_count=0))
        d=DeviceSnapshot(**self.base(collection_status='PARTIAL',returned_count=1));self.assertIsNone(d.network_client_count)
    def test_pagination_complete_partial_unknown(self):
        self.assertEqual(Pagination(start=0,page_size=20,returned_count=0,total_count=0).completeness,'COMPLETE')
        self.assertEqual(Pagination(start=0,page_size=20,returned_count=1,total_count=9).completeness,'PARTIAL')
        self.assertEqual(Pagination(start=0,page_size=20,returned_count=0).completeness,'UNKNOWN')
        for bad in [dict(returned_count=2,total_count=1),dict(returned_count=True,total_count=1)]:
            with self.assertRaises(ValidationError):Pagination(start=0,page_size=20,**bad)
    def test_unknown_accounting_unit_rejects_numbers(self):
        with self.assertRaises(ValidationError):DeviceSnapshot(**self.base(quota_used_mb=0))
        d=DeviceSnapshot(**self.base(accounting_unit='MB',quota_used_mb=0,quota_remaining_mb=5120));self.assertEqual(d.quota_used_mb,0)
    def test_raw_mac_never_in_public_device_model(self):
        with self.assertRaises(ValidationError):Device(mac='02:00:00:00:12:34',status='ONLINE')
        d=Device(mac='02:**:**:**:12:34',status='ONLINE',password='not-retained')
        self.assertNotIn('password',d.model_dump())
    def test_unverified_relation_cannot_publish_devices(self):
        with self.assertRaises(ValidationError):DeviceSnapshot(**self.base(devices=[Device(mac='02:**:**:**:12:34',status='ONLINE')]))
    def test_mock_live_isolation_in_model_and_transport(self):
        with self.assertRaises(ValidationError):DeviceSnapshot(**self.base(source='RUIJIE_READ_ONLY',live_verified=True))
        with self.assertRaises(RuijieLiveDisabled):RuijieOpenApiClient(None)
    def test_normalizer_preserves_documented_fields_and_partial_metadata(self):
        c,f=fixture_client();original=f.handle
        def handle(request):
            if request.url.path.endswith('/current-user'):
                return httpx.Response(200,json={'code':0,'totalCount':9,'list':[{'mac':'02:00:00:00:12:34','ip':'192.168.110.101','userName':'fixture-host','deviceName':'fixture-ap','updateTime':1793040000000}]})
            return original(request)
        c._transport=httpx.MockTransport(handle)
        page=RuijieSessionReader(c).current_page();self.assertEqual(page.pagination.completeness,'PARTIAL')
        self.assertEqual(page.pagination.total_count,9);self.assertIsNone(page.observed_at)
        client=page.items[0];self.assertEqual(str(client.ip),'192.168.110.101');self.assertEqual(client.userName,'fixture-host');self.assertIsNotNone(client.observed_at)
        self.assertNotIn('mac',client.model_dump());self.assertIsNone(page.remote_voucher_uuid)
    def test_total_missing_stays_unknown_and_legacy_tuple_remains(self):
        c,f=fixture_client();original=f.handle
        def handle(request):
            if request.url.path.endswith('/current-user'):return httpx.Response(200,json={'code':0,'list':[]})
            return original(request)
        c._transport=httpx.MockTransport(handle)
        page=RuijieSessionReader(c).current_page();self.assertIsNone(page.pagination.total_count)
        self.assertEqual(page.pagination.completeness,'UNKNOWN');self.assertIsInstance(RuijieSessionReader(c).current(),tuple)
    def test_duplicate_client_identity_rejected(self):
        c,f=fixture_client();original=f.handle
        def handle(request):
            if request.url.path.endswith('/current-user'):return httpx.Response(200,json={'code':0,'totalCount':2,'list':[{'mac':'02:00:00:00:00:01'},{'mac':'02:00:00:00:00:01'}]})
            return original(request)
        c._transport=httpx.MockTransport(handle)
        with self.assertRaisesRegex(RuijieApiError,'DUPLICATE_CLIENT_IDENTITY'):RuijieSessionReader(c).current_page()
    def test_capacity_semantics_not_aliased(self):
        v=RemoteVoucher(uuid='fixture',status='1',expiryTime=4102444800000,usedQuota=0,usedTime=0,currentClients=0,bindMac=0,
            profileId='fixture-profile',quota=1,timePeriod=1,maxClients=1,limitClients=3)
        p={'auth_profile_id':'fixture-profile','quota_mb':1,'duration_minutes':1,'max_devices':1}
        self.assertFalse(reviewable(v,p))
        self.assertTrue(reviewable(v,{**p,'device_limit_semantics_verified':True,'device_limit_field':'maxClients'}))
        self.assertFalse(reviewable(v,{**p,'device_limit_semantics_verified':True,'device_limit_field':'limitClients'}))

    def test_unknown_capacity_duration_total_quota_remain_null(self):
        d=self.base();d.update(quota_total_mb=None,quota_unit='UNKNOWN',duration_minutes=None,duration_unit='UNKNOWN',max_devices=None)
        result=DeviceSnapshot(**d);self.assertIsNone(result.max_device_count);self.assertIsNone(result.quota_total_mb)
        with self.assertRaises(ValidationError):DeviceSnapshot(**self.base(quota_unit='UNKNOWN'))
