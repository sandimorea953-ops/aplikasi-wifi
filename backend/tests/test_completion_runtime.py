"""Final completion: scheduler startup must fail before sending on schema failure."""
import contextlib,importlib.util,io,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
from pydantic import SecretStr
from test_voucher_operations import VoucherCustomerFixture
from app.core.local_runtime import LocalProblem

spec=importlib.util.spec_from_file_location('completion_run_m7',Path(__file__).resolve().parents[1]/'scripts/run_m7.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)


class CompletionRuntimeTests(VoucherCustomerFixture):
    def configuration(self):
        return self.config.model_copy(update={'environment':'development','database_url':SecretStr('postgresql+psycopg://unused@localhost/test_scheduler')})

    def test_scheduler_schema_failure_stops_before_provider(self):
        with patch.object(sys,'argv',['run_m7.py','--scheduler']),patch('app.core.config.Settings',return_value=self.configuration()),patch('sqlalchemy.create_engine',return_value=self.engine),patch('app.core.local_runtime.database_readiness',side_effect=LocalProblem('private backend detail')),patch('app.api.meta_fake.get_cloud_adapter') as cloud,patch('app.services.notifications.tick') as tick,contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(runner.main(),1)
            cloud.assert_not_called();tick.assert_not_called()
            self.assertNotIn('private backend detail',output.getvalue())

    def test_ready_scheduler_one_tick_uses_only_fake_provider(self):
        from app.services.notifications import tick
        with patch.object(sys,'argv',['run_m7.py','--scheduler']),patch('app.core.config.Settings',return_value=self.configuration()),patch('sqlalchemy.create_engine',return_value=self.engine),patch('httpx.HTTPTransport.handle_request',side_effect=AssertionError('Network forbidden')),patch('app.services.notifications.tick',wraps=tick) as calls,contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(),0);self.assertEqual(calls.call_count,1)


class PostgreSQLCompletionRuntimeTests(CompletionRuntimeTests):
    @classmethod
    def setUpClass(cls):
        cls.postgres_url=os.getenv('BICONNECT_TEST_POSTGRES_URL')
        if not cls.postgres_url:raise unittest.SkipTest('PostgreSQL not configured')
