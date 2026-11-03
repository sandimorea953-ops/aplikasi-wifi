"""Official-shaped pilot contracts; synthetic identities, fake token and zero sockets."""
import hashlib,hmac,json,os,secrets,unittest,uuid
from pathlib import Path
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select,func,text,inspect
from alembic.config import Config
from alembic import command
import httpx
import test_orders
from app.core.config import Settings
from app.api.meta_pilot import create_ingress,PATH,readiness
from app.integrations.whatsapp.pilot import MetaPilotAdapter,PilotBlocked,authorize,decrypt,scope
from app.integrations.whatsapp.cloud import CloudProblem
from app.integrations.whatsapp.pilot_store import PilotEvent,PilotContact,PilotOutbox,PilotBudget
from app.services.meta_pilot import prepare,send_one
from app.db.models import Order,Payment,MockHotspotVoucher

def config():
    return Settings(_env_file=None,environment='test',meta_provider_mode='PILOT',meta_pilot_enabled=True,
        meta_sender_kind='META_TEST_NUMBER',meta_eligibility_status='VERIFIED_INDEPENDENT',
        meta_eligibility_reference='unit-evidence-only',meta_pilot_approval_reference='unit-approval-only',meta_pilot_consent_reference='unit-consent-only',
        meta_app_id='111111111',meta_waba_id='222222222',meta_phone_number_id='333333333',meta_graph_api_version='v99.0',
        meta_test_recipient_allowlist=['15555550123'],meta_access_token='unit-test-not-a-vendor-token-'+secrets.token_urlsafe(32),
        meta_app_secret=secrets.token_urlsafe(32),meta_verify_token=secrets.token_urlsafe(32),meta_pilot_encryption_key=Fernet.generate_key().decode(),
        meta_pilot_identity_key=secrets.token_urlsafe(32),meta_pilot_expires_at=(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat(),
        meta_pilot_database_url='postgresql+psycopg://unused@127.0.0.1/test_meta_pilot')

class PilotContractTests(unittest.TestCase):
    def test_default_deny_and_no_test_socket(self):
        with patch('httpx.HTTPTransport',side_effect=AssertionError('Socket construction forbidden')) as sockets:
            with self.assertRaises(PilotBlocked):MetaPilotAdapter(Settings(_env_file=None))
            with self.assertRaises(PilotBlocked):MetaPilotAdapter(config())
            with self.assertRaises(PilotBlocked):MetaPilotAdapter(config().model_copy(update={'environment':'development'}),httpx.MockTransport(lambda r:httpx.Response(200)))
            for fields in [dict(meta_pilot_enabled=False),dict(meta_eligibility_status='UNVERIFIED'),dict(meta_eligibility_status='INELIGIBLE'),dict(meta_sender_kind='UNVERIFIED'),dict(meta_pilot_approval_reference=None),dict(meta_access_token=None),dict(meta_test_recipient_allowlist=['15555550123','15555550124']),dict(meta_pilot_expires_at='2020-01-01T00:00:00+00:00'),dict(meta_pilot_database_url=None),dict(meta_graph_api_version=None)]:
                with self.assertRaises(PilotBlocked):MetaPilotAdapter(config().model_copy(update=fields),httpx.MockTransport(lambda r:httpx.Response(200)))
            sockets.assert_not_called()
    def test_official_request_shape_scope_and_no_secret_response(self):
        c=config();seen=[]
        def handler(r):seen.append(r);return httpx.Response(200,json={'messages':[{'id':'wamid.unit-response'}]})
        adapter=MetaPilotAdapter(c,httpx.MockTransport(handler))
        self.assertEqual(adapter.send(c.meta_test_recipient_allowlist[0],'Halo',[('MENU','Menu')]),'wamid.unit-response')
        self.assertEqual(seen[0].url.host,'graph.facebook.com');self.assertEqual(seen[0].url.path,'/v99.0/333333333/messages')
        self.assertFalse(seen[0].url.query);self.assertEqual(json.loads(seen[0].content)['type'],'interactive')
        with self.assertRaises(PilotBlocked):adapter.send('15555550999','denied')
        with self.assertRaises(PilotBlocked):adapter.send_template('unapproved template')
        self.assertEqual(len(seen),1)
    def test_timeout_network_auth_rate_and_schema_are_sanitized(self):
        for code,kind in [(401,'AUTHORIZATION_FAILED'),(403,'AUTHORIZATION_FAILED'),(429,'RATE_LIMITED'),(500,'AMBIGUOUS'),(400,'MESSAGE_REJECTED'),(200,'AMBIGUOUS')]:
            calls=[];adapter=MetaPilotAdapter(config(),httpx.MockTransport(lambda r:(calls.append(1) or httpx.Response(code,json={'private':'not-logged'},headers={'Retry-After':'12'}))))
            with self.assertRaisesRegex(CloudProblem,kind) as error:adapter.send('15555550123','Halo')
            self.assertNotIn('not-logged',str(error.exception));self.assertEqual(len(calls),1)
        for error in [httpx.ReadTimeout('private token'),httpx.ConnectError('private URL')]:
            adapter=MetaPilotAdapter(config(),httpx.MockTransport(lambda r:(_ for _ in ()).throw(error)))
            with self.assertRaisesRegex(CloudProblem,'AMBIGUOUS'):adapter.send('15555550123','Halo')
        expired=MetaPilotAdapter(config(),httpx.MockTransport(lambda r:httpx.Response(400,json={'error':{'type':'OAuthException','code':190,'message':'private expired token'}})))
        with self.assertRaisesRegex(CloudProblem,'MESSAGE_REJECTED') as error:expired.send('15555550123','Halo')
        self.assertNotIn('private',str(error.exception)) # generic terminal4xx, never refresh/retry

class PilotFlowTests(unittest.TestCase):
    postgres_url=None
    def setUp(self):
        fixture=test_orders.OrderTests('test_create_snapshot_and_get');fixture.postgres_url=self.postgres_url;self.addCleanup(fixture.doCleanups);fixture.setUp()
        self.engine=fixture.engine;self.factory=fixture.factory;self.config=config();self.client=TestClient(create_ingress(self.config,self.factory));self.requests=[]
        self.migration=Config(str(Path(__file__).resolve().parents[1]/'meta_alembic.ini'))
        with self.engine.begin() as c:self.migration.attributes['connection']=c;command.upgrade(self.migration,'head')
        def handler(r):self.requests.append(json.loads(r.content));return httpx.Response(200,json={'messages':[{'id':'wamid.unit-'+uuid.uuid4().hex}]})
        self.adapter=MetaPilotAdapter(self.config,httpx.MockTransport(handler))
    def payload(self,body='halo',identifier=None,kind='text'):
        msg={'id':identifier or 'wamid.in-'+uuid.uuid4().hex,'from':'15555550123','timestamp':str(int(datetime.now(timezone.utc).timestamp())),'type':kind}
        if kind=='text':msg['text']={'body':body}
        elif kind=='interactive':msg['interactive']={'type':'button_reply','button_reply':{'id':body,'title':'test label'}}
        return {'object':'whatsapp_business_account','entry':[{'id':'222222222','changes':[{'field':'messages','value':{'messaging_product':'whatsapp','metadata':{'phone_number_id':'333333333'},'messages':[msg]}}]}]}
    def post(self,payload,bad=False):
        body=json.dumps(payload).encode();signature='sha256='+hmac.new(self.config.meta_app_secret.get_secret_value().encode(),body,hashlib.sha256).hexdigest()
        return self.client.post(PATH,content=body,headers={'X-Hub-Signature-256':'bad' if bad else signature})
    def rows(self,model):
        with self.factory() as s:return s.scalars(select(model)).all()
    def tick(self):prepare(self.factory,self.config);return send_one(self.factory,self.config,self.adapter)
    def unlock(self):
        with self.factory.begin() as s:
            for b in s.scalars(select(PilotBudget)):b.next_send_at=datetime.now(timezone.utc)-timedelta(seconds=1)
            for j in s.scalars(select(PilotOutbox)):j.retry_at=datetime.now(timezone.utc)-timedelta(seconds=1)
    def test_verification_and_ingress_exposes_no_other_app(self):
        query={'hub.mode':'subscribe','hub.challenge':'1234','hub.verify_token':self.config.meta_verify_token.get_secret_value()}
        self.assertEqual(self.client.get(PATH,params=query).text,'1234')
        query['hub.verify_token']='wrong';self.assertEqual(self.client.get(PATH,params=query).status_code,403)
        for p in ['/docs','/openapi.json','/health','/admin','/orders','/bot/inventory']:self.assertEqual(self.client.get(p).status_code,404)
        self.assertEqual(self.client.delete(PATH).status_code,405)
        self.assertEqual(self.client.post(PATH,content=b'x'*65537).status_code,413)
    def test_invalid_signature_cross_scope_and_restricted_sender(self):
        p=self.payload();self.assertEqual(self.post(p,bad=True).status_code,403)
        for mutate in [lambda p:p['entry'][0].update(id='999999999'),lambda p:p['entry'][0]['changes'][0]['value']['metadata'].update(phone_number_id='999999999'),lambda p:p['entry'][0]['changes'][0]['value']['messages'][0].update(**{'from':'15555550999'})]:
            p=self.payload();mutate(p);self.assertEqual(self.post(p).status_code,403)
        self.assertEqual(len(self.rows(PilotEvent)),0);self.assertEqual(len(self.requests),0)
    def test_durable_dedup_shared_catalogue_no_mock_customer_or_finance(self):
        p=self.payload('paket');self.assertEqual(self.post(p).status_code,200)
        self.client=TestClient(create_ingress(self.config,self.factory)) # fresh application, same durable namespace
        self.assertEqual(self.post(p).status_code,200)
        # Fast acknowledgement did not send anything; durable worker does it later.
        self.assertEqual(len(self.requests),0);self.assertTrue(self.tick());self.assertFalse(self.tick())
        self.assertEqual(len(self.rows(PilotEvent)),1);self.assertEqual(len(self.rows(PilotOutbox)),1)
        with self.factory() as s:
            job=s.scalar(select(PilotOutbox));body=decrypt(self.config,job.body_ciphertext)
            self.assertIn('Rp100,000',body);self.assertIn('140GB',body);self.assertIn('Khusus simulasi',body)
            for model in [Order,Payment,MockHotspotVoucher]:self.assertEqual(s.scalar(select(func.count()).select_from(model)),0)
        changed=self.payload('different',p['entry'][0]['changes'][0]['value']['messages'][0]['id']);self.assertEqual(self.post(changed).status_code,409)
    def test_interactive_dedup_unknown_type_and_purchase_disabled(self):
        p=self.payload('PACKAGES',kind='interactive');self.assertEqual(self.post(p).status_code,200);self.assertEqual(self.post(p).status_code,200);self.tick()
        self.unlock();self.assertEqual(self.post(self.payload('konfirmasi')).status_code,200);self.tick()
        self.unlock();self.assertEqual(self.post(self.payload(kind='image')).status_code,200);self.tick()
        with self.factory() as s:
            bodies=[decrypt(self.config,j.body_ciphertext) for j in s.scalars(select(PilotOutbox))]
            self.assertTrue(any('Tidak ada pesanan' in b for b in bodies));self.assertTrue(any('Pesan belum dikenali' in b for b in bodies));self.assertEqual(s.scalar(select(func.count()).select_from(Order)),0)
    def test_status_receipts_monotonic_and_wrong_recipient_denied(self):
        self.post(self.payload());self.tick();job=self.rows(PilotOutbox)[0];provider=decrypt(self.config,job.provider_ciphertext)
        # A provider retry repeats the original receipt timestamp. Generating a
        # fresh wall-clock timestamp for the second READ made this fixture
        # intermittently conflict with the intentional strict replay check.
        receipt_time=str(int(datetime.now(timezone.utc).timestamp()))
        for status in ['read','delivered','sent','failed','read']:
            p=self.payload();v=p['entry'][0]['changes'][0]['value'];v.pop('messages');v['statuses']=[{'id':provider,'recipient_id':'15555550123','status':status,'timestamp':receipt_time}]
            self.assertEqual(self.post(p).status_code,200);prepare(self.factory,self.config)
        self.assertEqual(self.rows(PilotOutbox)[0].status,'READ');self.assertEqual(len(self.requests),1)
        v['statuses'][0]['recipient_id']='15555550999'
        self.assertEqual(self.post(p).status_code,403)
    def test_timeout_and_restart_never_duplicate_an_ambiguous_send(self):
        self.post(self.payload());prepare(self.factory,self.config)
        self.adapter=MetaPilotAdapter(self.config,httpx.MockTransport(lambda r:(_ for _ in ()).throw(httpx.ReadTimeout('private'))))
        self.assertTrue(send_one(self.factory,self.config,self.adapter));self.assertEqual(self.rows(PilotOutbox)[0].status,'UNKNOWN')
        prepare(self.factory,self.config);self.unlock();self.assertFalse(send_one(self.factory,self.config,self.adapter))
        with self.factory.begin() as s:s.get(PilotOutbox,self.rows(PilotOutbox)[0].id).status='SENDING'
        self.assertFalse(send_one(self.factory,self.config,self.adapter))
    def test_rate_limit_persistent_cooldown_and_optout(self):
        self.post(self.payload());prepare(self.factory,self.config)
        adapter=MetaPilotAdapter(self.config,httpx.MockTransport(lambda r:httpx.Response(429,headers={'Retry-After':'120'})))
        self.assertTrue(send_one(self.factory,self.config,adapter));self.assertEqual(self.rows(PilotOutbox)[0].status,'RETRY_PENDING')
        self.assertFalse(send_one(self.factory,self.config,adapter));self.post(self.payload('STOP'));self.unlock()
        prepare(self.factory,self.config);self.assertFalse(send_one(self.factory,self.config,adapter));self.assertTrue(self.rows(PilotContact)[0].opted_out)
        self.post(self.payload('mulai'));prepare(self.factory,self.config);self.assertEqual(len(self.rows(PilotOutbox)),1)
    def test_auth_failure_no_automatic_retry_and_expiry(self):
        self.post(self.payload());prepare(self.factory,self.config)
        adapter=MetaPilotAdapter(self.config,httpx.MockTransport(lambda r:httpx.Response(401)))
        self.assertTrue(send_one(self.factory,self.config,adapter));self.assertEqual(self.rows(PilotOutbox)[0].status,'FAILED');self.unlock();self.assertFalse(send_one(self.factory,self.config,adapter))
        expired=self.config.model_copy(update={'meta_pilot_expires_at':'2020-01-01T00:00:00+00:00'})
        with self.assertRaises(PilotBlocked):send_one(self.factory,expired,adapter)
    def test_database_failure_no_acknowledgement_and_no_send(self):
        from sqlalchemy.exc import OperationalError
        with patch('app.api.meta_pilot.ingest',side_effect=OperationalError('private',{},Exception('private'))):
            response=self.post(self.payload());self.assertEqual(response.status_code,503);self.assertNotIn('private',response.text)
        self.assertEqual(len(self.requests),0)
    def test_commit_failure_rolls_back_ingress(self):
        from sqlalchemy.exc import OperationalError
        with patch('sqlalchemy.orm.Session.commit',side_effect=OperationalError('private',{},Exception('private'))):
            self.assertEqual(self.post(self.payload()).status_code,503)
        self.assertEqual(self.rows(PilotEvent),[]);self.assertEqual(self.rows(PilotContact),[]);self.assertEqual(self.requests,[])
    def test_lost_send_persistence_leaves_nonreplayable_sending(self):
        from sqlalchemy.exc import OperationalError
        self.post(self.payload());prepare(self.factory,self.config)
        original=self.factory.begin;calls=[]
        def begin():
            calls.append(1)
            if len(calls)==2:raise OperationalError('private',{},Exception('private'))
            return original()
        with patch.object(self.factory,'begin',side_effect=begin):
            with self.assertRaises(OperationalError):send_one(self.factory,self.config,self.adapter)
        self.assertEqual(self.rows(PilotOutbox)[0].status,'SENDING');self.assertEqual(len(self.requests),1)
        self.unlock();self.assertFalse(send_one(self.factory,self.config,self.adapter));self.assertEqual(len(self.requests),1)
    def test_persistent_bounded_budget(self):
        for _ in range(7):self.post(self.payload())
        prepare(self.factory,self.config)
        for _ in range(7):self.unlock();send_one(self.factory,self.config,self.adapter)
        self.assertEqual(len(self.requests),5)
        self.assertEqual(self.rows(PilotBudget)[0].attempts,5)
    def test_disabled_scope_never_processes_any_inbound_or_constructs_socket(self):
        blocked=self.config.model_copy(update={'meta_pilot_enabled':False})
        client=TestClient(create_ingress(blocked,self.factory))
        with patch('httpx.HTTPTransport',side_effect=AssertionError('socket forbidden')) as socket:
            self.assertEqual(client.post(PATH,content=b'{}').status_code,503)
            with self.assertRaises(PilotBlocked):MetaPilotAdapter(blocked)
            socket.assert_not_called()
        self.assertEqual(self.rows(PilotEvent),[])
    def test_isolated_migration_readiness_main_revision_unchanged(self):
        readiness(self.factory,self.config)
        with self.engine.begin() as c:
            self.assertEqual(c.execute(text('SELECT version_num FROM alembic_version')).scalar_one(),'0014')
            self.migration.attributes['connection']=c;command.downgrade(self.migration,'base');command.upgrade(self.migration,'head')
            self.assertEqual(len(inspect(c).get_foreign_keys('meta_pilot_outbox')),2)
    def test_expired_window_and_encrypted_storage(self):
        p=self.payload();p['entry'][0]['changes'][0]['value']['messages'][0]['timestamp']=str(int((datetime.now(timezone.utc)-timedelta(days=2)).timestamp()))
        self.post(p);prepare(self.factory,self.config);self.assertFalse(send_one(self.factory,self.config,self.adapter));self.assertEqual(self.rows(PilotOutbox)[0].status,'CANCELLED')
        for row in self.rows(PilotEvent):self.assertNotIn('15555550123',row.payload_ciphertext)

class PostgreSQLPilotTests(PilotFlowTests):
    @classmethod
    def setUpClass(cls):
        cls.postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
        if not cls.postgres_url:raise unittest.SkipTest('PostgreSQL not configured')
    def test_concurrent_inbound_and_worker_claim_only_one_reply(self):
        p=self.payload(identifier='wamid.concurrent')
        with ThreadPoolExecutor(max_workers=4) as pool:codes=list(pool.map(lambda _:self.post(p).status_code,range(4)))
        self.assertEqual(codes,[200]*4);prepare(self.factory,self.config)
        with ThreadPoolExecutor(max_workers=4) as pool:sent=list(pool.map(lambda _:send_one(self.factory,self.config,self.adapter),range(4)))
        self.assertEqual(sent.count(True),1);self.assertEqual(len(self.requests),1);self.assertEqual(len(self.rows(PilotOutbox)),1)
    def test_two_jobs_share_atomic_rate_pause(self):
        self.post(self.payload());self.post(self.payload());prepare(self.factory,self.config)
        with ThreadPoolExecutor(max_workers=2) as pool:sent=list(pool.map(lambda _:send_one(self.factory,self.config,self.adapter),range(2)))
        self.assertEqual(sent.count(True),1);self.assertEqual(len(self.requests),1)
        self.unlock();self.assertTrue(send_one(self.factory,self.config,self.adapter));self.assertEqual(len(self.requests),2)
