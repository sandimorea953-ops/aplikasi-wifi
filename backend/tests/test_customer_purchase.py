"""M4 customer purchase: VOUCHER ONLY. Historical accounts are regression fixtures."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import unittest
import uuid

from fastapi import HTTPException
from sqlalchemy import select, func
from unittest.mock import patch

from app.api.bot import get_transport
from app.core.admin_auth import hash_admin_password
from app.core.security import is_valid_hotspot_password
from app.db.models import (Order, Payment, VoucherInventory, VoucherPurchase, BotConversation,
    BotMessage, BotOutbox, MockProvisioningRequest, MockHotspotVoucher, MockCredentialDelivery, InventoryLedger)
from app.integrations.ruijie_mock import MockCredentialRecipient, MockVoucherUnavailable
import test_bot
import test_customer_purchase_legacy as history
import test_voucher_purchase as vouchers


class ReceivingMockCustomer(MockCredentialRecipient):
    """Test recipient consumes a SecretStr; never prints or sends its value."""
    def __init__(self):self.fail=False;self.received={}
    def deliver(self, identifier, username, password):
        if self.fail:raise MockVoucherUnavailable('mock recipient unavailable')
        self.received[identifier]=password
        return super().deliver(identifier,username,password)


class CustomerPurchaseTests(unittest.TestCase):
    postgres_url=None
    @classmethod
    def setUpClass(cls):cls.admin_hash=hash_admin_password('isolated-admin-test-only!')
    def make_client(self):
        client=history.LegacyAccountRegressionTests.make_client(self)
        self.config=self.config.model_copy(update={'bot_legacy_account_test_enabled':False})
        client.app.state.settings=self.config
        self.adapter=vouchers.CountingVoucher();self.recipient=ReceivingMockCustomer()
        return client
    def setUp(self):test_bot.BotTests.setUp(self)
    def new_session(self):
        response=self.client.post('/bot/voucher-sessions',headers=self.operator,json={'label':'M4 voucher customer'})
        self.assertEqual(response.status_code,200)
        self.session_id=response.json()['id'];self.token=response.json()['token']
    headers_bot=test_bot.BotTests.headers_bot
    endpoint=test_bot.BotTests.endpoint
    say=test_bot.BotTests.say
    state=test_bot.BotTests.state
    pay=test_bot.BotTests.pay
    process=test_bot.BotTests.process
    count=test_bot.BotTests.count
    admin=history.LegacyAccountRegressionTests.admin
    notification=history.LegacyAccountRegressionTests.notification
    stock=vouchers.VoucherPurchaseTests.stock
    test_catalog_matches_database_public_and_bot_without_client_prices=history.LegacyAccountRegressionTests.test_catalog_matches_database_public_and_bot_without_client_prices
    def checkout(self, code='14HARI_50GB'):
        self.say('MENU');catalog=self.say('Beli Paket');self.assertIn(code,catalog)
        summary=self.say(code);self.assertIn('konfirmasi',summary)
        self.assertEqual(self.state()['state'],'CONFIRM');self.assertNotIn('username',self.state())
        self.say('konfirmasi');return uuid.UUID(self.state()['order']['order_id'])

    def test_50gb_voucher_service_chain_and_code_delivery(self):
        with (patch('httpx.HTTPTransport',side_effect=AssertionError('External HTTP forbidden')),
                patch('app.integrations.whatsapp.MetaTransport.send',side_effect=AssertionError('Real WhatsApp forbidden')),
                patch('app.integrations.ruijie_production.ProductionRuijieProvisioner.prepare',side_effect=AssertionError('Real WiFi forbidden'))):
            order=self.checkout();self.assertEqual(self.state()['order']['amount_idr'],65000)
            self.assertEqual(self.notification().status_code,200);self.assertEqual(self.process().status_code,200)
            snapshot=self.state();self.assertEqual(snapshot['order']['stage'],'MOCK_DELIVERED')
            self.assertEqual(snapshot['order']['kind'],'VOUCHER_PURCHASE')
        code_response=self.client.get(self.endpoint('/vouchers/'+snapshot['order']['voucher_id']+'/mock-code'),headers=self.headers_bot())
        self.assertEqual(code_response.status_code,200)
        value=code_response.json()['code']
        self.assertTrue(is_valid_hotspot_password(value))
        self.assertEqual(len(self.recipient.received),1)
        self.assertTrue(next(iter(self.recipient.received.values())).get_secret_value()==value)
        self.assertTrue(value not in json.dumps(snapshot) and value not in json.dumps(self.admin(order)))
        self.assertEqual(code_response.headers['cache-control'],'no-store')
        self.assertEqual(self.adapter.calls,1)
        for model in (Order,Payment,VoucherPurchase,VoucherInventory,MockProvisioningRequest,MockHotspotVoucher,MockCredentialDelivery):self.assertEqual(self.count(model),1)

    def test_existing_stock_allocation_does_not_create_another_voucher(self):
        self.assertEqual(self.stock('14HARI_50GB').status_code,200)
        with self.factory() as s:existing=s.scalar(select(VoucherInventory.id))
        order=self.checkout();self.pay();self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.adapter.calls,1);self.assertEqual(self.state()['order']['allocation_source'],'INVENTORY')
        with self.factory() as s:
            stock=s.get(VoucherInventory,existing);self.assertEqual(stock.allocated_order_id,order)
            self.assertEqual(s.scalar(select(VoucherPurchase.inventory_id)),existing)

    def test_duplicate_callback_and_parallel_fulfillment(self):
        self.checkout()
        with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(lambda _:self.notification(event_id='m4-one-payment'),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(lambda _:self.process(),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        self.assertEqual(self.adapter.calls,1);self.assertEqual(len(self.recipient.received),1)
        self.assertEqual(self.count(VoucherInventory),1);self.assertEqual(self.count(MockProvisioningRequest),1)
        with self.factory() as s:self.assertEqual(s.scalar(select(func.count()).select_from(BotOutbox).where(BotOutbox.kind=='VOUCHER')),1)

    def test_empty_stock_factory_failure_is_actionable_and_retry_reuses_order(self):
        order=self.checkout();self.pay();self.adapter.fail=True
        self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.count(VoucherInventory),0)
        detail=self.admin(order);self.assertTrue(detail['payments'][0]['verified'])
        self.assertTrue(detail['fulfillment']['requires_attention'])
        self.assertEqual(detail['fulfillment']['stage'],'ALLOCATION_FAILED')
        with self.factory() as s:self.assertIn('FALLBACK_FAILED',s.scalars(select(InventoryLedger.action)).all())
        self.adapter.fail=False;self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.count(Order),1);self.assertEqual(self.count(VoucherInventory),1)
        self.assertEqual(self.state()['order']['allocation_source'],'RUIJIE_MOCK_CREATED')

    def test_credential_delivery_retry_does_not_allocate_stock_twice(self):
        order=self.checkout();self.pay();self.recipient.fail=True
        self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.admin(order)['fulfillment']['stage'],'DELIVERY_FAILED')
        self.recipient.fail=False
        for _ in range(2):self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.adapter.calls,1);self.assertEqual(len(self.recipient.received),1)
        self.assertEqual(self.count(VoucherInventory),1);self.assertEqual(self.count(MockCredentialDelivery),1)

    def test_final_notification_failure_is_not_completed_and_retries_same_outbox(self):
        order=self.checkout();self.pay()
        class Fail:
            def deliver(self,*args):raise RuntimeError('mock message unavailable')
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_transport]=lambda:Fail()
        self.assertEqual(self.process().status_code,503)
        self.assertEqual(self.state()['order']['stage'],'DELIVERY_FAILED')
        self.assertTrue(self.admin(order)['fulfillment']['requires_attention'])
        module.dependency_overrides.pop(get_transport)
        self.assertEqual(self.process().status_code,200)
        self.assertEqual(self.adapter.calls,1);self.assertEqual(len(self.recipient.received),1)

    def test_invalid_signature_amount_reference_and_order_do_not_allocate(self):
        self.checkout()
        for changes in ({'signature':False},{'amount_idr':1},{'reference':'sim-doku-'+'0'*32},{'order_id':str(uuid.uuid4())}):
            self.assertIn(self.notification(**changes).status_code,(403,404,409))
        self.assertEqual(self.process().status_code,409);self.assertEqual(self.adapter.calls,0)
        self.assertEqual(self.count(VoucherInventory),0)

    def test_terminal_payments_and_late_success_never_allocate(self):
        for status in ('FAILED','EXPIRED','CANCELLED'):
            self.new_session();self.checkout()
            self.assertEqual(self.notification(status=status).status_code,200)
            self.assertEqual(self.notification().status_code,409)
            self.assertEqual(self.process().status_code,409)
        self.assertEqual(self.adapter.calls,0);self.assertEqual(self.count(VoucherInventory),0)

    def test_legacy_create_and_mutations_disabled_for_customer_runtime(self):
        self.assertEqual(self.client.post('/bot/sessions',headers=self.operator,json={'label':'Not a customer account'}).status_code,410)
        token='isolated-historical-capability'
        with self.factory() as s:
            row=BotConversation(purchase_flow='LEGACY',token_hash=hashlib.sha256(token.encode()).hexdigest(),label='Historical fixture')
            s.add(row);s.commit();identifier=str(row.id)
        headers={**self.operator,'X-Bot-Session':token};root='/bot/sessions/'+identifier
        self.assertEqual(self.client.get(root,headers=headers).status_code,200)
        for path,body in [('/messages',{'message_id':'no-legacy-buy','text':'paket'}),('/simulate-payment',{'status':'SUCCESS','event_id':'no-account-pay'}),('/process',{}),('/mock-exhaustion',{'simulation_exhausted':True,'event_id':'no-renewal'}),('/verify-ownership',{'key':'not-a-proof'})]:
            self.assertEqual(self.client.post(root+path,headers=headers,json=body).status_code,410)
        self.assertEqual(self.count(Order),0);self.assertEqual(self.count(BotMessage),0)
        # A test-fixture switch cannot reopen this path in a development runtime.
        self.client.app.state.settings=self.config.model_copy(update={'environment':'development','bot_legacy_account_test_enabled':True})
        from app.services.bot import ensure_legacy_fixture
        with self.assertRaises(HTTPException):ensure_legacy_fixture(self.client.app.state.settings)

    def test_customer_never_supplies_username_and_account_renewal_is_not_a_purchase_action(self):
        self.checkout()
        self.assertNotIn('username',self.state())
        self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json={'simulation_exhausted':True,'event_id':'no-account-renewal'}).status_code,409)
        with self.factory() as s:
            self.assertIsNone(s.get(BotConversation,uuid.UUID(self.session_id)).username)
        self.assertEqual(self.admin(uuid.UUID(self.state()['order']['order_id']))['fulfillment']['flow'],'VOUCHER')


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLCustomerPurchaseTests(CustomerPurchaseTests):
    postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
