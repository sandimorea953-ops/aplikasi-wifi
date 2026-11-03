"""Eight-package voucher-only acceptance with fake providers and owned storage."""
import json
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from sqlalchemy import select, func
from app.db.models import (Order,Payment,VoucherInventory,MockHotspotVoucher,MockCredentialDelivery,
    BotMessage,BotConversation,InternetPackageCatalog,now)
from app.domain.packages import PACKAGES
from app.domain.conversation_intents import normalize
from app.core.security import is_valid_hotspot_password
import test_voucher_operations as fixtures


EXPECTED = {
    '8JAM_2GB':(6000,2048,480,1), '1HARI_5GB':(11000,5120,1440,1),
    '3HARI_12GB':(22000,12288,4320,1), '7HARI_25GB':(40000,25600,10080,1),
    '14HARI_50GB':(65000,51200,20160,1), '30HARI_80GB':(100000,81920,43200,1),
    '30HARI_140GB_2HP':(150000,143360,43200,2), '30HARI_190GB_3HP':(200000,194560,43200,3)}


class IntentTests(unittest.TestCase):
    def test_all_eight_quantities_and_ambiguous_duration(self):
        for package in PACKAGES:
            self.assertEqual(normalize(f'Ada paket {package.quota_mb//1024}gb?'),package.code.lower())
        self.assertEqual(normalize('saya mau beli yang 14 hari'),'14hari_50gb')
        self.assertEqual(normalize('paket 30 hari'),'paket')
        self.assertEqual(normalize('2'),'2')  # only the active context may interpret it

    def test_aliases_keep_claims_and_sensitive_commands_inert(self):
        self.assertEqual(normalize('B_signed_Case_sensitive'),'B_signed_Case_sensitive')
        for raw,expected in [('  HALO   MIN ','halo'),('Mau beli wifi','paket'),
            ('Berapa harga internet?','paket'),('Saya sudah bayar','sudah bayar'),
            ('Konfirmasi pesanan','konfirmasi'),('Kuota','cek kuota'),('Kembali','menu'),
            ('Internet saya tidak bisa digunakan','bantuan wifi'),('reset voucher','reset voucher')]:
            self.assertEqual(normalize(raw),expected)


