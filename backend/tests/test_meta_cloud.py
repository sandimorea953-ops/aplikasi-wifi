"""M6 official-shaped contracts on fake transport only."""
import hashlib,hmac,json,os,uuid
from unittest.mock import patch
import unittest
import httpx
from pydantic import SecretStr
from sqlalchemy import select
from app.integrations.whatsapp.cloud import CloudApiOfflineAdapter,CloudProblem,FakeCloudVoucherRecipient
from app.api.meta_fake import get_cloud_adapter
from app.db.models import BotOutbox,BotConversation,Order,MockHotspotVoucher,MetaInbox
from test_voucher_operations import VoucherCustomerFixture


class CloudContractTests(unittest.TestCase):
    def test_text_interactive_and_no_socket(self):
        seen=[]
        def handler(r):seen.append(json.loads(r.content));return httpx.Response(200,json={'messages':[{'id':'fake-response'}]})
        with patch('httpx.HTTPTransport',side_effect=AssertionError('socket forbidden')):
            adapter=CloudApiOfflineAdapter(httpx.MockTransport(handler))
            adapter.send('test-customer','SIMULASI');adapter.send('test-customer','Pilih',[('paket','Paket')])
        self.assertEqual(seen[0]['messaging_product'],'whatsapp');self.assertEqual(seen[1]['type'],'interactive')
        with self.assertRaises(CloudProblem):CloudApiOfflineAdapter(None)
        with self.assertRaises(CloudProblem):adapter.send('628500000000','forbidden')
    def test_errors_normalized_and_no_ambiguous_retry(self):
        for status in (401,403,429,500,400):
            count=[]
            adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(count.append(1) or httpx.Response(status,text='sensitive upstream details',headers={'Retry-After':'12'}))))
            with self.assertRaises(CloudProblem) as error:adapter.send('test-user','SIMULASI')
            self.assertNotIn('sensitive',str(error.exception));self.assertEqual(len(count),1)
            if status==429:self.assertEqual(error.exception.retry_after,12)
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(_ for _ in ()).throw(httpx.ReadTimeout('private token'))))
        with self.assertRaisesRegex(CloudProblem,'AMBIGUOUS'):adapter.send('test-user','SIMULASI')
    def test_invalid_schema_and_private_voucher_recipient(self):
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(200,json={})))
        with self.assertRaisesRegex(CloudProblem,'INVALID_PROVIDER'):adapter.send('test-user','SIMULASI')
        calls=[]
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(calls.append(1) or httpx.Response(200,json={'messages':[{'id':'fake-id'}]}))))
        recipient=FakeCloudVoucherRecipient(adapter,'test-user');key=uuid.uuid4()
        for _ in range(2):recipient.deliver(key,'unused',SecretStr('fake00'))
        self.assertEqual(len(calls),1)


