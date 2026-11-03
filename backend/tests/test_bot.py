import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
import hashlib,hmac,json
from cryptography.fernet import Fernet
from pydantic import SecretStr
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from app.core.config import Settings
from app.main import create_app
from app.db.models import (Order,Payment,MockProvisioningRequest,MockHotspotVoucher,MockCredentialDelivery,
    BotMessage,BotOutbox,BotAccount,BotRenewal,MetaInbox)
from app.api.bot import get_transport
from app.api.ruijie_mock import get_voucher_adapter,get_mock_recipient
from app.integrations.ruijie_mock import MockVoucherProvisioner,MockCredentialRecipient,MockVoucherUnavailable
from app.integrations.whatsapp import MetaTransport,valid_meta_signature
import test_orders

class FlakyVoucher(MockVoucherProvisioner):
    fail=False
    def prepare(self,order_id):
        if self.fail:raise MockVoucherUnavailable('private failure')
        return super().prepare(order_id)
class FlakyRecipient(MockCredentialRecipient):
    fail=False
    def deliver(self,*args):
        if self.fail:raise MockVoucherUnavailable('private failure')
        return super().deliver(*args)

class BotTests(unittest.TestCase):
    postgres_url=None
    def make_client(self):
        self.adapter=FlakyVoucher();self.recipient=FlakyRecipient()
        config=self.settings.model_copy(update={'environment':'test','bot_simulator_enabled':True,
            'bot_legacy_account_test_enabled':True,
            'bot_simulator_key':SecretStr('operator-test-'+'a'*40),'bot_encryption_key':SecretStr(Fernet.generate_key().decode()),
            'bot_ownership_secret':SecretStr('ownership-test-'+'b'*40),'doku_mock_enabled':True,
            'doku_mock_webhook_secret':SecretStr('doku-test-'+'c'*40),'ruijie_mock_enabled':True,
            'ruijie_mock_encryption_key':SecretStr(Fernet.generate_key().decode()),
            'meta_webhook_test_enabled':True,'meta_app_secret':SecretStr('meta-test-'+'d'*40),
            'meta_verify_token':SecretStr('verify-test-'+'e'*40)})
        self.config=config;app=create_app(config);app.state.session_factory=self.factory
        module=next(r.app for r in app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_voucher_adapter]=lambda:self.adapter
        module.dependency_overrides[get_mock_recipient]=lambda:self.recipient
        return TestClient(app)
    def setUp(self):
        test_orders.OrderTests.setUp(self)
        self.operator={'Authorization':'Bearer '+self.config.bot_simulator_key.get_secret_value()}
        self.new_session()
    def new_session(self):
        result=self.client.post('/bot/sessions',json={'label':'Pelanggan simulasi'},headers=self.operator)
        self.assertEqual(result.status_code,200,result.text)
        self.session_id=result.json()['id'];self.token=result.json()['token']
    def headers_bot(self):return {**self.operator,'X-Bot-Session':self.token}
    def endpoint(self,suffix=''):return '/bot/sessions/'+self.session_id+suffix
    def say(self,value,identifier=None):
        response=self.client.post(self.endpoint('/messages'),json={'message_id':identifier or uuid.uuid4().hex,'text':value},headers=self.headers_bot())
        self.assertEqual(response.status_code,200,response.text)
        return response.json()['reply']
    def state(self):return self.client.get(self.endpoint(),headers=self.headers_bot()).json()
    def order(self,username='pelanggan_satu'):
        self.say('paket');self.say('3');self.say(username);self.say('konfirmasi')
        return self.state()['order']
    def pay(self,status='SUCCESS',event_id=None):
        return self.client.post(self.endpoint('/simulate-payment'),json={'status':status,'event_id':event_id or uuid.uuid4().hex},headers=self.headers_bot())
    def process(self):return self.client.post(self.endpoint('/process'),headers=self.headers_bot())
    def count(self,model):
        with self.factory() as session:return session.scalar(select(func.count()).select_from(model))
    def test_greeting_catalog_cancel_unknown_handoff(self):
        self.assertIn('BiConnect',self.say('halo'))
        catalog=self.say('paket')
        for code in ['30HARI_80GB','14HARI_50GB','7HARI_25GB','3HARI_12GB','1HARI_5GB','8JAM_2GB']:self.assertIn(code,catalog)
        self.say('1');self.assertIn('Format',self.say('!!'))
        self.assertIn('tersedia',self.say('akun_baru'))
        self.say('batal');self.assertEqual(self.count(Order),0)
        self.assertIn('belum dikenali',self.say('sesuatu'))
        self.assertIn('Handoff',self.say('admin'))
    def test_complete_flow_and_protected_history(self):
        order=self.order();self.assertEqual(order['amount_idr'],40000)
        self.say('sudah bayar');self.assertEqual(self.state()['order']['order_status'],'PENDING_PAYMENT')
        self.assertEqual(self.process().status_code,409)
        self.assertEqual(self.pay().status_code,200)
        self.assertEqual(self.state()['order']['order_status'],'PAID')
        self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.state()['order']['stage'],'MOCK_DELIVERED')
        for model in [Order,Payment,MockProvisioningRequest,MockHotspotVoucher,MockCredentialDelivery]:self.assertEqual(self.count(model),1)
        with self.factory() as session:
            voucher=session.scalar(select(MockHotspotVoucher));self.assertEqual(voucher.username,'pelanggan_satu')
            response=json.dumps(self.state());self.assertNotIn(voucher.password_ciphertext,response)
            msg=session.scalar(select(BotMessage));self.assertNotIn('paket',msg.body_ciphertext)
        self.assertEqual(self.count(BotOutbox),6) # four ordering replies + sudah bayar + voucher notification
        self.assertNotIn('password_ciphertext',response)
        self.assertIn('PAID',self.say('status'))
    def test_payment_terminal_and_signature(self):
        self.order()
        self.assertEqual(self.pay('FAILED').status_code,200)
        self.assertEqual(self.pay('SUCCESS').status_code,409)
        self.assertEqual(self.process().status_code,409)
        self.new_session();self.order('akun_dua')
        self.assertEqual(self.pay('EXPIRED').status_code,200)
        self.assertEqual(self.state()['order']['order_status'],'EXPIRED')
        self.assertEqual(self.client.post('/doku/mock/notifications',content=b'{}',headers={'X-BiConnect-Mock-Signature':'bad'}).status_code,403)
    def test_dedup_and_conflicts(self):
        self.order();self.say('konfirmasi','repeat');self.say('konfirmasi','repeat')
        self.assertEqual(self.count(Order),1)
        response=self.client.post(self.endpoint('/messages'),json={'message_id':'repeat','text':'batal'},headers=self.headers_bot())
        self.assertEqual(response.status_code,409)
        self.assertEqual(self.pay(event_id='same').status_code,200)
        self.assertEqual(self.pay(event_id='same').status_code,200)
        self.assertEqual(self.pay('FAILED',event_id='same').status_code,409)
        self.assertEqual(self.count(MockProvisioningRequest),1)
    def test_cross_conversation_and_ownership_renewal(self):
        self.order();self.pay();self.process()
        first_id=self.session_id;first_token=self.token
        key=self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        self.new_session()
        self.assertEqual(self.client.get('/bot/sessions/'+first_id,headers=self.headers_bot()).status_code,404)
        self.say('paket');self.say('2');self.assertIn('terdaftar',self.say('pelanggan_satu'))
        self.assertEqual(self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).status_code,404)
        self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),json={'key':'wrong'},headers=self.headers_bot()).status_code,403)
        self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),json={'key':key},headers=self.headers_bot()).status_code,200)
        self.say('konfirmasi');self.pay();self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(BotRenewal),1);self.assertEqual(self.count(MockHotspotVoucher),1)
        self.assertEqual(self.state()['order']['stage'],'RENEWAL_QUEUED')
        response=self.client.post(self.endpoint('/mock-exhaustion'),json={'simulation_exhausted':True,'event_id':'test-exhaustion'},headers=self.headers_bot())
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.count(MockHotspotVoucher),1)
        self.assertEqual(self.count(BotAccount),1)
        self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.state()['order']['stage'],'MOCK_DELIVERED')
        self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),json={'simulation_exhausted':True,'event_id':'test-exhaustion'},headers=self.headers_bot()).status_code,200)
        self.assertEqual(self.count(MockHotspotVoucher),1)
        self.session_id=first_id;self.token=first_token
        self.assertNotIn(key,json.dumps(self.state()))
    def test_provision_delivery_failures_retry(self):
        self.order();self.pay();self.adapter.fail=True
        self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.state()['order']['stage'],'PROVISIONING_FAILED')
        self.adapter.fail=False;self.recipient.fail=True
        self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.count(MockHotspotVoucher),1)
        self.recipient.fail=False;self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(MockHotspotVoucher),1)
        self.assertEqual(self.state()['order']['order_status'],'PAID')
    def test_auth_fail_closed_and_meta(self):
        self.assertEqual(self.client.get(self.endpoint()).status_code,401)
        with self.assertRaises(RuntimeError):MetaTransport().send('no-real-recipient')
        body=json.dumps({'object':'whatsapp_business_account','entry':[{'changes':[{'value':{'messages':[{'id':'wamid.test','text':{'body':'hello'}}]}}]}]}).encode()
        secret=self.config.meta_app_secret.get_secret_value();signature='sha256='+hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()
        self.assertTrue(valid_meta_signature(body,signature,secret))
        self.assertFalse(valid_meta_signature(body,'bad',secret))
        for _ in range(2):self.assertEqual(self.client.post('/bot/meta/webhook',content=body,headers={'X-Hub-Signature-256':signature}).status_code,200)
        self.assertEqual(self.count(MetaInbox),1)
        self.assertEqual(self.count(Order),0)
        self.assertEqual(self.client.post('/bot/meta/webhook',content=body,headers={'X-Hub-Signature-256':'bad'}).status_code,403)
        verify=self.config.meta_verify_token.get_secret_value()
        self.assertEqual(self.client.get('/bot/meta/webhook',params={'hub.mode':'subscribe','hub.challenge':'123','hub.verify_token':verify}).text,'123')
    def test_parallel_confirm_payment_process(self):
        self.say('paket');self.say('1');self.say('paralel_test')
        with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda _:self.say('konfirmasi','parallel'),range(4)))
        self.assertEqual(self.count(Order),1)
        with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(lambda _:self.pay(event_id='parallel-pay'),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(lambda _:self.process(),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        for model in [Payment,MockProvisioningRequest,MockHotspotVoucher,MockCredentialDelivery]:self.assertEqual(self.count(model),1)

    def test_all_six_packages_and_no_external_clients(self):
        from unittest.mock import patch
        from app.domain.packages import PACKAGES
        with patch('app.integrations.whatsapp.MetaTransport.send',side_effect=AssertionError('External send forbidden')), patch('app.integrations.ruijie_production.ProductionRuijieProvisioner.prepare',side_effect=AssertionError('Production forbidden')):
            for i,p in enumerate(PACKAGES):
                self.new_session();self.say('paket');self.say(str(i+1));self.say('paket_uji_'+str(i));self.say('konfirmasi')
                self.assertEqual(self.state()['order']['amount_idr'],p.price_idr)
                self.assertEqual(self.pay().status_code,200)
                self.assertEqual(self.process().status_code,200)
                with self.factory() as session:
                    voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==uuid.UUID(self.state()['order']['order_id'])))
                    self.assertEqual((voucher.user_group_id,voucher.speed_mbps,voucher.max_devices),(p.user_group_id,5,p.max_devices))
    def test_reply_outbox_failure_retry_is_unique(self):
        class FailTransport:
            fail=True
            def deliver(self,*args):
                if self.fail:raise RuntimeError('private error')
        transport=FailTransport()
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_transport]=lambda:transport
        payload={'text':'halo','message_id':'retry-transport'}
        first=self.client.post(self.endpoint('/messages'),json=payload,headers=self.headers_bot())
        self.assertEqual(first.status_code,503)
        transport.fail=False
        for _ in range(2):self.assertEqual(self.client.post(self.endpoint('/messages'),json=payload,headers=self.headers_bot()).status_code,200)
        self.assertEqual(self.count(BotMessage),1);self.assertEqual(self.count(BotOutbox),1)
        with self.factory() as session:self.assertEqual(session.scalar(select(BotOutbox)).attempts,2)
    def test_renewal_fifo_evidence_replay_preserves_old_voucher(self):
        self.order();self.pay();self.process()
        key=self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        with self.factory() as session:
            old=session.scalar(select(MockHotspotVoucher));old_id=old.id;profile=(old.quota_mb,old.duration_minutes,old.password_ciphertext)
        for i in range(2):
            self.new_session();self.say('paket');self.say(str(i+1));self.say('pelanggan_satu')
            self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),json={'key':key},headers=self.headers_bot()).status_code,200)
            self.say('konfirmasi');self.pay();self.process()
        event={'simulation_exhausted':True,'event_id':'same-exhaustion-evidence'}
        for _ in range(3):self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),json=event,headers=self.headers_bot()).status_code,200)
        self.assertEqual(self.count(MockHotspotVoucher),1)
        with self.factory() as session:
            statuses=session.scalars(select(BotRenewal.status)).all();self.assertEqual(statuses.count('WAITING_MOCK'),1)
            old=session.get(MockHotspotVoucher,old_id);self.assertEqual((old.quota_mb,old.duration_minutes,old.password_ciphertext),profile)
    def test_secrets_logs_and_verification_limit(self):
        import io,logging
        self.order();self.pay();self.process()
        key=self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        self.new_session();self.say('paket');self.say('1');self.say('pelanggan_satu')
        stream=io.StringIO();handler=logging.StreamHandler(stream);logger=logging.getLogger();logger.addHandler(handler)
        try:
            for _ in range(5):self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),json={'key':'incorrect-private-key'},headers=self.headers_bot()).status_code,403)
            self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),json={'key':key},headers=self.headers_bot()).status_code,429)
        finally:logger.removeHandler(handler)
        for value in [key,self.token,self.config.bot_simulator_key.get_secret_value(),self.config.bot_encryption_key.get_secret_value(),'incorrect-private-key']:
            self.assertNotIn(value,stream.getvalue())
            self.assertNotIn(value,json.dumps(self.state()))
        for _ in range(5):
            self.assertEqual(self.client.get('/bot/packages',headers={'Authorization':'Bearer wrong'}).status_code,401)
        self.assertEqual(self.client.get('/bot/packages',headers=self.operator).status_code,429)
        disabled=create_app(Settings(_env_file=None,environment='test'))
        self.assertEqual(TestClient(disabled).get('/bot/packages').status_code,503)
        self.assertEqual(TestClient(disabled).get('/bot/meta/webhook').status_code,503)
        production=create_app(self.config.model_copy(update={'environment':'production'}))
        self.assertEqual(TestClient(production).get('/bot/packages',headers=self.operator).status_code,403)

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLBotTests(BotTests):postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
