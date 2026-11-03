import json
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
import httpx
from sqlalchemy import select
from pydantic import ValidationError
from app.db.models import BotOutbox,Order,MockHotspotVoucher
from app.domain.packages import PACKAGES
from app.domain.interactive_messages import list_message,buttons_message,validate_wire
from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.api_co_id_interactive import ApiCoIdInteractiveAdapter,normalize_provider_event
from app.services import bot,interactive_conversation as interactive
from app.core.config import Settings
import test_voucher_operations as fixtures

def choices(view):
    wire=view['interactive']
    return [r for s in wire['action']['sections'] for r in s['rows']] if wire['type']=='list' else [b['reply'] for b in wire['action']['buttons']]

class WireTests(unittest.TestCase):
    def test_limits_unique_ids_and_cta_safety(self):
        for payload in (
            lambda:list_message('x',[{'id':str(i),'title':'r'} for i in range(11)]),
            lambda:list_message('x',[{'id':'a','title':'r'},{'id':'a','title':'r'}]),
            lambda:buttons_message('x',[(str(i),'b') for i in range(4)]),
            lambda:buttons_message('x'*1025,[('b','ok')]),
            lambda:buttons_message('x',[('b','b'*21)]),
            lambda:list_message('x',[{'id':'i','title':'t'*25}]),
            lambda:list_message('x',[{'id':'i','title':'t','description':'d'*73}]),
        ):
            with self.assertRaises(ValidationError):payload()
        payload={'type':'cta_url','body':{'text':'Open'},'action':{'name':'cta_url','parameters':{'display_text':'Open','url':'https://biconnect.click'}}}
        self.assertEqual(validate_wire(payload)['type'],'cta_url')
        payload['action']['parameters']['url']='https://user:password@example.invalid'
        with self.assertRaises(ValidationError):validate_wire(payload)

    def test_provider_outbound_and_no_ambiguous_fallback(self):
        sent=[];status=[200]
        def handler(request):
            sent.append(json.loads(request.content))
            if status[0]==0:raise httpx.ReadTimeout('private-error')
            return httpx.Response(status[0],json={'success':True,'data':{'message_id':'offline-sent'}})
        c=Settings(_env_file=None,environment='test',api_co_id_api_key='offline-fixture',api_co_id_phone_number_id='offline-business',api_co_id_test_recipient='6280000000000')
        adapter=ApiCoIdInteractiveAdapter(c,httpx.MockTransport(handler));wire=buttons_message('SIMULASI',[('ok','OK')])
        window=datetime.now(timezone.utc)
        self.assertEqual(adapter.send_native(c.api_co_id_test_recipient.get_secret_value(),wire,last_verified_inbound=window,capability_verified=True),'offline-sent')
        self.assertEqual(sent[-1]['message_type'],'interactive');self.assertEqual(sent[-1]['interactive'],wire)
        adapter.send_native(c.api_co_id_test_recipient.get_secret_value(),wire,last_verified_inbound=window,fallback_text='Fallback')
        self.assertEqual(sent[-1]['message_type'],'text')
        for failure in (0,400,401,403,429,500):
            status[0]=failure;before=len(sent)
            with self.assertRaises(ProviderProblem):adapter.send_native(c.api_co_id_test_recipient.get_secret_value(),wire,last_verified_inbound=window,capability_verified=True,fallback_text='Never resend')
            self.assertEqual(len(sent),before+1)
        before=len(sent)
        for last in (None,window-timedelta(hours=25),window+timedelta(hours=1)):
            with self.assertRaises(ProviderProblem):adapter.send_native(c.api_co_id_test_recipient.get_secret_value(),wire,last_verified_inbound=last,capability_verified=True)
        self.assertEqual(len(sent),before)
        with self.assertRaises(ProviderProblem):ApiCoIdInteractiveAdapter(c,None)

    def test_official_text_normalization_and_unverified_interactive_block(self):
        data={'message_id':'offline','channel':'whatsapp','direction':'inbound','message_type':'text','content':'Halo'}
        event={'event':'message.received','data':data}
        with self.assertRaises(ProviderProblem):normalize_provider_event(event)
        self.assertEqual(normalize_provider_event(event,authenticated=True)['text'],'Halo')
        data['message_type']='interactive'
        with self.assertRaisesRegex(ProviderProblem,'INTERACTIVE_INBOUND_CONTRACT_UNVERIFIED'):normalize_provider_event(event,authenticated=True)
        polling={'id':'offline','message_type':'TEXT','direction':'INBOUND','content':'2'}
        self.assertEqual(normalize_provider_event(polling,authenticated=True,source='polling')['text'],'2')
        with self.assertRaises(ProviderProblem):normalize_provider_event({},authenticated=True)

