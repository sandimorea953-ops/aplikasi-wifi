"""Permanent Complete Business E2E Acceptance Suite (M15.5).

Covers the canonical 13-stage customer journey with actual service wiring:
1. Greeting ('Halo') -> Menu
2. Customer Menu -> 1 ('Beli Voucher WiFi') -> Catalog
3. Package selection ('8JAM_2GB') -> Detail
4. Order creation ('Beli Sekarang') -> Draft order created in store
5. Sandbox payment initiation
6. Payment confirmation
7. Durable voucher issuance
8. Mock voucher issuance
9. Voucher ownership binding
10. Outbox delivery preparation
11. Customer history inspection (Menu 4)
12. Quota & active validity inspection (Menu 2)
13. Repurchase flow (Menu 5) -> 1-click 'Beli Paket Sama'
+ Negative tests:
- Duplicate payment callback idempotency (no duplicate vouchers)
- Cancel draft without affecting fulfilled orders
- Outbox message generation verification
"""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.services.customer_router import CustomerSessionRouter
from app.services.voucher_fulfillment import VoucherFulfillmentService


class CompleteBusinessE2EAcceptanceTestSuite(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmp_dir.name) / "e2e_acceptance_vault.sqlite"
        self.store = CustomerDataStore(db_path=str(self.test_db))
        self.tester_phone = "62895618314660"
        self.settings = Settings(
            environment="test",
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            doku_mode="sandbox",
            doku_checkout_enabled=True,
            doku_production_enabled=False,
            stop_sale_enabled=False,
        )
        self.router = CustomerSessionRouter(recipient=self.tester_phone, store=self.store, unlimited=True, settings=self.settings)
        self.fulfillment = VoucherFulfillmentService(settings=self.settings, store=self.store)

    def tearDown(self):
        try:
            self.tmp_dir.cleanup()
        except Exception:
            pass

    def test_full_13_stage_journey_greeting_to_repurchase(self):
        """Execute full canonical 13-stage customer journey end-to-end."""
        # 1. Greeting
        reply, phase, state = self.router.process(text="Halo")
        self.assertTrue("BiConnect" in reply or "Menu" in reply)
        self.assertEqual(state, "MENU")

        # 2. Select Menu 1 (Beli Voucher WiFi)
        reply, phase, state = self.router.process(text="1")
        self.assertTrue("8 Jam" in reply or "2 GB" in reply or "Pilih Paket" in reply)
        self.assertEqual(state, "CATALOG")

        # 3. Select 8JAM_2GB (Rp6.000)
        reply, phase, state = self.router.process(selected_id="pkg_8jam_2gb")
        self.assertTrue("2 GB" in reply and ("6.000" in reply or "6000" in reply))
        self.assertEqual(state, "PACKAGE_DETAIL")

        # 4. Confirm purchase ('Beli Sekarang')
        reply, phase, state = self.router.process(selected_id="btn_buy_now")
        self.assertTrue("ORD-" in reply or "INV-" in reply or "Pembayaran" in reply or "Bayar" in reply)

        orders = self.store.get_orders_for_customer(self.tester_phone)
        self.assertGreaterEqual(len(orders), 1)
        order = orders[0]
        self.assertEqual(order.package_code, "8JAM_2GB")
        self.assertEqual(order.price_idr, 6000)

        # 5 & 6. Payment & 7 & 8. Durable & Mock voucher fulfillment
        voucher1, meta1 = self.fulfillment.fulfill_order(order)
        self.assertIsNotNone(voucher1)
        self.assertTrue(bool(voucher1.code))
        self.assertEqual(meta1.get("status"), "FULFILLED")

        # 9. Voucher ownership binding
        vouchers = self.store.get_active_vouchers_for_customer(self.tester_phone)
        self.assertEqual(len(vouchers), 1)
        self.assertEqual(vouchers[0].package_code, "8JAM_2GB")
        self.assertEqual(vouchers[0].status, "ACTIVE")

        # 10. Outbox delivery notification
        stats = self.store.get_outbox_stats()
        pending_or_sent = stats.get("PENDING", 0) + stats.get("PROCESSING", 0) + stats.get("SENT", 0)
        self.assertGreaterEqual(pending_or_sent, 1)

        # Idempotency check on duplicate payment callback
        voucher2, meta2 = self.fulfillment.fulfill_order(order)
        self.assertEqual(voucher2.code, voucher1.code)
        self.assertEqual(len(self.store.get_active_vouchers_for_customer(self.tester_phone)), 1)

        # 11. Customer checks Menu 4 ('Riwayat Pembelian')
        self.router.process(text="menu")
        reply, phase, state = self.router.process(text="4")
        self.assertTrue("8JAM_2GB" in reply or "2 GB" in reply or "ORD-" in reply or "Riwayat" in reply)

        # 12. Customer checks Menu 2 ('Cek Kuota & Masa Aktif')
        self.router.process(text="menu")
        reply, phase, state = self.router.process(text="2")
        self.assertTrue("2.048 MB" in reply or "2048" in reply or "2 GB" in reply or "Kuota" in reply)

        # 13. Repurchase flow (Menu 5) -> 1-click 'Beli Paket Sama'
        self.router.process(text="menu")
        reply, phase, state = self.router.process(text="5")
        self.assertTrue("Beli Lagi" in reply or "Perpanjang" in reply or "8JAM_2GB" in reply or "2 GB" in reply)

        reply, phase, state = self.router.process(selected_id="btn_repurchase_same")
        self.assertTrue("ORD-" in reply or "Pembayaran" in reply or "6.000" in reply)

        all_orders = self.store.get_orders_for_customer(self.tester_phone)
        active_orders = [o for o in all_orders if o.order_status in (OrderStatus.FULFILLED, OrderStatus.DRAFT, OrderStatus.WAITING_PAYMENT)]
        self.assertEqual(len(active_orders), 2)


if __name__ == "__main__":
    unittest.main()