class MetaFlowTests(VoucherCustomerFixture):
    def webhook(self,text='paket',identifier=None,sender='test-alice',interactive=False,bad=False):
        message={'id':identifier or 'fake-'+uuid.uuid4().hex,'from':sender,'timestamp':'0','type':'text','text':{'body':text}}
        if interactive:message.update(type='interactive',interactive={'type':'button_reply','button_reply':{'id':text,'title':'fixture'}});message.pop('text')
        data={'object':'whatsapp_business_account','entry':[{'id':'offline-tenant','changes':[{'field':'messages','value':{'messaging_product':'whatsapp','metadata':{'phone_number_id':'offline-phone'},'messages':[message]}}]}]}
        body=json.dumps(data).encode();signature='sha256='+hmac.new(self.config.meta_app_secret.get_secret_value().encode(),body,hashlib.sha256).hexdigest()
        return self.client.post('/bot/meta/fake-webhook',content=body,headers={**self.operator,'X-Hub-Signature-256':'bad' if bad else signature})
    def test_fake_inbound_uses_voucher_service_mapping_and_dedup(self):
        for text in ('menu','14HARI_50GB','konfirmasi'):
            identifier='fake-'+text
            r=self.webhook(text,identifier,interactive=True);self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(self.webhook(text,identifier,interactive=True).status_code,200)
        self.assertEqual(self.count(Order),1)
        with self.factory() as session:
            binding=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_BIND'))
            actor=session.get(BotConversation,binding.conversation_id)
            self.assertEqual(actor.purchase_flow,'VOUCHER');self.assertIsNone(actor.username)
        self.assertEqual(self.webhook('status',sender='test-bob').status_code,200)
        self.assertEqual(self.count(Order),1)
        self.assertEqual(self.webhook('paket',bad=True).status_code,403)
        self.assertEqual(self.webhook('paket',sender='628500000000').status_code,400)
        self.assertEqual(self.webhook('changed','fake-menu').status_code,409)
    def test_fake_outbound_failure_retries_business_message_without_duplicate_order(self):
        for text in ('paket','8JAM_2GB'):self.assertEqual(self.webhook(text).status_code,200)
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_cloud_adapter]=lambda:CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(429)))
        self.assertEqual(self.webhook('konfirmasi','fake-retry').status_code,503)
        self.assertEqual(self.count(Order),1)
        self.assertEqual(self.webhook('konfirmasi','fake-retry').status_code,429)
        from app.services import bot
        with self.factory() as session:
            event=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_SEND',BotOutbox.status=='MOCK_FAILED'))
            event.body_ciphertext=bot.encrypt(self.config,json.dumps({'retry_at':0}));session.commit()
        module.dependency_overrides.pop(get_cloud_adapter)
        self.assertEqual(self.webhook('konfirmasi','fake-retry').status_code,200)
        self.assertEqual(self.count(Order),1)
    def test_fake_provider_to_paid_voucher_delivery(self):
        from app.services import bot,voucher_purchase
        from app.services.doku import process_mock_notification,mock_payment
        from app.api.doku import MockNotification
        from app.integrations.whatsapp import MockTransport
        calls=[]
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(calls.append(1) or httpx.Response(200,json={'messages':[{'id':'fake-voucher-delivery'}]}))))
        for text in ('menu','8JAM_2GB','konfirmasi'):self.assertEqual(self.webhook(text).status_code,200)
        with self.factory() as session:
            binding=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_BIND'))
            actor=session.get(BotConversation,binding.conversation_id);row=voucher_purchase.latest(session,actor)
            payment=mock_payment(session,row.order_id)
            process_mock_notification(session,MockNotification(simulation=True,event_id='fake-payment',order_id=row.order_id,reference=payment.merchant_order_id,amount_idr=6000,currency='IDR',status='SUCCESS'))
            recipient=FakeCloudVoucherRecipient(adapter,'test-alice')
            with bot.serialize(session):
                for _ in range(2):voucher_purchase.process(session,self.config,actor,self.adapter,recipient,MockTransport())
            self.assertEqual(row.stage,'MOCK_DELIVERED')
        self.assertEqual(len(calls),1);self.assertEqual(self.count(MockHotspotVoucher),1)
    def test_status_callbacks_do_not_regress_or_affect_payment(self):
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_cloud_adapter]=lambda:CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(200,json={'messages':[{'id':'fake-status-message'}]})))
        self.assertEqual(self.webhook('menu').status_code,200)
        for status in ('delivered','sent','read','failed'):
            data={'object':'whatsapp_business_account','entry':[{'changes':[{'field':'messages','value':{'messaging_product':'whatsapp','metadata':{'phone_number_id':'offline-phone'},'statuses':[{'id':'fake-status-message','status':status,'timestamp':'0'}]}}]}]}
            body=json.dumps(data).encode();signature='sha256='+hmac.new(self.config.meta_app_secret.get_secret_value().encode(),body,hashlib.sha256).hexdigest()
            for _ in range(2):self.assertEqual(self.client.post('/bot/meta/fake-webhook',content=body,headers={**self.operator,'X-Hub-Signature-256':signature}).status_code,200)
        with self.factory() as session:
            notice=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_REPLY'))
            self.assertEqual(notice.status,'MOCK_READ')
        self.assertEqual(self.count(Order),0)


class PostgreSQLMetaFlowTests(MetaFlowTests):
    postgres_url=os.environ.get('BICONNECT_TEST_POSTGRES_URL')
    @classmethod
    def setUpClass(cls):
        if not cls.postgres_url:raise unittest.SkipTest('PostgreSQL test URL not configured')
        super().setUpClass()
