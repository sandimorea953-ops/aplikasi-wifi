"""Historical account-mode M4 regression; NOT a supported customer purchase flow."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch
import uuid

from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import select, func

from app.api.bot import get_transport
from app.core.admin_auth import hash_admin_password
from app.core.security import is_valid_hotspot_password
from app.db.models import (Order, Payment, BotAccount, BotOrder, BotRenewal, BotOutbox, BotMessage,
    MockProvisioningRequest, MockHotspotVoucher, MockCredentialDelivery, InternetPackageCatalog, DokuMockEvent)
from app.domain.packages import PACKAGES
from app.integrations.doku.mock import mock_signature
import test_bot


class LegacyAccountRegressionTests(unittest.TestCase):
    postgres_url = None
    @classmethod
    def setUpClass(cls):cls.admin_hash = hash_admin_password('isolated-admin-test-only!')
    def make_client(self):
        client = test_bot.BotTests.make_client(self)
        self.config = self.config.model_copy(update={'admin_enabled': True, 'admin_username': 'isolated-admin',
            'admin_password_hash': SecretStr(self.admin_hash)})
        client.app.state.settings = self.config
        return client
    def setUp(self):test_bot.BotTests.setUp(self)
    new_session = test_bot.BotTests.new_session
    headers_bot = test_bot.BotTests.headers_bot
    endpoint = test_bot.BotTests.endpoint
    say = test_bot.BotTests.say
    state = test_bot.BotTests.state
    pay = test_bot.BotTests.pay
    process = test_bot.BotTests.process
    count = test_bot.BotTests.count

    def checkout(self, name='budi123', code='14HARI_50GB'):
        self.say('MENU');self.say('Beli Paket');self.say(code);self.say(name);self.say('konfirmasi')
        return uuid.UUID(self.state()['order']['order_id'])

    def notification(self, *, status='SUCCESS', signature=True, **changes):
        order = self.state()['order']
        with self.factory() as s:p = s.scalar(select(Payment).where(Payment.order_id == uuid.UUID(order['order_id'])))
        data = dict(simulation=True,event_id='event-'+uuid.uuid4().hex,order_id=order['order_id'],
            reference=p.merchant_order_id,amount_idr=order['amount_idr'],currency='IDR',status=status)
        data.update(changes);body = json.dumps(data,separators=(',',':')).encode();stamp = str(int(time.time()))
        signed = mock_signature(body,stamp,self.config.doku_mock_webhook_secret) if signature else 'invalid'
        return self.client.post('/doku/mock/notifications',content=body,
            headers={'X-BiConnect-Mock-Timestamp':stamp,'X-BiConnect-Mock-Signature':signed})

    def admin(self, order):
        r = self.client.get('/admin/orders/'+str(order),auth=('isolated-admin','isolated-admin-test-only!'))
        self.assertEqual(r.status_code,200);return r.json()

    def renewal(self, code='8JAM_2GB'):
        key = self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        self.new_session();self.say('paket');self.say(code);self.say('budi123')
        r = self.client.post(self.endpoint('/verify-ownership'),headers=self.headers_bot(),json={'key':key})
        self.assertEqual(r.status_code,200);self.say('konfirmasi');self.pay();self.process()
        return uuid.UUID(self.state()['order']['order_id'])

    def test_budi50gb_real_service_chain_and_no_external_clients(self):
        with (patch('httpx.HTTPTransport',side_effect=AssertionError('External HTTP forbidden')),
                patch('app.integrations.whatsapp.MetaTransport.send',side_effect=AssertionError('Real WhatsApp forbidden')),
                patch('app.integrations.ruijie_production.ProductionRuijieProvisioner.prepare',side_effect=AssertionError('Real WiFi forbidden'))):
            order = self.checkout();self.assertEqual(self.state()['order']['amount_idr'],65000)
            self.assertEqual(self.notification().status_code,200)
            self.assertEqual(self.process().status_code,200)
            self.assertEqual(self.state()['order']['stage'],'MOCK_DELIVERED')
        for model in (Order,Payment,BotAccount,MockProvisioningRequest,MockHotspotVoucher,MockCredentialDelivery):self.assertEqual(self.count(model),1)
        with self.factory() as s:
            voucher=s.scalar(select(MockHotspotVoucher));self.assertEqual(voucher.username,'budi123')
            secret=Fernet(self.config.ruijie_mock_encryption_key.get_secret_value().encode()).decrypt(voucher.password_ciphertext.encode()).decode()
            self.assertTrue(is_valid_hotspot_password(secret))
            self.assertTrue(secret not in json.dumps(self.state()))
            self.assertEqual(s.get(Order,order).price_idr,65000)
        self.assertFalse(self.admin(order)['fulfillment']['requires_attention'])

    def test_duplicate_callback_and_processing_parallel(self):
        order=self.checkout()
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses=list(pool.map(lambda _:self.notification(event_id='same-confirmed-payment'),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(lambda _:self.process(),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        self.assertEqual(self.count(Payment),1);self.assertEqual(self.count(DokuMockEvent),1)
        self.assertEqual(self.count(MockHotspotVoucher),1)
        with self.factory() as s:
            self.assertEqual(s.scalar(select(MockProvisioningRequest.attempts)),1)
            self.assertEqual(s.scalar(select(func.count()).select_from(BotOutbox).where(BotOutbox.kind=='VOUCHER')),1)
        self.assertEqual(self.admin(order)['fulfillment']['stage'],'MOCK_DELIVERED')

    def test_wrong_signature_amount_reference_order_never_provisions(self):
        self.checkout()
        for changes in ({'signature':False},{'amount_idr':1},{'reference':'sim-doku-'+'0'*32},{'order_id':str(uuid.uuid4())}):
            r=self.notification(**changes);self.assertIn(r.status_code,(403,404,409))
        self.assertEqual(self.state()['order']['order_status'],'PENDING_PAYMENT')
        self.assertEqual(self.process().status_code,409)
        self.assertEqual(self.count(MockProvisioningRequest),0);self.assertEqual(self.count(MockHotspotVoucher),0)

    def test_failed_expired_cancelled_and_late_success(self):
        for index,status in enumerate(('FAILED','EXPIRED','CANCELLED')):
            self.new_session();order=self.checkout('terminal_'+str(index))
            self.assertEqual(self.notification(status=status).status_code,200)
            self.assertEqual(self.notification().status_code,409)
            self.assertEqual(self.process().status_code,409)
            self.assertEqual(self.admin(order)['status'],status)
        self.assertEqual(self.count(MockProvisioningRequest),0)
        self.assertEqual(self.count(DokuMockEvent),3)

    def test_provision_failure_keeps_payment_and_admin_attention_then_retry(self):
        order=self.checkout();self.pay();self.adapter.fail=True
        self.assertEqual(self.process().status_code,503)
        detail=self.admin(order);self.assertEqual(detail['fulfillment']['stage'],'PROVISIONING_FAILED')
        self.assertTrue(detail['fulfillment']['requires_attention']);self.assertTrue(detail['payments'][0]['verified'])
        self.assertEqual(self.count(MockHotspotVoucher),0)
        self.adapter.fail=False;self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(MockHotspotVoucher),1)

    def test_delivery_failure_and_retry_never_duplicates_credentials(self):
        order=self.checkout();self.pay();self.recipient.fail=True
        self.assertEqual(self.process().status_code,503)
        self.assertTrue(self.admin(order)['fulfillment']['requires_attention'])
        self.assertNotEqual(self.admin(order)['fulfillment']['delivery_status'],'NOT_SCHEDULED')
        self.recipient.fail=False;self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(MockCredentialDelivery),1);self.assertEqual(self.count(MockHotspotVoucher),1)

    def test_outbox_delivery_failure_is_not_completed(self):
        order=self.checkout();self.pay()
        class Fail:
            def deliver(self,*args):raise RuntimeError('unavailable')
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_transport]=lambda:Fail()
        self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.admin(order)['fulfillment']['stage'],'DELIVERY_FAILED')
        module.dependency_overrides.pop(get_transport)
        self.assertEqual(self.process().status_code,200);self.assertEqual(self.count(MockHotspotVoucher),1)

    def test_active_unknown_renewal_queued_no_package_overwrite(self):
        self.checkout();self.pay();self.process()
        self.say('paket');self.say('8JAM_2GB')
        self.assertIn('akun persisten',self.say('different_name'))
        self.assertEqual(self.count(BotAccount),1)
        with self.factory() as s:
            old=s.scalar(select(MockHotspotVoucher));previous=(old.id,old.package_code,old.quota_mb,old.duration_minutes,old.password_ciphertext)
        renewal=self.renewal()
        self.assertEqual(self.state()['order']['stage'],'RENEWAL_QUEUED')
        self.assertEqual(self.admin(renewal)['fulfillment']['renewal_status'],'WAITING_MOCK')
        self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(BotRenewal),1);self.assertEqual(self.count(MockHotspotVoucher),1)
        r=self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json={'simulation_exhausted':False,'event_id':'no-evidence'})
        self.assertEqual(r.status_code,422)
        with self.factory() as s:
            old=s.scalar(select(MockHotspotVoucher));self.assertTrue((old.id,old.package_code,old.quota_mb,old.duration_minutes,old.password_ciphertext)==previous)

    def test_renewal_after_evidence_and_delivery_failure_retry(self):
        self.checkout();self.pay();self.process();renewal=self.renewal()
        class Fail:
            def deliver(self,*args):raise RuntimeError('unavailable')
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_transport]=lambda:Fail()
        payload={'simulation_exhausted':True,'event_id':'verified-mock-only'}
        self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json=payload).status_code,503)
        self.assertEqual(self.admin(renewal)['fulfillment']['stage'],'DELIVERY_FAILED')
        module.dependency_overrides.pop(get_transport)
        for _ in range(2):self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json=payload).status_code,200)
        self.assertEqual(self.count(BotAccount),1);self.assertEqual(self.count(MockHotspotVoucher),1)
        self.assertEqual(self.state()['order']['stage'],'MOCK_DELIVERED')

    def test_renewal_activation_missing_job_keeps_old_account_active(self):
        self.checkout();self.pay();self.process();renewal=self.renewal()
        with self.factory() as s:
            job=s.scalar(select(MockProvisioningRequest).where(MockProvisioningRequest.order_id==renewal));s.delete(job);s.commit()
        response=self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json={'simulation_exhausted':True,'event_id':'missing-job'})
        self.assertEqual(response.status_code,409)
        self.assertTrue(self.admin(renewal)['fulfillment']['requires_attention'])
        with self.factory() as s:
            self.assertTrue(s.scalar(select(BotAccount.active)))
            self.assertEqual(s.scalar(select(BotRenewal.status)),'WAITING_MOCK')

    def test_confirm_crash_replay_binds_original_encrypted_context(self):
        self.say('paket');self.say('14HARI_50GB');self.say('budi123')
        from app.services import bot
        original=bot.create_order
        def crash(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('simulated post-commit crash')
        body={'message_id':'crashed-confirm','text':'konfirmasi'}
        with patch.object(bot,'create_order',side_effect=crash):
            with self.assertRaises(RuntimeError):self.client.post(self.endpoint('/messages'),headers=self.headers_bot(),json=body)
        from app.db.models import BotConversation
        with self.factory() as s:
            conversation=s.get(BotConversation,uuid.UUID(self.session_id));conversation.sequence+=1;conversation.username='other_account';conversation.package_code='8JAM_2GB';s.commit()
        response=self.client.post(self.endpoint('/messages'),headers=self.headers_bot(),json=body)
        self.assertEqual(response.status_code,200);self.assertEqual(self.count(Order),1)
        with self.factory() as s:
            self.assertEqual(s.scalar(select(Order.price_idr)),65000)
            self.assertEqual(s.scalar(select(BotOrder.sequence)),1)

    def test_expired_draft_cancel_unknown_and_unfinished_order(self):
        self.say('konfirmasi');self.assertEqual(self.count(Order),0)
        self.say('paket');self.say('14HARI_50GB');self.say('bad!');self.say('budi123')
        with self.factory() as s:
            for msg in s.scalars(select(BotMessage)).all():msg.created_at=datetime.now(timezone.utc)-timedelta(minutes=31)
            s.commit()
        self.assertIn('kedaluwarsa',self.say('konfirmasi'));self.assertEqual(self.count(Order),0)
        self.say('paket');self.say('14HARI_50GB');self.say('batal');self.assertEqual(self.count(Order),0)
        self.checkout();self.assertIn('belum selesai',self.say('8JAM_2GB'))
        self.say('konfirmasi');self.assertEqual(self.count(Order),1)

    def test_catalog_matches_database_public_and_bot_without_client_prices(self):
        from app.domain.packages import BOT_PACKAGES, project_website_catalog
        expected={2:6000,5:11000,12:22000,25:40000,50:65000,80:100000,140:150000,190:200000}
        self.assertEqual({p.quota_mb//1024:p.price_idr for p in PACKAGES},expected)
        public=json.loads((Path(__file__).resolve().parents[2]/'public-web/src/features/packages/catalog.json').read_text(encoding='utf-8'))
        self.assertEqual({p['code']:p['price_idr'] for p in public},{p.code:p.price_idr for p in BOT_PACKAGES})
        self.assertEqual(public, project_website_catalog())
        with self.factory() as s:self.assertEqual({p.code:p.price_idr for p in s.scalars(select(InternetPackageCatalog))},{p.code:p.price_idr for p in PACKAGES})
        catalog=self.client.get('/bot/packages',headers=self.operator).json()
        self.assertEqual({p['code']:p['price_idr'] for p in catalog},{p.code:p.price_idr for p in PACKAGES})
        response=self.client.post('/orders',headers=self.headers,json={**self.payload,'price_idr':1})
        self.assertEqual(response.status_code,422)


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLLegacyAccountRegressionTests(LegacyAccountRegressionTests):
    postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
