import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from pydantic import SecretStr
import httpx

from app.core.config import Settings
from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.api_co_id_polling import Reader, PollStore, PollingSender, timestamp, worker_lock


class PollingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.config = Settings(_env_file=None, environment='test', api_co_id_mode='MOCK',
            api_co_id_polling_mode='PILOT', api_co_id_api_key='offline-fixture',
            api_co_id_queue_key=Fernet.generate_key().decode(), api_co_id_test_recipient='6280000000000',
            api_co_id_sender_e164='6280000000001', api_co_id_phone_number_id='offline-business',
            api_co_id_approval_reference='offline-approval', api_co_id_consent_reference='offline-consent',
            api_co_id_expires_at=(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat())
        self.pages = [[]]; self.sent = []; self.read_status = 200; self.send_status = 200
        self.wrong_customer = False; self.read_calls = 0; self.timeout = False
        transport = httpx.MockTransport(self.handler)
        self.reader = Reader(self.config, approved=True, transport=transport)
        self.sender = PollingSender(self.config, approved=True, transport=transport)
        self.store = PollStore(Path(self.temp.name)/'store.sqlite', self.config)
        self.fence = self.store.arm(self.reader, approved=True)

    def handler(self, request):
        if request.method == 'POST':
            self.sent.append(json.loads(request.content))
            if self.timeout: raise httpx.ReadTimeout('private-body')
            return httpx.Response(self.send_status, json={'success':True,'data':{'message_id':'offline-sent'}})
        self.read_calls += 1
        if self.read_status != 200: return httpx.Response(self.read_status, text='private-response-body')
        if request.url.path.endswith('/conversations'):
            return httpx.Response(200, json={'success':True,'data':[], 'pagination':{'has_more':False,'next_cursor':None}})
        self.assertEqual(request.url.params['direction'], 'inbound')
        self.assertNotIn('channel', request.url.params)
        index = 1 if 'cursor' in request.url.params else 0
        index = min(index, len(self.pages)-1)
        more = index < len(self.pages)-1
        return httpx.Response(200, json={'success':True,'data':{
            'customer':{'phone_number':'6281111111111' if self.wrong_customer else '6280000000000'},
            'messages':self.pages[index]},'pagination':{'has_more':more,
            'next_cursor':self.pages[index][-1]['timestamp'] if more and self.pages[index] else None}})

    def message(self, identifier='m1', text='Halo', at=None, **changes):
        value = {'id':identifier,'message_type':'TEXT','direction':'INBOUND','content':text,
            'timestamp':(at or datetime.now(timezone.utc)).isoformat(),'whatsapp_phone_number_id':'offline-business'}
        value.update(changes); return value

    def reset_cooldown(self):
        with self.store.db() as db: self.store.put(db, 'last_attempt', 0)

    def test_halo_catalog_help_with_no_signing_secret(self):
        self.assertIsNone(self.config.api_co_id_webhook_secret)
        with patch('httpx.HTTPTransport', side_effect=AssertionError('socket forbidden')):
            for index,text in enumerate(('Halo','katalog','bantuan')):
                self.pages = [[self.message(str(index),text)]]
                self.reset_cooldown(); self.assertTrue(self.store.tick(self.reader,self.sender))
        self.assertEqual(len(self.sent),3)
        self.assertIn('Halo!',self.sent[0]['content']); self.assertIn('8JAM_2GB',self.sent[1]['content'])

    def test_first_fence_does_not_reply_to_history(self):
        self.pages = [[self.message(at=self.fence-timedelta(seconds=1))]]
        self.assertFalse(self.store.tick(self.reader,self.sender)); self.assertEqual(self.sent,[])

    def test_restart_duplicate_id_no_repeat(self):
        self.pages=[[self.message()]]; self.store.tick(self.reader,self.sender)
        restarted=PollStore(self.store.path,self.config)
        self.assertEqual(restarted.arm(self.reader,approved=True),self.fence)
        self.reset_cooldown(); self.assertFalse(restarted.tick(self.reader,self.sender));self.assertEqual(len(self.sent),1)

    def test_head_growth_not_skipped(self):
        first=self.message();self.pages=[[first]];self.store.tick(self.reader,self.sender)
        self.pages=[[self.message('m2'),first]];self.reset_cooldown();self.assertTrue(self.store.tick(self.reader,self.sender))
        self.assertEqual(len(self.sent),2)

    def test_mock_pagination_all_new_records(self):
        old=self.message('older');new=self.message('newer')
        self.pages=[[new],[old]]
        collected=self.reader.collect(self.fence)
        self.assertEqual({m['id'] for m in collected},{'older','newer'})
        self.store.tick(self.reader,self.sender);self.reset_cooldown();self.store.tick(self.reader,self.sender)
        self.assertEqual(len(self.sent),2)

    def test_live_ambiguous_timestamp_cursor_fails_closed(self):
        self.pages=[[self.message('new')],[self.message('old',at=self.fence-timedelta(seconds=1))]]
        fixture_page=self.reader.page()
        self.reader.config=self.config.model_copy(update={'environment':'development'})
        with patch.object(self.reader,'page',return_value=fixture_page):
            with self.assertRaisesRegex(ProviderProblem,'PAGINATION_TIE_CONTRACT_UNVERIFIED'):
                self.reader.collect(self.fence)

    def test_failed_read_never_advances_checkpoint_or_sends(self):
        with self.store.db() as db: before=self.store.meta(db,'last_successful_read')
        self.read_status=500
        with self.assertRaises(ProviderProblem):self.store.tick(self.reader,self.sender)
        with self.store.db() as db:self.assertEqual(self.store.meta(db,'last_successful_read'),before)
        self.assertEqual(self.sent,[])

    def test_http_errors_redacted(self):
        for status in (401,403,429,500,404,302):
            self.read_status=status
            with self.assertRaises(ProviderProblem) as error:self.reader.page()
            self.assertNotIn('private',str(error.exception)); self.assertEqual(self.sent,[])

    def test_read_timeout_not_empty(self):
        def failure(request):raise httpx.ConnectTimeout('private-value')
        reader=Reader(self.config,approved=True,transport=httpx.MockTransport(failure))
        with self.assertRaisesRegex(ProviderProblem,'READ_TRANSPORT_FAILED'):reader.page()

    def test_customer_allowlist(self):
        self.wrong_customer=True
        with self.assertRaisesRegex(ProviderProblem,'CUSTOMER_OUTSIDE_ALLOWLIST'):self.reader.page()

    def test_sender_direction_and_malformed_payload(self):
        for changes in ({'direction':'OUTBOUND'},{'whatsapp_phone_number_id':'other'},{'timestamp':'not-time'},{'id':None}):
            self.pages=[[self.message(**changes)]]
            with self.assertRaises(ProviderProblem):self.reader.page()

    def test_consent_expiry_mode_and_fake_socket_guards(self):
        transport=httpx.MockTransport(self.handler)
        for changes in ({'api_co_id_consent_reference':None},{'api_co_id_polling_mode':'OFF'},
                        {'api_co_id_expires_at':'2020-01-01T00:00:00Z'},{'environment':'production'}):
            with self.assertRaises(ProviderProblem):PollingSender(self.config.model_copy(update=changes),approved=True,transport=transport)
        with self.assertRaises(ProviderProblem):PollingSender(self.config,approved=False,transport=transport)
        with self.assertRaises(ProviderProblem):PollingSender(self.config,approved=True)
        with self.assertRaises(ProviderProblem):Reader(self.config,approved=False,transport=transport)

    def test_business_sender_cannot_be_its_own_test_recipient(self):
        config=self.config.model_copy(update={'api_co_id_test_recipient':self.config.api_co_id_sender_e164})
        with patch('httpx.HTTPTransport',side_effect=AssertionError('socket forbidden')):
            with self.assertRaisesRegex(ProviderProblem,'TEST_RECIPIENT_EQUALS_BUSINESS_SENDER'):
                Reader(config,approved=True,transport=httpx.MockTransport(self.handler))

    def test_observer_records_without_constructing_sender(self):
        self.pages=[[self.message()]]
        with patch('app.integrations.whatsapp.api_co_id_polling.PollingSender',side_effect=AssertionError('sender forbidden')):
            self.assertEqual(self.store.observe_tick(self.reader),1)
            self.assertEqual(self.store.observe_tick(self.reader),0)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT status FROM polling_events').fetchone()[0],'OBSERVED_NO_SEND')
        self.assertEqual(self.sent,[])

    def test_initial_halo_only_scope_does_not_send_catalog(self):
        self.store.allowed_commands={'halo','hai','hi'}
        self.pages=[[self.message('catalog','katalog')]]
        self.assertFalse(self.store.tick(self.reader,self.sender));self.assertEqual(self.sent,[])
        self.pages=[[self.message('hello','Halo')]]
        self.assertTrue(self.store.tick(self.reader,self.sender));self.assertEqual(len(self.sent),1)

    def test_observer_restart_and_stop(self):
        self.pages=[[self.message(text='STOP')]]
        self.store.observe_tick(self.reader)
        restarted=PollStore(self.store.path,self.config)
        self.pages=[[self.message('later')]]
        self.assertEqual(restarted.observe_tick(self.reader),0)
        self.assertFalse(restarted.tick(self.reader,self.sender));self.assertEqual(self.sent,[])

    def test_observer_api_error_does_not_advance(self):
        self.read_status=500
        with self.store.db() as db: before=self.store.meta(db,'last_successful_read')
        with self.assertRaises(ProviderProblem):self.store.observe_tick(self.reader)
        with self.store.db() as db:self.assertEqual(before,self.store.meta(db,'last_successful_read'))
        self.assertEqual(self.sent,[])

    def test_three_reply_initial_budget(self):
        for index in range(4):
            self.pages=[[self.message(str(index))]];self.reset_cooldown()
            result=self.store.tick(self.reader,self.sender)
            self.assertEqual(result,index<3)
        self.assertEqual(len(self.sent),3)

    def test_observed_inbound_is_not_replied_after_new_approval(self):
        first=self.message();self.pages=[[first]];self.store.observe_tick(self.reader)
        self.config.api_co_id_approval_reference='second-offline-approval'
        self.store.arm(self.reader,approved=True)
        self.assertFalse(self.store.tick(self.reader,self.sender))
        self.pages=[[self.message('fresh-after-approval'),first]]
        self.assertTrue(self.store.tick(self.reader,self.sender));self.assertEqual(len(self.sent),1)

    def test_stop_persists_and_cancels_pending(self):
        first=self.message();stop=self.message('stop','STOP');self.pages=[[stop,first]]
        self.assertFalse(self.store.tick(self.reader,self.sender))
        restarted=PollStore(self.store.path,self.config);self.reset_cooldown()
        self.pages=[[self.message('later')]]
        self.assertFalse(restarted.tick(self.reader,self.sender));self.assertEqual(self.sent,[])

    def test_cooldown_and_attempt_cap(self):
        first=self.message();self.pages=[[first]];self.store.tick(self.reader,self.sender)
        self.pages=[[self.message('second'),first]];self.assertFalse(self.store.tick(self.reader,self.sender))
        with self.store.db() as db:self.store.put(db,'attempts',10);self.store.put(db,'last_attempt',0)
        self.assertFalse(self.store.tick(self.reader,self.sender));self.assertEqual(len(self.sent),1)

    def test_ambiguous_send_blocks_restart(self):
        self.pages=[[self.message()]];self.timeout=True
        with self.assertRaises(ProviderProblem):self.store.tick(self.reader,self.sender)
        restarted=PollStore(self.store.path,self.config);self.reset_cooldown()
        with self.assertRaisesRegex(ProviderProblem,'RECONCILIATION_REQUIRED'):restarted.tick(self.reader,self.sender)
        self.assertEqual(len(self.sent),1)

    def test_post_failures_not_retried(self):
        for status in (401,403,429,500):
            self.send_status=status
            with self.assertRaises(ProviderProblem):self.sender.send('6280000000000','Halo')
        self.assertEqual(len(self.sent),4)

    def test_encryption_scope_and_secret_scan(self):
        self.pages=[[self.message(text='private-sentinel')]];self.store.tick(self.reader,self.sender)
        raw=Path(self.store.path).read_bytes()
        for value in (b'private-sentinel',b'6280000000000',b'offline-fixture'):self.assertNotIn(value,raw)
        with self.assertRaises(ProviderProblem):PollStore(self.store.path,self.config.model_copy(update={'api_co_id_queue_key':SecretStr(Fernet.generate_key().decode())}))

    def test_worker_lock_restart(self):
        path=Path(self.temp.name)/'worker.lock'
        with worker_lock(path):
            with self.assertRaises(ProviderProblem):
                with worker_lock(path):self.fail('second worker')
        with worker_lock(path):pass

    def test_conflicting_replay_rejected(self):
        message=self.message();self.pages=[[message]];self.store.tick(self.reader,self.sender)
        self.pages=[[{**message,'content':'bantuan'}]]
        with self.assertRaisesRegex(ProviderProblem,'CONFLICTING_MESSAGE_ID'):self.store.tick(self.reader,self.sender)
        self.assertEqual(len(self.sent),1)

    def test_audit_failure_rolls_back_before_send(self):
        self.pages=[[self.message()]]
        with self.store.db() as db:
            db.execute("CREATE TRIGGER fail_claim BEFORE UPDATE OF status ON polling_events WHEN NEW.status='SENDING' BEGIN SELECT RAISE(ABORT,'fixture audit unavailable'); END")
        with self.assertRaises(Exception):self.store.tick(self.reader,self.sender)
        self.assertEqual(self.sent,[])

    def test_failed_bootstrap_never_creates_prepared_checkpoint(self):
        self.read_status=404
        fresh=PollStore(Path(self.temp.name)/'fresh.sqlite',self.config)
        with self.assertRaises(ProviderProblem):fresh.prepare(self.reader)
        with fresh.db() as db:self.assertIsNone(fresh.meta(db,'prepared'))

    def test_parallel_same_event_at_most_one_attempt(self):
        from concurrent.futures import ThreadPoolExecutor
        self.pages=[[self.message()]]
        def tick(_):
            try:return self.store.tick(self.reader,self.sender)
            except ProviderProblem as error:
                self.assertEqual(str(error),'RECONCILIATION_REQUIRED');return False
        with ThreadPoolExecutor(4) as pool: results=list(pool.map(tick,range(4)))
        self.assertEqual(sum(results),1);self.assertEqual(len(self.sent),1)

    def test_pagination_failure_does_not_commit_partial_batch(self):
        self.pages=[[self.message('a')],[]]
        # First page advertises more; the next page fails, never partial success.
        original=self.reader.page
        def page(cursor=None):
            if cursor is not None:raise ProviderProblem('READ_TRANSPORT_FAILED')
            return original(cursor)
        with patch.object(self.reader,'page',side_effect=page):
            with self.assertRaises(ProviderProblem):self.store.tick(self.reader,self.sender)
        with self.store.db() as db:self.assertEqual(db.execute('SELECT count(*) FROM polling_events').fetchone()[0],0)
        self.assertEqual(self.sent,[])
