"""BiConnect M24.2 - Staging Concurrency & Persistence Verification Suite

Authoritative verification for:
1. Multi-customer concurrent access and state isolation.
2. Same-customer concurrent message processing with session synchronization.
3. Duplicate checkout handling and draft order cancellation / supersession.
4. Idempotent payment callback processing and mock voucher delivery.
5. Session state and message thread persistence across service reinstantiation.
6. Fail-closed safety guard preventing operation against production vaults.
7. Credential masking and data sanitization.
"""

import concurrent.futures
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest

# Environment & sys.path setup
BACKEND = Path(__file__).resolve().parents[1]
import sys
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
venv_site = BACKEND / ".venv" / "Lib" / "site-packages"
if venv_site.exists():
    sys.path.insert(0, str(venv_site))

from app.domain.customer_store import get_customer_store, CustomerDataStore
from app.domain.order_snapshot import OrderStatus, PaymentStatus
from app.domain.packages import BOT_PACKAGES
from app.domain.whatsapp_contract import normalize_phone
from app.services.whatsapp_simulator_service import (
    WhatsAppSimulatorService,
    SecurityViolationError,
    is_synthetic_phone,
)


class TestM242StagingConcurrencyAndPersistence(unittest.TestCase):
    """Authoritative test suite for M24.2 staging concurrency, persistence, and isolation."""

    def setUp(self):
        WhatsAppSimulatorService.reset_instance()
        self.temp_dir = tempfile.mkdtemp(prefix="biconnect_m24_2_test_")
        self.db_path = Path(self.temp_dir) / "staging_simulator_test.sqlite"
        self.old_env_db = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.db_path)

        # Initialize test data store
        self.store = get_customer_store(str(self.db_path))
        self.sim = WhatsAppSimulatorService(store=self.store)

    def tearDown(self):
        WhatsAppSimulatorService.reset_instance()
        if self.old_env_db:
            os.environ["BICONNECT_VAULT_DB_PATH"] = self.old_env_db
        else:
            os.environ.pop("BICONNECT_VAULT_DB_PATH", None)

        if hasattr(self, "temp_dir") and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_multi_customer_concurrent_isolation(self):
        """Scenario 1: Multiple simulated customers transact simultaneously without data leakage."""
        test_phones = [
            "62895618314660",
            "6281234567890",
            "6285123456789",
            "6289999999999",
            "6288888888888",
        ]
        results = {}
        errors = []

        def customer_workflow(phone: str, pkg_code: str):
            try:
                # 1. Select package -> PACKAGE_DETAIL
                st1 = self.sim.send_message(phone, selected_id=f"pkg_{pkg_code.lower()}")
                # 2. Buy now -> PURCHASE
                st2 = self.sim.send_message(phone, selected_id="btn_buy_now")
                # 3. Confirm pay -> WAITING_PAYMENT
                st3 = self.sim.send_message(phone, selected_id="btn_confirm_pay")
                # 4. Read final state
                final_state = self.sim.get_simulator_state(phone)
                return phone, final_state
            except Exception as e:
                errors.append((phone, str(e)))
                raise

        packages = [
            "BOT_8JAM_2GB",
            "BOT_1HARI_5GB",
            "BOT_3HARI_15GB",
            "BOT_7HARI_30GB",
            "BOT_14HARI_50GB",
        ]

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_phone = {
                executor.submit(customer_workflow, phone, pkg): phone
                for phone, pkg in zip(test_phones, packages)
            }
            for future in concurrent.futures.as_completed(future_to_phone):
                phone, state = future.result()
                results[phone] = state

        self.assertEqual(len(errors), 0, f"Encountered concurrency errors: {errors}")
        self.assertEqual(len(results), 5)

        # Verify strict isolation: each phone has its own order and correct package
        for phone, pkg in zip(test_phones, packages):
            state = results[phone]
            self.assertEqual(state["customer"]["phone"], phone)
            self.assertEqual(state["router_state"], "WAITING_PAYMENT")
            self.assertIsNotNone(state["current_order"])
            self.assertEqual(state["current_order"]["package_code"], pkg)
            # Verify masked phone
            self.assertTrue(state["customer"]["phone_masked"].endswith(phone[-4:]))

    def test_same_customer_concurrent_requests_safety(self):
        """Scenario 2: Concurrent requests from the same customer do not corrupt session state."""
        phone = "62895618314660"
        messages = ["menu", "katalog", "bantuan", "menu_quota", "menu_history"]

        errors = []
        lock = threading.Lock()

        def send_msg(text):
            try:
                if text.startswith("menu_"):
                    return self.sim.send_message(phone, selected_id=text)
                return self.sim.send_message(phone, text=text)
            except Exception as e:
                with lock:
                    errors.append(str(e))
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(send_msg, msg) for msg in messages]
            concurrent.futures.wait(futures)

        self.assertEqual(len(errors), 0)

        # Check final state is coherent
        state = self.sim.get_simulator_state(phone)
        self.assertIn(state["router_state"], ["MENU", "CATALOG", "SUPPORT", "QUOTA", "HISTORY"])
        # Thread must have messages recorded coherently
        thread = state["thread"]
        self.assertGreaterEqual(len(thread), 5)

    def test_duplicate_checkout_replaces_draft(self):
        """Scenario 3: Selecting a new package while order is WAITING_PAYMENT supersedes draft."""
        phone = "62895618314660"

        # First checkout: 1 Hari 5 GB
        self.sim.send_message(phone, selected_id="pkg_bot_1hari_5gb")
        self.sim.send_message(phone, selected_id="btn_buy_now")
        st1 = self.sim.send_message(phone, selected_id="btn_confirm_pay")
        order_id_1 = st1["current_order"]["order_id"]
        self.assertEqual(st1["current_order"]["package_code"], "BOT_1HARI_5GB")

        # Second checkout: 7 Hari 30 GB (customer changes mind)
        self.sim.send_message(phone, selected_id="pkg_bot_7hari_30gb")
        self.sim.send_message(phone, selected_id="btn_buy_now")
        st2 = self.sim.send_message(phone, selected_id="btn_confirm_pay")
        order_id_2 = st2["current_order"]["order_id"]

        self.assertNotEqual(order_id_1, order_id_2)
        self.assertEqual(st2["current_order"]["package_code"], "BOT_7HARI_30GB")
        self.assertEqual(st2["current_order"]["price_idr"], 30000)

    def test_duplicate_payment_idempotency(self):
        """Scenario 4: Duplicate payment callbacks return idempotent results without double issuance."""
        phone = "62895618314660"

        # Checkout
        self.sim.send_message(phone, selected_id="pkg_bot_7hari_30gb")
        self.sim.send_message(phone, selected_id="btn_buy_now")
        self.sim.send_message(phone, selected_id="btn_confirm_pay")

        # First payment simulation
        pay1 = self.sim.simulate_payment(phone)
        self.assertTrue(pay1["success"])
        voucher_code_1 = pay1["voucher"]
        self.assertEqual(pay1["payment_status"], "PAID")

        # Second payment simulation (duplicate callback)
        pay2 = self.sim.simulate_payment(phone)
        self.assertTrue(pay2["success"])
        voucher_code_2 = pay2["voucher"]
        self.assertEqual(pay2["payment_status"], "PAID")

        # Vouchers must match identically (idempotent fulfillment)
        self.assertEqual(voucher_code_1, voucher_code_2)

    def test_persistence_across_service_reinstantiation(self):
        """Scenario 5: State and conversation history persist across service process restarts."""
        phone = "62895618314660"

        # Transact on first simulator instance
        self.sim.send_message(phone, selected_id="pkg_bot_30hari_100gb")
        self.sim.send_message(phone, selected_id="btn_buy_now")
        self.sim.send_message(phone, selected_id="btn_confirm_pay")
        state1 = self.sim.get_simulator_state(phone)
        order_id = state1["current_order"]["order_id"]

        # Simulate payment
        pay_result = self.sim.simulate_payment(phone)
        issued_voucher = pay_result["voucher"]

        # Drop simulator instance and recreate completely new instance pointing to same SQLite DB
        WhatsAppSimulatorService.reset_instance()
        del self.sim
        del self.store

        # Fresh data store pointing to the exact same database file
        new_store = get_customer_store(str(self.db_path))

        # Verify persistent store state
        restored_order = new_store.get_order(order_id)
        self.assertIsNotNone(restored_order)
        self.assertEqual(restored_order.order_status, OrderStatus.FULFILLED)
        self.assertEqual(restored_order.payment_status, PaymentStatus.PAID)
        self.assertEqual(restored_order.package_code, "BOT_30HARI_100GB")

        # Verify voucher persistence
        restored_voucher = new_store.get_voucher_by_order_id(order_id)
        self.assertIsNotNone(restored_voucher)
        self.assertEqual(restored_voucher.code, issued_voucher)
        self.assertEqual(restored_voucher.package_code, "BOT_30HARI_100GB")

    def test_fail_closed_production_db_guard(self):
        """Scenario 6: Instantiating simulator pointing to production customer_vault.sqlite raises SecurityViolationError."""
        WhatsAppSimulatorService.reset_instance()
        class MockProductionStore:
            db_path = Path("/var/lib/biconnect/customer_vault.sqlite")

        with self.assertRaises(SecurityViolationError):
            WhatsAppSimulatorService(store=MockProductionStore())

    def test_credential_and_data_masking(self):
        """Scenario 7: Ensure phone numbers and voucher codes are properly masked in UI outputs."""
        phone = "62895618314660"
        self.sim.send_message(phone, selected_id="pkg_bot_1hari_5gb")
        self.sim.send_message(phone, selected_id="btn_buy_now")
        self.sim.send_message(phone, selected_id="btn_confirm_pay")
        state = self.sim.get_simulator_state(phone)
        pay = self.sim.simulate_payment(phone)

        # Phone masking
        phone_masked = state["customer"]["phone_masked"]
        self.assertEqual(phone_masked, "628***4660")
        self.assertNotIn("61831", phone_masked)

        # Voucher masking
        state_after_pay = self.sim.get_simulator_state(phone)
        raw_code = state_after_pay["active_voucher"]["voucher_code_raw"]
        masked_code = state_after_pay["active_voucher"]["voucher_code_masked"]
        self.assertTrue(masked_code.startswith("VC-***-"))
        self.assertEqual(masked_code[-4:], raw_code[-4:])


if __name__ == "__main__":
    unittest.main()
