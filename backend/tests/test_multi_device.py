import os,uuid,unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from sqlalchemy import select,func
from pydantic import SecretStr
from app.core.admin_auth import hash_admin_password
from app.db.models import InternetPackageCatalog,VoucherInventory,MockHotspotVoucher,MockProvisioningRequest,InventoryLedger
from app.api.admin import get_device_reader
from app.services.voucher_devices import MockVoucherDeviceReader,ClientFixture
from app.domain.packages import PACKAGES
import test_voucher_purchase as purchase

class MultiDeviceTests(unittest.TestCase):
    postgres_url=None
    make_client=purchase.VoucherPurchaseTests.make_client
    new_session=purchase.VoucherPurchaseTests.new_session
    headers_bot=purchase.VoucherPurchaseTests.headers_bot
    endpoint=purchase.VoucherPurchaseTests.endpoint
    say=purchase.VoucherPurchaseTests.say
    state=purchase.VoucherPurchaseTests.state
    pay=purchase.VoucherPurchaseTests.pay
    process=purchase.VoucherPurchaseTests.process
    count=purchase.VoucherPurchaseTests.count
    checkout=purchase.VoucherPurchaseTests.checkout
    stock=purchase.VoucherPurchaseTests.stock
    def setUp(self):
        purchase.VoucherPurchaseTests.setUp(self)
        self.config=self.config.model_copy(update={'admin_enabled':True,'admin_username':'multi-admin','admin_password_hash':SecretStr(hash_admin_password('test-only-multi-admin!'))})
        self.client.app.state.settings=self.config;self.auth=('multi-admin','test-only-multi-admin!')
        self.admin=next(route.app for route in self.client.app.routes if getattr(route,'path',None)=='/admin')
    def bought(self,code='30HARI_140GB_2HP'):
        order=self.checkout(code);self.assertEqual(self.pay().status_code,200);self.assertEqual(self.process().status_code,200)
        return uuid.UUID(self.state()['order']['voucher_id'])
    def monitor(self,vid,**kwargs):return self.client.get('/admin/vouchers/'+str(vid)+'/devices',auth=self.auth,**kwargs)
    def inject(self,reader):self.admin.dependency_overrides[get_device_reader]=lambda:reader
    def test_eight_catalog_entries_persisted_with_no_invented_ids(self):
        self.assertEqual(len(PACKAGES),8);self.assertEqual(len({p.code for p in PACKAGES}),8)
        with self.factory() as s:
            rows=s.scalars(select(InternetPackageCatalog)).all();self.assertEqual(len(rows),8)
            for p in PACKAGES:
                r=next(r for r in rows if r.code==p.code)
                self.assertEqual((r.price_idr,r.max_devices,r.user_group_id),(p.price_idr,p.max_devices,p.user_group_id))
                self.assertEqual(r.display_name,p.display_name)
        for p in PACKAGES[-2:]:
            self.assertIsNone(p.user_group_id);self.assertIsNone(p.auth_profile_id);self.assertTrue(p.mock_only and p.shared_quota);self.assertIn(chr(183),p.display_name)
    def test_two_new_packages_paid_allocated_delivered_and_idempotent(self):
        for p in PACKAGES[-2:]:
            self.new_session();vid=self.bought(p.code)
            self.assertEqual(self.process().status_code,200)
            self.assertEqual(self.monitor(vid).json()['online_count'],p.max_devices)
            with self.factory() as s:
                v=s.get(MockHotspotVoucher,vid);stock=s.scalar(select(VoucherInventory).where(VoucherInventory.allocated_order_id==v.order_id))
                self.assertEqual((v.max_devices,stock.max_devices,v.user_group_id),(p.max_devices,p.max_devices,None))
                actions=s.scalars(select(InventoryLedger.action).where(InventoryLedger.order_id==v.order_id)).all()
                self.assertEqual(actions.count('STOCK_ALLOCATED'),1);self.assertIn('STOCK_EMPTY_CONFIRMED',actions)
        self.assertEqual(self.count(MockHotspotVoucher),2);self.assertEqual(self.count(MockProvisioningRequest),2)
    def test_inventory_first_multi_device(self):
        for p in PACKAGES[-2:]:
            self.assertEqual(self.stock(p.code,key=p.code).status_code,200)
            calls=self.adapter.calls;self.new_session();self.bought(p.code)
            self.assertEqual(self.adapter.calls,calls);self.assertEqual(self.state()['order']['allocation_source'],'INVENTORY')
    def test_parallel_two_orders_one_stock_no_duplicate(self):
        code=PACKAGES[-2].code;self.stock(code)
        self.checkout(code);self.pay();first=(self.session_id,self.token)
        self.new_session();self.checkout(code);self.pay();second=(self.session_id,self.token)
        def run(actor):return self.client.post('/bot/sessions/'+actor[0]+'/process',headers={**self.operator,'X-Bot-Session':actor[1]})
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[first,second]))
        self.assertTrue(all(r.status_code==200 for r in results));self.assertEqual(self.count(MockHotspotVoucher),2)
        with self.factory() as s:
            rows=s.scalars(select(VoucherInventory)).all();self.assertEqual(len({r.allocated_order_id for r in rows}),2)
            self.assertTrue(all(r.max_devices==2 for r in rows))
    def test_parallel_same_three_device_order_once(self):
        self.checkout(PACKAGES[-1].code);self.pay()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.process(),range(4)))
        self.assertTrue(all(r.status_code==200 for r in results));self.assertEqual(self.count(MockHotspotVoucher),1);self.assertEqual(self.adapter.calls,1)
    def test_monitoring_auth_public_boundaries_and_unknown_id(self):
        vid=self.bought();path='/admin/vouchers/'+str(vid)+'/devices'
        self.assertEqual(self.client.get(path).status_code,401)
        self.assertEqual(self.client.get(path,headers=self.operator).status_code,401)
        self.assertEqual(self.client.get('/vouchers/'+str(vid)+'/devices').status_code,404)
        self.assertEqual(self.monitor(uuid.uuid4()).status_code,404)
        self.assertEqual(self.monitor(vid,params={'mode':'PRODUCTION'}).status_code,503)
        response=self.monitor(vid);self.assertEqual(response.headers['cache-control'],'no-store')
        for value in ['password','ciphertext','accessToken','voucherCode']:self.assertNotIn(value,response.text)
    def test_association_never_based_on_ip_and_offline_is_preserved(self):
        vid=self.bought();now=datetime.now(timezone.utc)
        clients=[ClientFixture(ip='192.168.110.101',mac='02:00:00:00:00:01',status='ONLINE',last_seen=now,voucher_id=vid,association_evidence='MOCK_EXPLICIT_VOUCHER_LINK'),
            ClientFixture(ip='192.168.110.102',mac='02:00:00:00:00:02',status='OFFLINE',last_seen=now,voucher_id=vid,association_evidence='MOCK_EXPLICIT_VOUCHER_LINK'),
            ClientFixture(ip='192.168.110.101',mac='02:00:00:00:00:03',status='ONLINE',bound_voucher_id=vid),
            ClientFixture(ip='192.168.110.104',mac='02:00:00:00:00:04',status='ONLINE',voucher_id=uuid.uuid4(),association_evidence='MOCK_EXPLICIT_VOUCHER_LINK')]
        self.inject(MockVoucherDeviceReader({vid:clients}));data=self.monitor(vid).json()
        self.assertEqual((len(data['devices']),data['online_count'],data['network_client_count'],data['bound_client_count']),(2,1,4,1))
        self.assertEqual(data['devices'][1]['status'],'OFFLINE')
        self.inject(MockVoucherDeviceReader({vid:[clients[2]]}));data=self.monitor(vid).json()
        self.assertEqual(data['devices'],[]);self.assertEqual(data['association_status'],'ASSOCIATION_UNVERIFIED')
    def test_ip_reconnect_uses_latest_snapshot_without_persisting_ips(self):
        vid=self.bought();now=datetime.now(timezone.utc)
        client=ClientFixture(ip='192.168.110.101',mac='02:00:00:00:00:01',status='ONLINE',last_seen=now,voucher_id=vid,association_evidence='MOCK_EXPLICIT_VOUCHER_LINK')
        reader=MockVoucherDeviceReader({vid:[client]});self.inject(reader)
        self.assertEqual(self.monitor(vid).json()['devices'][0]['ip'],'192.168.110.101')
        reader.fixtures[vid]=[client.model_copy(update={'ip':'192.168.110.105','last_seen':now+timedelta(seconds=5)})]
        data=self.monitor(vid).json();self.assertEqual(data['devices'][0]['ip'],'192.168.110.105')
        self.assertEqual(self.count(MockHotspotVoucher),1)
        with self.factory() as s:self.assertNotIn('ip',MockHotspotVoucher.__table__.columns.keys())
    def test_accounting_unknown_until_units_verified_and_no_mutations(self):
        vid=self.bought();self.assertIsNone(self.monitor(vid).json()['quota_remaining_mb'])
        now=datetime.now(timezone.utc);reader=MockVoucherDeviceReader(accounting={vid:{'quota_used_mb':1024,'unit_verified':False,'activated_at':now,'expires_at':now+timedelta(days=30)}})
        self.inject(reader);self.assertIsNone(self.monitor(vid).json()['quota_used_mb'])
        reader.accounting[vid]['unit_verified']=True;data=self.monitor(vid).json()
        self.assertEqual((data['quota_used_mb'],data['quota_remaining_mb']),(1024,142336))
        with self.factory() as s:self.assertEqual(s.get(MockHotspotVoucher,vid).quota_mb,143360)
    def test_unavailable_duplicate_snapshot_fail_closed(self):
        vid=self.bought();self.inject(MockVoucherDeviceReader({}));data=self.monitor(vid).json()
        self.assertEqual(data['availability'],'UNAVAILABLE');self.assertIsNone(data['online_count'])
        c=ClientFixture(ip='192.168.110.101',mac='02:00:00:00:00:01',status='ONLINE',voucher_id=vid,association_evidence='MOCK_EXPLICIT_VOUCHER_LINK')
        self.inject(MockVoucherDeviceReader({vid:[c,c]}));self.assertEqual(self.monitor(vid).json()['availability'],'UNAVAILABLE')
    def test_new_packages_cannot_use_midtrans_network(self):
        from unittest.mock import Mock
        from app.services.payments import initiate_qris,PaymentProblem
        order=self.checkout(PACKAGES[-1].code)
        gateway=Mock()
        with self.factory() as s:
            from app.services.bot import scope
            from app.db.models import BotConversation
            actor=s.get(BotConversation,uuid.UUID(self.session_id))
            with self.assertRaises(PaymentProblem) as failure:initiate_qris(s,uuid.UUID(order['order_id']),scope(actor),gateway)
            self.assertIn("DOKU MOCK only",failure.exception.detail)
        self.assertEqual(gateway.mock_calls,[])

    def test_contract_metadata_masked_mac_and_no_fake_observation(self):
        vid=self.bought();data=self.monitor(vid).json()
        self.assertEqual(data['source'],'MOCK');self.assertEqual(data['identity_source'],'DATABASE')
        self.assertIsNone(data['observed_at']);self.assertEqual(data['freshness_status'],'UNKNOWN')
        self.assertEqual(data['bound_device_count'],data['bound_client_count']);self.assertEqual(data['max_device_count'],2)
        self.assertTrue(all('**' in d['mac'] and d['last_seen'] is None for d in data['devices']))
    def test_contract_failure_discards_partial_counts(self):
        vid=self.bought();reader=MockVoucherDeviceReader(accounting={vid:{'quota_used_mb':99999999,'unit_verified':True}})
        self.inject(reader);data=self.monitor(vid).json();self.assertEqual(data['availability'],'UNAVAILABLE')
        for key in ['online_count','network_client_count','bound_device_count','bound_client_count','unverified_client_count','total_count','quota_used_mb']:self.assertIsNone(data[key])
        self.assertEqual(data['devices'],[])
    def test_contract_partial_and_stale_are_explicit(self):
        vid=self.bought();reader=MockVoucherDeviceReader(observed_at=datetime.now(timezone.utc)-timedelta(minutes=10),completeness='PARTIAL')
        self.inject(reader);data=self.monitor(vid).json()
        self.assertEqual(data['collection_status'],'PARTIAL');self.assertEqual(data['freshness_status'],'STALE')
        self.assertIsNone(data['online_count']);self.assertIsNone(data['network_client_count']);self.assertTrue(data['devices'])

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLMultiDeviceTests(MultiDeviceTests):postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
