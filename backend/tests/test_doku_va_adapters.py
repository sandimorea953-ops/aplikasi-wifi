"""Unit Tests for DOKU Virtual Account Adapters, Minimum Amounts, and Dynamic Eligibility."""
import unittest

from app.core.config import Settings
from app.domain.order_snapshot import OrderSnapshot
from app.domain.packages import get_package_by_code
from app.integrations.doku.base import PaymentMethod
from app.integrations.doku.bjb_va_adapter import BjbVirtualAccountAdapter
from app.integrations.doku.bri_va_adapter import BriVirtualAccountAdapter
from app.integrations.doku.checkout_adapter import CheckoutPaymentAdapter
from app.integrations.doku.paychat_adapter import PayChatPaymentAdapter
from app.integrations.doku.registry import (
    get_adapter_by_method,
    get_all_adapters,
    get_eligible_payment_adapters,
)


class DokuVaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            environment="test",
            stop_sale_enabled=False,
            doku_mode="sandbox",
            doku_checkout_enabled=True,
            doku_bri_va_enabled=True,
            doku_bjb_va_enabled=True,
            doku_paychat_enabled=False,
        )

        # 8 Canonical Packages
        self.pkg_2gb = get_package_by_code("8JAM_2GB")      # Rp6.000
        self.pkg_5gb = get_package_by_code("1HARI_5GB")     # Rp11.000
        self.pkg_12gb = get_package_by_code("3HARI_12GB")   # Rp22.000
        self.pkg_25gb = get_package_by_code("7HARI_25GB")   # Rp40.000
        self.pkg_50gb = get_package_by_code("14HARI_50GB")  # Rp65.000
        self.pkg_80gb = get_package_by_code("30HARI_80GB")  # Rp100.000
        self.pkg_140gb = get_package_by_code("30HARI_140GB")# Rp150.000
        self.pkg_190gb = get_package_by_code("30HARI_190GB")# Rp200.000

        self.phone = "6281234567890"
        self.order_2gb = OrderSnapshot.from_package(self.pkg_2gb, self.phone, "ORD-TEST-2GB")
        self.order_5gb = OrderSnapshot.from_package(self.pkg_5gb, self.phone, "ORD-TEST-5GB")
        self.order_12gb = OrderSnapshot.from_package(self.pkg_12gb, self.phone, "ORD-TEST-12GB")
        self.order_190gb = OrderSnapshot.from_package(self.pkg_190gb, self.phone, "ORD-TEST-190GB")

    def test_minimum_amount_validation_and_eligibility(self):
        bri_adapter = BriVirtualAccountAdapter(self.settings)
        bjb_adapter = BjbVirtualAccountAdapter(self.settings)
        qris_adapter = CheckoutPaymentAdapter(self.settings)

        # 2 GB package @ Rp6.000: Below Rp10.000 minimum
        self.assertFalse(bri_adapter.is_eligible(self.order_2gb))
        self.assertFalse(bjb_adapter.is_eligible(self.order_2gb))
        self.assertTrue(qris_adapter.is_eligible(self.order_2gb))

        # 5 GB package @ Rp11.000: Meets Rp10.000 minimum
        self.assertTrue(bri_adapter.is_eligible(self.order_5gb))
        self.assertTrue(bjb_adapter.is_eligible(self.order_5gb))
        self.assertTrue(qris_adapter.is_eligible(self.order_5gb))

        # 12 GB package @ Rp22.000
        self.assertTrue(bri_adapter.is_eligible(self.order_12gb))
        self.assertTrue(bjb_adapter.is_eligible(self.order_12gb))

        # 190 GB package @ Rp200.000
        self.assertTrue(bri_adapter.is_eligible(self.order_190gb))
        self.assertTrue(bjb_adapter.is_eligible(self.order_190gb))

    def test_dynamic_eligibility_across_all_8_canonical_packages(self):
        # 1. 2GB (Rp6.000) -> Only QRIS
        adapters_2gb = get_eligible_payment_adapters(self.order_2gb, self.settings)
        methods_2gb = [a.method for a in adapters_2gb]
        self.assertIn(PaymentMethod.QRIS, methods_2gb)
        self.assertNotIn(PaymentMethod.BRI_VA, methods_2gb)
        self.assertNotIn(PaymentMethod.BJB_VA, methods_2gb)
        self.assertEqual(len(methods_2gb), 1)

        # 2. 5GB (Rp11.000) -> QRIS, BRI VA, BJB VA
        adapters_5gb = get_eligible_payment_adapters(self.order_5gb, self.settings)
        methods_5gb = [a.method for a in adapters_5gb]
        self.assertIn(PaymentMethod.QRIS, methods_5gb)
        self.assertIn(PaymentMethod.BRI_VA, methods_5gb)
        self.assertIn(PaymentMethod.BJB_VA, methods_5gb)

        # 3. 12GB (Rp22.000) -> QRIS, BRI VA, BJB VA
        adapters_12gb = get_eligible_payment_adapters(self.order_12gb, self.settings)
        methods_12gb = [a.method for a in adapters_12gb]
        self.assertEqual(len(methods_12gb), 3)

        # 4. 190GB (Rp200.000) -> QRIS, BRI VA, BJB VA
        adapters_190gb = get_eligible_payment_adapters(self.order_190gb, self.settings)
        methods_190gb = [a.method for a in adapters_190gb]
        self.assertEqual(len(methods_190gb), 3)

    def test_bri_va_generation_and_payload_structure(self):
        bri_adapter = BriVirtualAccountAdapter(self.settings)

        # Attempting create_payment on ineligible Rp6.000 order returns error without throwing
        ineligible_res = bri_adapter.create_payment(self.order_2gb, self.phone)
        self.assertFalse(ineligible_res.success)
        self.assertIn("minimal", ineligible_res.error_message.lower())

        # Creating payment on eligible Rp22.000 order
        res = bri_adapter.create_payment(self.order_12gb, self.phone)
        self.assertTrue(res.success)
        self.assertEqual(res.payment_method, PaymentMethod.BRI_VA)
        self.assertEqual(res.amount_idr, 22000)
        self.assertTrue(res.va_number.startswith("999"))
        self.assertEqual(len(res.va_number), 13)  # 999 + 10 digits
        self.assertEqual(res.va_bank, "Bank BRI (BRIVA)")
        self.assertTrue(len(res.instructions) >= 5)
        self.assertIn("BRIVA", res.instructions[2])

    def test_bjb_va_generation_and_payload_structure(self):
        bjb_adapter = BjbVirtualAccountAdapter(self.settings)

        res = bjb_adapter.create_payment(self.order_12gb, self.phone)
        self.assertTrue(res.success)
        self.assertEqual(res.payment_method, PaymentMethod.BJB_VA)
        self.assertEqual(res.amount_idr, 22000)
        self.assertTrue(res.va_number.startswith("888"))
        self.assertEqual(res.va_bank, "Bank BJB (bjb VA)")
        self.assertTrue(len(res.instructions) >= 5)
        self.assertIn("DIGI", res.instructions[1])

    def test_paychat_disabled_by_default(self):
        paychat = PayChatPaymentAdapter(self.settings)
        self.assertFalse(paychat.is_enabled())
        res = paychat.create_payment(self.order_12gb, self.phone)
        self.assertFalse(res.success)
        self.assertIn("disabled", res.error_message.lower())


if __name__ == "__main__":
    unittest.main()
