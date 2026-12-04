"""Tests for Universal WhatsApp Response & Contextual Protection (P3 & P11.B).

Verifies:
1. All standard greetings & pings (Halo, Hi, Hai, Hello, P, Ping, Tes, Test, Assalamualaikum, Menu, Mulai) return Main Menu.
2. Unrecognized text while in MENU state returns Main Menu.
3. Unrecognized text while in active transaction provides contextual help without wiping the order.
4. Clean cancellation and return to menu when explicitly requested.
"""
from pathlib import Path
import sys
import unittest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.domain.customer_store import get_customer_store
from app.services.customer_router import CustomerSessionRouter, GREETING_KEYWORDS


class UniversalWhatsAppTestSuite(unittest.TestCase):
    def setUp(self):
        self.store = get_customer_store()
        self.store.clear_all()
        from app.core.config import Settings
        self.phone = "62895618314660"
        self._test_settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False)
        self.router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)

    def tearDown(self):
        self.store.clear_all()

    def test_01_all_greetings_return_main_menu_when_idle(self):
        """Test that every greeting keyword in GREETING_KEYWORDS returns main menu when idle."""
        test_greetings = [
            "Halo", "hi", "Hai", "hello", "P", "p", "ping", "PING",
            "tes", "test", "Assalamualaikum", "assalam", "menu", "mulai", "start",
        ]
        for greet in test_greetings:
            router = CustomerSessionRouter(recipient=self.phone, store=self.store, settings=self._test_settings)
            reply_text, phase, state = router.process(text=greet)
            self.assertEqual(state, "MENU", f"Greeting '{greet}' failed to return MENU state")
            self.assertEqual(phase, "MENU_REPLY")
            self.assertIn("LAYANAN RESMI BICONNECT WIFI", reply_text)
            self.assertIsNotNone(router.get_current_interactive())

    def test_02_unknown_input_in_menu_state_returns_main_menu(self):
        """Test that unknown text or typos while in MENU state safely returns main menu."""
        typos = ["asdfghjk", "xyz123", "mau tanya dong min", "apa kabar", "adakah paket murah?"]
        for t in typos:
            self.router.state = "MENU"
            reply_text, phase, state = self.router.process(text=t)
            self.assertEqual(state, "MENU")
            self.assertEqual(phase, "MENU_REPLY")
            self.assertIn("LAYANAN RESMI BICONNECT WIFI", reply_text)

    def test_03_unknown_input_during_active_order_preserves_order(self):
        """Test that random input during active transaction gives contextual help and does NOT reset order."""
        # 1. Customer stages 80 GB package
        self.router.process(text="80gb", selected_id="pkg_30hari_80gb")
        self.router.process(text="1", selected_id="btn_buy_now")
        self.assertEqual(self.router.state, "PURCHASE")
        self.assertIsNotNone(self.router.current_order)
        self.assertEqual(self.router.current_order.package_code, "30HARI_80GB")

        # 2. Customer types random greeting or query
        reply_hint, phase_hint, state_hint = self.router.process(text="gimana ya min?")
        # State MUST remain in PURCHASE or provide ACTIVE_ORDER_HINT, NOT reset to MENU!
        self.assertEqual(state_hint, "PURCHASE")
        self.assertIn(phase_hint, ("PURCHASE_HINT_REPLY", "ACTIVE_ORDER_HINT"))
        self.assertIn("80 GB", reply_hint)
        self.assertIn("Pesanan Anda", reply_hint)
        # Order snapshot is preserved!
        self.assertIsNotNone(self.router.current_order)
        self.assertEqual(self.router.current_order.package_code, "30HARI_80GB")

    def test_04_explicit_cancel_cleans_active_order(self):
        """Test that typing 'batal' or clicking btn_cancel cancels the draft order."""
        self.router.process(text="25gb", selected_id="pkg_7hari_25gb")
        self.router.process(text="1", selected_id="btn_buy_now")
        self.assertEqual(self.router.state, "PURCHASE")

        reply_cancel, phase_cancel, state_cancel = self.router.process(text="batal", selected_id="btn_cancel")
        self.assertEqual(state_cancel, "CATALOG")
        self.assertIsNone(self.router.current_order)
        self.assertIn("dibatalkan", reply_cancel.lower())


if __name__ == "__main__":
    unittest.main()

