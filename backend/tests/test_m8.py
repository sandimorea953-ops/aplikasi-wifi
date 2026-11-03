"""Focused M8 runtime, migration and failure UAT; owned test resources only."""
import os,socket,uuid,json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
import unittest
import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import select,inspect,text
from app.core.local_runtime import validate_database,validate_mock,check_ports,database_readiness,LocalProblem
from app.db.models import NotificationJob,VoucherTelemetryMock,now
from app.services import notifications,bot
from app.integrations.whatsapp.cloud import CloudApiOfflineAdapter
import test_m7
from test_voucher_operations import VoucherCustomerFixture


class RuntimeTests(unittest.TestCase):
    def test_port_conflict_does_not_terminate_process(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen();port=listener.getsockname()[1]
            with patch('app.core.local_runtime.port_owner',return_value=123):
                with self.assertRaisesRegex(LocalProblem,'123'):check_ports([port])
            self.assertEqual(listener.getsockname()[1],port)
    def test_production_and_remote_database_denied_without_secret_output(self):
        from app.core.config import Settings
        from pydantic import SecretStr
        for url in ('postgresql+psycopg://example:fake-private-password@remote.invalid/db_dev','postgresql+psycopg://example:fake-private-password@localhost/production'):
            config=Settings(_env_file=None,database_url=SecretStr(url))
            with self.assertRaises(LocalProblem) as error:validate_database(config)
            self.assertNotIn('fake-private-password',str(error.exception))


class M8Tests(VoucherCustomerFixture):
    voucher=test_m7.M7Tests.voucher
    activate=test_m7.M7Tests.activate
    consent=test_m7.M7Tests.consent
    jobs=test_m7.M7Tests.jobs
    tick=test_m7.M7Tests.tick
    def test_authenticated_readiness_and_database_outage(self):
        r=self.client.get('/bot/readiness',headers=self.operator)
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['schema_revision'],'0014')
        self.assertFalse(r.json()['real_outbound_enabled'])
        self.assertEqual(self.client.get('/bot/readiness').status_code,401)
        with self.factory() as session:validate_mock(self.config);self.assertEqual(database_readiness(session),'0014')
        with patch('app.api.runtime.database_readiness',side_effect=LocalProblem('Database unavailable')):
            self.assertEqual(self.client.get('/bot/readiness',headers=self.operator).status_code,503)
    def test_0013_to_0014_downgrade_upgrade_preserves_prior_tables(self):
        config=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
        # Fixture schema is test-owned. No operational URL/migration is used.
        with self.engine.begin() as c:
            config.attributes['connection']=c
            command.downgrade(config,'0013')
            self.assertNotIn('notification_jobs_mock',inspect(c).get_table_names())
            self.assertIn('orders',inspect(c).get_table_names())
            command.upgrade(config,'0014')
            self.assertIn('notification_jobs_mock',inspect(c).get_table_names())
        self.assertEqual(self.client.get('/bot/readiness',headers=self.operator).status_code,200)
    def test_malformed_telemetry_isolated_healthy_reminder_still_sent(self):
        bad=self.voucher();self.activate(bad);good=self.voucher();self.activate(good);self.consent()
        with self.factory() as session:
            row=session.get(VoucherTelemetryMock,bad);row.payload='{}';session.commit()
        self.assertEqual(self.tick().status_code,200)
        jobs=self.jobs();self.assertTrue(any(j['failure']=='TELEMETRY_UNAVAILABLE' for j in jobs))
        self.assertTrue(any(j['voucher_id']==str(good) and j['status']=='SENT' for j in jobs))
        self.assertEqual(self.tick().status_code,200)
        self.assertEqual(len(self.jobs()),2)
    def test_unexpected_send_failure_is_persisted_not_retried(self):
        v=self.voucher();self.activate(v);self.consent()
        from app.api.meta_fake import get_cloud_adapter
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:(_ for _ in ()).throw(RuntimeError('private upstream detail'))))
        module.dependency_overrides[get_cloud_adapter]=lambda:adapter
        self.assertEqual(self.tick().status_code,200)
        job=self.jobs()[0];self.assertEqual(job['failure'],'AMBIGUOUS_PROVIDER_OUTCOME');self.assertEqual(job['status'],'FAILED')
        self.tick();self.assertEqual(self.jobs()[0]['attempts'],1)
    def test_optout_during_retry_and_non_template_alert(self):
        v=self.voucher();self.activate(v);self.consent()
        from app.api.meta_fake import get_cloud_adapter
        module=next(r.app for r in self.client.app.routes if getattr(r,'path',None)=='/bot')
        module.dependency_overrides[get_cloud_adapter]=lambda:CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(429)))
        self.tick();self.consent(False,False);self.tick();self.assertEqual(self.jobs()[0]['status'],'CANCELLED')
        with self.factory() as session:
            notifications.enqueue(session,self.config,'standalone-admin','NETWORK_ALERT','SIMULASI admin',now());session.commit()
            adapter=CloudApiOfflineAdapter(httpx.MockTransport(lambda r:httpx.Response(200,json={'messages':[{'id':'fake-admin-'+uuid.uuid4().hex}]})))
            with bot.serialize(session):notifications.tick(session,self.config,adapter,template_available=False)
            row=session.scalar(select(NotificationJob).where(NotificationJob.kind=='NETWORK_ALERT'))
            self.assertEqual(row.status,'SENT')


class PostgreSQLM8Tests(M8Tests):
    postgres_url=os.environ.get('BICONNECT_TEST_POSTGRES_URL')
    @classmethod
    def setUpClass(cls):
        if not cls.postgres_url:raise unittest.SkipTest('PostgreSQL test URL not configured')
        super().setUpClass()
