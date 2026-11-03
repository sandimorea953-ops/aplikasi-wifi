import os,unittest,uuid,json
from concurrent.futures import ThreadPoolExecutor
from cryptography.fernet import Fernet
from sqlalchemy import select,func
from app.db.models import VoucherPurchase,VoucherInventory,VoucherStockBatch,Order,Payment,MockHotspotVoucher,MockProvisioningRequest,MockCredentialDelivery,BotOutbox,BotConversation
from app.core.security import is_valid_hotspot_password
from app.integrations.ruijie_mock import MockVoucherProvisioner,MockVoucherUnavailable
import test_bot

class CountingVoucher(MockVoucherProvisioner):
    def __init__(self):self.calls=0;self.fail=False
    def prepare(self,identifier):
        self.calls+=1
        if self.fail:raise MockVoucherUnavailable('private adapter detail')
        return super().prepare(identifier)

class VoucherPurchaseTests(unittest.TestCase):
    postgres_url=None
    def make_client(self):
        client=test_bot.BotTests.make_client(self);self.adapter=CountingVoucher()
        self.config=self.config.model_copy(update={'session_recovery_mock_enabled':True});client.app.state.settings=self.config
        return client
    def setUp(self):test_bot.BotTests.setUp(self)
    def new_session(self):
        response=self.client.post('/bot/voucher-sessions',headers=self.operator,json={'label':'Pelanggan voucher'})
        self.assertEqual(response.status_code,200,response.text);self.session_id=response.json()['id'];self.token=response.json()['token']
    headers_bot=test_bot.BotTests.headers_bot
    endpoint=test_bot.BotTests.endpoint
    say=test_bot.BotTests.say
    state=test_bot.BotTests.state
    pay=test_bot.BotTests.pay
    process=test_bot.BotTests.process
    count=test_bot.BotTests.count
    def checkout(self,code='7HARI_25GB'):
        self.say('paket');summary=self.say(code);self.assertIn('Ketik konfirmasi',summary)
        self.assertEqual(self.state()['state'],'CONFIRM');self.say('konfirmasi');return self.state()['order']
    def stock(self,code='7HARI_25GB',quantity=1,key='stock-test'):
        return self.client.post('/bot/inventory/mock-stock',headers=self.operator,json={'package_code':code,'quantity':quantity,'request_key':key})
    def voucher(self):return self.state()['order']['voucher_id']
    def test_checkout_never_asks_username_and_uses_backend_price(self):
        order=self.checkout();self.assertEqual((order['amount_idr'],order['kind']),(40000,'VOUCHER_PURCHASE'))
        self.assertNotIn('username',self.state());self.assertIsNone(order['voucher_id']);self.assertEqual(self.count(VoucherInventory),0)
        self.say('sudah bayar');self.assertEqual(self.state()['order']['order_status'],'PENDING_PAYMENT')
        self.assertEqual(self.process().status_code,409);self.assertEqual(self.adapter.calls,0)
        with self.factory() as session:self.assertIsNone(session.get(BotConversation,uuid.UUID(self.session_id)).username)
    def test_inventory_first_and_no_new_provision_when_stock_exists(self):
        self.assertEqual(self.stock().status_code,200);self.assertEqual(self.adapter.calls,1)
        with self.factory() as session:stock_id=session.scalar(select(VoucherInventory.id))
        self.checkout();self.pay();self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.adapter.calls,1);self.assertEqual(self.state()['order']['allocation_source'],'INVENTORY')
        with self.factory() as session:
            stock=session.get(VoucherInventory,stock_id);self.assertEqual(stock.status,'ALLOCATED')
            self.assertEqual(stock.allocated_order_id,uuid.UUID(self.state()['order']['order_id']))
        for model in [Order,Payment,MockHotspotVoucher,MockProvisioningRequest,MockCredentialDelivery,VoucherInventory]:self.assertEqual(self.count(model),1)
    def test_empty_stock_fallback_retry_and_encrypted_code(self):
        self.checkout();self.pay();self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.state()['order']['allocation_source'],'RUIJIE_MOCK_CREATED')
        for _ in range(3):self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.adapter.calls,1);self.assertEqual(self.count(VoucherInventory),1)
        response=self.client.get(self.endpoint('/vouchers/'+self.voucher()+'/mock-code'),headers=self.headers_bot())
        self.assertEqual(response.status_code,200,response.text);code=response.json()['code'];self.assertTrue(is_valid_hotspot_password(code))
        with self.factory() as session:
            stock=session.scalar(select(VoucherInventory));voucher=session.scalar(select(MockHotspotVoucher))
            self.assertNotEqual(stock.code_ciphertext,code);self.assertNotIn(code,stock.code_ciphertext)
            self.assertEqual(stock.code_ciphertext,voucher.password_ciphertext)
            self.assertTrue(Fernet(self.config.ruijie_mock_encryption_key.get_secret_value().encode()).decrypt(stock.code_ciphertext.encode()).decode()==code)
        self.assertNotIn(code,json.dumps(self.state()));self.assertEqual(response.headers['cache-control'],'no-store')
    def test_payment_message_idempotency_and_conflicts(self):
        self.checkout()
        for _ in range(3):self.say('konfirmasi','same-confirm')
        self.assertEqual(self.count(Order),1);self.assertEqual(self.count(Payment),1)
        bad=self.client.post(self.endpoint('/messages'),headers=self.headers_bot(),json={'message_id':'same-confirm','text':'batal'})
        self.assertEqual(bad.status_code,409)
        for _ in range(3):self.assertEqual(self.pay(event_id='same-payment').status_code,200)
        for _ in range(3):self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(MockProvisioningRequest),1);self.assertEqual(self.count(MockHotspotVoucher),1)
        with self.factory() as session:self.assertEqual(session.scalar(select(func.count()).select_from(BotOutbox).where(BotOutbox.kind=='VOUCHER')),1)
    def test_two_buyers_cannot_allocate_same_stock(self):
        self.stock();one=self.checkout();self.pay();actor1=(self.session_id,self.token)
        self.new_session();two=self.checkout();self.pay();actor2=(self.session_id,self.token)
        def run(actor):return self.client.post('/bot/sessions/'+actor[0]+'/process',headers={**self.operator,'X-Bot-Session':actor[1]})
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[actor1,actor2]))
        self.assertTrue(all(r.status_code==200 for r in results))
        with self.factory() as session:
            purchases=session.scalars(select(VoucherPurchase)).all();self.assertEqual(len({p.inventory_id for p in purchases}),2)
            self.assertEqual({p.allocation_source for p in purchases},{'INVENTORY','RUIJIE_MOCK_CREATED'})
        self.assertEqual(self.adapter.calls,2);self.assertEqual(self.count(MockHotspotVoucher),2)
    def test_parallel_processing_one_order_is_exactly_once(self):
        self.checkout();self.pay()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.process(),range(4)))
        self.assertTrue(all(r.status_code==200 for r in results));self.assertEqual(self.adapter.calls,1)
        for model in [VoucherInventory,MockHotspotVoucher,MockCredentialDelivery]:self.assertEqual(self.count(model),1)
    def test_allocation_failure_and_delivery_retry_do_not_take_more_stock(self):
        self.checkout();self.pay();self.adapter.fail=True
        self.assertEqual(self.process().status_code,503);self.assertEqual(self.count(VoucherInventory),0)
        self.assertEqual(self.state()['order']['order_status'],'PAID')
        self.adapter.fail=False;self.recipient.fail=True
        self.assertEqual(self.process().status_code,503);self.assertEqual(self.count(VoucherInventory),1)
        calls=self.adapter.calls;self.recipient.fail=False
        self.assertEqual(self.process().status_code,200);self.assertEqual(self.adapter.calls,calls);self.assertEqual(self.count(MockCredentialDelivery),1)
    def test_stock_batch_idempotency_validation_and_tamper(self):
        self.assertEqual(self.stock().status_code,200);self.assertEqual(self.stock().status_code,200)
        self.assertEqual(self.count(VoucherStockBatch),1);self.assertEqual(self.count(VoucherInventory),1)
        self.assertEqual(self.stock(quantity=2).status_code,409);self.assertEqual(self.stock(code='INVALID',key='invalid').status_code,422)
        self.assertEqual(self.stock(quantity=11,key='too-many').status_code,422)
        self.checkout();self.pay()
        with self.factory() as session:stock=session.scalar(select(VoucherInventory));stock.quota_mb+=1;session.commit()
        self.assertEqual(self.process().status_code,503);self.assertEqual(self.count(MockHotspotVoucher),0)
        with self.factory() as session:self.assertEqual(session.scalar(select(VoucherInventory.status)),'DISABLED')
    def test_voucher_ownership_by_id_without_username_or_new_purchase(self):
        self.checkout();self.pay();self.process();vid=self.voucher()
        key=self.client.get(self.endpoint('/vouchers/'+vid+'/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        code=self.client.get(self.endpoint('/vouchers/'+vid+'/mock-code'),headers=self.headers_bot()).json()['code']
        self.new_session();self.assertEqual(self.client.get(self.endpoint('/vouchers/'+vid+'/mock-code'),headers=self.headers_bot()).status_code,404)
        self.assertEqual(self.client.post(self.endpoint('/claim-voucher'),headers=self.headers_bot(),json={'voucher_id':vid,'key':code}).status_code,403)
        self.assertEqual(self.client.post(self.endpoint('/claim-voucher'),headers=self.headers_bot(),json={'voucher_id':vid,'key':key}).status_code,200)
        self.assertEqual(self.count(Order),1);self.assertIsNone(self.state()['order'])
        result=self.client.get(self.endpoint('/vouchers/'+vid+'/recovery'),headers=self.headers_bot());self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.client.post(self.endpoint('/vouchers/'+vid+'/recovery/mock-scenario'),headers=self.headers_bot(),json={'scenario':'STUCK'}).status_code,200)
        snap=self.client.get(self.endpoint('/vouchers/'+vid+'/recovery'),headers=self.headers_bot()).json()['snapshot']
        payload={'request_key':'recover-new-voucher','expected_revision':snap['revision'],'expected_session_id':snap['session_id'],'confirm':True}
        result=self.client.post(self.endpoint('/vouchers/'+vid+'/recovery/kick-offline'),headers=self.headers_bot(),json=payload);self.assertEqual(result.status_code,200,result.text)
        after=self.client.get(self.endpoint('/vouchers/'+vid+'/recovery'),headers=self.headers_bot()).json()['snapshot']
        self.assertEqual(after['quota_used_bytes'],snap['quota_used_bytes']);self.assertEqual(after['expires_at'],snap['expires_at'])
    def test_all_six_profiles_and_terminal_payments(self):
        from app.domain.packages import PACKAGES
        for p in PACKAGES:
            self.new_session();self.checkout(p.code);self.pay();self.assertEqual(self.process().status_code,200)
            with self.factory() as session:
                item=session.scalar(select(VoucherInventory).where(VoucherInventory.allocated_order_id==uuid.UUID(self.state()['order']['order_id'])))
                self.assertEqual((item.user_group_id,item.quota_mb,item.duration_minutes,item.speed_mbps,item.max_devices),(p.user_group_id,p.quota_mb,p.duration_minutes,5,p.max_devices))
        for status in ['FAILED','EXPIRED']:
            self.new_session();self.checkout();self.assertEqual(self.pay(status).status_code,200);self.assertEqual(self.process().status_code,409)
        self.assertEqual(self.count(VoucherInventory),8)
    def test_recovery_core_remains_compatible_and_legacy_state_is_not_rewritten(self):
        self.assertEqual(self.client.post('/bot/sessions',headers=self.operator,json={'label':'Legacy fixture'}).status_code,200)
        self.checkout();self.pay();self.process()
        snapshot=self.state();self.assertNotIn('username',snapshot);self.assertEqual(snapshot['flow'],'VOUCHER')
        self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),headers=self.headers_bot(),json={'key':'unused'}).status_code,409)
        self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json={'simulation_exhausted':True,'event_id':'not-renewal'}).status_code,409)
    def test_inventory_auth_and_sensitive_response_boundaries(self):
        self.assertEqual(self.client.get('/bot/inventory').status_code,401)
        self.checkout();self.pay();self.process()
        text=self.client.get('/bot/inventory',headers=self.operator).text+json.dumps(self.state())
        for forbidden in ['code_ciphertext','code_fingerprint',self.token,self.config.ruijie_mock_encryption_key.get_secret_value()]:self.assertNotIn(forbidden,text)
        self.client.app.state.settings=self.config.model_copy(update={'ruijie_mode':'production','ruijie_production_enabled':True})
        self.assertEqual(self.client.get('/bot/inventory',headers=self.operator).status_code,503)

    def test_confirmation_crash_context_is_frozen_across_later_package_choices(self):
        from unittest.mock import patch
        from app.services import voucher_purchase as purchase_service
        original=purchase_service.create_order
        def crash(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError('injected crash after durable order')
        self.say('7HARI_25GB')
        body={'message_id':'crashed-confirm','text':'konfirmasi'}
        with patch('app.services.voucher_purchase.create_order',side_effect=crash):
            with self.assertRaises(RuntimeError):self.client.post(self.endpoint('/messages'),headers=self.headers_bot(),json=body)
        self.assertEqual(self.count(Order),1)
        self.say('8JAM_2GB');self.say('konfirmasi')
        replay=self.client.post(self.endpoint('/messages'),headers=self.headers_bot(),json=body)
        self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(self.count(Order),2);self.assertEqual(self.count(VoucherPurchase),2)
        self.assertEqual(self.state()['order']['package_code'],'8JAM_2GB')

    def test_collision_and_invalid_encryption_roll_back_stock_or_allocation(self):
        from app.integrations.ruijie_mock import VoucherCandidate
        from pydantic import SecretStr
        from unittest.mock import patch
        with patch.object(self.adapter,'prepare',side_effect=lambda identifier:VoucherCandidate('mock-'+identifier.hex,SecretStr('abc123'))):
            self.assertEqual(self.stock(quantity=2,key='collision').status_code,503)
        self.assertEqual(self.count(VoucherInventory),0);self.assertEqual(self.count(VoucherStockBatch),0)
        self.assertEqual(self.stock(key='valid-stock').status_code,200)
        with self.factory() as session:
            stock=session.scalar(select(VoucherInventory));stock.code_ciphertext=Fernet(Fernet.generate_key()).encrypt(b'abc123').decode();session.commit()
        self.checkout();self.pay();self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.count(MockHotspotVoucher),0)
        with self.factory() as session:self.assertEqual(session.scalar(select(VoucherInventory.status)),'DISABLED')

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLVoucherPurchaseTests(VoucherPurchaseTests):postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
