import os,unittest,uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch
from sqlalchemy import select,func
from pydantic import SecretStr
from app.core.admin_auth import hash_admin_password
from app.db.models import Order,Payment,MockHotspotVoucher,MockProvisioningRequest,MockCredentialDelivery,BotAccount,VoucherSessionMock,SessionRecoveryRequest,SessionRecoveryAudit
from app.api.session_recovery import get_recovery_adapter
from app.integrations.session_recovery import SessionRecoveryMock,SessionRecoveryProductionDisabled,RecoveryProductionDisabled
from app.services import session_recovery as recovery
import test_bot

class CountingRecovery(SessionRecoveryMock):
    def __init__(self):self.kicks=0;self.unbinds=0;self.tamper=False
    def kick_offline(self,snapshot):
        self.kicks+=1
        result=super().kick_offline(snapshot)
        return replace(result,quota_used_bytes=0) if self.tamper else result
    def unbind_mac(self,snapshot):
        self.unbinds+=1
        return super().unbind_mac(snapshot)

class RecoveryTests(unittest.TestCase):
    postgres_url=None
    password='admin-local-test-only!'
    @classmethod
    def setUpClass(cls):cls.admin_hash=hash_admin_password(cls.password)
    def make_client(self):
        client=test_bot.BotTests.make_client(self)
        self.config=self.config.model_copy(update={'session_recovery_mock_enabled':True,'admin_enabled':True,'admin_username':'recovery-admin','admin_password_hash':SecretStr(self.admin_hash)})
        client.app.state.settings=self.config
        module=next(r.app for r in client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_recovery_adapter]=lambda:self.recovery_adapter
        return client
    new_session=test_bot.BotTests.new_session
    headers_bot=test_bot.BotTests.headers_bot
    endpoint=test_bot.BotTests.endpoint
    say=test_bot.BotTests.say
    order=test_bot.BotTests.order
    pay=test_bot.BotTests.pay
    process=test_bot.BotTests.process
    state=test_bot.BotTests.state
    count=test_bot.BotTests.count
    def setUp(self):
        self.recovery_adapter=CountingRecovery();test_bot.BotTests.setUp(self)
        self.order();self.assertEqual(self.pay().status_code,200);self.assertEqual(self.process().status_code,200)
        with self.factory() as session:self.voucher_id=str(session.scalar(select(MockHotspotVoucher.id)))
    def base(self):return self.endpoint('/vouchers/'+self.voucher_id+'/recovery')
    def seed(self,scenario='STUCK'):
        response=self.client.post(self.base()+'/mock-scenario',headers=self.headers_bot(),json={'scenario':scenario});self.assertEqual(response.status_code,200,response.text)
        return self.inspect()['snapshot']
    def inspect(self):
        response=self.client.get(self.base(),headers=self.headers_bot());self.assertEqual(response.status_code,200,response.text);return response.json()
    def action_payload(self,snap,key=None):return {'request_key':key or uuid.uuid4().hex,'expected_revision':snap['revision'],'expected_session_id':snap['session_id'],'confirm':True}
    def call(self,action,payload):return self.client.post(self.base()+'/'+action,headers=self.headers_bot(),json=payload)
    def immutable_rows(self):
        with self.factory() as session:
            return {m.__tablename__:[tuple(getattr(row,c.key) for c in m.__table__.columns) for row in session.scalars(select(m).order_by(m.id))] for m in [Order,Payment,MockHotspotVoucher,MockProvisioningRequest,MockCredentialDelivery,BotAccount]}
    def test_kick_and_separate_unbind_preserve_all_accounting(self):
        snap=self.seed();before=self.immutable_rows();result=self.call('kick-offline',self.action_payload(snap));self.assertEqual(result.status_code,200,result.text)
        kicked=self.inspect()['snapshot'];self.assertFalse(kicked['online']);self.assertIsNotNone(kicked['bound_mac'])
        with patch('app.services.session_recovery.clock',return_value=recovery.clock()+timedelta(seconds=61)):
            result=self.call('unbind-mac',self.action_payload(kicked));self.assertEqual(result.status_code,200,result.text)
        after=self.inspect()['snapshot'];self.assertIsNone(after['bound_mac'])
        for name in ['quota_total_bytes','quota_used_bytes','quota_remaining_bytes','activated_at','expires_at','package_code','entitlement_order_id']:self.assertEqual(snap[name],after[name])
        self.assertTrue(before==self.immutable_rows(),'Existing transaction/credential/profile rows changed')
        self.assertEqual((self.recovery_adapter.kicks,self.recovery_adapter.unbinds),(1,1))
        with self.factory() as session:
            rows=session.scalars(select(SessionRecoveryAudit).where(SessionRecoveryAudit.protected_before.is_not(None))).all()
            self.assertTrue(all(row.protected_before==row.protected_after for row in rows))
    def test_parallel_replay_and_conflicting_key(self):
        payload=self.action_payload(self.seed(),'same-recovery')
        with ThreadPoolExecutor(max_workers=4) as pool:responses=list(pool.map(lambda _:self.call('kick-offline',payload),range(4)))
        self.assertTrue(all(r.status_code==200 for r in responses));self.assertEqual(sum(not r.json()['duplicate'] for r in responses),1)
        self.assertEqual(self.recovery_adapter.kicks,1);self.assertEqual(self.count(SessionRecoveryRequest),1);self.assertEqual(self.count(MockHotspotVoucher),1)
        self.assertEqual(self.call('unbind-mac',payload).status_code,409)
    def test_cooldown_and_daily_budget_cannot_be_bypassed_by_new_identity(self):
        snap=self.seed();at=recovery.clock()
        # Deterministic policy clock: wall-time scheduling delays must not consume
        # the 1-second margin between the 60-second rule and at+61 in this test.
        with patch('app.services.session_recovery.clock',return_value=at):
            self.assertEqual(self.call('kick-offline',self.action_payload(snap)).status_code,200)
            current=self.inspect()['snapshot'];blocked=self.call('unbind-mac',self.action_payload(current));self.assertEqual(blocked.status_code,429);self.assertEqual(blocked.json()['result'],'COOLDOWN')
        with patch('app.services.session_recovery.clock',return_value=at+timedelta(seconds=61)):
            self.assertEqual(self.call('unbind-mac',self.action_payload(current)).status_code,200)
        proof=self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        self.new_session();self.say('paket');self.say('1');self.say('pelanggan_satu')
        self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),headers=self.headers_bot(),json={'key':proof}).status_code,200)
        with patch('app.services.session_recovery.clock',return_value=at+timedelta(seconds=122)):
            result=self.call('kick-offline',self.action_payload(current));self.assertEqual(result.status_code,429);self.assertEqual(result.json()['result'],'ATTEMPT_LIMIT')
    def test_active_unknown_identity_expired_depleted_disabled_blocked(self):
        for i,scenario in enumerate(['ACTIVE_TRAFFIC','UNKNOWN_TRAFFIC','IDENTITY_UNCERTAIN','EXPIRED','DEPLETED','DISABLED']):
            if i:
                self.new_session();self.order('blocked_'+str(i));self.pay();self.process()
                with self.factory() as session:self.voucher_id=str(session.scalar(select(MockHotspotVoucher.id).where(MockHotspotVoucher.order_id==uuid.UUID(self.state()['order']['order_id']))))
            snap=self.seed(scenario);before=self.immutable_rows();result=self.call('kick-offline',self.action_payload(snap))
            self.assertEqual(result.status_code,409,result.text);self.assertTrue(result.json()['handoff_required']);self.assertTrue(before==self.immutable_rows())
        self.assertEqual(self.recovery_adapter.kicks,0)
    def test_voucher_code_or_customer_label_is_not_ownership(self):
        self.seed();original_id=self.session_id;self.new_session()
        self.assertEqual(self.client.get(self.base(),headers=self.headers_bot()).status_code,404)
        payload={'request_key':'foreign','expected_revision':1,'expected_session_id':'sim-'+'a'*32,'confirm':True}
        self.assertEqual(self.call('kick-offline',payload).status_code,404)
        self.assertEqual(self.client.get('/bot/sessions/'+original_id+'/vouchers/'+self.voucher_id+'/recovery',headers=self.headers_bot()).status_code,404)
        self.assertEqual(self.client.get(self.endpoint('/recovery/vouchers'),headers=self.headers_bot()).json()['items'],[])
        self.assertEqual(self.recovery_adapter.kicks,0)
    def test_ownership_proof_without_new_order(self):
        self.seed();key=self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        self.new_session();self.say('paket');self.say('2');self.say('pelanggan_satu')
        self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),headers=self.headers_bot(),json={'key':key}).status_code,200)
        self.assertEqual(self.call('kick-offline',self.action_payload(self.inspect()['snapshot'])).status_code,200)
        self.assertEqual(self.count(Order),1);self.assertEqual(self.count(MockHotspotVoucher),1)
    def test_stale_session_missing_confirmation_and_no_reset_endpoint(self):
        payload=self.action_payload(self.seed());self.assertEqual(self.call('kick-offline',{**payload,'confirm':False}).status_code,422)
        with self.factory() as session:
            state=session.scalar(select(VoucherSessionMock));state.session_id='sim-'+uuid.uuid4().hex;state.revision+=1;session.commit()
        result=self.call('kick-offline',payload);self.assertEqual(result.status_code,409);self.assertEqual(result.json()['result'],'STALE_SESSION_ADMIN');self.assertEqual(self.recovery_adapter.kicks,0)
        self.assertEqual(self.client.post(self.base()+'/reset-voucher',headers=self.headers_bot(),json=payload).status_code,404)
    def test_unbind_is_separate_and_never_online(self):
        result=self.call('unbind-mac',self.action_payload(self.seed()));self.assertEqual(result.status_code,409);self.assertEqual(result.json()['result'],'KICK_REQUIRED_SEPARATELY');self.assertEqual(self.recovery_adapter.unbinds,0)
    def test_adapter_tamper_failure_and_retry_preserve_quota(self):
        snap=self.seed();before=self.immutable_rows();self.recovery_adapter.tamper=True;payload=self.action_payload(snap)
        for _ in range(2):self.assertEqual(self.call('kick-offline',payload).status_code,503)
        self.assertEqual(self.recovery_adapter.kicks,1);current=self.inspect()['snapshot'];self.assertTrue(current['online']);self.assertEqual(current['quota_used_bytes'],snap['quota_used_bytes']);self.assertTrue(before==self.immutable_rows())
        self.recovery_adapter.tamper=False
        with patch('app.services.session_recovery.clock',return_value=recovery.clock()+timedelta(seconds=61)):
            self.assertEqual(self.call('kick-offline',self.action_payload(current)).status_code,200)
    def test_fixture_cannot_reset_existing_state_and_inspection_rate_limit(self):
        self.seed();before=self.immutable_rows()
        self.assertEqual(self.client.post(self.base()+'/mock-scenario',headers=self.headers_bot(),json={'scenario':'ACTIVE_TRAFFIC'}).status_code,409)
        for _ in range(29):self.assertEqual(self.client.get(self.base(),headers=self.headers_bot()).status_code,200)
        self.assertEqual(self.client.get(self.base(),headers=self.headers_bot()).status_code,429);self.assertTrue(before==self.immutable_rows())
    def test_production_disabled_and_admin_review_read_only(self):
        for method in ['read_session','kick_offline','unbind_mac']:
            with self.assertRaises(RecoveryProductionDisabled):getattr(SessionRecoveryProductionDisabled(),method)()
        self.assertFalse(hasattr(SessionRecoveryMock(),'reset_voucher'))
        self.assertEqual(self.client.get('/admin/voucher-recovery').status_code,401);self.seed()
        result=self.client.get('/admin/voucher-recovery',auth=('recovery-admin',self.password));self.assertEqual(result.status_code,200,result.text)
        self.assertFalse(result.json()['admin_actions_enabled']);self.assertTrue(all(i['value'] is None for i in result.json()['checklist']['items']))
        self.assertEqual(self.client.post('/admin/voucher-recovery',auth=('recovery-admin',self.password),json={}).status_code,405)
        self.assertEqual(self.client.get('/admin/voucher-recovery?page_size=51',auth=('recovery-admin',self.password)).status_code,422)
        self.client.app.state.settings=self.config.model_copy(update={'session_recovery_mock_enabled':False})
        self.assertEqual(self.client.get(self.base(),headers=self.headers_bot()).status_code,503)
        self.client.app.state.settings=self.config.model_copy(update={'ruijie_mode':'production','ruijie_production_enabled':True})
        self.assertEqual(self.client.get(self.base(),headers=self.headers_bot()).status_code,503)
        self.client.app.state.settings=self.config.model_copy(update={'environment':'production'})
        self.assertEqual(self.client.get(self.base(),headers=self.headers_bot()).status_code,403)
    def test_credentials_not_exposed_in_recovery_or_logs(self):
        import io,logging
        snap=self.seed();stream=io.StringIO();handler=logging.StreamHandler(stream);logger=logging.getLogger();logger.addHandler(handler)
        try:result=self.call('kick-offline',self.action_payload(snap))
        finally:logger.removeHandler(handler)
        data=result.text+str(self.inspect())+stream.getvalue()
        with self.factory() as session:
            voucher=session.get(MockHotspotVoucher,uuid.UUID(self.voucher_id))
            for value in [voucher.password_ciphertext,self.token,self.config.bot_encryption_key.get_secret_value(),self.config.ruijie_mock_encryption_key.get_secret_value()]:self.assertNotIn(value,data)
        self.assertNotIn('password',result.text)

    def test_renewal_allocation_change_never_reinitializes_usage_or_package(self):
        snapshot=self.seed()
        proof=self.client.get(self.endpoint('/ownership-key'),headers=self.headers_bot()).json()['ownership_key']
        self.say('paket');self.say('1');self.say('pelanggan_satu')
        self.assertEqual(self.client.post(self.endpoint('/verify-ownership'),headers=self.headers_bot(),json={'key':proof}).status_code,200)
        self.say('konfirmasi');self.pay();self.process()
        self.assertEqual(self.client.post(self.endpoint('/mock-exhaustion'),headers=self.headers_bot(),json={'simulation_exhausted':True,'event_id':'new-allocation'}).status_code,200)
        result=self.call('kick-offline',self.action_payload(snapshot))
        self.assertEqual(result.status_code,409);self.assertEqual(result.json()['result'],'ALLOCATION_CHANGED_ADMIN')
        after=self.inspect()['snapshot'];self.assertFalse(after['allocation_current'])
        for field in ['quota_total_bytes','quota_used_bytes','activated_at','expires_at','package_code']:self.assertEqual(snapshot[field],after[field])
        self.assertEqual(self.count(MockHotspotVoucher),1);self.assertEqual(self.recovery_adapter.kicks,0)

@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'),'PostgreSQL test URL not configured')
class PostgreSQLRecoveryTests(RecoveryTests):postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
