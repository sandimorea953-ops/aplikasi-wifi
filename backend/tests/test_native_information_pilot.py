import hashlib,hmac,json,tempfile,unittest,uuid
from datetime import datetime,timedelta,timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import httpx
from cryptography.fernet import Fernet
from pydantic import ValidationError
from app.core.config import Settings
from app.domain.packages import PACKAGES
from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.native_information import Inbound,compose,PACKAGE_IDS,SCOPE
from app.integrations.whatsapp.api_co_id_native_pilot import (NativePermit,NativeStore,NativePilotSender,NativeReader,
    PendingProviderContract,contract_gate,load_permit,run_native_worker,webhook_event,route_webhook,utc)

class FixtureContract(PendingProviderContract):
    """Test-only INTERNAL normalized fixtures, never claim these are vendor JSON."""
    fixture_only=True
    def native(self,raw,source,config):
        fixture=raw['fixture_normalized']
        return Inbound.model_validate({**fixture,'at':datetime.fromisoformat(fixture['at'])})

class NativeInformationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.config=Settings(_env_file=None,environment='test',api_co_id_api_key='offline-fixture-only',
            api_co_id_sender_e164='6280000000001',api_co_id_test_recipient='6280000000000',api_co_id_phone_number_id='offline-business',
            api_co_id_queue_key=Fernet.generate_key().decode(),api_co_id_approval_reference='offline-new-native-approval',api_co_id_consent_reference='offline-owner-consent')
        self.permit=NativePermit(id=uuid.uuid4(),scope=SCOPE,starts_at=utc()-timedelta(seconds=1),expires_at=utc()+timedelta(minutes=19),
            max_outbound=8,sender='6280000000001',recipient='6280000000000',phone_id='offline-business',
            approval_reference='offline-new-native-approval',consent_reference='offline-owner-consent')
        self.store=NativeStore(self.root/'native.sqlite',self.config);self.store.arm(self.permit)
        with self.store.db() as db:db.execute('UPDATE native_sessions SET fence=?',((utc()-timedelta(seconds=10)).isoformat(),))
        self.sent=[];self.status=200;self.timeout=False;self.contract=FixtureContract();self.seq=0
        def handler(request):
            self.assertEqual(request.url.host,'chat.api.co.id');self.assertEqual(request.method,'POST')
            self.assertEqual(request.url.path,'/api/v1/public/messages/send')
            self.assertEqual(request.headers['Authorization'],'Bearer offline-fixture-only')
            with self.store.db() as db:db.execute('BEGIN IMMEDIATE')  # no transaction held over HTTP
            self.sent.append(json.loads(request.content))
            if self.timeout:raise httpx.ReadTimeout('private response must not leak')
            return httpx.Response(self.status,json={'success':True,'data':{'message_id':'fixture-out-'+str(len(self.sent))}})
        self.transport=httpx.MockTransport(handler)
        self.sender=NativePilotSender(self.config,self.permit,self.store,self.contract,transport=self.transport)
    def state(self):
        with self.store.db() as db:return self.store.unpack(db.execute('SELECT state FROM native_sessions').fetchone()[0])
    def reset(self):
        with self.store.db() as db:db.execute('UPDATE native_sessions SET last_at=0')
    def event(self,text='Halo',*,selected=None,kind=None,identifier=None,at=None):
        self.seq+=1
        return Inbound(id=identifier or str(self.seq),at=at or utc(),kind=kind or ('BUTTON_REPLY' if selected else 'TEXT'),text=None if selected else text,selected_id=selected)
    def send(self,event):
        self.reset();ticket=self.store.ingest(self.permit,event)
        if ticket:self.sender.send_claim(ticket)
        return ticket
    def click(self,action):
        state=self.state();return self.send(self.event(selected='ni.'+state['context']+'.'+action,kind=state['reply_kind']))
    def test_native_journey_eight_rows_quick_reply_legacy_and_no_purchase(self):
        with patch('app.services.voucher_purchase.confirm',side_effect=AssertionError('transaction forbidden')):
            self.send(self.event());self.assertEqual(len(self.sent[-1]['interactive']['action']['sections'][0]['rows']),8)
            self.click('menu_packages');rows=self.sent[-1]['interactive']['action']['sections'][0]['rows']
            self.assertEqual(len(rows),8);self.assertIn('2 GB',rows[0]['title']);self.assertIn('3 perangkat',rows[-1]['description'])
            self.click(PACKAGE_IDS['14HARI_50GB']);wire=self.sent[-1]['interactive']
            self.assertIn('Rp65.000',wire['body']['text']);self.assertIn('1 perangkat',wire['body']['text']);self.assertEqual(len(wire['action']['buttons']),3)
            self.click('back');self.send(self.event('2'));self.assertIn('14HARI_50GB',self.sent[-1]['interactive']['body']['text'])
            self.click('buy');self.assertIn('Pembelian dinonaktifkan',self.sent[-1]['interactive']['body']['text'])
            self.click('menu');self.assertEqual(self.store.usage(self.permit)[0],7)
            self.assertIsNone(self.send(self.event('2')));self.assertEqual(self.store.usage(self.permit)[0],7)
    def test_all_eight_package_snapshots(self):
        for p in PACKAGES:
            _,state=compose(self.event('Paket'),{})
            wire,_=compose(self.event(selected='ni.'+state['context']+'.'+PACKAGE_IDS[p.code],kind='LIST_REPLY'),state)
            self.assertIn(f'{p.price_idr:,}'.replace(',','.'),wire['body']['text']);self.assertIn(str(p.max_devices)+' perangkat',wire['body']['text'])
    def test_invalid_forged_stale_type_and_expired_session(self):
        self.send(self.event());old=self.state();self.click('menu_packages')
        for identifier,kind in [('ni.'+old['context']+'.menu_packages','LIST_REPLY'),('ni.'+self.state()['context']+'.confirm','LIST_REPLY'),('ni.'+self.state()['context']+'.menu_packages','BUTTON_REPLY')]:
            before=len(self.sent);self.assertIsNone(self.send(self.event(selected=identifier,kind=kind)));self.assertEqual(len(self.sent),before)
        with self.store.db() as db:
            state=self.state();state['expires_at']=(utc()-timedelta(seconds=1)).isoformat();db.execute('UPDATE native_sessions SET state=?',(self.store.pack(state),))
        self.assertIsNone(self.send(self.event('2')))
    def test_duplicate_polling_webhook_and_parallel_outbound(self):
        event=self.event(identifier='shared-provider-id');self.reset()
        with ThreadPoolExecutor(max_workers=4) as pool:tickets=list(pool.map(lambda _:self.store.ingest(self.permit,event),range(4)))
        self.assertEqual(sum(t is not None for t in tickets),1)
        ticket=next(t for t in tickets if t);self.sender.send_claim(ticket)
        with self.assertRaises(ProviderProblem):self.sender.send_claim(ticket)
        self.assertIsNone(self.store.ingest(self.permit,event));self.assertEqual(len(self.sent),1)
        with self.assertRaisesRegex(ProviderProblem,'DUPLICATE_CONFLICT'):self.store.ingest(self.permit,self.event('Paket',identifier=event.id,at=event.at))
    def test_budget_eight_persistent_restart_and_exhausted(self):
        for _ in range(7):self.send(self.event())
        self.reset();events=[self.event() for _ in range(4)]
        def reserve(event):
            try:return self.store.ingest(self.permit,event)
            except ProviderProblem:return None
        with ThreadPoolExecutor(max_workers=4) as pool:tickets=list(pool.map(reserve,events))
        self.assertEqual(sum(t is not None for t in tickets),1)
        self.sender.send_claim(next(t for t in tickets if t))
        restarted=NativeStore(self.root/'native.sqlite',self.config);restarted.arm(self.permit)
        self.assertEqual(restarted.usage(self.permit)[0],8)
        with self.assertRaisesRegex(ProviderProblem,'BUDGET_EXHAUSTED'):restarted.ingest(self.permit,self.event())
        self.assertEqual(len(self.sent),8)
    def test_timeout_ambiguous_no_resend_or_fallback(self):
        self.timeout=True
        with self.assertRaisesRegex(ProviderProblem,'NO_RETRY'):self.send(self.event())
        self.assertEqual(self.store.usage(self.permit)[0],1)
        restart=NativeStore(self.root/'native.sqlite',self.config);restart.arm(self.permit)
        with self.assertRaisesRegex(ProviderProblem,'RECONCILIATION'):restart.ingest(self.permit,self.event())
        self.assertEqual(len(self.sent),1)
    def test_provider_rejections_held_and_no_automatic_fallback(self):
        for status in (400,401,403,429,500):
            with self.subTest(status=status):
                self.status=status;self.reset()
                # Isolated new store each case; never clear ambiguity to retry it.
                self.store=NativeStore(self.root/(str(status)+'.sqlite'),self.config);self.store.arm(self.permit)
                with self.store.db() as db:db.execute('UPDATE native_sessions SET fence=?',((utc()-timedelta(seconds=10)).isoformat(),))
                self.sender=NativePilotSender(self.config,self.permit,self.store,self.contract,transport=self.transport)
                event=self.event()
                before=len(self.sent)
                with self.assertRaises(ProviderProblem):self.send(event)
                self.assertEqual(len(self.sent),before+1)
    def test_expired_wrong_identity_wrong_scope_and_missing_permit(self):
        changes=[{'expires_at':utc()-timedelta(seconds=1)},{'phone_id':'other'},{'scope':'purchase'},
                 {'recipient':__import__('pydantic').SecretStr('6280000000002')},{'sender':__import__('pydantic').SecretStr('6280000000002')},
                 {'approval_reference':'forged-reference'},{'consent_reference':'forged-consent'},
                 {'max_outbound':99},{'expires_at':utc()+timedelta(hours=2)}]
        for permit in [None]+[self.permit.model_copy(update=value) for value in changes]:
            with self.assertRaises(ProviderProblem):NativePilotSender(self.config,permit,self.store,self.contract,transport=self.transport)
        self.assertEqual(self.sent,[])
        with self.assertRaises(ValidationError):NativePermit.model_validate({**self.permit.model_dump(),'max_outbound':9})
    def test_pending_provider_contract_and_fake_cannot_enable_runtime_socket(self):
        self.assertFalse(Settings(_env_file=None).api_co_id_native_enabled)
        c=self.config.model_copy(update={'environment':'development','api_co_id_native_enabled':True,'api_co_id_mode':'PILOT'})
        with patch('httpx.HTTPTransport',side_effect=AssertionError('socket constructed')):
            for contract in (PendingProviderContract(),self.contract):
                with self.assertRaises(ProviderProblem):NativePilotSender(c,self.permit,self.store,contract)
        self.assertEqual(self.sent,[])
    def test_private_signed_permit_no_issuer(self):
        raw=json.loads(self.permit.model_dump_json());raw['sender']=self.permit.sender.get_secret_value();raw['recipient']=self.permit.recipient.get_secret_value()
        signature=hmac.new(self.config.api_co_id_queue_key.get_secret_value().encode(),b'native-permit-v1:'+json.dumps(raw,sort_keys=True,separators=(',',':')).encode(),hashlib.sha256).hexdigest()
        path=self.root/'permit.json';path.write_text(json.dumps({'permit':raw,'signature':signature}),encoding='utf-8')
        self.assertEqual(load_permit(path,self.config).id,self.permit.id)
        raw['max_outbound']=9;path.write_text(json.dumps({'permit':raw,'signature':signature}),encoding='utf-8')
        with self.assertRaises(ProviderProblem):load_permit(path,self.config)
    def test_text_fixture_native_pending_unknown_invalid(self):
        contract=PendingProviderContract()
        text={'id':'official-text','timestamp':utc().isoformat(),'message_type':'TEXT','direction':'INBOUND','content':'Halo'}
        self.assertEqual(contract.normalize(text,'polling',self.config).kind,'TEXT')
        for raw in ({},dict(text,message_type='INTERACTIVE'),dict(text,message_type='UNKNOWN')):
            with self.assertRaises(ProviderProblem):contract.normalize(raw,'polling',self.config)
        with self.assertRaisesRegex(ProviderProblem,'PENDING'):contract.native({},'polling',self.config)
    def test_polling_normalization_scoped_and_incomplete_fails_closed(self):
        event=self.event();body={'success':True,'data':{'customer':{'phone_number':'6280000000000'},'messages':[{'id':event.id,'timestamp':event.at.isoformat(),'direction':'INBOUND','message_type':'TEXT','content':'Halo','whatsapp_phone_number_id':'offline-business'}]},'pagination':{'has_more':False,'next_cursor':None}}
        reader=NativeReader(self.config,self.contract,transport=httpx.MockTransport(lambda r:httpx.Response(200,json=body)))
        self.assertEqual(len(reader.collect_events(event.at-timedelta(seconds=1))),1)
        body['pagination']={'has_more':True,'next_cursor':'next'}
        with self.assertRaisesRegex(ProviderProblem,'PAGINATION'):reader.collect_events(event.at-timedelta(seconds=1))
    def test_webhook_raw_hmac_scope_then_pending_contract(self):
        c=self.config.model_copy(update={'api_co_id_webhook_secret':__import__('pydantic').SecretStr('offline-signing-only')})
        body=json.dumps({'event':'message.received','timestamp':utc().isoformat(),'data':{'message_id':'official','channel':'whatsapp','direction':'inbound','customer_phone':'6280000000000'}}).encode()
        with self.assertRaisesRegex(ProviderProblem,'AUTHENTICATION'):webhook_event(body,'wrong',c,self.contract)
        signature=hmac.new(b'offline-signing-only',body,hashlib.sha256).hexdigest()
        with self.assertRaisesRegex(ProviderProblem,'PENDING'):webhook_event(body,signature,c,PendingProviderContract())
    def test_history_session_isolation_and_stop_persisted(self):
        self.assertIsNone(self.send(self.event(at=utc()-timedelta(hours=1))))
        other=self.permit.model_copy(update={'id':uuid.uuid4()})
        with self.assertRaisesRegex(ProviderProblem,'OTHER_SESSION'):self.store.arm(other)
        self.send(self.event());state=self.state();self.store.lifecycle(self.permit,'STOPPED_OPERATOR');self.store.arm(other)
        self.assertIsNone(self.store.ingest(other,self.event(selected='ni.'+state['context']+'.menu_packages',kind='LIST_REPLY')))
        self.permit=other
        self.send(self.event('STOP'))
        restart=NativeStore(self.root/'native.sqlite',self.config)
        with self.assertRaises(ProviderProblem):restart.arm(self.permit)
    def test_audit_failure_rolls_back_and_plaintext_not_in_sqlite(self):
        with patch.object(self.store,'audit',side_effect=OSError('offline audit failure')):
            with self.assertRaises(OSError):self.send(self.event())
        self.assertEqual(self.store.usage(self.permit)[0],0);self.assertEqual(self.sent,[])
        self.send(self.event());data=(self.root/'native.sqlite').read_bytes()
        self.assertNotIn(b'Pilot navigasi informasi',data);self.assertNotIn(b'fixture-out-1',data)
    def test_status_receipt_not_inferred_from_http_success(self):
        self.send(self.event())
        with self.store.db() as db:self.assertIsNone(db.execute('SELECT delivery FROM native_messages').fetchone()[0])
        with self.assertRaises(ProviderProblem):self.store.observe_receipt(self.permit,'fixture-out-1','READ')
        self.store.observe_receipt(self.permit,'fixture-out-1','READ',authenticated=True)
        self.store.observe_receipt(self.permit,'fixture-out-1','DELIVERED',authenticated=True)
        with self.store.db() as db:self.assertEqual(db.execute('SELECT delivery FROM native_messages').fetchone()[0],'READ')
    def test_worker_budget_stop_and_normal_shutdown_no_real_worker(self):
        class ReaderFixture:
            def __init__(inner):inner.index=0
            def collect_events(inner,fence):
                self.reset();inner.index+=1;return [self.event(identifier='worker-'+str(inner.index))]
        ticks=[0.0]
        def sleep(delta):ticks[0]+=delta
        ready=[]
        run_native_worker(self.config,self.permit,self.store,ReaderFixture(),self.sender,clock=lambda:ticks[0],sleep=sleep,on_ready=ready.append)
        self.assertEqual(ready[0]['remaining_budget'],8);self.assertEqual(ready[0]['state'],'NATIVE_WORKER_RUNNING')
        self.assertEqual(self.store.usage(self.permit)[0],8);self.assertEqual(len(self.sent),8)
        with self.store.db() as db:self.assertEqual(db.execute('SELECT event FROM native_audit ORDER BY seq DESC LIMIT 1').fetchone()[0],'STOPPED_BUDGET')

    def test_transaction_commands_denied_and_no_sensitive_service_imports(self):
        for text in ('konfirmasi','bayar','refund','reset','unbind','create order','PAID'):
            self.assertIsNone(self.send(self.event(text)))
        self.assertEqual(len(self.sent),0);self.assertEqual(self.store.usage(self.permit)[0],0)
        import ast
        import app.integrations.whatsapp.native_information as navigation
        tree=ast.parse(Path(navigation.__file__).read_text(encoding='utf-8'))
        imports=[n.module or '' for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
        self.assertFalse(any('services' in n or '.db' in n for n in imports))

    def test_worker_emergency_stop_duration_and_expired_permission(self):
        class EmptyReader:
            def collect_events(inner,fence):return []
        run_native_worker(self.config,self.permit,self.store,EmptyReader(),self.sender,stop_requested=lambda:True)
        with self.store.db() as db:self.assertEqual(db.execute('SELECT event FROM native_audit ORDER BY seq DESC LIMIT 1').fetchone()[0],'STOPPED_OPERATOR')
        with self.assertRaisesRegex(ProviderProblem,'SESSION_STOPPED'):self.store.arm(self.permit)
        self.permit=self.permit.model_copy(update={'id':uuid.uuid4()})
        self.sender=NativePilotSender(self.config,self.permit,self.store,self.contract,transport=self.transport)
        ticks=[0.0]
        def sleep(d):ticks[0]+=d
        run_native_worker(self.config,self.permit,self.store,EmptyReader(),self.sender,duration=1,sleep=sleep,clock=lambda:ticks[0])
        with self.store.db() as db:self.assertEqual(db.execute('SELECT event FROM native_audit ORDER BY seq DESC LIMIT 1').fetchone()[0],'STOPPED_DURATION')
        expired=self.permit.model_copy(update={'expires_at':utc()-timedelta(seconds=1)})
        sender=object.__new__(NativePilotSender);sender.config=self.config;sender.permit=expired;sender.contract=self.contract;sender.transport=self.transport
        with self.assertRaises(ProviderProblem):run_native_worker(self.config,expired,self.store,EmptyReader(),sender)
        self.assertEqual(self.sent,[])

    def test_cooldown_reservation_and_transport_reuse(self):
        self.send(self.event())
        with self.assertRaisesRegex(ProviderProblem,'COOLDOWN'):self.store.ingest(self.permit,self.event())
        with self.assertRaisesRegex(ProviderProblem,'RESERVATION'):self.sender.send_native('6280000000000',{},last_verified_inbound=utc())
        self.assertEqual(self.store.usage(self.permit)[0],1)

    def test_labeled_fixtures_are_separate_from_vendor_native_contract(self):
        root=Path(__file__).parent/'fixtures/native_pilot'
        text=json.loads((root/'text.json').read_text(encoding='utf-8'))
        self.assertEqual(PendingProviderContract().normalize(text['provider_payload'],'polling',self.config).kind,'TEXT')
        for name in ('list_reply','button_reply','duplicate','stale'):
            fixture=json.loads((root/(name+'.json')).read_text(encoding='utf-8'))
            self.assertEqual(fixture['evidence'],'INTERNAL_ONLY_NOT_VENDOR_ENVELOPE')
            normalized=fixture['normalized'];normalized['at']=datetime.fromisoformat(normalized['at'].replace('Z','+00:00'))
            self.assertIsInstance(Inbound.model_validate(normalized),Inbound)
        for name in ('invalid','unknown'):
            fixture=json.loads((root/(name+'.json')).read_text(encoding='utf-8'))
            with self.assertRaises(ProviderProblem):PendingProviderContract().normalize(fixture['provider_payload'],'polling',self.config)

    def test_webhook_and_polling_share_canonical_dedup_in_fake_contract(self):
        event=self.event(identifier='one-canonical-inbound');self.send(event)
        c=self.config.model_copy(update={'api_co_id_webhook_secret':__import__('pydantic').SecretStr('offline-webhook-key')})
        # Explicit internal fixture; NOT claimed to be an official native envelope.
        normalized=json.loads(event.model_dump_json());normalized['at']=event.at.astimezone(timezone(timedelta(hours=7))).isoformat()
        body=json.dumps({'event':'message.received','data':{'channel':'whatsapp','direction':'inbound','customer_phone':'6280000000000'},'fixture_normalized':normalized}).encode()
        signature=hmac.new(b'offline-webhook-key',body,hashlib.sha256).hexdigest()
        self.assertIsNone(route_webhook(body,signature,c,self.permit,self.store,self.sender,self.contract))
        self.assertEqual(len(self.sent),1);self.assertEqual(self.store.usage(self.permit)[0],1)
        with self.store.db() as db:
            metadata=self.store.unpack(db.execute('SELECT inbound_meta FROM native_messages').fetchone()[0])
            self.assertEqual(metadata['provider_inbound_id'],event.id);self.assertEqual(metadata['kind'],'TEXT')

    def test_audit_failure_after_http_holds_sending_without_retry(self):
        original=self.store.audit
        def fail_accept(db,permit,event,message=None):
            if event=='PROVIDER_ACCEPTED':raise OSError('offline persistence failure')
            return original(db,permit,event,message)
        with patch.object(self.store,'audit',side_effect=fail_accept):
            with self.assertRaises(OSError):self.send(self.event())
        with self.store.db() as db:
            row=db.execute('SELECT status,ticket FROM native_messages').fetchone();self.assertEqual(row['status'],'SENDING');ticket=row['ticket']
        with self.assertRaises(ProviderProblem):self.sender.send_claim(ticket)
        self.assertEqual(len(self.sent),1)

    def test_changed_scope_key_and_reused_permit_do_not_reset_budget(self):
        self.send(self.event())
        with self.assertRaises(ProviderProblem):self.store.arm(self.permit.model_copy(update={'expires_at':self.permit.expires_at-timedelta(seconds=1)}))
        changed=self.config.model_copy(update={'api_co_id_queue_key':__import__('pydantic').SecretStr(Fernet.generate_key().decode())})
        with self.assertRaises(ProviderProblem):NativeStore(self.root/'native.sqlite',changed)
        self.assertEqual(self.store.usage(self.permit)[0],1)
        with self.assertRaisesRegex(ProviderProblem,'STATE_CONFLICT'):self.store.finish(self.permit,'not-an-outbound','PROVIDER_ACCEPTED','unverified-id')