class InteractiveTests(fixtures.VoucherCustomerFixture):
    def open(self):
        r=self.client.post(self.endpoint('/interactive/open'),headers=self.headers_bot(),json={});self.assertEqual(r.status_code,200,r.text);self.view=r.json();return self.view
    def click_payload(self,logical,identifier=None):
        row=next(r for r in choices(self.view) if r['id'].endswith('.'+logical))
        return {'context_id':self.view['context_id'],'selection_id':row['id'],'message_id':identifier or uuid.uuid4().hex}
    def click(self,logical):
        r=self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=self.click_payload(logical));self.assertEqual(r.status_code,200,r.text);self.view=r.json();return self.view
    def selected(self):
        self.say('Halo');self.open();self.click('menu_packages');self.click('pkg_50gb_14d')

    def test_eight_native_package_journeys_and_legacy_mapping(self):
        self.assertEqual(PACKAGES[1].code,'14HARI_50GB')
        for package in PACKAGES:
            self.new_session();self.say('Halo');self.assertEqual(len(choices(self.open())),8)
            self.click('menu_packages');self.assertEqual(len(choices(self.view)),8)
            self.click(interactive.PACKAGE_IDS[package.code]);self.assertEqual(self.view['phase'],'DETAIL')
            self.assertLessEqual(len(choices(self.view)),3);self.click('buy');self.assertEqual(self.view['phase'],'CONFIRM')
            payload=self.click_payload('confirm','confirm-'+package.code)
            for _ in range(2):
                r=self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload);self.assertEqual(r.status_code,200)
            self.assertEqual(self.state()['order']['amount_idr'],package.price_idr)
            self.assertEqual(self.pay().status_code,200);self.assertEqual(self.process().status_code,200)
            self.open();self.click('status');self.assertIn('MOCK_DELIVERED',self.view['interactive']['body']['text'])
        self.assertEqual(self.count(Order),8);self.assertEqual(self.count(MockHotspotVoucher),8)

    def test_stale_cross_owner_expired_and_cancel(self):
        self.selected();old=self.click_payload('buy');self.click('buy')
        self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=old).status_code,409)
        self.click('cancel');self.assertEqual(self.count(Order),0)
        self.open();payload=self.click_payload('menu_packages');path=self.endpoint('/interactive/select')
        self.new_session();self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code,403)
        self.assertEqual(self.client.post(path,json=payload).status_code,401)
        self.open();payload=self.click_payload('menu_packages')
        with self.factory() as s:
            row=s.scalar(select(BotOutbox).where(BotOutbox.reference==payload['context_id']));view=json.loads(bot.decrypt(self.config,row.body_ciphertext));view['expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat();row.body_ciphertext=bot.encrypt(self.config,json.dumps(view));s.commit()
        self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code,409)
        payload['selection_id']='wrong';self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code,409)

    def test_quota_owned_selection_device_ticket_and_help(self):
        self.checkout();self.pay();self.process()
        from app.services import session_recovery
        from app.db.models import BotConversation
        with self.factory() as s:session_recovery.seed(s,s.get(BotConversation,uuid.UUID(self.session_id)),uuid.UUID(self.state()['order']['voucher_id']),'STUCK_IDLE')
        self.say('Menu');self.open()
        self.click('menu_quota');self.assertIn('MOCK',self.view['interactive']['body']['text']);self.click('main')
        self.click('menu_expiry');self.assertEqual(self.view['phase'],'EXPIRY');self.click('main')
        self.click('menu_devices');self.assertEqual(self.view['phase'],'DEVICE_LIST')
        logical=choices(self.view)[0]['id'].split('.',2)[2];self.click(logical)
        self.assertEqual(self.view['phase'],'DEVICES');self.assertIn('**:',self.view['interactive']['body']['text']);self.click('request')
        self.assertEqual(self.view['phase'],'UNBIND_CONFIRM');self.click('request_unbind')
        self.assertEqual(self.view['phase'],'SUPPORT');self.assertEqual(self.count(Order),1)
        self.click('report');self.assertIn('Kasus MOCK',self.view['interactive']['body']['text'])

    def test_pending_confirmation_does_not_confirm_changed_package(self):
        self.selected();self.click('buy');payload=self.click_payload('confirm','held')
        with patch('app.services.bot.message',side_effect=RuntimeError('offline crash')):
            with self.assertRaises(RuntimeError):self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload)
        self.say('30HARI_80GB')
        self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code,409)
        self.assertEqual(self.count(Order),0)

    def test_restart_crash_after_business_reuses_one_order(self):
        self.selected();self.click('buy');payload=self.click_payload('confirm','crash-after')
        with patch('app.services.interactive_conversation.build',side_effect=RuntimeError('offline crash')):
            with self.assertRaises(RuntimeError):self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload)
        self.say('30HARI_80GB')
        from app.main import create_app
        from fastapi.testclient import TestClient
        restarted=create_app(self.config);restarted.state.session_factory=self.factory
        with TestClient(restarted) as client:
            self.assertEqual(client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code,200)
        self.assertEqual(self.count(Order),1)
        with self.factory() as s:self.assertEqual(s.scalar(select(Order.package_code)),'14HARI_50GB')

    def test_admin_native_authorization_and_no_customer_routing(self):
        self.assertEqual(self.client.post('/admin/interactive/menu',json={}).status_code,401)
        auth=('isolated-admin','isolated-admin-test-only!')
        r=self.client.post('/admin/interactive/menu',auth=auth,json={});self.assertEqual(r.status_code,200,r.text);admin=r.json()
        rows=[r for s in admin['interactive']['action']['sections'] for r in s['rows']];self.assertEqual(len(rows),9)
        for row in rows:
            r=self.client.post('/admin/interactive/select',auth=auth,json={'context_id':admin['context_id'],'selection_id':row['id']});self.assertEqual(r.status_code,200,r.text);self.assertFalse(r.json()['live_mutation'])
        self.assertEqual(self.client.post('/admin/interactive/select',auth=auth,json={'context_id':admin['context_id'],'selection_id':'reset'}).status_code,403)

    def test_parallel_duplicate_click_one_order_and_conflicting_replay(self):
        self.selected();self.click('buy');payload=self.click_payload('confirm','parallel')
        def send(_):return self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code
        with ThreadPoolExecutor(max_workers=4) as pool:self.assertEqual(list(pool.map(send,range(4))),[200]*4)
        self.assertEqual(self.count(Order),1)
        changed={**payload,'selection_id':'m10.'+payload['context_id']+'.cancel'}
        self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=changed).status_code,409)

    def test_session_expiry_invalid_selection_and_multi_voucher_owned_list(self):
        self.open();payload=self.click_payload('menu_packages');payload['selection_id']='m10.'+payload['context_id']+'.admin_orders'
        self.assertEqual(self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json=payload).status_code,403)
        for _ in range(2):self.checkout();self.pay();self.process()
        self.say('menu');self.open();self.click('menu_quota');self.assertEqual(self.view['phase'],'VOUCHERS')
        row=choices(self.view)[0];r=self.client.post(self.endpoint('/interactive/select'),headers=self.headers_bot(),json={'context_id':self.view['context_id'],'selection_id':row['id'],'message_id':'owned-quota'})
        self.assertEqual(r.status_code,200);self.assertEqual(r.json()['phase'],'QUOTA')
        with self.factory() as s:
            from app.db.models import BotConversation
            actor=s.get(BotConversation,uuid.UUID(self.session_id));actor.created_at=datetime.now(timezone.utc)-timedelta(hours=25);s.commit()
        self.assertEqual(self.client.post(self.endpoint('/interactive/open'),headers=self.headers_bot(),json={}).status_code,401)

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLInteractiveTests(InteractiveTests):
    postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
