from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from pydantic import SecretStr

from app.core.security import is_valid_hotspot_password
from app.domain.packages import PACKAGES
from app.integrations.ruijie_mock import MockCredentialRecipient, MockVoucherProvisioner
from app.integrations.ruijie_production import ProductionProvisioningDisabled, ProductionRuijieProvisioner
from app.services.ruijie_mock import validate_profile


class RuijieAdapterTests(unittest.TestCase):
    def test_all_six_approved_group_profiles(self):
        expected = [(430305, 81920, 43200), (430316, 51200, 20160), (430317, 25600, 10080),
                    (484370, 12288, 4320), (436676, 5120, 1440), (430324, 2048, 480)]
        self.assertEqual(len(PACKAGES), 8)
        for item, values in zip(PACKAGES[:6], expected):
            self.assertEqual((item.user_group_id, item.quota_mb, item.duration_minutes), values)
            self.assertEqual((item.speed_mbps, item.max_devices), (5, 1))
            validate_profile(SimpleNamespace(package_code=item.code, **item.model_dump()))

    def test_candidate_uses_secure_six_character_generator_and_safe_repr(self):
        with patch('app.core.security.secrets.choice', return_value='a') as choice:
            candidate = MockVoucherProvisioner().prepare(uuid.uuid4())
            self.assertEqual(choice.call_count, 6)
            self.assertIsInstance(candidate.password, SecretStr)
            self.assertTrue(is_valid_hotspot_password(candidate.password.get_secret_value()))
            self.assertNotIn(candidate.password.get_secret_value(), repr(candidate))
        first = MockVoucherProvisioner().prepare(uuid.uuid4())
        second = MockVoucherProvisioner().prepare(uuid.uuid4())
        self.assertNotEqual(first.username, second.username)

    def test_mock_has_no_network_and_production_is_always_disabled(self):
        with patch('socket.create_connection', side_effect=AssertionError('Network prohibited')):
            candidate = MockVoucherProvisioner().prepare(uuid.uuid4())
            reference = MockCredentialRecipient().deliver(uuid.uuid4(), candidate.username, candidate.password)
            self.assertTrue(reference.startswith('MOCK-NOT-SENT-'))
            with self.assertRaises(ProductionProvisioningDisabled):
                ProductionRuijieProvisioner().prepare()
