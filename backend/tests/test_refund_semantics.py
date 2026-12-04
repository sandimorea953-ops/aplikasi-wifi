"""Unit tests for Phased Refund Semantics, Invariants, and Audit Ledger.

Validates:
1. Multi-phase refund state machine:
   PAID / PAID_AWAITING_STOCK -> REFUND_REQUESTED -> REFUND_PENDING -> REFUNDED.
2. Mandatory proof reference: confirm_order_refund strictly forbids empty/missing proof.
3. Truth-in-messaging invariant: Early phases never claim funds have been returned.
4. Failure path: fail_order_refund records REFUND_FAILED with explicit error reasons.
5. Inventory release: Reserved stock is safely released back to AVAILABLE upon refund.
6. Immutable audit ledger: All transitions are durably recorded in refund_audit_ledger.
"""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService


class RefundSemanticsUnitTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        db_path = Path(self.temp_dir.name) / "test_refund_vault.sqlite"
        self.store = CustomerDataStore(db_path=db_path)
        self.settings = Settings(
            _env_file=None,
            biconnect_ruijie_mode="MOCK",
            environment="test",
        )
        self.service = VoucherFulfillmentService(
            settings=self.settings,
            store=self.store,
        )

    def _create_sample_order(self, order_id: str = "ORD-TEST-REF-01", status: OrderStatus = OrderStatus.PAID_AWAITING_STOCK) -> OrderSnapshot:
        from app.domain.packages import get_package_by_code
        pkg = get_package_by_code("1HARI_5GB")
        return OrderSnapshot(
            order_id=order_id,
            customer_phone="6281234567890",
            package_code=pkg.code,
            package_name=pkg.display_name or pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_seconds,
            price_idr=pkg.price_idr,
            max_devices=pkg.max_devices,
            order_status=status,
            payment_status=PaymentStatus.PAID if status == OrderStatus.PAID_AWAITING_STOCK else PaymentStatus.UNPAID,
            created_at=datetime.now(timezone.utc),
        )

    def test_01_multi_phase_refund_state_transitions(self):
        order = self._create_sample_order("ORD-PHASE-01")
        self.store.save_order(order)

        # Phase 1: Request refund
        res1 = self.service.request_order_refund(
            order_id="ORD-PHASE-01",
            operator_id="SUPPORT_OP_1",
            reason="Customer requested cancellation due to stock delay",
        )
        self.assertEqual(res1["status"], "REFUND_REQUESTED")
        db_order = self.store.get_order("ORD-PHASE-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUND_REQUESTED)
        self.assertEqual(db_order.payment_status, PaymentStatus.REFUND_REQUESTED)

        # Phase 2: Mark pending (submitted to gateway)
        res2 = self.service.mark_refund_pending(
            order_id="ORD-PHASE-01",
            operator_id="FINANCE_OP_1",
            gateway_reference="DOKU-BATCH-REF-7721",
            reason="Queued for automated disbursement",
        )
        self.assertEqual(res2["status"], "REFUND_PENDING")
        db_order = self.store.get_order("ORD-PHASE-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUND_PENDING)
        self.assertEqual(db_order.payment_status, PaymentStatus.REFUND_PENDING)

        # Phase 3: Confirm refund with proof
        res3 = self.service.confirm_order_refund(
            order_id="ORD-PHASE-01",
            operator_id="FINANCE_OP_1",
            refund_reference="DOKU-SETTLE-883910",
            proof_data="DOKU Disbursement status: COMPLETED at 2026-11-08T09:00:00Z",
        )
        self.assertEqual(res3["status"], "REFUNDED")
        db_order = self.store.get_order("ORD-PHASE-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUNDED)
        self.assertEqual(db_order.payment_status, PaymentStatus.REFUNDED)

    def test_02_mandatory_proof_reference_enforced(self):
        order = self._create_sample_order("ORD-PROOF-01")
        self.store.save_order(order)

        # Attempt to confirm without proof reference
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-PROOF-01",
                operator_id="OP_TEST",
                refund_reference="",
            )
        self.assertIn("strictly required", str(ctx.exception))

        # Attempt with whitespace only
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-PROOF-01",
                operator_id="OP_TEST",
                refund_reference="   ",
            )
        self.assertIn("strictly required", str(ctx.exception))

        # Status must remain unchanged
        db_order = self.store.get_order("ORD-PROOF-01")
        self.assertEqual(db_order.order_status, OrderStatus.PAID_AWAITING_STOCK)

    def test_03_truth_in_messaging_invariant(self):
        order = self._create_sample_order("ORD-NOTIF-01")
        self.store.save_order(order)

        # Request phase
        self.service.request_order_refund("ORD-NOTIF-01", operator_id="OP_1", reason="Delay")
        notifs = self.store.get_pending_notifications()
        req_notifs = [n for n in notifs if n["notification_type"] == "REFUND_REQUESTED"]
        self.assertEqual(len(req_notifs), 1)
        msg_req = req_notifs[0]["payload"]["message"]
        # Invariant: Must NOT claim money is refunded
        self.assertNotIn("telah sukses dikembalikan", msg_req)
        self.assertNotIn("dana telah masuk", msg_req)
        self.assertIn("sedang diproses", msg_req)

        # Confirm phase
        self.service.confirm_order_refund(
            "ORD-NOTIF-01",
            operator_id="OP_1",
            refund_reference="REF-PROOF-12345",
            proof_data="SETTLED:GATEWAY_TRANSFER_REF-PROOF-12345",
        )
        notifs = self.store.get_pending_notifications()
        conf_notifs = [n for n in notifs if n["notification_type"] == "REFUND_CONFIRMED"]
        self.assertEqual(len(conf_notifs), 1)
        msg_conf = conf_notifs[0]["payload"]["message"]
        # Invariant: Confirms refund and includes exact reference
        self.assertIn("REF-PROOF-12345", msg_conf)
        self.assertIn("sukses dikembalikan", msg_conf)

    def test_04_failure_path_records_refund_failed(self):
        order = self._create_sample_order("ORD-FAIL-01")
        self.store.save_order(order)

        res = self.service.fail_order_refund(
            order_id="ORD-FAIL-01",
            operator_id="BANK_WEBHOOK",
            error_reason="Destination account closed / invalid bank code",
        )
        self.assertEqual(res["status"], "REFUND_FAILED")
        db_order = self.store.get_order("ORD-FAIL-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUND_FAILED)
        self.assertEqual(db_order.payment_status, PaymentStatus.REFUND_FAILED)

        # Check ledger
        history = self.store.get_refund_history("ORD-FAIL-01")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["action"], "FAILED")
        self.assertEqual(history[0]["reason"], "Destination account closed / invalid bank code")

    def test_05_inventory_reservation_released_on_refund(self):
        # 1. Import 1 item
        row = VoucherImportRow(
            package_code="1HARI_5GB",
            voucher_code="RJ-HELD-001",
            hotspot_password="secretpassword",
            profile_id="prof-5gb",
        )
        self.store.import_inventory_batch([row], operator_id="TEST_SETUP")
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 1)

        # 2. Reserve item for order
        item = self.store.reserve_inventory_voucher("1HARI_5GB", order_id="ORD-HELD-01", phone="6281234567890")
        self.assertIsNotNone(item)
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 0)

        # 3. Create and refund order
        order = self._create_sample_order("ORD-HELD-01")
        self.store.save_order(order)
        self.service.confirm_order_refund(
            "ORD-HELD-01",
            operator_id="ADMIN",
            refund_reference="REF-RELEASE-01",
            proof_data="SETTLED:BANK_RELEASE_CONFIRMED_01",
        )

        # 4. Inventory must be returned to AVAILABLE
        self.assertEqual(self.store.get_available_inventory_count("1HARI_5GB"), 1)
        released_item = self.store.get_inventory_item(item.inventory_id)
        self.assertEqual(released_item.status, InventoryStatus.AVAILABLE)

    def test_06_refund_audit_ledger_full_trail(self):
        order = self._create_sample_order("ORD-TRAIL-01")
        self.store.save_order(order)

        self.service.request_order_refund("ORD-TRAIL-01", operator_id="OP_SUPPORT", reason="Cust cancellation")
        self.service.mark_refund_pending("ORD-TRAIL-01", operator_id="OP_FINANCE", gateway_reference="GW-1122")
        self.service.confirm_order_refund(
            "ORD-TRAIL-01",
            operator_id="OP_FINANCE",
            refund_reference="GW-SETTLE-3344",
            proof_data="SETTLED:GATEWAY_DISBURSEMENT_PROOF_3344",
        )

        history = self.store.get_refund_history("ORD-TRAIL-01")
        self.assertEqual(len(history), 3)

        # Step 1
        self.assertEqual(history[0]["action"], "REQUESTED")
        self.assertEqual(history[0]["before_status"], "PAID_AWAITING_STOCK")
        self.assertEqual(history[0]["after_status"], "REFUND_REQUESTED")
        self.assertEqual(history[0]["operator_id"], "OP_SUPPORT")

        # Step 2
        self.assertEqual(history[1]["action"], "SUBMIT_GATEWAY")
        self.assertEqual(history[1]["before_status"], "REFUND_REQUESTED")
        self.assertEqual(history[1]["after_status"], "REFUND_PENDING")
        self.assertEqual(history[1]["gateway_reference"], "GW-1122")

        # Step 3
        self.assertEqual(history[2]["action"], "CONFIRMED")
        self.assertEqual(history[2]["before_status"], "REFUND_PENDING")
        self.assertEqual(history[2]["after_status"], "REFUNDED")
        self.assertEqual(history[2]["gateway_reference"], "GW-SETTLE-3344")

    def test_07_fake_or_dummy_refund_reference_rejected(self):
        order = self._create_sample_order("ORD-FAKE-REF-01")
        self.store.save_order(order)

        dummy_refs = ["12345678", "00000000", "testtest", "dummyref", "abcdefgh", "99999999"]
        for dummy in dummy_refs:
            with self.assertRaises(ValueError) as ctx:
                self.service.confirm_order_refund(
                    order_id="ORD-FAKE-REF-01",
                    operator_id="OP_TEST",
                    refund_reference=dummy,
                    proof_data="SETTLED:GENUINE_GATEWAY_RECEIPT_VALID",
                )
            self.assertIn("Rejecting unverified/dummy refund reference", str(ctx.exception))

    def test_08_incomplete_or_identical_proof_rejected(self):
        order = self._create_sample_order("ORD-PROOF-REJ-01")
        self.store.save_order(order)

        # Missing proof
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-PROOF-REJ-01",
                operator_id="OP_TEST",
                refund_reference="DOKU-DISBURSE-998811",
                proof_data="",
            )
        self.assertIn("strictly required", str(ctx.exception))

        # Proof too short
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-PROOF-REJ-01",
                operator_id="OP_TEST",
                refund_reference="DOKU-DISBURSE-998811",
                proof_data="short",
            )
        self.assertIn("must include verifiable settlement details", str(ctx.exception))

        # Proof identical to reference
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-PROOF-REJ-01",
                operator_id="OP_TEST",
                refund_reference="DOKU-DISBURSE-998811",
                proof_data="DOKU-DISBURSE-998811",
            )
        self.assertIn("cannot merely be the reference string repeated", str(ctx.exception))

    def test_09_duplicate_refund_is_idempotent_and_safe(self):
        order = self._create_sample_order("ORD-DUP-REF-01")
        self.store.save_order(order)

        # First refund succeeds
        res1 = self.service.confirm_order_refund(
            order_id="ORD-DUP-REF-01",
            operator_id="FINANCE",
            refund_reference="DOKU-SETTLE-REAL-1234",
            proof_data="SETTLED:DOKU_DISBURSEMENT_COMPLETED_2026",
        )
        self.assertEqual(res1["status"], "REFUNDED")

        # Second refund is safely idempotent
        res2 = self.service.confirm_order_refund(
            order_id="ORD-DUP-REF-01",
            operator_id="FINANCE",
            refund_reference="DOKU-SETTLE-REAL-1234",
            proof_data="SETTLED:DOKU_DISBURSEMENT_COMPLETED_2026",
        )
        self.assertEqual(res2["status"], "ALREADY_REFUNDED")

        # Ledger records only 1 confirmation
        history = self.store.get_refund_history("ORD-DUP-REF-01")
        self.assertEqual(len(history), 1)

    def test_10_unrefundable_order_status_rejected(self):
        # Order in UNPAID / DRAFT status cannot be refunded
        order = self._create_sample_order("ORD-UNPAID-01", status=OrderStatus.DRAFT)
        self.store.save_order(order)

        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-UNPAID-01",
                operator_id="FINANCE",
                refund_reference="DOKU-SETTLE-REAL-9999",
                proof_data="SETTLED:GATEWAY_TRANSFER_OK_2026",
            )
        self.assertIn("cannot be refunded", str(ctx.exception))

    def test_11_arbitrary_string_proof_rejected_as_settlement(self):
        order = self._create_sample_order("ORD-ARBITRARY-PROOF-01")
        self.store.save_order(order)

        # An arbitrary text string without settlement marker must be rejected
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-ARBITRARY-PROOF-01",
                operator_id="FINANCE",
                refund_reference="DOKU-SETTLE-REAL-8877",
                proof_data="this is just some random english sentence without proof marker",
            )
        self.assertIn("cannot be an arbitrary string", str(ctx.exception))

    def test_12_dummy_placeholder_proof_rejected(self):
        order = self._create_sample_order("ORD-DUMMY-PROOF-01")
        self.store.save_order(order)

        # Dummy placeholder phrases must be rejected
        with self.assertRaises(ValueError) as ctx:
            self.service.confirm_order_refund(
                order_id="ORD-DUMMY-PROOF-01",
                operator_id="FINANCE",
                refund_reference="DOKU-SETTLE-REAL-8877",
                proof_data="sample proof placeholder test",
            )
        self.assertIn("dummy refund proof data", str(ctx.exception))

    def test_13_full_phased_refund_proof_submission_and_verification(self):
        order = self._create_sample_order("ORD-6PHASE-01")
        self.store.save_order(order)

        # Phase 1: Request
        res1 = self.service.request_order_refund(order_id="ORD-6PHASE-01", operator_id="OP1", reason="Customer stock wait")
        self.assertEqual(res1["status"], "REFUND_REQUESTED")

        # Phase 2: Pending
        res2 = self.service.mark_refund_pending(order_id="ORD-6PHASE-01", operator_id="OP2", gateway_reference="GW-PENDING-1234")
        self.assertEqual(res2["status"], "REFUND_PENDING")

        # Phase 3: Submit proof artifact
        res3 = self.service.submit_refund_proof(
            order_id="ORD-6PHASE-01",
            operator_id="FINANCE_STAFF",
            refund_reference="DOKU-DISBURSE-998877",
            proof_data="SETTLED:BANK_TRANSFER_RECEIPT_TRX_998877",
        )
        self.assertEqual(res3["status"], "REFUND_PROOF_SUBMITTED")
        db_order = self.store.get_order("ORD-6PHASE-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUND_PROOF_SUBMITTED)

        # Phase 4: Supervisor verifies proof
        res4 = self.service.verify_refund_proof(
            order_id="ORD-6PHASE-01",
            verifier_operator_id="SUPERVISOR_AUDIT",
            verification_method="MANUAL_BANK_MUTATION_CHECKED",
            verification_notes="Mutasi bank BCA tanggal 2026-11-09 Rp11.000 cocok",
        )
        self.assertEqual(res4["status"], "REFUND_VERIFIED")
        db_order = self.store.get_order("ORD-6PHASE-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUND_VERIFIED)

        # Phase 5: Confirm refund
        res5 = self.service.confirm_order_refund(
            order_id="ORD-6PHASE-01",
            operator_id="FINANCE_LEAD",
            refund_reference="DOKU-DISBURSE-998877",
            proof_data="SETTLED:BANK_TRANSFER_RECEIPT_TRX_998877",
            verifier_id="SUPERVISOR_AUDIT",
        )
        self.assertEqual(res5["status"], "REFUNDED")
        db_order = self.store.get_order("ORD-6PHASE-01")
        self.assertEqual(db_order.order_status, OrderStatus.REFUNDED)
        self.assertEqual(db_order.payment_status, PaymentStatus.REFUNDED)

        # Verify complete audit ledger
        history = self.store.get_refund_history("ORD-6PHASE-01")
        actions = [h["action"] for h in history]
        self.assertIn("REQUESTED", actions)
        self.assertIn("SUBMIT_GATEWAY", actions)
        self.assertIn("PROOF_SUBMITTED", actions)
        self.assertIn("PROOF_VERIFIED", actions)
        self.assertIn("CONFIRMED", actions)


if __name__ == "__main__":
    unittest.main()
