import os
import unittest
from sqlalchemy import select, func
from app.db.models import BotOutbox, Order, MockHotspotVoucher
from test_voucher_operations import VoucherCustomerFixture


class MasterCommandsTests(VoucherCustomerFixture):
    def make_client(self):
        client = super().make_client()
        self.config = self.config.model_copy(update={'session_recovery_mock_enabled': True})
        client.app.state.settings = self.config
        return client

    def test_numbered_menu_does_not_steal_package_numbers(self):
        self.assertIn('9. Bantuan WiFi', self.say('halo'))
        self.assertIn('8JAM_2GB', self.say('2'))
        self.assertIn('Ringkasan voucher: 8JAM_2GB', self.say('6'))
        self.say('konfirmasi')
        self.assertEqual(self.state()['order']['amount_idr'], 6000)
        self.assertEqual(self.count(Order), 1)

    def test_owned_mac_request_from_chat_is_deduplicated_and_preserves_voucher(self):
        self.checkout(); self.pay(); self.process()
        voucher = self.state()['order']['voucher_id']
        response = self.client.post(self.endpoint('/vouchers/' + voucher + '/recovery/mock-scenario'),
            headers=self.headers_bot(), json={'scenario': 'BOUND_OFFLINE'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('OFFLINE; MAC BOUND', self.say('cek status mac'))
        reply = self.say('ajukan pelepasan mac', 'stable-mac-command')
        self.assertIn('tercatat', reply)
        self.assertEqual(self.say('ajukan pelepasan mac', 'stable-mac-command'), reply)
        self.assertIn('REQUESTED', self.say('status permintaan'))
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(BotOutbox).where(BotOutbox.kind == 'MAC_REQUEST')), 1)
        self.assertEqual(self.count(MockHotspotVoucher), 1)
        self.new_session()
        self.assertIn('Belum ada voucher', self.say('ajukan pelepasan mac'))
        self.assertIn('Belum ada permohonan', self.say('status permintaan'))

    def test_device_and_expiry_aliases_preserve_unknown(self):
        self.checkout(); self.pay(); self.process()
        self.assertIn('UNKNOWN', self.say('perangkat saya'))
        self.assertIn('UNKNOWN', self.say('masa aktif'))
        self.assertIn('UNKNOWN', self.say('cek status mac'))
        self.assertIn('Voucher milik Anda', self.say('voucher saya'))


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'Isolated PostgreSQL not configured')
class PostgresMasterCommandsTests(MasterCommandsTests):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')
