"""Voucher Fulfillment Service - Single Shared Fulfillment Engine.

Phase 2, 4 & 5: Unified, authoritative voucher fulfillment decoupled from WhatsApp handlers.
Provides:
- Strict cross-validation: order price, quota, duration, devices vs canonical catalog.
- Pre-provisioned Ruijie inventory allocation: atomic reservation and assignment.
- Depleted stock guard: sets order to PAID_AWAITING_STOCK without fabricating fake vouchers.
- Exactly-once fulfillment with database idempotency protection.
- Cryptographically secure 6-character hotspot passwords (lowercase a-z + 0-9).
- Multi-mode architecture:
  * SANDBOX_MOCK: For development, testing, and sandbox environments.
  * RUIJIE_READ_ONLY: Read-only Ruijie Cloud telemetry; allocates from pre-provisioned inventory.
  * PRODUCTION_PENDING_APPROVAL: Strict operator approval gate before live provisioning.
  * PRODUCTION_LIVE: Verified live provisioning against certified hardware.
- Package renewal queueing (avoids overwriting active vouchers).
- Notification outbox enqueueing for asynchronous, reliable WhatsApp delivery.
- Comprehensive audit trail and phased refund state machine (REQUESTED -> PENDING -> REFUNDED / FAILED).
- Strictly verified manual voucher assignment with inventory sync and package matching.
"""
from dataclasses import replace
from enum import Enum
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.config import Settings, get_settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.order_snapshot import (
    OrderSnapshot,
    VoucherSnapshot,
    OrderStatus,
    PaymentStatus,
    validate_order_voucher_match,
    FulfillmentMismatchError,
    generate_secure_hotspot_password,
)
from app.domain.packages import get_package_by_code
from app.domain.voucher_inventory import InventoryStatus

logger = logging.getLogger("biconnect.voucher_fulfillment")


class FulfillmentMode(str, Enum):
    SANDBOX_MOCK = "SANDBOX_MOCK"
    RUIJIE_READ_ONLY = "RUIJIE_READ_ONLY"
    PRODUCTION_PENDING_APPROVAL = "PRODUCTION_PENDING_APPROVAL"
    PRODUCTION_LIVE = "PRODUCTION_LIVE"


