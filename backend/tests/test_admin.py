import os
import unittest
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, func
from app.core.admin_auth import hash_admin_password, verify_admin_password
from app.db.models import Payment, DokuMockEvent, Order
from app.main import create_app
import test_orders

class AdminTests(unittest.TestCase):
    postgres_url = None
    @classmethod
    def setUpClass(cls):
        cls.password = 'test-only-admin-password!'
        cls.password_hash = hash_admin_password(cls.password)
    def make_client(self):
        app = create_app(self.settings.model_copy(update={'environment':'test','admin_enabled':True,'admin_username':'administrator','admin_password_hash':SecretStr(self.password_hash)}))
        app.state.session_factory = self.factory
        return TestClient(app)
    def setUp(self):
        test_orders.OrderTests.setUp(self)
        self.auth = ('administrator', self.password)
    def post(self):
        return self.client.post('/orders',json=self.payload,headers=self.headers)
    def get(self,path):
        return self.client.get('/admin'+path,auth=self.auth)
    def test_auth_all_routes_and_bot_key_rejected(self):
        for path in ['/me','/settings','/overview','/orders','/payments','/vouchers','/packages','/inventory','/ruijie-readiness','/network-devices','/network-clients','/ruijie/reconciliation']:
            client=self.make_client()
            self.assertEqual(client.get('/admin'+path,headers={'X-API-Key':self.key}).status_code,401)
            self.assertEqual(client.get('/admin'+path,auth=self.auth).status_code,200)
            self.assertEqual(client.get('/admin'+path,auth=('administrator','wrong')).status_code,401)

    def test_ruijie_reconciliation_summary_endpoint(self):
        response = self.get('/ruijie/reconciliation')
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data['status'], 'M19_4_CATALOG_AND_PROFILE_VERIFIED')
        self.assertEqual(data['authentication']['status'], 'VERIFIED')
        self.assertEqual(data['cloud_inventory']['pilot_vouchers_found_in_cloud'], 40)
        self.assertEqual(data['cloud_inventory']['pilot_reconciliation_percentage'], 100.0)
        self.assertEqual(data['local_production_vault']['sale_eligible_count'], 39)
    def test_inventory_ledger_projection_has_no_secret_fields(self):
        response=self.get('/inventory')
        self.assertEqual(response.status_code,200,response.text)
        data=response.json();self.assertEqual(data['mode'],'MOCK');self.assertEqual(len(data['items']),8)
        self.assertFalse(data['history_complete']);self.assertEqual(data['events'],[])
        self.assertEqual(self.get('/inventory?page_size=100').status_code,422)
        self.assertEqual(self.get('/inventory?package=invalid').status_code,422)
        self.assertNotIn('ciphertext',response.text);self.assertNotIn('password',response.text)
        self.assertEqual(self.client.post('/admin/inventory',auth=self.auth).status_code,405)

    def test_ruijie_readiness_readonly_and_no_secret_or_database_mutation(self):
        from sqlalchemy import inspect,text
        with self.factory() as session:
            names=inspect(session.bind).get_table_names()
            before={name:session.scalar(text('SELECT count(*) FROM "'+name+'"')) for name in names}
        response=self.get('/ruijie-readiness');self.assertEqual(response.status_code,200)
        data=response.json();self.assertEqual(data['mode'],'MOCK/DRY_RUN');self.assertEqual(len(data['profiles']),8)
        self.assertFalse(data['flags']['production_create_enabled']);self.assertFalse(data['flags']['live_transport_enabled'])
        def keys(value):
            if isinstance(value,dict):
                for key,item in value.items():
                    yield key
                    yield from keys(item)
            elif isinstance(value,list):
                for item in value:yield from keys(item)
        for forbidden in ['accessToken','voucherCode','codeNo','password_ciphertext','code_ciphertext']:
            self.assertNotIn(forbidden,set(keys(data)))
        with self.factory() as session:
            self.assertEqual(before,{name:session.scalar(text('SELECT count(*) FROM "'+name+'"')) for name in names})
        self.assertEqual(self.client.post('/admin/ruijie-readiness',auth=self.auth).status_code,405)

    def test_disabled_and_tls(self):
        app=create_app(self.settings.model_copy(update={'environment':'test'}))
        self.assertEqual(TestClient(app).get('/admin/me',auth=self.auth).status_code,503)
        config=self.settings.model_copy(update={'environment':'production','admin_enabled':True,'admin_username':'administrator','admin_password_hash':SecretStr(self.password_hash)})
        app=create_app(config)
        self.assertEqual(TestClient(app).get('/admin/me',auth=self.auth).status_code,403)
        self.assertEqual(TestClient(app,base_url='https://localhost').get('/admin/me',auth=self.auth).status_code,200)
    def test_limiter_and_hash(self):
        self.assertTrue(verify_admin_password(self.password,self.password_hash))
        self.assertFalse(verify_admin_password(self.password,'invalid'))
        for _ in range(5): self.assertEqual(self.client.get('/admin/me',auth=('bad','bad')).status_code,401)
        self.assertEqual(self.get('/me').status_code,429)
    def test_pagination_filters_and_no_write(self):
        order=self.post().json()
        self.assertEqual(self.get('/orders?page_size=1').json()['total'],1)
        self.assertEqual(self.get('/orders?status=PAID').json()['total'],0)
        self.assertEqual(self.get('/orders?q=%25').json()['total'],0)
        for query in ['page=0','page_size=51','status=INVALID','package=INVALID','provider=production']:
            self.assertEqual(self.get('/orders?'+query).status_code,422)
        self.assertEqual(self.get('/orders/'+str(uuid.uuid4())).status_code,404)
        for method in ['post','patch','put','delete']:
            self.assertEqual(getattr(self.client,method)('/admin/orders/'+order['id'],auth=self.auth).status_code,405)
        with self.factory() as session:
            self.assertEqual(session.get(Order,uuid.UUID(order['id'])).status.value,'PENDING_PAYMENT')
    def test_verified_metrics_exclude_simulation(self):
        order=self.post().json()
        with self.factory() as session:
            p=Payment(order_id=uuid.UUID(order['id']),provider='doku_mock',status='SUCCESS',amount_idr=6000,paid_at=datetime.now(timezone.utc))
            session.add(p);session.flush()
            session.add(DokuMockEvent(payment_id=p.id,event_id='event',fingerprint='f'*64,status='SUCCESS'));session.commit()
        result=self.get('/overview');self.assertEqual(result.status_code,200,result.text)
        data=result.json()
        self.assertEqual((data['total_orders'],data['verified_payments'],data['simulation_revenue_idr'],data['real_revenue_idr']),(1,1,6000,0))
        self.assertEqual(sum(p['orders'] for p in data['chart']),1)
        self.assertEqual(sum(p['verified_payments'] for p in data['chart']),1)
        self.assertTrue(self.get('/payments?status=PAID').json()['items'][0]['verified'])
    def test_unverified_paid_not_counted(self):
        order=self.post().json()
        with self.factory() as session:
            session.add(Payment(order_id=uuid.UUID(order['id']),provider='doku_mock',status='SUCCESS',amount_idr=6000,paid_at=datetime.now(timezone.utc)));session.commit()
        self.assertEqual(self.get('/overview').json()['verified_payments'],0)
        self.assertEqual(self.get('/payments?status=PAID').json()['total'],0)
    def test_allowlists_cors_cache(self):
        order=self.post().json()
        for path in ['/settings','/orders','/orders/'+order['id'],'/payments','/vouchers','/packages','/overview']:
            response=self.get(path);self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.headers['cache-control'],'no-store')
            self.assertNotIn('access-control-allow-origin',response.headers)
            for private in [self.key,self.password,self.password_hash,'password_ciphertext','request_hash','idempotency_key','whatsapp_number']:
                self.assertNotIn(private,response.text)
        self.assertEqual(len(self.get('/packages').json()),8)
        with self.assertRaises(ValueError): create_app(self.settings.model_copy(update={'admin_allowed_origins':['*']}))
    def test_parallel_reads_do_not_change_orders(self):
        self.post()
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses=list(pool.map(lambda _:self.get('/overview'),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses))
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Order)),1)

    def test_voucher_outbox_metadata_never_contains_ciphertext(self):
        from cryptography.fernet import Fernet
        from app.db.models import HotspotCredential, MockProvisioningRequest, MockHotspotVoucher, MockCredentialDelivery
        order_id=uuid.UUID(self.post().json()['id'])
        ciphertext=Fernet(Fernet.generate_key()).encrypt(b'abc123').decode()
        with self.factory() as session:
            payment=Payment(order_id=order_id,provider='doku_mock',status='SUCCESS',amount_idr=6000)
            session.add(payment);session.flush()
            job=MockProvisioningRequest(order_id=order_id,payment_id=payment.id,status='MOCK_COMPLETED',attempts=2)
            session.add(job);session.flush()
            voucher=MockHotspotVoucher(order_id=order_id,job_id=job.id,username='mock_test',password_ciphertext=ciphertext,
                package_code='8JAM_2GB',user_group_id=430324,quota_mb=2048,duration_minutes=480,speed_mbps=5,max_devices=1)
            session.add(voucher);session.flush()
            session.add(MockCredentialDelivery(voucher_id=voucher.id,status='MOCK_QUEUED'))
            credential=HotspotCredential(order_id=order_id,username='record_only',_password_ciphertext=ciphertext,provisioning_status='PENDING')
            session.add(credential);session.commit()
        for path in ['/vouchers','/vouchers?mode=PRODUCTION','/provisioning-jobs','/deliveries']:
            response=self.get(path);self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['total'],1)
            self.assertNotIn(ciphertext,response.text);self.assertNotIn('abc123',response.text)
            self.assertNotIn('password',response.text)
            self.assertEqual(self.client.get('/admin'+path).status_code,401)
        self.assertEqual(self.get('/vouchers').json()['items'][0]['user_group_id'],430324)
        self.assertEqual(self.get('/vouchers?mode=PRODUCTION').json()['items'][0]['mode'],'PRODUCTION_RECORD')
        self.assertEqual(self.get('/provisioning-jobs').json()['items'][0]['attempts'],2)

    def test_explicit_cors_and_loopback_restriction(self):
        config=self.settings.model_copy(update={'environment':'test','admin_enabled':True,'admin_username':'administrator',
            'admin_password_hash':SecretStr(self.password_hash),'admin_allowed_origins':['http://127.0.0.1:5174']})
        client=TestClient(create_app(config))
        good=client.get('/admin/me',auth=self.auth,headers={'Origin':'http://127.0.0.1:5174'})
        self.assertEqual(good.headers['access-control-allow-origin'],'http://127.0.0.1:5174')
        bad=client.get('/admin/me',auth=self.auth,headers={'Origin':'https://example.invalid'})
        self.assertNotIn('access-control-allow-origin',bad.headers)
        dev=TestClient(create_app(config.model_copy(update={'environment':'development'})))
        self.assertEqual(dev.get('/admin/me',auth=self.auth).status_code,403)

    def test_no_secrets_in_application_logs(self):
        import io, logging
        stream=io.StringIO();handler=logging.StreamHandler(stream);logger=logging.getLogger()
        logger.addHandler(handler)
        try:
            self.get('/settings')
            self.client.get('/admin/me',auth=('administrator','invalid-secret-value'))
        finally: logger.removeHandler(handler)
        for value in [self.password,self.password_hash,self.key,'invalid-secret-value']:
            self.assertNotIn(value,stream.getvalue())

    def test_network_inventory_is_mock_scoped_readonly_and_not_voucher_devices(self):
        devices=self.get('/network-devices');clients=self.get('/network-clients')
        self.assertEqual(devices.status_code,200,devices.text);self.assertEqual(clients.status_code,200,clients.text)
        self.assertEqual(devices.json()['source'],'MOCK');self.assertEqual(devices.json()['collection_kind'],'NETWORK_DEVICES')
        self.assertFalse(devices.json()['live_transport_active']);self.assertEqual(devices.json()['items'][0]['online_status'],'UNKNOWN')
        self.assertEqual(clients.json()['verification_status'],'ASSOCIATION_UNVERIFIED')
        self.assertTrue(all(c['remote_voucher_uuid'] is None and '**' in c['mac'] for c in clients.json()['items']))
        self.assertIsNone(clients.json()['observed_at']);self.assertEqual(clients.headers['cache-control'],'no-store')
        self.assertEqual(self.get('/network-devices?common_type=unsupported').status_code,422)
        self.assertEqual(self.get('/network-clients?page_size=999').status_code,422)
        self.assertEqual(self.client.post('/admin/network-devices',auth=self.auth).status_code,405)
        for forbidden in ['accessToken','password','voucherCode']:self.assertNotIn(forbidden,clients.text)
    def test_live_network_requested_without_permit_never_dispatches_or_falls_back(self):
        from unittest.mock import patch
        app=self.client.app
        app.state.settings=app.state.settings.model_copy(update={'ruijie_open_api_transport_mode':'LIVE','ruijie_open_api_readonly_enabled':True})
        with patch('httpx.HTTPTransport') as wire:
            response=self.get('/network-clients');self.assertEqual(response.status_code,503)
            wire.assert_not_called();self.assertNotIn('items',response.json())

    def test_admin_unbind_tickets_and_vault_summary(self):
        from app.domain.customer_store import get_customer_store
        store = get_customer_store()
        store.clear_all()
        req_id = store.create_unbind_request(
            customer_phone="62895618314660",
            voucher_code="VC-TEST-ADMIN-01",
            mac_address="00:1A:2B:3C:D4:E5",
            action_token="TOK-ADM",
            status="UNBIND_REQUESTED",
            notes="Customer initial request",
        )
        # 1. Unauthenticated gets 401
        self.assertEqual(self.client.get('/admin/unbind-tickets').status_code, 401)
        self.assertEqual(self.client.get('/admin/customer-vault-summary').status_code, 401)

        # 2. Authenticated gets 200
        res = self.get('/unbind-tickets')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreaterEqual(data['total'], 1)
        self.assertEqual(data['items'][0]['request_id'], req_id)

        # 3. Detail
        res_det = self.get(f'/unbind-tickets/{req_id}')
        self.assertEqual(res_det.status_code, 200)
        self.assertEqual(res_det.json()['voucher_code'], 'VC-TEST-ADMIN-01')

        # 4. Vault summary
        res_sum = self.get('/customer-vault-summary')
        self.assertEqual(res_sum.status_code, 200)
        sum_data = res_sum.json()
        self.assertIn('vault_storage', sum_data)
        self.assertGreaterEqual(sum_data['unbind_tickets']['total'], 1)

        # 5. Start processing
        res_proc = self.client.post(f'/admin/unbind-tickets/{req_id}/start?operator_id=OP-ADMIN', auth=self.auth)
        self.assertEqual(res_proc.status_code, 200)
        self.assertEqual(res_proc.json()['ticket']['status'], 'UNBIND_PROCESSING')

        # 6. Verify and complete
        res_comp = self.client.post(f'/admin/unbind-tickets/{req_id}/verify-and-complete?operator_id=OP-ADMIN', auth=self.auth)
        self.assertEqual(res_comp.status_code, 200)
        self.assertTrue(res_comp.json()['verified'])
        self.assertEqual(res_comp.json()['ticket']['status'], 'COMPLETED_VERIFIED')

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLAdminTests(AdminTests):
    postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
