"""M5 service/API acceptance with real persistence, no external delivery."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import unittest
from sqlalchemy import select
from app.db.models import BotOutbox,MockHotspotVoucher,VoucherInventory,Order,now
from app.services import bot
import test_customer_purchase as m4


class VoucherCustomerFixture(unittest.TestCase):
    """Reuse M4 setup/helpers without duplicating its already-covered scenarios."""
    postgres_url=None
    setUpClass=classmethod(m4.CustomerPurchaseTests.setUpClass.__func__)
    make_client=m4.CustomerPurchaseTests.make_client
    setUp=m4.CustomerPurchaseTests.setUp
    new_session=m4.CustomerPurchaseTests.new_session
    headers_bot=m4.CustomerPurchaseTests.headers_bot
    endpoint=m4.CustomerPurchaseTests.endpoint
    say=m4.CustomerPurchaseTests.say
    state=m4.CustomerPurchaseTests.state
    pay=m4.CustomerPurchaseTests.pay
    process=m4.CustomerPurchaseTests.process
    count=m4.CustomerPurchaseTests.count
    checkout=m4.CustomerPurchaseTests.checkout
    notification=m4.CustomerPurchaseTests.notification


class VoucherOperationsTests(VoucherCustomerFixture):
    def history(self):return self.client.get(self.endpoint('/orders'),headers=self.headers_bot())
    def redeliver(self,order,key='safe-redelivery'):
        return self.client.post(self.endpoint('/orders/'+str(order)+'/redeliver'),headers=self.headers_bot(),json={'request_key':key})
    def admin_action(self,order,action='RETRY_MOCK',key='admin-retry',capability=True):
        import base64
        headers={'Authorization':'Basic '+base64.b64encode(b'isolated-admin:isolated-admin-test-only!').decode()}
        if capability:headers['X-Simulator-Key']=self.config.bot_simulator_key.get_secret_value()
        return self.client.post('/admin/operations/orders/'+str(order)+'/actions',headers=headers,
            json={'action':action,'request_key':key,'confirmed':True})
    def test_history_and_foreign_order_denied(self):
        order=self.checkout();self.pay();self.process()
        result=self.history();self.assertEqual(result.status_code,200)
        item=result.json()['items'][0];self.assertEqual(item['order_id'],str(order));self.assertIsNone(item['expires_at'])
        self.assertIn(str(order),self.say('riwayat'));self.assertIn('SUCCESS',self.say('pembayaran'))
        self.new_session()
        self.assertEqual(self.history().json()['total'],0)
        self.assertEqual(self.client.get(self.endpoint('/orders/'+str(order)),headers=self.headers_bot()).status_code,404)
        self.assertEqual(self.redeliver(order).status_code,404)
    def test_cancel_unpaid_and_deny_paid(self):
        order=self.checkout()
        self.assertIn('dibatalkan',self.say('batalkan pesanan'))
        self.assertEqual(self.history().json()['items'][0]['order_status'],'CANCELLED')
        self.assertEqual(self.pay().status_code,409)
        self.assertEqual(self.process().status_code,409)
    def test_redelivery_concurrent_idempotent_same_voucher(self):
        order=self.checkout();self.pay();self.process()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.redeliver(order),range(4)))
        self.assertTrue(all(r.status_code==200 for r in results))
        self.assertEqual(sum(not r.json()['duplicate'] for r in results),1)
        self.assertEqual(self.count(MockHotspotVoucher),1);self.assertEqual(self.count(VoucherInventory),1)
        self.assertEqual(self.redeliver(order,'another-key').status_code,429)
        self.assertEqual(len(self.recipient.received),2) # original + one safe redelivery
    def test_redelivery_failure_backoff_exhaustion_and_no_reallocation(self):
        order=self.checkout();self.pay();self.process();self.recipient.fail=True
        self.assertEqual(self.redeliver(order).status_code,503)
        self.assertEqual(self.redeliver(order).status_code,429)
        for _ in range(2):
            with self.factory() as session:
                event=session.scalar(select(BotOutbox).where(BotOutbox.kind=='REDELIVERY'))
                data=json.loads(bot.decrypt(self.config,event.body_ciphertext));data['retry_at']=0
                event.body_ciphertext=bot.encrypt(self.config,json.dumps(data));session.commit()
            self.assertEqual(self.redeliver(order).status_code,503)
        self.assertEqual(self.redeliver(order).status_code,409)
        self.assertEqual(self.count(MockHotspotVoucher),1)
    def test_unpaid_redelivery_rejected(self):
        order=self.checkout();self.assertEqual(self.redeliver(order).status_code,409)
        self.assertEqual(self.count(MockHotspotVoucher),0)
    def test_audit_failure_stops_redelivery_before_recipient(self):
        from unittest.mock import patch
        from fastapi import HTTPException
        order=self.checkout();self.pay();self.process()
        with patch('app.services.voucher_operations.record',side_effect=HTTPException(503,'Audit unavailable')):
            self.assertEqual(self.redeliver(order).status_code,503)
        self.assertEqual(len(self.recipient.received),1)
    def test_operator_intents_require_admin_and_reject_mutations(self):
        import base64
        order=self.checkout();payload={'order_id':str(order),'command':'STATUS','confirmed':True}
        self.assertEqual(self.client.post('/admin/operations/intents',headers=self.operator,json=payload).status_code,401)
        headers={'Authorization':'Basic '+base64.b64encode(b'isolated-admin:isolated-admin-test-only!').decode()}
        r=self.client.post('/admin/operations/intents',headers=headers,json=payload)
        self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['read_only'])
        payload['command']='RESET_VOUCHER'
        self.assertEqual(self.client.post('/admin/operations/intents',headers=headers,json=payload).status_code,422)
    def test_expired_session_denied_without_disclosing_history(self):
        from app.db.models import BotConversation
        order=self.checkout()
        with self.factory() as session:
            row=session.get(BotConversation,uuid.UUID(self.session_id));row.created_at=now()-timedelta(days=2);session.commit()
        self.assertEqual(self.history().status_code,401)
        self.assertEqual(self.redeliver(order).status_code,401)
    def test_reconciliation_reports_inventory_mismatch_without_mutation(self):
        order=self.checkout();self.pay();self.process()
        from app.services.voucher_operations import reconciliation
        with self.factory() as session:
            stock=session.scalar(select(VoucherInventory));stock.status='DISABLED';stock.allocated_order_id=None;stock.allocated_at=None;session.commit()
            report=reconciliation(session)
            self.assertIn('INVENTORY_MISMATCH',report['items'][0]['issues'])
            self.assertEqual(stock.status,'DISABLED')
    def test_reconciliation_and_admin_capability(self):
        order=self.checkout();self.pay()
        # Use fixture's configured username, not a caller-supplied actor/role.
        import base64
        headers={'Authorization':'Basic '+base64.b64encode(b'isolated-admin:isolated-admin-test-only!').decode()}
        r=self.client.get('/admin/operations',headers=headers)
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn('PAID_NOT_ALLOCATED',r.json()['items'][0]['issues'])
        self.assertEqual(self.admin_action(order,capability=False).status_code,403)
        r=self.admin_action(order);self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(self.admin_action(order).json()['duplicate'])
        self.assertEqual(self.admin_action(order,action='MANUAL_ATTENTION').status_code,409)
        self.assertEqual(self.count(MockHotspotVoucher),1)
    def test_verified_duplicate_callback_has_durable_audit_evidence(self):
        import base64
        order=self.checkout()
        self.assertEqual(self.notification(event_id='observed-repeat').status_code,200)
        self.assertEqual(self.notification(event_id='observed-repeat').status_code,200)
        headers={'Authorization':'Basic '+base64.b64encode(b'isolated-admin:isolated-admin-test-only!').decode()}
        report=self.client.get('/admin/operations',headers=headers)
        self.assertEqual(report.status_code,200,report.text)
        item=report.json()['items'][0]
        self.assertIs(item['duplicate_callback_observed'],True)
        self.assertIn('DUPLICATE_CALLBACK_OBSERVED',item['issues'])


class PostgreSQLVoucherOperationsTests(VoucherOperationsTests):
    postgres_url=os.environ.get('BICONNECT_TEST_POSTGRES_URL')
    @classmethod
    def setUpClass(cls):
        import unittest
        if not cls.postgres_url:raise unittest.SkipTest('PostgreSQL test URL not configured')
        super().setUpClass()
