import os, unittest
from cryptography.fernet import Fernet
from datetime import timedelta
from sqlalchemy import select
from app.db.models import InventoryLedger, VoucherInventory, MockHotspotVoucher, now
import test_voucher_purchase as purchase_tests

class InventoryReliabilityTests(unittest.TestCase):
    postgres_url=None
    make_client=purchase_tests.VoucherPurchaseTests.make_client
    setUp=purchase_tests.VoucherPurchaseTests.setUp
    new_session=purchase_tests.VoucherPurchaseTests.new_session
    headers_bot=purchase_tests.VoucherPurchaseTests.headers_bot
    endpoint=purchase_tests.VoucherPurchaseTests.endpoint
    say=purchase_tests.VoucherPurchaseTests.say
    state=purchase_tests.VoucherPurchaseTests.state
    pay=purchase_tests.VoucherPurchaseTests.pay
    process=purchase_tests.VoucherPurchaseTests.process
    count=purchase_tests.VoucherPurchaseTests.count
    checkout=purchase_tests.VoucherPurchaseTests.checkout
    stock=purchase_tests.VoucherPurchaseTests.stock
    def events(self):
        with self.factory() as s:return s.scalars(select(InventoryLedger).order_by(InventoryLedger.created_at)).all()
    def test_empty_ledger_and_retry(self):
        self.checkout();self.pay();self.assertEqual(self.process().status_code,200)
        events=self.events();actions=[e.action for e in events]
        for action in ['STOCK_EMPTY_CONFIRMED','FALLBACK_REQUESTED','STOCK_CREATED_MOCK','STOCK_RESERVED','STOCK_ALLOCATED','FALLBACK_COMPLETED']:self.assertIn(action,actions)
        self.assertEqual(next(e for e in events if e.action=='STOCK_EMPTY_CONFIRMED').available_count,0)
        self.process();self.assertEqual(len(self.events()),len(events));self.assertEqual(self.adapter.calls,1)
        self.assertFalse(any('private' in e.reason for e in events))
    def test_factory_failure_persistent_audit_then_retry(self):
        self.checkout();self.pay();self.adapter.fail=True
        self.assertEqual(self.process().status_code,503)
        self.assertIn('FALLBACK_FAILED',[e.action for e in self.events()]);self.assertEqual(self.count(VoucherInventory),0)
        self.adapter.fail=False;self.assertEqual(self.process().status_code,200);self.assertEqual(self.count(MockHotspotVoucher),1)
    def test_expired_stock_is_not_issued(self):
        self.stock()
        with self.factory() as s:
            stock=s.scalar(select(VoucherInventory));stock.expires_at=now()-timedelta(seconds=1);s.commit()
            from app.api.admin import inventory
            item=next(p for p in inventory(page=1,page_size=20,package=None,session=s)['items'] if p['package_code']=='7HARI_25GB')
            self.assertEqual((item['available'],item['expired']),(0,1))
        self.checkout();self.pay();self.assertEqual(self.process().status_code,200)
        self.assertIn('STOCK_EXPIRED',[e.action for e in self.events()]);self.assertEqual(self.adapter.calls,2)
    def test_check_failure_is_not_empty_stock(self):
        from unittest.mock import patch
        self.checkout();self.pay()
        with patch('app.services.inventory_audit.candidate',side_effect=RuntimeError('private query detail')):
            self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.adapter.calls,0)
        actions=[e.action for e in self.events()]
        self.assertIn('ALLOCATION_FAILED',actions);self.assertNotIn('STOCK_EMPTY_CONFIRMED',actions)
        self.assertNotIn('FALLBACK_REQUESTED',actions)

    def test_admin_ledger_never_exposes_credential_material(self):
        from app.core.admin_auth import hash_admin_password
        from pydantic import SecretStr
        self.checkout();self.pay();self.assertEqual(self.process().status_code,200)
        password='test-only-inventory-admin!'
        self.client.app.state.settings=self.config.model_copy(update={'admin_enabled':True,'admin_username':'inventory-admin','admin_password_hash':SecretStr(hash_admin_password(password))})
        response=self.client.get('/admin/inventory',auth=('inventory-admin',password))
        self.assertEqual(response.status_code,200)
        self.assertTrue(len(response.json()['events'])>=6)
        with self.factory() as session:
            stock=session.scalar(select(VoucherInventory))
            code=Fernet(self.config.ruijie_mock_encryption_key.get_secret_value().encode()).decrypt(stock.code_ciphertext.encode()).decode()
            self.assertTrue(code not in response.text,'Voucher code must not appear in audit response')
            self.assertTrue(stock.code_ciphertext not in response.text,'Ciphertext must not appear in audit response')
            self.assertTrue(stock.code_fingerprint not in response.text,'Fingerprint must not appear in audit response')
        for event in response.json()['events']:
            self.assertEqual(event['source'],'MOCK')
            self.assertNotIn('password',event);self.assertNotIn('code',event)

    def test_fallback_transaction_failure_is_distinct_from_factory_failure(self):
        from sqlalchemy import event
        self.checkout();self.pay()
        def fail(*args):raise RuntimeError('private database detail')
        event.listen(MockHotspotVoucher,'before_insert',fail)
        try:self.assertEqual(self.process().status_code,503)
        finally:event.remove(MockHotspotVoucher,'before_insert',fail)
        failure=next(e for e in self.events() if e.action=='FALLBACK_FAILED')
        self.assertEqual(failure.reason,'ALLOCATION_TRANSACTION_FAILED')
        self.assertEqual(self.count(VoucherInventory),0)
        self.assertNotIn('FALLBACK_COMPLETED',[e.action for e in self.events()])
        self.assertEqual(self.process().status_code,200);self.assertEqual(self.count(VoucherInventory),1)

    def test_reservation_rollback_release_ledger(self):
        from sqlalchemy import event
        self.stock();self.checkout();self.pay()
        def fail(*args):raise RuntimeError('private detail')
        event.listen(MockHotspotVoucher,'before_insert',fail)
        try:self.assertEqual(self.process().status_code,503)
        finally:event.remove(MockHotspotVoucher,'before_insert',fail)
        self.assertIn('STOCK_RELEASED',[e.action for e in self.events()])
        self.assertNotIn('STOCK_ALLOCATED',[e.action for e in self.events()])
        with self.factory() as s:self.assertEqual(s.scalar(select(VoucherInventory.status)),'AVAILABLE')
        self.assertEqual(self.process().status_code,200);self.assertEqual(self.adapter.calls,1)

    def test_invalid_stock_fails_closed_then_retry_uses_fallback(self):
        self.stock()
        with self.factory() as s:
            stock=s.scalar(select(VoucherInventory));stock.user_group_id=999;s.commit()
        self.checkout();self.pay();self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.adapter.calls,1);self.assertIn('STOCK_INVALIDATED',[e.action for e in self.events()])
        self.assertEqual(self.process().status_code,200);self.assertEqual(self.adapter.calls,2)

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLInventoryReliabilityTests(InventoryReliabilityTests):
    postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
    def test_external_row_lock_defers_without_fallback_and_retries(self):
        self.stock();self.checkout();self.pay()
        with self.factory() as locker:
            locker.scalar(select(VoucherInventory).with_for_update())
            self.assertEqual(self.process().status_code,503)
            self.assertEqual(self.adapter.calls,1)
            actions=[e.action for e in self.events()]
            self.assertIn('STOCK_LOCKED',actions);self.assertNotIn('FALLBACK_REQUESTED',actions)
            self.assertEqual(self.count(MockHotspotVoucher),0)
            locker.rollback()
        self.assertEqual(self.process().status_code,200);self.assertEqual(self.adapter.calls,1)
        self.assertEqual(self.state()['order']['allocation_source'],'INVENTORY')
    def test_package_lock_defers(self):
        from app.services.inventory_audit import coordinate
        self.checkout();self.pay()
        with self.factory() as locker:
            coordinate(locker,'7HARI_25GB')
            self.assertEqual(self.process().status_code,503);self.assertEqual(self.adapter.calls,0)
            locker.rollback()
        self.assertEqual(self.process().status_code,200)
