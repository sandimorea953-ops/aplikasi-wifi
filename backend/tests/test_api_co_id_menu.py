"""Offline menu and worker rehearsal; no sockets or operational store."""
import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import test_api_co_id_polling as baseline
from app.integrations.whatsapp.api_co_id import ProviderProblem
from app.integrations.whatsapp.api_co_id_polling import PollStore, run_worker


class MenuTests(unittest.TestCase):
    setUp = baseline.PollingTests.setUp
    handler = baseline.PollingTests.handler
    message = baseline.PollingTests.message
    reset_cooldown = baseline.PollingTests.reset_cooldown

    def enable(self):
        self.store = PollStore(self.store.path, self.config, menu_enabled=True)

    def send(self, text, identifier):
        self.pages = [[self.message(identifier, text)]]
        self.reset_cooldown()
        return self.store.tick(self.reader, self.sender)

    def test_catalog_numeric_restart(self):
        self.enable()
        self.assertTrue(self.send('  PaKeT  ', 'catalog'))
        self.enable()  # restart keeps encrypted context
        self.assertTrue(self.send('2', 'choice'))
        self.assertIn('14HARI_50GB', self.sent[-1]['content'])
        self.assertIn('belum tersedia', self.sent[-1]['content'])
        self.assertFalse(self.store.tick(self.reader, self.sender))
        self.assertEqual(len(self.sent), 2)

    def test_numeric_without_context_safe(self):
        self.enable(); self.send('2', 'number')
        self.assertIn('Ketik Paket', self.sent[0]['content'])

    def test_invalid_choice_keeps_context(self):
        self.enable(); self.send('Paket', 'catalog'); self.send('99', 'bad'); self.send('2', 'good')
        self.assertIn('Pilihan tidak valid', self.sent[1]['content'])
        self.assertIn('14HARI_50GB', self.sent[2]['content'])

    def test_expired_context_not_revived(self):
        self.enable(); self.send('Paket', 'catalog')
        with self.store.db() as db:
            scope, body = db.execute('SELECT scope,body FROM polling_conversation').fetchone()
            state = json.loads(self.store.cipher.decrypt(body))
            state['expires_at'] = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
            db.execute('UPDATE polling_conversation SET body=? WHERE scope=?',
                (self.store.cipher.encrypt(json.dumps(state).encode()), scope))
        self.send('2', 'expired'); self.send('2', 'again')
        self.assertTrue(all('Ketik Paket' in x['content'] for x in self.sent[1:]))

    def test_back_to_menu_clears_choices(self):
        self.enable(); self.send('Paket', 'catalog'); self.send(' Menu ', 'menu'); self.send('2', 'choice')
        self.assertIn('Menu BiConnect', self.sent[1]['content'])
        self.assertIn('Ketik Paket', self.sent[2]['content'])

    def test_empty_unknown_and_media_never_dispatch(self):
        self.enable()
        with self.assertRaisesRegex(ProviderProblem, 'MESSAGES_SCHEMA_INVALID'):
            self.send('', 'empty')
        self.send('unrecognized', 'unknown')
        self.pages = [[self.message('media', None, message_type='IMAGE')]]
        self.assertFalse(self.store.tick(self.reader, self.sender))
        self.assertEqual(self.sent, [])

    def test_old_scope_still_ignores_numbers(self):
        self.send('Paket', 'catalog'); self.assertFalse(self.send('2', 'choice'))
        self.assertEqual(len(self.sent), 1)

    def test_context_encrypted(self):
        self.enable(); self.send('Paket', 'catalog')
        with self.store.db() as db:
            body = db.execute('SELECT body FROM polling_conversation').fetchone()[0]
            self.assertNotIn(b'14HARI', body)
            receipt = db.execute('SELECT provider_id FROM polling_receipts').fetchone()[0]
            self.assertNotIn(b'offline-sent', receipt)
            self.assertEqual(self.store.cipher.decrypt(receipt), b'offline-sent')

    def test_halo_capitalization_and_cancel(self):
        self.enable(); self.send('  hAi ', 'hello'); self.send(' BATAL ', 'cancel')
        self.assertTrue(all('Menu BiConnect' in item['content'] for item in self.sent))

    def test_scope_cannot_be_reused_by_another_customer(self):
        from pydantic import SecretStr
        other = self.config.model_copy(update={'api_co_id_test_recipient': SecretStr('6280000000002')})
        with self.assertRaisesRegex(ProviderProblem, 'POLLING_KEY_OR_SCOPE_CHANGED'):
            PollStore(self.store.path, other, menu_enabled=True)

    def test_context_and_claim_roll_back_together(self):
        self.enable()
        with self.store.db() as db:
            db.execute("CREATE TRIGGER reject_claim BEFORE UPDATE OF status ON polling_events WHEN NEW.status='SENDING' BEGIN SELECT RAISE(ABORT,'audit failure'); END")
        with self.assertRaises(Exception): self.send('Paket', 'catalog')
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM polling_conversation').fetchone()[0], 0)
            self.assertEqual(self.store.meta(db, 'attempts', '0'), '0')
        self.assertEqual(self.sent, [])

    def test_menu_budget_and_stop_preserved(self):
        self.enable(); self.send('Paket', 'catalog'); self.send('2', 'choice'); self.send('menu', 'menu')
        self.assertFalse(self.send('bantuan', 'over-budget'))
        self.assertFalse(self.send('STOP', 'stop'))
        self.enable()
        self.assertFalse(self.send('halo', 'after-stop'))
        self.assertEqual(len(self.sent), 3)

    def test_new_approval_budget_preserves_lifetime_and_restart(self):
        self.send('halo', 'old')
        old_config = self.config
        self.config = self.config.model_copy(update={'api_co_id_approval_reference':'offline-new-session'})
        self.reader.config = self.sender.config = self.config
        self.store = PollStore(self.store.path, self.config, menu_enabled=True)
        self.store.arm(self.reader, approved=True)
        with self.store.db() as db:
            self.assertEqual(self.store.meta(db,'attempts'),'1')
            self.assertEqual(self.store.budget_attempts(db),0)
        for index,text in enumerate(('halo','paket','2')):self.assertTrue(self.send(text,'new-'+str(index)))
        self.assertFalse(self.send('menu','over'))
        restarted = PollStore(self.store.path,self.config,menu_enabled=True)
        restarted.arm(self.reader,approved=True)
        with restarted.db() as db:
            self.assertEqual(restarted.budget_attempts(db),3)
            self.assertEqual(restarted.meta(db,'attempts'),'4')
            self.assertEqual(db.execute('SELECT count(*) FROM polling_events WHERE status=?',('MOCK_SENT',)).fetchone()[0],4)
        self.reader.config = self.sender.config = old_config
        old = PollStore(self.store.path,old_config)
        with self.assertRaisesRegex(ProviderProblem,'POLLING_APPROVAL_REUSED'):old.arm(self.reader,approved=True)

    def test_unknown_is_safely_audited_not_open_whitelist(self):
        self.enable(); self.assertFalse(self.send('bayar sekarang', 'unsafe'))
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT status FROM polling_events').fetchone()[0], 'IGNORED')

    def test_worker_read_recovery(self):
        now = [0.0]
        with patch.object(self.store, 'tick', side_effect=[ProviderProblem('READ_TRANSPORT_FAILED'), False]) as tick:
            with redirect_stdout(io.StringIO()):
                run_worker(self.store, self.reader, self.sender, duration=100, interval=15, watch=False,
                    sleep=lambda seconds: now.__setitem__(0, now[0]+seconds), clock=lambda: now[0])
        self.assertEqual(tick.call_count, 2)
        self.assertIn(('RUNNING', 'READ_RETRY_BACKOFF'), self.states())
        self.assertEqual(self.states()[-1][0], 'STOPPED')

    def test_worker_rate_limit_waits_without_send(self):
        now = [0.0]
        with patch.object(self.store, 'tick', side_effect=ProviderProblem('READ_RATE_LIMITED')) as tick:
            with redirect_stdout(io.StringIO()):
                run_worker(self.store, self.reader, self.sender, duration=1, interval=15,
                    sleep=lambda seconds: now.__setitem__(0, now[0]+seconds), clock=lambda: now[0])
        self.assertEqual(tick.call_count, 1)
        self.assertEqual(self.sent, [])

    def rehearse(self, **kwargs):
        output = io.StringIO()
        with redirect_stdout(output), patch('httpx.HTTPTransport', side_effect=AssertionError('socket forbidden')):
            run_worker(self.store, self.reader, self.sender, duration=1, interval=15, **kwargs)
        return output.getvalue()

    def states(self):
        with self.store.db() as db:
            return db.execute('SELECT state,reason FROM polling_lifecycle ORDER BY seq').fetchall()

    def test_worker_single_tick_lifecycle(self):
        output = self.rehearse(watch=False)
        self.assertEqual(self.states()[-1], ('STOPPED', 'SINGLE_TICK_COMPLETE'))
        self.assertNotIn('offline-fixture', output)

    def test_worker_stop_before_poll(self):
        before = self.read_calls
        self.rehearse(stop_requested=lambda: True)
        self.assertEqual(self.read_calls, before)
        self.assertEqual(self.states()[-1], ('STOPPED', 'STOP_REQUESTED'))

    def test_worker_audit_unavailable_blocks_before_get(self):
        with self.store.db() as db:
            db.execute("CREATE TRIGGER fail_lifecycle BEFORE INSERT ON polling_lifecycle BEGIN SELECT RAISE(ABORT,'audit unavailable'); END")
        before = self.read_calls
        with self.assertRaises(Exception): self.rehearse()
        self.assertEqual(self.read_calls, before)
        self.assertEqual(self.sent, [])

    def test_worker_budget_exhaustion_logged(self):
        with self.store.db() as db: self.store.put(db, 'attempts', 3)
        self.rehearse()
        self.assertEqual(self.states()[-1], ('STOPPED', 'BUDGET_EXHAUSTED'))

    def test_worker_expired_no_request(self):
        before = self.read_calls
        with patch.object(self.sender, 'authorize', side_effect=ProviderProblem('POLLING_APPROVAL_EXPIRED')):
            with self.assertRaises(ProviderProblem): self.rehearse()
        self.assertEqual(self.states()[-1][0], 'EXPIRED')
        self.assertEqual(self.read_calls, before)
        self.assertEqual(self.sent, [])

    def test_worker_keyboard_interrupt(self):
        with patch.object(self.store, 'tick', side_effect=KeyboardInterrupt): self.rehearse()
        self.assertEqual(self.states()[-1], ('STOPPED', 'INTERRUPTED'))

    def test_retry_read_failure_bounded(self):
        now = [0.0]
        def sleep(seconds): now[0] += seconds
        with patch.object(self.store, 'tick', side_effect=ProviderProblem('READ_TRANSPORT_FAILED')) as tick:
            with redirect_stdout(io.StringIO()), self.assertRaises(ProviderProblem):
                run_worker(self.store, self.reader, self.sender, duration=100, interval=15,
                    sleep=sleep, clock=lambda: now[0])
        self.assertEqual(tick.call_count, 3)
        self.assertEqual(self.states()[-1][0], 'FAILED')
        self.assertEqual(self.sent, [])

    def test_ambiguous_send_never_retried(self):
        with patch.object(self.store, 'tick', side_effect=ProviderProblem('OUTBOUND_HELD_NO_AUTOMATIC_RETRY')) as tick:
            with self.assertRaises(ProviderProblem): self.rehearse()
        self.assertEqual(tick.call_count, 1)

    def test_duration_shutdown(self):
        now = [0.0]
        with redirect_stdout(io.StringIO()):
            run_worker(self.store, self.reader, self.sender, duration=1, interval=15,
                sleep=lambda seconds: now.__setitem__(0, now[0]+seconds), clock=lambda: now[0])
        self.assertEqual(self.states()[-1], ('STOPPED', 'DURATION_ELAPSED'))
