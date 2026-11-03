import secrets
import unittest
from pathlib import Path
from pydantic import SecretStr
from cryptography.fernet import Fernet
from app.core.config import Settings
from app.core.demo_runtime import validate_profile, prepare_profile, launcher_lock_path, PROFILE
from app.core.local_runtime import LocalProblem


class DemoSafetyTests(unittest.TestCase):
    def setUp(self):
        self.config = Settings(_env_file=None, environment='test',
            database_url='postgresql+psycopg://localhost/test_demo?options=-csearch_path%3Dbiconnect_demo_'+'a'*32,
            bot_simulator_enabled=True,bot_simulator_key=secrets.token_urlsafe(32),
            bot_encryption_key=Fernet.generate_key().decode(),bot_ownership_secret=secrets.token_urlsafe(32),
            doku_mock_enabled=True,doku_mock_webhook_secret=secrets.token_urlsafe(32),
            ruijie_mock_enabled=True,ruijie_mock_encryption_key=Fernet.generate_key().decode(),
            admin_enabled=True,admin_username='fixture-only',admin_password_hash=SecretStr('offline-placeholder'))

    def test_explicit_isolated_mock_profile(self):
        self.assertIsNotNone(validate_profile(self.config))

    def test_profile_lock_isolation_and_default_compatibility(self):
        self.assertEqual(launcher_lock_path().name,'biconnect-demo.launcher.lock')
        self.assertEqual(launcher_lock_path(),launcher_lock_path(PROFILE))
        self.assertNotEqual(launcher_lock_path(PROFILE.parent/'uat-a'),launcher_lock_path(PROFILE.parent/'uat-b'))
        self.assertEqual(launcher_lock_path(PROFILE.parent/'uat-a'),launcher_lock_path(PROFILE.parent/'uat-a'))

    def test_public_schema_denied(self):
        config = self.config.model_copy(update={'database_url': SecretStr('postgresql+psycopg://localhost/test_demo')})
        with self.assertRaisesRegex(LocalProblem,'DEMO_SCOPE_INVALID'): validate_profile(config)

    def test_live_and_legacy_modes_denied(self):
        for field,value in (('api_co_id_mode','PILOT'),('api_co_id_polling_mode','PILOT'),
                ('meta_pilot_enabled',True),('midtrans_enabled',True),('bridge_enabled',True),
                ('bot_legacy_account_test_enabled',True),('admin_data_mode','demo')):
            with self.subTest(field=field), self.assertRaises(LocalProblem):
                validate_profile(self.config.model_copy(update={field:value}))

    def test_production_and_remote_database_denied(self):
        with self.assertRaises(LocalProblem): validate_profile(self.config.model_copy(update={'environment':'production'}))
        remote = SecretStr(self.config.database_url.get_secret_value().replace('localhost','example.invalid'))
        with self.assertRaises(LocalProblem): validate_profile(self.config.model_copy(update={'database_url':remote}))

    def test_missing_admin_identity_denied(self):
        with self.assertRaises(LocalProblem): validate_profile(self.config.model_copy(update={'admin_username':None}))

    def test_profile_outside_private_directory_denied(self):
        with self.assertRaisesRegex(LocalProblem,'DEMO_PROFILE_PATH_INVALID'):
            prepare_profile(Path(__file__).parent/'not-a-profile')