class M9ConversationTests(fixtures.VoucherCustomerFixture):
    def test_all_eight_full_conversations_and_projections(self):
        public=self.client.get('/packages').json()
        self.assertEqual({p['code'] for p in public},set(EXPECTED))
        self.assertEqual(PACKAGES[1].code,'14HARI_50GB')
        for index,p in enumerate(PACKAGES):
            with self.subTest(package=p.code):
                self.new_session();self.say('Halo min');catalog=self.say('Berapa harga internet?')
                for code in EXPECTED:self.assertIn(code,catalog)
                if p.mock_only:self.assertIn('LIVE BLOCKED',catalog)
                self.say(str(index+1));self.assertIn(p.code,self.say('Beli'))
                self.say('ya konfirmasi','confirm-'+p.code);self.say('ya konfirmasi','confirm-'+p.code)
                order=self.state()['order'];self.assertEqual(order['amount_idr'],EXPECTED[p.code][0])
                self.say('pembayaran saya sudah berhasil');self.assertEqual(self.state()['order']['order_status'],'PENDING_PAYMENT')
                self.assertEqual(self.pay(event_id='payment-'+p.code).status_code,200)
                self.assertEqual(self.pay(event_id='payment-'+p.code).status_code,200)
                self.assertEqual(self.process().status_code,200);self.assertEqual(self.process().status_code,200)
                state=self.state();self.assertEqual(state['order']['stage'],'MOCK_DELIVERED');self.assertNotIn('username',state)
                self.assertIn(p.code,self.say('status'));self.assertIn(p.code,self.say('riwayat 1'))
                self.assertIn('MOCK',self.say('Kuota'))
                response=self.client.get(self.endpoint('/vouchers/'+state['order']['voucher_id']+'/mock-code'),headers=self.headers_bot())
                self.assertEqual(response.status_code,200);secret=response.json()['code'];self.assertTrue(is_valid_hotspot_password(secret))
                admin=self.client.get('/admin/orders/'+order['order_id'],auth=('isolated-admin','isolated-admin-test-only!'))
                self.assertEqual(admin.status_code,200);self.assertTrue(secret not in admin.text,'Credential leakage detected; values suppressed')
                with self.factory() as s:
                    stored=s.get(Order,uuid.UUID(order['order_id']));mirror=s.get(InternetPackageCatalog,p.code)
                    self.assertEqual((stored.price_idr,stored.quota_mb,stored.duration_minutes,stored.max_devices),EXPECTED[p.code])
                    self.assertEqual((mirror.price_idr,mirror.quota_mb,mirror.duration_minutes,mirror.max_devices),EXPECTED[p.code])
                    voucher=s.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==stored.id))
                    self.assertEqual((voucher.quota_mb,voucher.max_devices),(p.quota_mb,p.max_devices))
                    self.assertTrue(voucher.password_ciphertext!=secret,'Voucher must be encrypted; values suppressed')
                    if p.mock_only:self.assertIsNone(voucher.user_group_id)
        for model in (Order,Payment,VoucherInventory,MockHotspotVoucher,MockCredentialDelivery):self.assertEqual(self.count(model),8)

    def test_natural_intents_ambiguous_duration_and_payment_claim(self):
        self.assertIn('SIMULASI',self.say('  HALO   MIN '))
        self.assertIn('14HARI_50GB',self.say('Ada paket 50gb?'))
        self.say('batal');self.say('Saya mau beli yang 14 hari');self.assertEqual(self.state()['state'],'CONFIRM')
        self.say('Kembali');self.assertEqual(self.state()['state'],'MENU')
        self.say('paket 30 hari');self.assertEqual(self.state()['state'],'PACKAGE')
        self.assertEqual(self.count(Order),0)
        self.assertIn('Handoff',self.say('Hubungi Admin'))
        self.assertIn('Kasus MOCK',self.say('Voucher saya belum masuk'))
        self.assertIn('voucher baru',self.say('perpanjang paket'))

    def test_context_expiry_invalid_input_and_cancellation(self):
        self.say('paket');self.say('2')
        with self.factory() as s:
            for message in s.scalars(select(BotMessage).where(BotMessage.conversation_id==uuid.UUID(self.session_id))):
                message.created_at=now()-timedelta(minutes=11)
            s.get(BotConversation,uuid.UUID(self.session_id)).created_at=now()-timedelta(minutes=11);s.commit()
        self.assertIn('kedaluwarsa',self.say('konfirmasi'));self.assertEqual(self.count(Order),0)
        self.say('paket');self.assertIn('belum dikenali',self.say('999'))
        self.say('2');self.say('batal');self.assertEqual(self.count(Order),0)
        self.assertIn('belum dikenali',self.say(' '))
        self.assertEqual(self.client.post(self.endpoint('/messages'),headers=self.headers_bot(),json={'message_id':'empty','text':''}).status_code,422)

    def test_one_five_twenty_fifty_customers_fake_transport_isolation(self):
        for count in (1,5,20,50):
            actors=[]
            for _ in range(count):
                self.new_session();actors.append((self.session_id,self.token))
            def journey(actor):
                identity,token=actor;path='/bot/sessions/'+identity;headers={**self.operator,'X-Bot-Session':token}
                for index,text in enumerate(('Halo','Paket','7','konfirmasi')):
                    r=self.client.post(path+'/messages',headers=headers,json={'text':text,'message_id':'load-'+str(index)})
                    self.assertEqual(r.status_code,200)
                order=self.client.get(path,headers=headers).json()['order']
                self.assertEqual(self.client.post(path+'/simulate-payment',headers=headers,json={'status':'SUCCESS','event_id':'load-'+identity}).status_code,200)
                self.assertEqual(self.client.post(path+'/process',headers=headers).status_code,200)
                result=self.client.get(path,headers=headers).json()['order']
                self.assertEqual(result['stage'],'MOCK_DELIVERED');return result
            with ThreadPoolExecutor(max_workers=5) as pool:results=list(pool.map(journey,actors))
            self.assertEqual(len({r['order_id'] for r in results}),count)
            self.assertEqual(len({r['voucher_id'] for r in results}),count)
            if count>1:
                a,b=actors[:2]
                self.assertEqual(self.client.get('/bot/sessions/'+a[0],headers={**self.operator,'X-Bot-Session':b[1]}).status_code,404)
        self.assertEqual(self.count(Order),76);self.assertEqual(self.count(MockHotspotVoucher),76)


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLM9ConversationTests(M9ConversationTests):
    postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
