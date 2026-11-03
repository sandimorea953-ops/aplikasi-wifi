import copy,hashlib,hmac,json,sqlite3,unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from pydantic import SecretStr
from fastapi.testclient import TestClient
from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.api_co_id_native_webhook import (WebhookInbox,PendingWebhookEnvelope,ParsedMessage,parse_meta_message,
    create_native_webhook,PATH,capture_shape_report,run_webhook_worker)
from app.integrations.whatsapp.api_co_id_native_pilot import NativeStore,NativePilotSender,utc
from app.integrations.whatsapp.native_information import Inbound,PACKAGE_IDS
from app.domain.packages import PACKAGES
import test_native_information_pilot as fixtures

class FixtureEnvelope:
    """INTERNAL API.CO.ID wrapper fixture, never claimed captured/official."""
    fixture_only=True
    def normalize(self,payload,config):
        data=payload['data']
        return parse_meta_message(data['fixture_raw_message'],business_meta_id=data['fixture_business_scope'],
            expected_business_meta_id=config.api_co_id_meta_phone_number_id.get_secret_value(),expected_customer=config.api_co_id_test_recipient.get_secret_value())

class NativeWebhookTests(unittest.TestCase):
    state=fixtures.NativeInformationTests.state
    reset=fixtures.NativeInformationTests.reset
    def setUp(self):
        fixtures.NativeInformationTests.setUp(self)
        self.config=self.config.model_copy(update={'api_co_id_native_webhook_mode':'PILOT',
            'api_co_id_webhook_secret':SecretStr('offline-webhook-signing-only'),'api_co_id_meta_phone_number_id':SecretStr('offline-meta-business')})
        # Model a session armed ten seconds ago; Meta timestamps are epoch
        # seconds, never fabricate future inbound times to pass a fence.
        with self.store.db() as db:db.execute('UPDATE native_sessions SET fence=?',((utc()-timedelta(seconds=10)).isoformat(),))
        self.inbox=WebhookInbox(self.root/'webhook.sqlite',self.config)
        self.envelope=FixtureEnvelope();self.client=TestClient(create_native_webhook(self.config,self.inbox,self.permit,self.envelope))
        self.n=0
    def payload(self,kind='text',text='Halo',selected=None,parent='wamid.outbound'):
        self.n+=1
        message={'id':'wamid.fixture-'+str(self.n),'from':'6280000000000','timestamp':str(int(utc().timestamp())),'type':kind}
        if kind=='text':message['text']={'body':text}
        elif kind=='interactive':
            reply='list_reply' if self.state().get('reply_kind')=='LIST_REPLY' else 'button_reply'
            message.update(context={'id':parent},interactive={'type':reply,reply:{'id':selected,'title':'Never used for routing'}})
        return {'event':'message.received','timestamp':utc().isoformat(),'data':{'channel':'whatsapp','direction':'inbound',
            'customer_phone':'6280000000000','message_id':'crm-different-'+str(self.n),'message_type':kind,
            'fixture_raw_message':message,'fixture_business_scope':'offline-meta-business'}}
    def post(self,payload,signature=True):
        body=json.dumps(payload,ensure_ascii=False).encode()
        header=hmac.new(b'offline-webhook-signing-only',body,hashlib.sha256).hexdigest() if signature else 'invalid'
        return self.client.post(PATH,content=body,headers={'X-Webhook-Signature':header})
    def process(self):
        self.reset();return self.inbox.process_one(self.permit,self.store,self.sender)
    def bind(self):
        count=len(self.sent);alias='wamid.outbound-'+str(count)
        self.inbox.bind_context(self.permit,self.store,'fixture-out-'+str(count),alias,authenticated=True);return alias
    def click(self,action):
        parent=self.bind();state=self.state();selected='ni.'+state['context']+'.'+action
        response=self.post(self.payload('interactive',selected=selected,parent=parent));self.assertEqual(response.status_code,200,response.text)
        self.process()
    def count(self,status=None):
        with self.inbox.db() as db:return db.execute('SELECT count(*) FROM webhook_inbox'+(' WHERE status=?' if status else ''),(status,) if status else ()).fetchone()[0]
    def test_signature_missing_invalid_and_modified_raw_body(self):
        payload=self.payload();self.assertEqual(self.post(payload,False).status_code,403)
        self.assertEqual(self.client.post(PATH,json=payload).status_code,403)
        self.assertEqual(self.client.post(PATH,content=b'{} ',headers={'X-Webhook-Signature':hmac.new(b'offline-webhook-signing-only',b'{}',hashlib.sha256).hexdigest()}).status_code,403)
        self.assertEqual(self.count(),0)
    def test_invalid_signature_flood_does_not_starve_authenticated_bucket(self):
        for _ in range(35):self.post(self.payload(),False)
        self.assertEqual(self.post(self.payload()).status_code,200)
        self.assertEqual(self.count('READY'),1)
    def test_capture_retention_redacts_body_and_preserves_audit(self):
        config=self.config.model_copy(update={'api_co_id_native_webhook_mode':'CAPTURE'})
        client=TestClient(create_native_webhook(config,self.inbox,self.permit))
        raw=json.dumps(self.payload()).encode()
        signature=hmac.new(b'offline-webhook-signing-only',raw,hashlib.sha256).hexdigest()
        self.assertEqual(client.post(PATH,content=raw,headers={'X-Webhook-Signature':signature}).status_code,200)
        with self.inbox.db() as db:
            before=db.execute('SELECT count(*) FROM webhook_audit').fetchone()[0]
        self.assertEqual(self.inbox.expire_captures(at=utc()+timedelta(hours=25)),1)
        with self.inbox.db() as db:
            row=db.execute('SELECT body,status FROM webhook_inbox').fetchone()
            self.assertEqual(row['status'],'EXPIRED_CAPTURE')
            self.assertEqual(self.inbox.cipher.decrypt(row['body']),b'{"expired":true}')
            self.assertEqual(db.execute('SELECT count(*) FROM webhook_audit').fetchone()[0],before+1)
        self.assertEqual(len(self.sent),0)
    def test_valid_signature_fast_durable_ack_before_bot_or_http(self):
        result=self.post(self.payload());self.assertEqual(result.status_code,200);self.assertEqual(result.json()['status'],'READY')
        self.assertEqual(self.sent,[]);self.assertEqual(self.count('READY'),1)
        self.process();self.assertEqual(len(self.sent),1);self.assertEqual(self.count('DONE'),1)
    def test_meta_message_id_not_context_or_outer_crm_id(self):
        self.post(self.payload());self.process();parent=self.bind();state=self.state()
        payload=self.payload('interactive',selected='ni.'+state['context']+'.menu_packages',parent=parent)
        parsed=self.envelope.normalize(payload,self.config)
        self.assertEqual(parsed.event.id,payload['data']['fixture_raw_message']['id']);self.assertNotEqual(parsed.event.id,parent)
        self.assertNotEqual(parsed.event.id,payload['data']['message_id'])
        root=Path(__file__).parent/'fixtures/native_webhook'
        for name,kind in [('meta_text','TEXT'),('meta_list','LIST_REPLY'),('meta_button','BUTTON_REPLY')]:
            fixture=json.loads((root/(name+'.json')).read_text(encoding='utf-8'))
            self.assertIn('NOT_CAPTURED',fixture['evidence']);message=fixture['message'];message['timestamp']=str(int(utc().timestamp()))
            parsed=parse_meta_message(message,business_meta_id='offline-meta-business',expected_business_meta_id='offline-meta-business',expected_customer='6280000000000')
            self.assertEqual(parsed.event.kind,kind)
    def test_list_button_navigation_and_information_only_purchase_denial(self):
        self.post(self.payload());self.process();self.click('menu_packages');self.click(PACKAGE_IDS['14HARI_50GB'])
        self.assertIn('Rp65.000',self.sent[-1]['interactive']['body']['text']);self.assertEqual(len(self.sent[-1]['interactive']['action']['buttons']),3)
        self.click('buy');self.assertIn('Pembelian dinonaktifkan',self.sent[-1]['interactive']['body']['text'])
        self.click('menu');self.assertEqual(len(self.sent),5)
    def test_legacy_text_paket_two_is_still_50gb(self):
        for text in ('Halo','Paket','2'):self.post(self.payload(text=text));self.process()
        self.assertIn('14HARI_50GB',self.sent[-1]['interactive']['body']['text'])
    def test_mac_unbind_is_informational_no_reset_or_ticket(self):
        self.post(self.payload());self.process();self.click('menu_devices')
        self.assertIn('Offline bukan Unbound',self.sent[-1]['interactive']['body']['text'])
        self.click('unbind_info');self.assertIn('tidak membuat tiket',self.sent[-1]['interactive']['body']['text'])
    def test_duplicate_retry_and_notification_timestamp_variation(self):
        payload=self.payload();self.assertEqual(self.post(payload).status_code,200)
        self.assertTrue(self.post(payload).json()['duplicate']);payload['timestamp']=utc().isoformat()
        self.assertTrue(self.post(payload).json()['duplicate']);self.assertEqual(self.count(),1)
        self.process();self.process();self.assertEqual(len(self.sent),1)
    def test_conflicting_duplicate_id_rejected(self):
        payload=self.payload();self.post(payload)
        payload['data']['fixture_raw_message']['text']['body']='Paket'
        self.assertEqual(self.post(payload).status_code,409);self.assertEqual(self.count(),1)
    def test_receipt_events_not_customer_commands(self):
        for event in ('message.sent','message.delivered','message.read','message.failed'):
            payload=self.payload();payload['event']=event
            self.assertEqual(self.post(payload).json()['status'],'IGNORED')
        self.assertEqual(self.count(),0);self.assertEqual(self.sent,[])
    def test_unknown_type_malformed_json_and_body_limit(self):
        self.assertEqual(self.post(self.payload('image')).status_code,422)
        self.assertEqual(self.post({'event':'unknown'}).status_code,422)
        self.assertEqual(self.client.post(PATH,content=b'x'*65537).status_code,413)
        body=b'not-json';signature=hmac.new(b'offline-webhook-signing-only',body,hashlib.sha256).hexdigest()
        self.assertEqual(self.client.post(PATH,content=body,headers={'X-Webhook-Signature':signature}).status_code,422)
    def test_cross_customer_and_business_scope_denied(self):
        payload=self.payload();payload['data']['customer_phone']='6280000000002'
        self.assertEqual(self.post(payload).json()['status'],'IGNORED');self.assertEqual(self.count(),0)
        payload=self.payload();payload['data']['fixture_raw_message']['from']='6280000000002'
        self.assertEqual(self.post(payload).status_code,422)
        payload=self.payload();payload['data']['fixture_business_scope']='other-business'
        self.assertEqual(self.post(payload).status_code,422)
    def test_forged_stale_and_unverified_reply_context(self):
        self.post(self.payload());self.process();parent=self.bind();old=self.state()
        payload=self.payload('interactive',selected='ni.'+old['context']+'.admin_reset',parent=parent);self.post(payload);self.process()
        self.assertEqual(len(self.sent),1)
        self.click('menu_packages')
        payload=self.payload('interactive',selected='ni.'+old['context']+'.menu_packages',parent=parent);self.post(payload);self.process()
        self.assertEqual(len(self.sent),2)
        state=self.state();self.post(self.payload('interactive',selected='ni.'+state['context']+'.'+PACKAGE_IDS['14HARI_50GB'],parent='unissued-context'));self.process()
        self.assertEqual(len(self.sent),2)
    def test_quarantine_capture_and_schema_only_report(self):
        config=self.config.model_copy(update={'api_co_id_native_webhook_mode':'CAPTURE'})
        self.client=TestClient(create_native_webhook(config,self.inbox,self.permit))
        payload=self.payload();payload['data']['raw']={'interactive':{'list_reply':{'id':'private-selection-not-for-report'}}}
        result=self.post(payload);self.assertEqual(result.json()['status'],'QUARANTINED');self.assertFalse(result.json()['processing_enabled'])
        self.assertTrue(self.post(payload).json()['duplicate']);self.assertFalse(self.process());self.assertEqual(self.sent,[])
        report=capture_shape_report(self.root/'webhook.sqlite',config);self.assertIn('data.raw.interactive.list_reply.id',report['known_field_paths'])
        self.assertNotIn('private-selection-not-for-report',json.dumps(report));self.assertNotIn(b'private-selection-not-for-report',(self.root/'webhook.sqlite').read_bytes())
    def test_pending_production_contract_and_standby_deny(self):
        client=TestClient(create_native_webhook());self.assertEqual(client.post(PATH).status_code,503)
        config=self.config.model_copy(update={'environment':'development'})
        client=TestClient(create_native_webhook(config,self.inbox,self.permit,self.envelope));self.assertEqual(client.post(PATH).status_code,503)
        client=TestClient(create_native_webhook(self.config,self.inbox,self.permit,PendingWebhookEnvelope()));self.assertEqual(client.post(PATH).status_code,503)
        missing=self.config.model_copy(update={'api_co_id_meta_phone_number_id':None})
        client=TestClient(create_native_webhook(missing,self.inbox,self.permit,self.envelope));self.assertEqual(client.post(PATH).status_code,503)
        for path in ('/docs','/admin','/orders','/health','/openapi.json'):self.assertEqual(client.get(path).status_code,404)
    def test_database_failure_returns_503_no_ack_or_send(self):
        with patch.object(self.inbox,'enqueue',side_effect=sqlite3.OperationalError('fixture only')):
            self.assertEqual(self.post(self.payload()).status_code,503)
        self.assertEqual(self.count(),0);self.assertEqual(self.sent,[])
        self.assertEqual(self.post(self.payload()).status_code,200)
    def test_queue_restart_preserves_and_does_not_resend_outbound(self):
        self.post(self.payload());self.inbox=WebhookInbox(self.root/'webhook.sqlite',self.config)
        original=self.inbox.audit
        def interrupted(db,permit,action,identifier=None):
            if action=='DONE':raise OSError('fixture crash after acceptance')
            return original(db,permit,action,identifier)
        with patch.object(self.inbox,'audit',side_effect=interrupted):
            with self.assertRaises(OSError):self.process()
        self.assertEqual(len(self.sent),1);self.assertEqual(self.count('CLAIMED'),1)
        self.inbox=WebhookInbox(self.root/'webhook.sqlite',self.config)
        self.assertTrue(self.process());self.assertFalse(self.process());self.assertEqual(len(self.sent),1)
    def test_concurrent_webhook_retries_one_queue_record_one_send(self):
        payload=self.payload()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.post(payload).status_code,range(4)))
        self.assertEqual(results,[200]*4);self.assertEqual(self.count(),1);self.process();self.assertEqual(len(self.sent),1)
    def test_shared_journal_prevents_second_response_to_same_canonical_text(self):
        payload=self.payload();parsed=self.envelope.normalize(payload,self.config)
        ticket=self.store.ingest(self.permit,parsed.event);self.sender.send_claim(ticket)
        self.post(payload);self.process();self.assertEqual(len(self.sent),1)
    def test_capture_quota_rate_limit_and_expired_permit(self):
        c=self.config.model_copy(update={'api_co_id_native_webhook_mode':'CAPTURE'})
        self.client=TestClient(create_native_webhook(c,self.inbox,self.permit))
        for _ in range(10):self.assertEqual(self.post(self.payload()).status_code,200)
        self.assertEqual(self.post(self.payload()).status_code,429)
        for _ in range(19):self.post(self.payload())
        self.assertEqual(self.post(self.payload()).status_code,429)
        expired=self.permit.model_copy(update={'expires_at':utc()-timedelta(seconds=1)})
        self.client=TestClient(create_native_webhook(c,self.inbox,expired));self.assertEqual(self.post(self.payload()).status_code,503)
    def test_history_denied_and_session_expiry_stops_click(self):
        payload=self.payload();payload['data']['fixture_raw_message']['timestamp']=str(int((utc()-timedelta(hours=1)).timestamp()))
        self.assertEqual(self.post(payload).status_code,422)
        self.post(self.payload());self.process();parent=self.bind();state=self.state()
        with self.store.db() as db:
            state['expires_at']=(utc()-timedelta(seconds=1)).isoformat();db.execute('UPDATE native_sessions SET state=?',(self.store.pack(state),))
        self.post(self.payload('interactive',selected='ni.'+state['context']+'.menu_packages',parent=parent));self.process();self.assertEqual(len(self.sent),1)
    def test_timeout_restart_keeps_claim_held_no_second_http(self):
        self.post(self.payload());self.timeout=True
        with self.assertRaises(ProviderProblem):self.process()
        self.inbox=WebhookInbox(self.root/'webhook.sqlite',self.config)
        with self.assertRaisesRegex(ProviderProblem,'RECONCILIATION'):self.process()
        self.assertEqual(len(self.sent),1);self.assertEqual(self.store.usage(self.permit)[0],1)
    def test_worker_eight_budget_stops_with_backlog_preserved(self):
        for _ in range(12):self.assertEqual(self.post(self.payload()).status_code,200)
        ticks=[0.0];ready=[];original=self.inbox.process_one
        def process(*args):self.reset();return original(*args)
        def sleep(delta):ticks[0]+=delta
        with patch.object(self.inbox,'process_one',side_effect=process):
            run_webhook_worker(self.config,self.permit,self.inbox,self.store,self.sender,self.envelope,
                sleep=sleep,clock=lambda:ticks[0],on_ready=ready.append)
        self.assertEqual(len(self.sent),8);self.assertEqual(self.count('READY'),4);self.assertEqual(ready[0]['remaining_budget'],8)
        self.assertTrue(self.store.usage(self.permit)[1])
    def test_all_eight_packages_through_authenticated_webhook(self):
        for p in PACKAGES:
            with self.subTest(package=p.code):
                self.store=NativeStore(self.root/(p.code+'.native.sqlite'),self.config);self.store.arm(self.permit)
                with self.store.db() as db:db.execute('UPDATE native_sessions SET fence=?',((utc()-timedelta(seconds=10)).isoformat(),))
                self.inbox=WebhookInbox(self.root/(p.code+'.inbox.sqlite'),self.config);self.sent=[]
                self.sender=NativePilotSender(self.config,self.permit,self.store,self.contract,transport=self.transport)
                client=TestClient(create_native_webhook(self.config,self.inbox,self.permit,self.envelope));self.addCleanup(client.close);self.client=client
                self.post(self.payload());self.process();self.click('menu_packages');self.click(PACKAGE_IDS[p.code])
                body=self.sent[-1]['interactive']['body']['text'];self.assertIn(f'{p.price_idr:,}'.replace(',','.'),body);self.assertIn(str(p.max_devices)+' perangkat',body)
    def test_audit_failure_rolls_back_webhook_ack(self):
        with patch.object(self.inbox,'audit',side_effect=OSError('fixture persistence failure')):
            self.assertEqual(self.post(self.payload()).status_code,503)
        self.assertEqual(self.count(),0);self.assertEqual(self.sent,[])