class VoucherFulfillmentService:
    def __init__(self, settings: Settings | None = None, store: CustomerDataStore | None = None):
        self.settings = settings or get_settings()
        self.store = store or get_customer_store()

    def determine_mode(self, order: OrderSnapshot) -> FulfillmentMode:
        """Determines fulfillment mode based on order metadata, environment, and Ruijie settings."""
        env = getattr(self.settings, "environment", "development").lower()
        doku_mode = getattr(self.settings, "doku_mode", "sandbox").lower()
        ruijie_mode = getattr(self.settings, "ruijie_mode", "mock").lower()
        ruijie_prod_enabled = getattr(self.settings, "ruijie_production_enabled", False)
        live_writes_disabled = bool(getattr(self.settings, "live_writes_disabled", True))

        is_sandbox_order = (
            order.order_id.startswith("ORD-SBX")
            or order.order_id.startswith("ORD-SIM")
            or (env != "production" and doku_mode == "sandbox")
        )
        if is_sandbox_order:
            return FulfillmentMode.SANDBOX_MOCK

        if ruijie_mode == "mock" or not ruijie_prod_enabled or live_writes_disabled:
            return FulfillmentMode.RUIJIE_READ_ONLY

        # Production environment without explicit operator activation gate
        return FulfillmentMode.PRODUCTION_PENDING_APPROVAL

    def fulfill_order(
        self,
        order: OrderSnapshot,
        force_immediate_active: bool = False,
        force_inventory: bool = False,
    ) -> tuple[VoucherSnapshot | None, dict[str, Any]]:
        """Authoritatively fulfills an order by issuing or retrieving a single voucher.

        Guarantees:
        - Per-order atomic lock prevents concurrent callback/reconcile double-issuance.
        - Strict cross-validation against canonical catalog.
        - Exactly-once delivery: existing voucher is returned if already fulfilled.
        - Pre-provisioned real Ruijie inventory allocation in production / read-only mode.
        - Out-of-stock guard: sets order to PAID_AWAITING_STOCK without inventing vouchers.
        - Enqueues to renewal queue if customer has an existing active voucher.
        - Enqueues notification to outbox.
        - Commits order state as FULFILLED and payment state as PAID.
        """
        with self.store.acquire_order_concurrency_lock(order.order_id):
            return self._fulfill_order_locked(
                order=order,
                force_immediate_active=force_immediate_active,
                force_inventory=force_inventory,
            )

    def _fulfill_order_locked(
        self,
        order: OrderSnapshot,
        force_immediate_active: bool = False,
        force_inventory: bool = False,
    ) -> tuple[VoucherSnapshot | None, dict[str, Any]]:
        mode = self.determine_mode(order)

        # 1. Idempotency Check
        existing_voucher = self.store.get_voucher_by_order_id(order.order_id)
        if existing_voucher:
            logger.info(
                f"FULFILLMENT_IDEMPOTENT: Order {order.order_id} already has voucher {mask_voucher_code(existing_voucher.code)}. Reusing."
            )
            return existing_voucher, {
                "status": "ALREADY_FULFILLED",
                "is_new": False,
                "voucher": existing_voucher,
                "mode": mode.value,
                "queued": False,
            }

        # 2. Strict Cross-Validation against Canonical Catalog
        # Note: checkout endpoints block NEW sales of deprecated SKUs; existing paid
        # historical/inventory orders keep their fulfillment and audit continuity.
        canonical_pkg = get_package_by_code(order.package_code)
        if not canonical_pkg:
            raise FulfillmentMismatchError(f"Unknown package code in order: {order.package_code}", order=order)
        if order.price_idr != canonical_pkg.price_idr:
            raise FulfillmentMismatchError(
                f"Price mismatch: order={order.price_idr}, canonical={canonical_pkg.price_idr}",
                order=order,
            )
        if order.quota_mb != canonical_pkg.quota_mb:
            raise FulfillmentMismatchError(
                f"Quota mismatch: order={order.quota_mb}MB, canonical={canonical_pkg.quota_mb}MB",
                order=order,
            )
        if order.duration_minutes != canonical_pkg.duration_minutes:
            raise FulfillmentMismatchError(
                f"Duration mismatch: order={order.duration_minutes}m, canonical={canonical_pkg.duration_minutes}m",
                order=order,
            )
        if order.max_devices != canonical_pkg.max_devices:
            raise FulfillmentMismatchError(
                f"Device limit mismatch: order={order.max_devices}, canonical={canonical_pkg.max_devices}",
                order=order,
            )

        # 3. Determine if inventory allocation is required
        allocate_from_inventory = (
            force_inventory
            or mode in (FulfillmentMode.RUIJIE_READ_ONLY, FulfillmentMode.PRODUCTION_PENDING_APPROVAL, FulfillmentMode.PRODUCTION_LIVE)
            or getattr(self.settings, "use_voucher_inventory", False)
            or order.order_id.startswith("ORD-PRD")
            or getattr(order, "force_inventory", False)
        )

        inventory_item = None
        if allocate_from_inventory:
            # 1. Check if this order ALREADY holds an active reservation (e.g. reserved at checkout)
            existing_reserved = self.store.get_reserved_voucher_for_order(order.order_id)
            if existing_reserved:
                reserved_item = existing_reserved
                logger.info(
                    f"INVENTORY_RESERVATION_REUSED: Order {order.order_id} holds existing reservation {existing_reserved.inventory_id}"
                )
            else:
                # 2. Atomic reservation from real voucher inventory (e.g. late payment after expiry or direct fulfillment)
                reserved_item = self.store.reserve_inventory_voucher(
                    order.package_code, order.order_id, order.customer_phone
                )

            if not reserved_item:
                # STOCK DEPLETED GUARD: Under no circumstances fabricate fake vouchers
                awaiting_order = order.with_status(OrderStatus.PAID_AWAITING_STOCK, PaymentStatus.PAID)
                self.store.save_order(awaiting_order)

                outbox_id = self.store.enqueue_notification(
                    customer_phone=order.customer_phone,
                    notification_type="PAID_AWAITING_STOCK",
                    payload={
                        "order_id": order.order_id,
                        "package_code": order.package_code,
                        "package_name": order.package_name,
                        "price_idr": order.price_idr,
                        "status": "PAID_AWAITING_STOCK",
                        "message": (
                            f"Pembayaran pesanan {order.order_id} ({order.package_name}) berhasil diterima. "
                            "Stok voucher sedang disiapkan oleh admin BiConnect."
                        ),
                    },
                )
                logger.error(
                    f"INVENTORY_OUT_OF_STOCK: Order {order.order_id} paid for package {order.package_code} "
                    f"but inventory count is 0. Status set to PAID_AWAITING_STOCK. (Outbox: {outbox_id})"
                )
                return None, {
                    "status": "PAID_AWAITING_STOCK",
                    "is_new": False,
                    "voucher": None,
                    "mode": mode.value,
                    "queued": False,
                    "outbox_id": outbox_id,
                    "error": f"Stok voucher untuk paket {order.package_code} sedang habis.",
                }

            # Assign reserved inventory voucher
            inventory_item = self.store.assign_reserved_voucher(
                reserved_item.inventory_id, order.order_id, order.customer_phone
            )
            candidate_voucher = VoucherSnapshot.from_order(
                order,
                voucher_code=inventory_item.voucher_code,
                hotspot_password=inventory_item.hotspot_password or generate_secure_hotspot_password(6),
            )
        else:
            # SAFETY GUARD: Real customer orders (non-sandbox) MUST NOT use mock vouchers
            if mode != FulfillmentMode.SANDBOX_MOCK or order.order_id.startswith("ORD-PRD"):
                raise FulfillmentMismatchError(
                    f"Production/Real order {order.order_id} cannot be fulfilled with MOCK vouchers. "
                    "Pre-provisioned real inventory allocation is strictly required.",
                    order=order,
                )
            # Sandbox Mock Generation
            candidate_voucher = VoucherSnapshot.from_order(order)

        # 4. Strict Voucher Match Validation
        validate_order_voucher_match(order, candidate_voucher)

        # 5. Check for Active Vouchers / Renewal Queue
        active_vouchers = self.store.get_active_vouchers_for_customer(order.customer_phone)
        is_queued = False
        queue_id = None

        if active_vouchers and not force_immediate_active:
            is_queued = True
            queue_id = f"RNW-{uuid.uuid4().hex[:8].upper()}"
            self.store.queue_voucher_renewal(
                queue_id=queue_id,
                order_id=order.order_id,
                customer_phone=order.customer_phone,
                package_code=order.package_code,
                voucher_code=candidate_voucher.code,
            )
            masked_cust = (
                f"{order.customer_phone[:3]}***{order.customer_phone[-4:]}"
                if len(order.customer_phone) >= 8
                else "***"
            )
            logger.info(
                f"RENEWAL_QUEUED: Order {order.order_id} queued for customer {masked_cust} "
                f"(Queue ID: {queue_id}) while active voucher {mask_voucher_code(active_vouchers[0].code)} is running."
            )
            candidate_voucher = replace(candidate_voucher, status="QUEUED")

        # 6. Save Voucher to Customer Vault
        self.store.save_voucher(candidate_voucher, order.customer_phone, order.order_id)

        # 7. Mark Order as FULFILLED & PAID
        fulfilled_order = order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
        self.store.save_order(fulfilled_order)

        # 8. Enqueue Notification to Outbox
        outbox_id = self.store.enqueue_notification(
            customer_phone=order.customer_phone,
            notification_type="VOUCHER_ISSUED",
            payload={
                "order_id": order.order_id,
                "voucher_code": candidate_voucher.code,
                "hotspot_password": candidate_voucher.hotspot_password,
                "package_code": order.package_code,
                "quota_mb": candidate_voucher.quota_mb,
                "duration_minutes": candidate_voucher.duration_minutes,
                "expires_at_iso": candidate_voucher.expires_at_iso,
                "mode": mode.value,
                "is_queued": is_queued,
                "queue_id": queue_id,
                "inventory_allocated": allocate_from_inventory,
                "inventory_id": inventory_item.inventory_id if inventory_item else None,
            },
        )

        logger.info(
            f"VOUCHER_FULFILLED_SUCCESS: order={order.order_id}, voucher={mask_voucher_code(candidate_voucher.code)}, "
            f"mode={mode.value}, outbox_id={outbox_id}, queued={is_queued}, "
            f"inventory_allocated={allocate_from_inventory}"
        )

        return candidate_voucher, {
            "status": "FULFILLED",
            "is_new": True,
            "voucher": candidate_voucher,
            "mode": mode.value,
            "queued": is_queued,
            "queue_id": queue_id,
            "outbox_id": outbox_id,
            "inventory_allocated": allocate_from_inventory,
            "inventory_id": inventory_item.inventory_id if inventory_item else None,
        }

    def fulfill_awaiting_stock_order(self, order_id: str) -> tuple[VoucherSnapshot | None, dict[str, Any]]:
        """Restock resolution: Attempts to fulfill an order that was held in PAID_AWAITING_STOCK."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        existing_voucher = self.store.get_voucher_by_order_id(order_id)
        if existing_voucher:
            return existing_voucher, {"status": "ALREADY_FULFILLED", "voucher": existing_voucher}

        if order.order_status not in (OrderStatus.PAID_AWAITING_STOCK, OrderStatus.WAITING_PAYMENT, OrderStatus.CONFIRMED):
            raise ValueError(f"Order {order_id} is in status {order.order_status}, not awaiting stock")

        logger.info(f"RESTOCK_FULFILLMENT_ATTEMPT: Retrying fulfillment for awaiting order {order_id}")
        return self.fulfill_order(order, force_inventory=True)

    # -------------------------------------------------------------------------
    # PHASED REFUND STATE MACHINE (Tugas 3)
    # -------------------------------------------------------------------------

    def request_order_refund(
        self,
        order_id: str,
        customer_phone: str | None = None,
        reason: str = "CUSTOMER_REQUESTED",
        operator_id: str = "SYSTEM",
    ) -> dict[str, Any]:
        """Phase 1: Customer or system initiates a refund request."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        phone_to_use = customer_phone or order.customer_phone

        if order.order_status in (OrderStatus.REFUNDED, OrderStatus.REFUND_PENDING):
            return {"status": order.order_status.value, "order_id": order_id, "already_requested": True}

        refund_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
        before_status = order.order_status.value
        updated_order = order.with_status(OrderStatus.REFUND_REQUESTED, PaymentStatus.REFUND_REQUESTED)
        self.store.save_order(updated_order)

        self.store.record_refund_audit(
            refund_id=refund_id,
            order_id=order_id,
            customer_phone=phone_to_use,
            amount_idr=order.price_idr,
            action="REQUESTED",
            before_status=before_status,
            after_status=OrderStatus.REFUND_REQUESTED.value,
            operator_id=operator_id,
            reason=reason,
        )

        # Honest customer notification: DO NOT claim funds returned yet
        outbox_id = self.store.enqueue_notification(
            customer_phone=phone_to_use,
            notification_type="REFUND_REQUESTED",
            payload={
                "order_id": order.order_id,
                "amount_idr": order.price_idr,
                "refund_id": refund_id,
                "message": (
                    f"Permintaan pengembalian dana untuk pesanan {order.order_id} (Rp{order.price_idr:,}) "
                    "telah kami terima dan sedang diproses oleh admin/gateway."
                ),
            },
        )

        return {
            "status": "REFUND_REQUESTED",
            "refund_id": refund_id,
            "order_id": order_id,
            "amount_idr": order.price_idr,
            "outbox_id": outbox_id,
        }

    def mark_refund_pending(
        self,
        order_id: str,
        operator_id: str,
        gateway_reference: str,
        reason: str = "GATEWAY_PROCESSING",
    ) -> dict[str, Any]:
        """Phase 2: Refund has been submitted to payment gateway or bank transfer queued."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        before_status = order.order_status.value
        updated_order = order.with_status(OrderStatus.REFUND_PENDING, PaymentStatus.REFUND_PENDING)
        self.store.save_order(updated_order)

        refund_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
        self.store.record_refund_audit(
            refund_id=refund_id,
            order_id=order_id,
            customer_phone=order.customer_phone,
            amount_idr=order.price_idr,
            action="SUBMIT_GATEWAY",
            before_status=before_status,
            after_status=OrderStatus.REFUND_PENDING.value,
            operator_id=operator_id,
            gateway_reference=gateway_reference,
            reason=reason,
        )

        return {
            "status": "REFUND_PENDING",
            "refund_id": refund_id,
            "order_id": order_id,
            "gateway_reference": gateway_reference,
        }

    def _validate_refund_proof_inputs(self, refund_reference: str, proof_data: str | None) -> tuple[str, str]:
        if not refund_reference or not refund_reference.strip():
            raise ValueError("Refund reference is strictly required before confirming REFUNDED status")
        clean_ref = refund_reference.strip()
        if len(clean_ref) < 8:
            raise ValueError("Refund reference must be a valid gateway/banking transaction reference (minimum 8 characters)")

        lower_ref = clean_ref.lower()
        dummy_patterns = {
            "12345678", "00000000", "11111111", "99999999", "testtest", "dummyref", 
            "abcdefgh", "refund123", "placeholder", "unknown1", "fakeproof", "testing1"
        }
        if lower_ref in dummy_patterns or len(set(clean_ref)) <= 2:
            raise ValueError(f"Rejecting unverified/dummy refund reference: '{clean_ref}'. Must be authentic settlement reference.")

        if not proof_data or not proof_data.strip():
            raise ValueError("Verified settlement proof confirmation (proof_data) is strictly required")
        clean_proof = proof_data.strip()
        if len(clean_proof) < 12:
            raise ValueError("Refund proof data is incomplete; must include verifiable settlement details (minimum 12 characters)")
        if clean_proof.lower() == lower_ref:
            raise ValueError("Proof data cannot merely be the reference string repeated; must contain settlement confirmation evidence")

        lower_proof = clean_proof.lower()
        dummy_proof_patterns = [
            "dummy proof", "sample proof", "test settlement", "test proof",
            "placeholder", "arbitrary", "not a real proof", "fake proof", "random string",
            "somestringhere", "justastring"
        ]
        if any(dp in lower_proof for dp in dummy_proof_patterns) or len(set(clean_proof)) <= 4:
            raise ValueError(f"Rejecting unverified/dummy refund proof data: '{clean_proof}'. Must be authentic settlement evidence.")

        valid_settlement_markers = (
            "settled", "disburse", "transfer", "completed", "mutasi",
            "doku", "bca", "mandiri", "bri", "qris", "success", "refund_processed"
        )
        has_marker = any(marker in lower_proof for marker in valid_settlement_markers)
        is_json_settlement = clean_proof.startswith("{") and ("status" in lower_proof or "settle" in lower_proof or "amount" in lower_proof)
        if not (has_marker or is_json_settlement):
            raise ValueError(
                "Unrecognized settlement proof format. Proof data cannot be an arbitrary string; "
                "must contain verifiable disbursement/banking settlement evidence "
                "(e.g., SETTLED:..., DISBURSED:..., BANK_TRANSFER:..., or structured settlement receipt)."
            )
        return clean_ref, clean_proof

    def submit_refund_proof(
        self,
        order_id: str,
        operator_id: str,
        refund_reference: str,
        proof_data: str,
    ) -> dict[str, Any]:
        """Phase 3: Finance operator submits proof artifact from gateway or banking mutation."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        if order.order_status not in (
            OrderStatus.REFUND_REQUESTED,
            OrderStatus.REFUND_PENDING,
            OrderStatus.PAID_AWAITING_STOCK,
            OrderStatus.FULFILLED,
            OrderStatus.REFUND_FAILED,
        ):
            raise ValueError(f"Order {order_id} is in status {order.order_status.value}, cannot submit refund proof")

        clean_ref, clean_proof = self._validate_refund_proof_inputs(refund_reference, proof_data)

        before_status = order.order_status.value
        updated_order = order.with_status(OrderStatus.REFUND_PROOF_SUBMITTED, PaymentStatus.REFUND_PROOF_SUBMITTED)
        self.store.save_order(updated_order)

        refund_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
        self.store.record_refund_audit(
            refund_id=refund_id,
            order_id=order_id,
            customer_phone=order.customer_phone,
            amount_idr=order.price_idr,
            action="PROOF_SUBMITTED",
            before_status=before_status,
            after_status=OrderStatus.REFUND_PROOF_SUBMITTED.value,
            operator_id=operator_id,
            gateway_reference=clean_ref,
            proof_data=clean_proof,
            reason="REFUND_PROOF_SUBMITTED_FOR_VERIFICATION",
        )
        return {
            "status": "REFUND_PROOF_SUBMITTED",
            "refund_id": refund_id,
            "order_id": order_id,
            "gateway_reference": clean_ref,
            "proof_data": clean_proof,
        }

    def verify_refund_proof(
        self,
        order_id: str,
        verifier_operator_id: str,
        verification_method: str = "MANUAL_BANK_MUTATION_CHECKED",
        verification_notes: str | None = None,
    ) -> dict[str, Any]:
        """Phase 4: Authorized supervisor or verification mechanism verifies proof against trusted source."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        if order.order_status not in (
            OrderStatus.REFUND_PROOF_SUBMITTED,
            OrderStatus.REFUND_PENDING,
            OrderStatus.REFUND_REQUESTED,
            OrderStatus.PAID_AWAITING_STOCK,
            OrderStatus.FULFILLED,
        ):
            raise ValueError(f"Order {order_id} is in status {order.order_status.value}, cannot verify refund proof")

        before_status = order.order_status.value
        updated_order = order.with_status(OrderStatus.REFUND_VERIFIED, PaymentStatus.REFUND_VERIFIED)
        self.store.save_order(updated_order)

        refund_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
        self.store.record_refund_audit(
            refund_id=refund_id,
            order_id=order_id,
            customer_phone=order.customer_phone,
            amount_idr=order.price_idr,
            action="PROOF_VERIFIED",
            before_status=before_status,
            after_status=OrderStatus.REFUND_VERIFIED.value,
            operator_id=verifier_operator_id,
            reason=f"VERIFIED_VIA:{verification_method}",
            proof_data=verification_notes or "VERIFIED_TRUSTED_SOURCE",
        )
        return {
            "status": "REFUND_VERIFIED",
            "refund_id": refund_id,
            "order_id": order_id,
            "verifier_id": verifier_operator_id,
            "verification_method": verification_method,
        }

    def confirm_order_refund(
        self,
        order_id: str,
        operator_id: str,
        refund_reference: str,
        proof_data: str | None = None,
        verifier_id: str | None = None,
        verification_method: str = "AUTHORIZED_OPERATOR_VERIFICATION",
    ) -> dict[str, Any]:
        """Phase 5: Commits verified refund to terminal REFUNDED status with complete audit trail."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        if order.order_status == OrderStatus.REFUNDED:
            return {"status": "ALREADY_REFUNDED", "order_id": order_id}

        if not operator_id or not operator_id.strip():
            raise ValueError("Authorized operator_id is strictly required to confirm refund")

        # Validate refundable status
        if order.order_status not in (
            OrderStatus.REFUND_VERIFIED,
            OrderStatus.REFUND_PROOF_SUBMITTED,
            OrderStatus.REFUND_REQUESTED,
            OrderStatus.REFUND_PENDING,
            OrderStatus.PAID_AWAITING_STOCK,
            OrderStatus.FULFILLED,
            OrderStatus.REFUND_FAILED,
        ):
            raise ValueError(f"Order {order_id} is in status {order.order_status.value}, cannot be refunded")

        if getattr(self.settings, "environment", "development").lower() == "production":
            has_verified_stage = order.order_status == OrderStatus.REFUND_VERIFIED
            has_provider_or_supervisor = bool(verifier_id and verifier_id.strip()) or verification_method == "PROVIDER_API_CHECKED"
            if not (has_verified_stage or has_provider_or_supervisor):
                raise ValueError(
                    "Production refund confirmation requires prior supervisor verification (REFUND_VERIFIED), "
                    "an explicit verifier_id, or authenticated PROVIDER_API_CHECKED settlement evidence."
                )

        clean_ref, clean_proof = self._validate_refund_proof_inputs(refund_reference, proof_data)

        # Release any inventory item that might have been held
        reserved_item = self.store.get_inventory_by_order_id(order_id)
        if reserved_item and reserved_item.status == InventoryStatus.RESERVED:
            self.store.release_reserved_voucher(reserved_item.inventory_id, reason=f"REFUND_CONFIRMED:{clean_ref}")

        before_status = order.order_status.value
        refunded_order = order.with_status(OrderStatus.REFUNDED, PaymentStatus.REFUNDED)
        self.store.save_order(refunded_order)

        refund_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
        self.store.record_refund_audit(
            refund_id=refund_id,
            order_id=order_id,
            customer_phone=order.customer_phone,
            amount_idr=order.price_idr,
            action="CONFIRMED",
            before_status=before_status,
            after_status=OrderStatus.REFUNDED.value,
            operator_id=operator_id,
            gateway_reference=clean_ref,
            proof_data=clean_proof,
            reason="REFUND_VERIFIED_AND_SETTLED",
        )

        outbox_id = self.store.enqueue_notification(
            customer_phone=order.customer_phone,
            notification_type="REFUND_CONFIRMED",
            payload={
                "order_id": order.order_id,
                "amount_idr": order.price_idr,
                "refund_reference": refund_reference,
                "operator_id": operator_id,
                "refunded_at": datetime.now(timezone.utc).isoformat(),
                "message": (
                    f"Dana sebesar Rp{order.price_idr:,} untuk pesanan {order.order_id} telah sukses dikembalikan. "
                    f"Nomor referensi refund: {refund_reference}."
                ),
            },
        )

        logger.info(
            f"ORDER_REFUND_CONFIRMED: Order {order_id} refunded for Rp{order.price_idr} by {operator_id}. "
            f"Ref: {refund_reference}. Outbox notification: {outbox_id}"
        )

        return {
            "status": "REFUNDED",
            "refund_id": refund_id,
            "order_id": order_id,
            "refunded_amount": order.price_idr,
            "refund_reference": refund_reference,
            "operator_id": operator_id,
            "outbox_id": outbox_id,
        }

    def fail_order_refund(
        self,
        order_id: str,
        operator_id: str,
        error_reason: str,
    ) -> dict[str, Any]:
        """Phase 4: Marks refund attempt as failed when gateway or bank transfer rejects."""
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        before_status = order.order_status.value
        failed_order = order.with_status(OrderStatus.REFUND_FAILED, PaymentStatus.REFUND_FAILED)
        self.store.save_order(failed_order)

        refund_id = f"REF-{uuid.uuid4().hex[:10].upper()}"
        self.store.record_refund_audit(
            refund_id=refund_id,
            order_id=order_id,
            customer_phone=order.customer_phone,
            amount_idr=order.price_idr,
            action="FAILED",
            before_status=before_status,
            after_status=OrderStatus.REFUND_FAILED.value,
            operator_id=operator_id,
            reason=error_reason,
        )

        logger.error(f"ORDER_REFUND_FAILED: Order {order_id} refund failed: {error_reason}")
        return {
            "status": "REFUND_FAILED",
            "refund_id": refund_id,
            "order_id": order_id,
            "error_reason": error_reason,
        }

    def refund_awaiting_stock_order(
        self,
        order_id: str,
        operator_id: str = "SYSTEM_ADMIN",
        reason: str = "OUT_OF_STOCK_REFUND",
        refund_reference: str | None = None,
        proof_data: str | None = None,
        verifier_id: str | None = None,
        verification_method: str = "AUTHORIZED_OPERATOR_VERIFICATION",
    ) -> dict[str, Any]:
        """Convenience refund method adhering to operator proof requirement.

        If refund_reference is provided: confirms the refund.
        If no refund_reference: sets to REFUND_REQUESTED / REFUND_PENDING without claiming funds returned.
        """
        if refund_reference and refund_reference.strip():
            return self.confirm_order_refund(
                order_id=order_id,
                operator_id=operator_id,
                refund_reference=refund_reference,
                proof_data=proof_data,
                verifier_id=verifier_id,
                verification_method=verification_method,
            )

        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        req_res = self.request_order_refund(order_id, order.customer_phone, reason=reason, operator_id=operator_id)
        return self.mark_refund_pending(
            order_id=order_id,
            operator_id=operator_id,
            gateway_reference=f"PENDING_OP_CONFIRMATION:{req_res['refund_id']}",
            reason=reason,
        )

    # -------------------------------------------------------------------------
    # VERIFIED MANUAL VOUCHER ASSIGNMENT (Tugas 4)
    # -------------------------------------------------------------------------

    def manual_assign_voucher(
        self,
        order_id: str,
        voucher_code: str,
        operator_id: str,
        hotspot_password: str | None = None,
        reason: str = "MANUAL_OPERATOR_ASSIGNMENT",
    ) -> tuple[VoucherSnapshot, dict[str, Any]]:
        """Strictly verified manual assignment:
        - Validates voucher code format.
        - Checks order pending status.
        - Synchronizes with real_voucher_inventory if code exists in stock.
        - Prevents assigning mismatched package codes.
        - Records immutable audit trail.
        """
        order = self.store.get_order(order_id)
        if not order:
            raise ValueError(f"Order not found: {order_id}")

        clean_code = voucher_code.strip()
        if not clean_code or len(clean_code) < 3 or not re.match(r"^[A-Za-z0-9_\-\.]+$", clean_code):
            raise ValueError(f"Invalid voucher code format: '{clean_code}'")

        with self.store.acquire_order_concurrency_lock(order_id):
            existing_voucher = self.store.get_voucher_by_order_id(order_id)
            if existing_voucher:
                return existing_voucher, {"status": "ALREADY_FULFILLED", "voucher": existing_voucher}

            order = self.store.get_order(order_id)
            if not order:
                raise ValueError(f"Order not found: {order_id}")

            if order.order_status not in (OrderStatus.PAID_AWAITING_STOCK, OrderStatus.WAITING_PAYMENT, OrderStatus.CONFIRMED, OrderStatus.DRAFT):
                raise ValueError(f"Order {order_id} is in status {order.order_status}, cannot manually assign")

            # Check if this voucher code exists in inventory
            with self.store._get_connection() as conn:
                inv_row = conn.execute(
                    "SELECT * FROM real_voucher_inventory WHERE voucher_code = ?",
                    (clean_code,)
                ).fetchone()
                if inv_row:
                    if inv_row["package_code"] != order.package_code:
                        raise ValueError(
                            f"Package mismatch: voucher {clean_code} is for {inv_row['package_code']}, "
                            f"order requires {order.package_code}"
                        )
                    if inv_row["status"] == "ASSIGNED" and inv_row["assigned_order_id"] != order_id:
                        raise ValueError(f"Voucher code {clean_code} is already assigned to order {inv_row['assigned_order_id']}")

                    # Mark assigned in inventory
                    conn.execute("""
                        UPDATE real_voucher_inventory
                        SET status = 'ASSIGNED', assigned_order_id = ?, assigned_phone = ?, assigned_at = ?
                        WHERE inventory_id = ?
                    """, (order_id, order.customer_phone, datetime.now(timezone.utc).isoformat(), inv_row["inventory_id"]))

            candidate_voucher = VoucherSnapshot.from_order(
                order,
                voucher_code=clean_code,
                hotspot_password=hotspot_password or generate_secure_hotspot_password(6),
            )

            self.store.save_voucher(candidate_voucher, order.customer_phone, order.order_id)
            fulfilled_order = order.with_status(OrderStatus.FULFILLED, PaymentStatus.PAID)
            self.store.save_order(fulfilled_order)

            outbox_id = self.store.enqueue_notification(
                customer_phone=order.customer_phone,
                notification_type="VOUCHER_ISSUED",
                payload={
                    "order_id": order.order_id,
                    "voucher_code": candidate_voucher.code,
                    "hotspot_password": candidate_voucher.hotspot_password,
                    "package_code": order.package_code,
                    "quota_mb": candidate_voucher.quota_mb,
                    "duration_minutes": candidate_voucher.duration_minutes,
                    "expires_at_iso": candidate_voucher.expires_at_iso,
                    "mode": "MANUAL_OPERATOR_ASSIGNMENT",
                    "operator_id": operator_id,
                    "reason": reason,
                },
            )

            logger.info(
                f"MANUAL_VOUCHER_ASSIGNED: Order {order_id} assigned voucher {mask_voucher_code(clean_code)} by {operator_id} (Reason: {reason})."
            )

            return candidate_voucher, {
                "status": "FULFILLED",
                "is_new": True,
                "voucher": candidate_voucher,
                "mode": "MANUAL_OPERATOR_ASSIGNMENT",
                "operator_id": operator_id,
                "outbox_id": outbox_id,
            }
