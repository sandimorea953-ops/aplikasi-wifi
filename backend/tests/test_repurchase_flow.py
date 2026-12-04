"""Tests for Repurchase & Renewal Workflow (P8 & P11).

Verifies:
1. Customer with prior successful order sees their exact package upon clicking "Beli Lagi".
2. Repurchase uses current catalog price snapshot.
3. Customer can choose "Beli Paket Sama" to stage order immediately.
4. Customer can choose "Pilih Paket Lain" to view 8-package catalog.
5. Customer with no prior history gracefully falls back to catalog.
"""
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.packages import get_package_by_code
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.customer_store import get_customer_store
from app.services.customer_router import CustomerSessionRouter


class RepurchaseFlowTestSuite(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        from app.core.config import Settings
        self.phone = "62895618314660"
        self.router = CustomerSessionRouter(
            recipient=self.phone,
            store=self.store,
            settings=Settings(_env_file=None, environment="test", stop_sale_enabled=False),
        )

    def tearDown(self):
        self.store.clear_all()

    def test_01_repurchase_with_prior_order_shows_exact_package(self):
        """Test that repurchase recognizes customer's last order (190 GB) and presents it."""
        # 1. Seed customer's prior fulfilled order for 190 GB
        pkg_190 = get_package_by_code("30HARI_190GB_3HP")
        prior_order = OrderSnapshot.from_package(pkg_190, self.phone).with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(prior_order)

        # 2. Customer navigates to Menu -> "Beli Lagi"
        reply_text, phase, state = self.router.process(text="beli lagi", selected_id="menu_repurchase")
        self.assertEqual(state, "REPURCHASE")
        self.assertEqual(phase, "REPURCHASE_REPLY")
        self.assertIn("190 GB", reply_text)
        self.assertIn("Rp200.000", reply_text)

        # Check interactive payload has repurchase buttons
        interactive = self.router.get_current_interactive()
        self.assertIsNotNone(interactive)
        btn_ids = [btn["reply"]["id"] for btn in interactive["action"]["buttons"]]
        self.assertIn("btn_repurchase_same", btn_ids)
        self.assertIn("btn_other_pkg", btn_ids)

        # 3. Customer clicks "Beli Paket Sama" -> stages order for 190 GB
        reply_buy, phase_buy, state_buy = self.router.process(text="beli", selected_id="btn_repurchase_same")
        self.assertEqual(state_buy, "PURCHASE")
        self.assertEqual(self.router.current_order.package_code, "30HARI_190GB_3HP")
        self.assertEqual(self.router.current_order.price_idr, 200000)
        self.assertIn("190 GB", reply_buy)

    def test_02_repurchase_without_history_redirects_to_catalog(self):
        """Test that customer without history is prompted to open catalog."""
        reply_text, phase, state = self.router.process(text="beli lagi", selected_id="menu_repurchase")
        self.assertEqual(state, "REPURCHASE")
        self.assertIn("belum memiliki riwayat", reply_text)

        # Clicking "Buka Katalog Paket"
        reply_cat, phase_cat, state_cat = self.router.process(text="katalog", selected_id="btn_other_pkg")
        self.assertEqual(state_cat, "CATALOG")
        self.assertEqual(phase_cat, "PACKAGES_REPLY")

    def test_03_abandoning_flow_preserves_fulfilled_order_and_allows_repurchase(self):
        """Regression test: Abandoning a subsequent purchase does not cancel a previously fulfilled order."""
        # 1. Complete and fulfill first order
        pkg_8jam = get_package_by_code("8JAM_2GB")
        fulfilled_order = OrderSnapshot.from_package(pkg_8jam, self.phone, order_id="ORD-FIRST-FULFILLED").with_status(
            OrderStatus.FULFILLED, PaymentStatus.PAID
        )
        self.store.save_order(fulfilled_order)

        # 2. Customer navigates and selects package (enters PACKAGE_DETAIL / stages draft)
        self.router.process(text="1", selected_id="menu_buy")
        self.router.process(text="50GB", selected_id="pkg_14hari_50gb")
        draft_order = self.router.current_order
        self.assertIsNotNone(draft_order)
        self.assertEqual(draft_order.package_code, "14HARI_50GB")

        # 3. Customer decides to cancel/abandon draft and return to menu
        reply_menu, phase_menu, state_menu = self.router.process(text="menu")
        self.assertEqual(state_menu, "MENU")

        # Draft order is cancelled
        draft_in_store = self.store.get_order(draft_order.order_id)
        self.assertEqual(draft_in_store.order_status, OrderStatus.CANCELLED)

        # Fulfilled order remains 100% FULFILLED
        prior_in_store = self.store.get_order("ORD-FIRST-FULFILLED")
        self.assertEqual(prior_in_store.order_status, OrderStatus.FULFILLED)
        self.assertEqual(prior_in_store.payment_status, PaymentStatus.PAID)

        # 4. Repurchase menu recognizes the fulfilled order, NOT the cancelled draft
        reply_rep, phase_rep, state_rep = self.router.process(text="beli lagi", selected_id="menu_repurchase")
        self.assertEqual(state_rep, "REPURCHASE")
        self.assertIn("2 GB", reply_rep)
        self.assertIn("Rp6.000", reply_rep)

    def test_04_asynchronous_order_fulfillment_is_not_overwritten_by_menu_navigation(self):
        """Regression test: If an order was fulfilled in store via webhook while router state was DRAFT,
        navigating back to menu does NOT cancel the fulfilled order."""
        pkg_8jam = get_package_by_code("8JAM_2GB")
        order = self.router.stage_package(pkg_8jam)

        # Simulate webhook callback fulfilling the order in the database store
        fulfilled = self.store.get_order(order.order_id).with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(fulfilled)

        # Customer sends "menu"
        self.router.process(text="menu")

        # In store, status MUST remain FULFILLED, NOT CANCELLED
        rechecked = self.store.get_order(order.order_id)
        self.assertEqual(rechecked.order_status, OrderStatus.FULFILLED)
        self.assertEqual(rechecked.payment_status, PaymentStatus.PAID)


if __name__ == "__main__":
    unittest.main()

