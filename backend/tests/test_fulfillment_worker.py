import os
import unittest
from datetime import timedelta
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from app.db.models import BotOutbox, MockHotspotVoucher, now
from app.services.fulfillment_worker import tick
from test_voucher_operations import VoucherCustomerFixture


class FulfillmentWorkerTests(VoucherCustomerFixture):
    def test_paid_order_once_across_parallel_ticks_and_restart(self):
        since = now() - timedelta(seconds=1)
        self.checkout(); self.pay()
        def run(_):
            with self.factory() as session: return tick(session, self.config, since)
        with ThreadPoolExecutor(max_workers=3) as pool: results = list(pool.map(run, range(3)))
        self.assertEqual(sum(results), 1); self.assertEqual(self.count(MockHotspotVoucher), 1)
        self.assertEqual(run(None), 0)
        with self.factory() as session:
            event = session.scalar(select(BotOutbox).where(BotOutbox.kind == 'FULFILL_WORK'))
            self.assertEqual(event.status, 'MOCK_COMPLETED'); self.assertEqual(event.attempts, 1)

    def test_unpaid_and_pre_scope_orders_are_not_processed(self):
        self.checkout()
        with self.factory() as session: self.assertEqual(tick(session, self.config, now()-timedelta(minutes=1)), 0)
        self.pay()
        with self.factory() as session: self.assertEqual(tick(session, self.config, now()+timedelta(seconds=1)), 0)
        self.assertEqual(self.count(MockHotspotVoucher), 0)

    def test_failure_has_bounded_persistent_retry(self):
        since = now() - timedelta(seconds=1); self.checkout(); self.pay()
        with patch('app.services.fulfillment_worker.voucher_purchase.process', side_effect=RuntimeError('fixture failure')):
            for n in range(5):
                with patch('app.services.fulfillment_worker.now', return_value=now()+timedelta(seconds=n*20)):
                    with self.factory() as session: self.assertEqual(tick(session, self.config, since), 0)
        with self.factory() as session:
            event = session.scalar(select(BotOutbox).where(BotOutbox.kind == 'FULFILL_WORK'))
            self.assertEqual(event.status, 'FAILED'); self.assertEqual(event.attempts, 3)
        self.assertEqual(self.count(MockHotspotVoucher), 0)


@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), 'Isolated PostgreSQL not configured')
class PostgresFulfillmentWorkerTests(FulfillmentWorkerTests):
    postgres_url = os.getenv('BICONNECT_TEST_POSTGRES_URL')
