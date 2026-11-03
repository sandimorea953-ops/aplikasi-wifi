"""M7 offline acceptance: real services/migrations, fake provider only."""
import os,uuid,json,base64
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import unittest
import httpx
from fastapi import HTTPException
from sqlalchemy import select,func
from app.db.models import (MockHotspotVoucher,NotificationJob,VoucherTelemetryMock,NetworkObservationMock,Order,now)
from app.domain.m7 import Usage,NetworkSnapshot,vendor_usage_page
from app.services import self_service,notifications,network_intelligence as network,bot
from app.integrations.whatsapp.cloud import CloudApiOfflineAdapter
from test_voucher_operations import VoucherCustomerFixture


class M7Tests(VoucherCustomerFixture):
    def voucher(self,code='14HARI_50GB'):
        self.checkout(code);self.assertEqual(self.pay().status_code,200);self.assertEqual(self.process().status_code,200)
        return uuid.UUID(self.state()['order']['voucher_id'])
    def activate(self,voucher,age=timedelta(days=13)):
        at=now()-age
        r=self.client.post(self.endpoint('/vouchers/'+str(voucher)+'/mock-activation'),headers=self.headers_bot(),json={'activated_at':at.isoformat(),'event_id':'activation-'+voucher.hex})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def consent(self,operational=True,marketing=True):
        r=self.client.post(self.endpoint('/notification-preferences'),headers=self.headers_bot(),json={'operational':operational,'marketing':marketing})
        self.assertEqual(r.status_code,200,r.text)
    def tick(self,template=True):return self.client.post('/bot/mock-scheduler/tick',headers=self.operator,json={'template_available':template})
    def jobs(self):return self.client.get(self.endpoint('/notifications'),headers=self.headers_bot()).json()['items']
    def adapter(self,status=200):return CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(status,json={'messages':[{'id':'fake-'+uuid.uuid4().hex}]})))
    def admin_headers(self):return {'Authorization':'Basic '+base64.b64encode(b'isolated-admin:isolated-admin-test-only!').decode()}
    def snapshot(self,key='sample',state='ONLINE',observed=None):
        stamp=observed or now()
        return NetworkSnapshot(snapshot_key=key,network_id=self.config.ruijie_open_api_group_id,
            tenant_id=self.config.ruijie_open_api_expected_tenant_id,observed_at=stamp,
            devices=[{'device_id':'fake-gateway','kind':'Gateway','alias':'Gateway MOCK','model':'EG310GH-P-E','status':state,'observed_at':stamp,'cpu_percent':20,'memory_percent':40,'wan':'UP','lan':'UP','poe_available':None,'restart_count':0}],
            online_clients=0,upload_mb=100,download_mb=200,flow_unit_verified=True,traffic_period='LAST_24_HOURS')

    def test_unused_activation_owned_usage_and_independent_repurchase(self):
        old=self.voucher();r=self.client.get(self.endpoint('/vouchers/'+str(old)+'/usage'),headers=self.headers_bot())
        self.assertEqual(r.json()['status'],'UNUSED');self.assertIsNone(r.json()['expires_at'])
        self.activate(old);self.assertIn('IN_USE',self.say('cek kuota'))
        new=self.voucher('8JAM_2GB')
        r=self.client.get(self.endpoint('/vouchers/'+str(new)+'/usage'),headers=self.headers_bot())
        self.assertEqual(r.json()['status'],'UNUSED');self.assertIsNone(r.json()['activated_at'])
        self.assertIn(str(old),self.say('cek masa aktif'));self.assertIn(str(new),self.say('cek masa aktif'))
        self.say('voucher '+str(old));self.assertIn('IN_USE',self.say('cek kuota'))
        self.new_session();self.assertEqual(self.client.get(self.endpoint('/vouchers/'+str(old)+'/usage'),headers=self.headers_bot()).status_code,404)
    def test_quota_unknown_unlimited_anomaly_stale_partial(self):
        identifier=self.voucher()
        with self.factory() as session:
            actor=session.get(__import__('app.db.models',fromlist=['BotConversation']).BotConversation,uuid.UUID(self.session_id))
            for used,total,unlimited,remaining,anomaly in [(1024,51200,False,50176,False),(None,51200,False,None,False),(0,0,True,None,False),(0,0,False,None,True),(99999,51200,False,None,True)]:
                value=Usage(voucher_id=identifier,status='IN_USE',total_mb=total,used_mb=used,units_verified=True,unlimited_verified=unlimited,observed_at=now())
                result=self_service.save_usage(session,self.config,actor,value)
                self.assertEqual(result['remaining_mb'],remaining);self.assertEqual(bool(result['anomalies']),anomaly)
                if unlimited:self.assertEqual(result['quota_label'],'Tidak dibatasi')
            value.collection_status='PARTIAL';value.observed_at=now();result=self_service.save_usage(session,self.config,actor,value)
            self.assertIsNone(result['remaining_mb'])
            result=self_service.usage(session,self.config,actor,identifier,now()+timedelta(hours=1))
            self.assertEqual(result['freshness_status'],'STALE');self.assertEqual(result['status'],'UNKNOWN')
            telemetry=session.get(VoucherTelemetryMock,identifier);telemetry.payload='{}';session.commit()
            with self.assertRaises(HTTPException) as error:self_service.usage(session,self.config,actor,identifier)
            self.assertEqual(error.exception.status_code,503)
    def test_vendor_nesting_ambiguous_timestamps_and_codes_never_projected(self):
        identifier=uuid.uuid4()
        raw={'voucherData':{'code':0,'count':2,'list':[{'uuid':'fixture','status':'2','quota':100,'usedQuota':10,'expiryTime':'ambiguous','voucherCode':'fixture-not-a-customer-code'}]}}
        value=vendor_usage_page(raw,voucher_uuid='fixture',local_id=identifier,units_verified=True,observed_at=now())
        self.assertEqual(value.collection_status,'PARTIAL');self.assertIsNone(value.expires_at)
        self.assertNotIn('voucherCode',value.model_dump_json())
        with self.assertRaises(ValueError):vendor_usage_page({'list':[]},voucher_uuid='fixture',local_id=identifier)
    def test_reminder_concurrent_single_send_and_buy_not_an_order(self):
        identifier=self.voucher();self.activate(identifier);self.consent()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:self.tick(),range(4)))
        self.assertTrue(all(r.status_code==200 for r in results))
        jobs=self.jobs();self.assertEqual(len(jobs),1);self.assertEqual(jobs[0]['attempts'],1);self.assertEqual(jobs[0]['status'],'SENT')
        action=jobs[0]['actions'][0]['id']
        for _ in range(2):self.assertIn('belum membuat order',self.say(action))
        self.assertEqual(self.count(Order),1)
        self.say('14HARI_50GB');self.say('konfirmasi');self.pay();self.process()
        self.assertEqual(self.count(MockHotspotVoucher),2)
        self.assertEqual(self.client.get(self.endpoint('/vouchers/'+str(identifier)+'/usage'),headers=self.headers_bot()).json()['status'],'IN_USE')
    def test_not_now_and_forged_cross_owner_actions(self):
        identifier=self.voucher();self.activate(identifier);self.consent();self.tick();job=self.jobs()[0]
        action=job['actions'][1]['id']
        self.assertIn('Tidak Sekarang',self.say(action));self.assertEqual(self.count(Order),1)
        r=self.client.post(self.endpoint('/notifications/action'),headers=self.headers_bot(),json={'action_id':job['actions'][0]['id']})
        self.assertEqual(r.status_code,409)
        self.new_session()
        r=self.client.post(self.endpoint('/notifications/action'),headers=self.headers_bot(),json={'action_id':action})
        self.assertEqual(r.status_code,403)
    def test_short_duration_optout_unknown_expiry_no_reminder(self):
        for code in ('8JAM_2GB','1HARI_5GB'):
            identifier=self.voucher(code);self.activate(identifier,age=timedelta(minutes=1));self.consent();self.tick()
        self.assertEqual(len(self.jobs()),0)
        identifier=self.voucher();self.activate(identifier);self.consent(False,False);self.tick();self.assertEqual(len(self.jobs()),0)
    def test_template_missing_retry_and_expiry_change(self):
        identifier=self.voucher();self.activate(identifier);self.consent();self.tick(False)
        self.assertEqual(self.jobs()[0]['status'],'RETRY_PENDING');self.assertEqual(self.jobs()[0]['attempts'],0)
        with self.factory() as session:
            row=session.get(VoucherTelemetryMock,identifier);value=Usage.model_validate_json(row.payload)
            value.expires_at+=timedelta(days=1);value.observed_at=now();row.payload=value.model_dump_json();session.commit()
        self.tick();statuses=[j['status'] for j in self.jobs()]
        self.assertIn('CANCELLED',statuses);self.assertIn('SCHEDULED',statuses)
    def test_timeout_restart_and_sent_not_delivered(self):
        identifier=self.voucher();self.activate(identifier);self.consent()
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        from app.api.meta_fake import get_cloud_adapter
        module.dependency_overrides[get_cloud_adapter]=lambda:CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(_ for _ in ()).throw(httpx.ReadTimeout('private upstream'))))
        self.tick();self.assertEqual(self.jobs()[0]['status'],'FAILED');self.tick();self.assertEqual(self.jobs()[0]['attempts'],1)
    def test_network_alert_transition_budget_stale_and_admin_authorization(self):
        headers=self.admin_headers()
        value=self.snapshot()
        r=self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=json.loads(value.model_dump_json()));self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=json.loads(value.model_dump_json())).status_code,200)
        with self.factory() as session:
            row=session.scalar(select(NetworkObservationMock));row.created_at-=timedelta(seconds=120);session.commit()
        value=self.snapshot('next','OFFLINE');r=self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=json.loads(value.model_dump_json()));self.assertEqual(r.status_code,200,r.text)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.kind=='NETWORK_ALERT')),1)
            result=network.overview(session,self.config,now()+timedelta(hours=1));self.assertEqual(result['devices'][0]['status'],'UNKNOWN')
        self.assertIn('Akses ditolak',self.say('status jaringan'))
        self.assertEqual(self.client.post('/admin/m7/commands',headers=self.operator,json={'command':'GATEWAY','confirmed':True}).status_code,401)
        for command in network.COMMANDS:
            self.assertEqual(self.client.post('/admin/m7/commands',headers=headers,json={'command':command,'confirmed':True}).status_code,200)
        self.assertEqual(self.client.post('/admin/m7/commands',headers=headers,json={'command':'KICK','confirmed':True}).status_code,403)
    def test_support_case_preferences_and_never_live(self):
        with patch('httpx.HTTPTransport',side_effect=AssertionError('No sockets')):
            self.assertIn('Kasus MOCK',self.say('internet lambat'));self.assertIn('default nonaktif',self.say('pengaturan notifikasi'))
            self.assertEqual(self.tick().status_code,200)
    def test_delivery_receipt_and_operational_template_without_marketing(self):
        identifier=self.voucher();self.activate(identifier);self.consent(True,False);self.tick()
        job=self.jobs()[0];self.assertEqual(job['status'],'SENT');self.assertEqual(job['actions'],[])
        self.assertNotIn('Beli',job['message']);self.assertNotIn('Voucher baru',job['message'])
        r=self.client.post(self.endpoint('/notifications/'+job['id']+'/mock-status'),headers=self.headers_bot(),json={'status':'delivered'})
        self.assertEqual(r.json()['status'],'DELIVERED');self.tick();self.assertEqual(self.jobs()[0]['attempts'],1)
    def test_optout_and_expiry_at_execution_invalidate_job(self):
        identifier=self.voucher();self.activate(identifier);self.consent()
        with self.factory() as session:
            notifications.plan(session,self.config,now())
        self.consent(False,False);self.tick();self.assertEqual(self.jobs()[0]['status'],'CANCELLED')
    def test_rate_limit_retry_cooldown_and_restart(self):
        identifier=self.voucher();self.activate(identifier);self.consent()
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        from app.api.meta_fake import get_cloud_adapter
        module.dependency_overrides[get_cloud_adapter]=lambda:CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(429,headers={'Retry-After':'60'})))
        self.tick();job=self.jobs()[0];self.assertEqual(job['status'],'RETRY_PENDING');self.assertEqual(job['attempts'],1)
        self.tick();self.assertEqual(self.jobs()[0]['attempts'],1)
        with self.factory() as session:
            row=session.get(NotificationJob,uuid.UUID(job['id']));row.status='SENDING';session.commit()
        self.tick();self.assertEqual(self.jobs()[0]['failure'],'AMBIGUOUS_AFTER_RESTART')
    def test_depleted_and_expired_do_not_remind(self):
        identifier=self.voucher();self.activate(identifier);self.consent()
        with self.factory() as session:
            row=session.get(VoucherTelemetryMock,identifier);value=Usage.model_validate_json(row.payload)
            value.used_mb=value.total_mb;row.payload=value.model_dump_json();session.commit()
        self.tick();self.assertEqual(self.jobs(),[])
        with self.factory() as session:
            value.used_mb=0;value.status='EXPIRED';value.expires_at=now()-timedelta(seconds=1)
            row=session.get(VoucherTelemetryMock,identifier);row.payload=value.model_dump_json();session.commit()
        self.tick();self.assertEqual(self.jobs(),[])
    def test_network_scope_budget_and_snapshot_schema(self):
        headers=self.admin_headers();value=self.snapshot();value.network_id+=1
        r=self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=json.loads(value.model_dump_json()));self.assertEqual(r.status_code,403)
        value.network_id-=1;self.assertEqual(self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=json.loads(value.model_dump_json())).status_code,200)
        r=self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=json.loads(self.snapshot('too-fast').model_dump_json()));self.assertEqual(r.status_code,429)
        with self.factory() as session:
            row=session.scalar(select(NetworkObservationMock));row.created_at-=timedelta(seconds=120);session.commit()
            config=self.config.model_copy(update={'m7_mock_daily_budget':1})
            with self.assertRaises(HTTPException) as error:network.save(session,config,self.snapshot('budget-blocked'))
            self.assertEqual(error.exception.status_code,429)
            other=self.config.model_copy(update={'ruijie_open_api_group_id':self.config.ruijie_open_api_group_id+1})
            self.assertEqual(network.overview(session,other)['devices'],[])
            self.assertIsNone(network.overview(session,other)['online_clients'])
        malformed=json.loads(self.snapshot('bad').model_dump_json());malformed['devices'][0]['cpu_percent']=101
        self.assertEqual(self.client.post('/admin/m7/network/mock-snapshot',headers=headers,json=malformed).status_code,422)
    def test_admin_fake_whatsapp_signed_dedup_and_customer_role_denied(self):
        import hmac,hashlib
        value={'object':'whatsapp_business_account','entry':[{'changes':[{'field':'messages','value':{'metadata':{'phone_number_id':'offline-phone'},'messages':[{'id':'fake-admin-command','from':'test-admin','type':'text','text':{'body':'RINGKASAN_JARINGAN'}}]}}]}]}
        body=json.dumps(value).encode();signature='sha256='+hmac.new(self.config.meta_app_secret.get_secret_value().encode(),body,hashlib.sha256).hexdigest()
        headers={**self.admin_headers(),'X-Hub-Signature-256':signature}
        for duplicate in (False,True):
            r=self.client.post('/admin/m7/meta/fake-webhook',content=body,headers=headers)
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['duplicate'],duplicate)
        self.assertEqual(self.client.post('/admin/m7/meta/fake-webhook',content=body,headers={**self.operator,'X-Hub-Signature-256':signature}).status_code,401)
    def test_network_stale_and_stock_alerts_daily_incomplete_dedup(self):
        with self.factory() as session:
            for _ in range(2):network.operational_alerts(session,self.config,now())
            self.assertEqual(session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.kind=='STOCK_ALERT')),8)
            self.assertEqual(session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.kind=='DAILY_SUMMARY')),1)
            self.assertEqual(session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.kind=='NETWORK_STALE')),1)
            self.assertIsNone(network.overview(session,self.config)['device_counts']['Gateway']['online'])
    def test_migration_constraints_indexes_and_atomic_duplicate_job(self):
        from sqlalchemy import inspect
        inspector=inspect(self.engine)
        for table in ('voucher_telemetry_mock','notification_preferences_mock','notification_jobs_mock','network_observations_mock'):
            self.assertIn(table,inspector.get_table_names())
        self.assertTrue(any('dedup_key' in c['column_names'] for c in inspector.get_unique_constraints('notification_jobs_mock')))
        self.assertIn('ix_notification_jobs_mock_scheduled_at',{i['name'] for i in inspector.get_indexes('notification_jobs_mock')})
        self.assertTrue(inspector.get_foreign_keys('notification_jobs_mock'))
    def test_forged_button_expired_context_and_no_state_regression(self):
        identifier=self.voucher();self.activate(identifier);self.consent();self.tick();job=self.jobs()[0]
        bad=job['actions'][0]['id'][:-1]+'Z'
        self.assertEqual(self.client.post(self.endpoint('/notifications/action'),headers=self.headers_bot(),json={'action_id':bad}).status_code,403)
        self.say(job['actions'][0]['id']);self.say('8JAM_2GB');self.say('konfirmasi')
        self.say(job['actions'][0]['id']);self.assertEqual(self.state()['state'],'ORDER')
        with self.factory() as session:
            row=session.get(NotificationJob,uuid.UUID(job['id']));row.verified_expiry=now()-timedelta(seconds=1);session.commit()
        self.assertEqual(self.client.post(self.endpoint('/notifications/action'),headers=self.headers_bot(),json={'action_id':job['actions'][0]['id']}).status_code,403)
    def test_full_fake_meta_purchase_reminder_repurchase_independent_activation(self):
        import test_meta_cloud as meta
        from app.db.models import BotConversation,BotOutbox
        from app.services.doku import process_mock_notification,mock_payment
        from app.api.doku import MockNotification
        from app.integrations.whatsapp import MockTransport
        from app.integrations.whatsapp.cloud import FakeCloudVoucherRecipient
        def webhook(text):
            if not text.startswith('B_'):return meta.MetaFlowTests.webhook(self,text,sender='test-alice')
            import hmac,hashlib
            value={'object':'whatsapp_business_account','entry':[{'changes':[{'field':'messages','value':{'messaging_product':'whatsapp','metadata':{'phone_number_id':'offline-phone'},'messages':[{'id':'fake-buy-'+uuid.uuid4().hex,'from':'test-alice','type':'button','button':{'payload':text,'text':'Beli Voucher Baru'}}]}}]}]}
            body=json.dumps(value).encode();signature='sha256='+hmac.new(self.config.meta_app_secret.get_secret_value().encode(),body,hashlib.sha256).hexdigest()
            return self.client.post('/bot/meta/fake-webhook',content=body,headers={**self.operator,'X-Hub-Signature-256':signature})
        for text in ('14HARI_50GB','konfirmasi'):self.assertEqual(webhook(text).status_code,200)
        destinations=[]
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(destinations.append(json.loads(r.content)['to']) or httpx.Response(200,json={'messages':[{'id':'fake-'+uuid.uuid4().hex}]}))))
        recipient=FakeCloudVoucherRecipient(adapter,'test-alice')
        from app.services import voucher_purchase
        def fulfill():
            with self.factory() as session:
                binding=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_BIND'))
                actor=session.get(BotConversation,binding.conversation_id);purchase=voucher_purchase.latest(session,actor)
                payment=mock_payment(session,purchase.order_id)
                event=MockNotification(simulation=True,event_id='success-'+purchase.order_id.hex,order_id=purchase.order_id,
                    reference=payment.merchant_order_id,amount_idr=payment.amount_idr,currency='IDR',status='SUCCESS')
                process_mock_notification(session,event)
                with bot.serialize(session):voucher_purchase.process(session,self.config,actor,self.adapter,recipient,MockTransport())
                voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==purchase.order_id))
                self.assertEqual(self_service.usage(session,self.config,actor,voucher.id)['status'],'UNUSED')
                return actor.id,voucher.id
        actor_id,old=fulfill()
        with self.factory() as session:
            actor=session.get(BotConversation,actor_id)
            self_service.activate(session,self.config,actor,old,now()-timedelta(days=13),'fake-meta-activation')
            self_service.preferences(session,self.config,actor,True,True)
            with bot.serialize(session):notifications.tick(session,self.config,adapter)
            job=session.scalar(select(NotificationJob).where(NotificationJob.voucher_id==old));action=notifications.buttons(self.config,job)[0][0]
        self.assertEqual(webhook('cek kuota').status_code,200)
        self.assertEqual(webhook(action).status_code,200);self.assertEqual(self.count(Order),1)
        for text in ('8JAM_2GB','konfirmasi'):self.assertEqual(webhook(text).status_code,200)
        _,new=fulfill();self.assertNotEqual(old,new);self.assertEqual(self.count(MockHotspotVoucher),2)
        self.assertTrue(destinations and all(d=='test-alice' for d in destinations))
        with self.factory() as session:
            self.assertEqual(self_service.usage(session,self.config,session.get(BotConversation,actor_id),old)['status'],'IN_USE')
    def test_ap_switch_outage_recovery_and_unknown_flow_units(self):
        value=self.snapshot('network-first')
        from app.domain.m7 import NetworkDevice
        for kind in ('AP','Switch'):
            value.devices.append(NetworkDevice(device_id='fixture-'+kind,kind=kind,alias=kind+' MOCK',status='ONLINE',observed_at=value.observed_at,cpu_percent=0,memory_percent=0,poe_available=False))
        with self.factory() as session:
            network.save(session,self.config,value)
            row=session.scalar(select(NetworkObservationMock));row.created_at-=timedelta(seconds=120);session.commit()
            second=value.model_copy(deep=True);second.snapshot_key='network-offline';second.observed_at=now();second.fetched_at=now()
            for device in second.devices[1:]:device.status='OFFLINE';device.observed_at=second.observed_at
            second.flow_unit_verified=False
            network.save(session,self.config,second)
            report=network.overview(session,self.config)
            self.assertIsNone(report['upload_mb']);self.assertEqual(report['online_clients'],0)
            self.assertEqual(report['devices'][1]['cpu_percent'],0)
            self.assertEqual(report['devices'][1]['poe_available'],False)
            self.assertEqual(session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.kind=='NETWORK_ALERT')),2)
            row=session.scalar(select(NetworkObservationMock).where(NetworkObservationMock.snapshot_key=='network-offline'));row.created_at-=timedelta(seconds=120);session.commit()
            third=second.model_copy(deep=True);third.snapshot_key='network-recovered';third.observed_at=now()
            for device in third.devices:device.status='ONLINE';device.observed_at=third.observed_at
            network.save(session,self.config,third)
            self.assertEqual(session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.kind=='NETWORK_ALERT')),4)


class PostgreSQLM7Tests(M7Tests):
    postgres_url=os.environ.get('BICONNECT_TEST_POSTGRES_URL')
    @classmethod
    def setUpClass(cls):
        if not cls.postgres_url:raise unittest.SkipTest('PostgreSQL test URL not configured')
        super().setUpClass()


class TemplateContractTests(unittest.TestCase):
    def test_two_mock_template_shapes_and_buttons_are_context_ids(self):
        captured=[]
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(captured.append(json.loads(r.content)) or httpx.Response(200,json={'messages':[{'id':'fake-template'}]}))))
        adapter.send_template('test-customer','SIMULASI expiry notice')
        adapter.send_template('test-customer','SIMULASI expiry offer',[('B_context_signature','Beli Voucher Baru'),('N_context_signature','Tidak Sekarang')])
        self.assertEqual(captured[0]['type'],'template')
        self.assertEqual(len(captured[0]['template']['components']),1)
        self.assertEqual(captured[1]['template']['components'][1]['parameters'][0]['payload'],'B_context_signature')
        self.assertEqual(captured[1]['template']['components'][1]['sub_type'],'quick_reply')
        self.assertTrue(all(p['template']['name'].startswith('mock_') for p in captured))
