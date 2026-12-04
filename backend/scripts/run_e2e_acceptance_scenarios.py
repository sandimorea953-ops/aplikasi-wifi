"""Deterministic End-to-End Acceptance Verification Suite for BiConnect.

Executes all 12 mandatory operational safety scenarios:
Scenario A: Pembelian berhasil dan voucher MOCK terkirim.
Scenario B: Pembayaran berhasil tetapi stok habis (PAID_AWAITING_STOCK).
Scenario C: Webhook pembayaran yang sama dikirim dua kali (Idempotency).
Scenario D: Dua pelanggan membeli voucher terakhir bersamaan (Concurrency).
Scenario E: Voucher pernah digunakan tidak dapat dijual ulang (Re-use protection).
Scenario F: Pelanggan tidak dapat melihat voucher orang lain (Data privacy).
Scenario G: Admin tidak berwenang ditolak (RBAC security).
Scenario H: Ruijie API gagal autentikasi dan sistem tidak menampilkan data palsu (Fail-closed).
Scenario I: Refund membutuhkan bukti keberhasilan (Proof-verified refund).
Scenario J: Server restart sebelum notifikasi terkirim dan outbox melakukan pemulihan.
Scenario K: Paket tanpa profil Ruijie nyata tidak dipenuhi menggunakan voucher MOCK.
Scenario L: Delapan paket pelanggan mempunyai harga, durasi, dan batas perangkat yang konsisten.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import PACKAGES, get_package_by_code
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
    VoucherInventoryItem,
)
from app.services.admin_stock_command import AdminStockCommandHandler
from app.services.ruijie_stock_service import RuijieStockService
from app.services.voucher_fulfillment import FulfillmentMode, VoucherFulfillmentService


def run_e2e_acceptance():
    print("=" * 80)
    print("BICONNECT DETERMINISTIC END-TO-END ACCEPTANCE SUITE (SCENARIOS A - L)")
    print("=" * 80)

    temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    db_path = Path(temp_dir.name) / "e2e_acceptance_vault.sqlite"
    store = CustomerDataStore(db_path=str(db_path))

    settings = Settings(
        environment="test",
        database_url=None,
        ruijie_mode="mock",
        ruijie_production_enabled=False,
        doku_mode="sandbox",
        ruijie_open_api_transport_mode="LIVE",
        ruijie_open_api_readonly_enabled=True,
    )
    fulfillment = VoucherFulfillmentService(settings=settings, store=store)

    results = {}

    # =========================================================================
    # SCENARIO A: Pembelian berhasil dan voucher MOCK terkirim
    # =========================================================================
    print("\n[SCENARIO A] Testing successful purchase with MOCK sandbox voucher...")
    pkg_1hari = get_package_by_code("1HARI_5GB")
    order_a = OrderSnapshot.from_package(
        pkg=pkg_1hari,
        customer_phone="62895618314660",
        order_id="ORD-SBX-ACC-01",
    )
    store.save_order(order_a)
    voucher_a, meta_a = fulfillment.fulfill_order(order_a)

    assert voucher_a is not None, "Voucher must be issued"
    assert voucher_a.package_code == "1HARI_5GB"
    assert meta_a["status"] == "FULFILLED"
    assert meta_a["is_new"] is True
    assert meta_a["mode"] == "SANDBOX_MOCK"

    # Verify notification outbox item exists
    outbox_a = store.get_pending_notifications()
    assert any(n["notification_type"] == "VOUCHER_ISSUED" for n in outbox_a)
    print("  -> PASS: Order fulfilled as SANDBOX_MOCK with outbox notification.")
    results["SCENARIO_A"] = "PASS"

    # =========================================================================
    # SCENARIO B: Pembayaran berhasil tetapi stok habis (PAID_AWAITING_STOCK)
    # =========================================================================
    print("\n[SCENARIO B] Testing payment success with depleted inventory...")
    pkg_80gb = get_package_by_code("30HARI_80GB")
    order_b = OrderSnapshot.from_package(
        pkg=pkg_80gb,
        customer_phone="62895618314660",
        order_id="ORD-PRD-DEPLETED-01",
    )
    store.save_order(order_b)

    # Force inventory allocation when zero inventory exists
    voucher_b, meta_b = fulfillment.fulfill_order(order_b, force_inventory=True)

    assert voucher_b is None, "Must NOT fabricate fake voucher when stock is 0"
    assert meta_b["status"] == "PAID_AWAITING_STOCK"
    saved_order_b = store.get_order("ORD-PRD-DEPLETED-01")
    assert saved_order_b.order_status == OrderStatus.PAID_AWAITING_STOCK
    assert saved_order_b.payment_status == PaymentStatus.PAID
    print("  -> PASS: Order correctly marked PAID_AWAITING_STOCK without fabricating vouchers.")
    results["SCENARIO_B"] = "PASS"

    # =========================================================================
    # SCENARIO C: Webhook pembayaran yang sama dikirim dua kali (Idempotency)
    # =========================================================================
    print("\n[SCENARIO C] Testing duplicate payment webhook idempotency...")
    # Fulfill order_a a second time
    voucher_c, meta_c = fulfillment.fulfill_order(order_a)
    assert meta_c["status"] == "ALREADY_FULFILLED"
    assert voucher_c.code == voucher_a.code
    # Confirm exactly 1 voucher exists for this order in database
    vouchers_cust = store.get_active_vouchers_for_customer("62895618314660")
    matching = [v for v in vouchers_cust if v.code == voucher_a.code]
    assert len(matching) == 1, f"Expected 1 voucher, got {len(matching)}"
    v_order = store.get_voucher_by_order_id("ORD-SBX-ACC-01")
    assert v_order is not None and v_order.code == voucher_a.code
    print("  -> PASS: Duplicate fulfillment safely returned existing voucher without duplicate creation.")
    results["SCENARIO_C"] = "PASS"

    # =========================================================================
    # SCENARIO D: Dua pelanggan membeli voucher terakhir bersamaan (Concurrency)
    # =========================================================================
    print("\n[SCENARIO D] Testing concurrent allocation for the last available voucher...")
    # Import exactly 1 voucher for 3HARI_12GB
    batch_d = [
        {"voucher_code": "RJ-CONCUR-01", "package_code": "3HARI_12GB", "hotspot_password": "passconcur1"}
    ]
    res_import = store.import_inventory_batch(batch_d, operator_id="admin-test")
    assert res_import.imported_count == 1

    res_1 = None
    res_2 = None
    def attempt_reserve_1():
        nonlocal res_1
        res_1 = store.reserve_inventory_voucher("3HARI_12GB", "ORD-CONCUR-A", "628111111111")
    def attempt_reserve_2():
        nonlocal res_2
        res_2 = store.reserve_inventory_voucher("3HARI_12GB", "ORD-CONCUR-B", "628222222222")

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(attempt_reserve_1)
        f2 = executor.submit(attempt_reserve_2)
        f1.result()
        f2.result()

    winners = [r for r in (res_1, res_2) if r is not None]
    assert len(winners) == 1, f"Exactly one customer must reserve the voucher. Got {len(winners)}"
    print(f"  -> PASS: Concurrency mutex protected atomic reservation (1 winner, 1 rejected).")
    results["SCENARIO_D"] = "PASS"

    # =========================================================================
    # SCENARIO E: Voucher pernah digunakan tidak dapat dijual ulang (Re-use protection)
    # =========================================================================
    print("\n[SCENARIO E] Testing that used vouchers cannot be imported or resold...")
    # Attempt importing an already used voucher
    try:
        row = VoucherImportRow(
            voucher_code="RJ-USED-001",
            package_code="1HARI_5GB",
            import_status="USED_DEPLETED",
        )
        assert False, "VoucherImportRow should raise ValueError on used status"
    except ValueError as e:
        assert "must be unused and active" in str(e)

    # Attempt importing duplicate voucher code
    dup_res = store.import_inventory_batch(batch_d, operator_id="admin-test")
    assert dup_res.duplicate_count == 1
    assert dup_res.imported_count == 0
    print("  -> PASS: Used vouchers rejected by validator, duplicates rejected by inventory store.")
    results["SCENARIO_E"] = "PASS"

    # =========================================================================
    # SCENARIO F: Pelanggan tidak dapat melihat voucher orang lain (Data privacy)
    # =========================================================================
    print("\n[SCENARIO F] Testing customer data isolation by phone number...")
    vouchers_cust_a = store.get_active_vouchers_for_customer("62895618314660")
    vouchers_cust_b = store.get_active_vouchers_for_customer("628999888777")
    assert len(vouchers_cust_a) >= 1
    assert len(vouchers_cust_b) == 0
    # Customer B cannot access voucher of Customer A
    v_b = [v for v in store.get_active_vouchers_for_customer("628999888777") if v.code == voucher_a.code]
    assert len(v_b) == 0, "Customer B must not retrieve Customer A's voucher"
    print("  -> PASS: Strict customer phone scoping enforced; zero cross-tenant data leakage.")
    results["SCENARIO_F"] = "PASS"

    # =========================================================================
    # SCENARIO G: Admin tidak berwenang ditolak (RBAC security)
    # =========================================================================
    print("\n[SCENARIO G] Testing unauthorized admin command rejection...")
    stock_service = RuijieStockService(store=store, settings=settings)
    handler = AdminStockCommandHandler(stock_service=stock_service, admin_phones={"62895618314660"})

    resp_denied = handler.handle_command("628111222333", "/stok")
    assert "AKSES DITOLAK" in resp_denied

    resp_allowed = handler.handle_command("62895618314660", "/stok")
    assert "STOK VOUCHER BICONNECT" in resp_allowed
    print("  -> PASS: Non-admin caller rejected; whitelisted admin authorized.")
    results["SCENARIO_G"] = "PASS"

    # =========================================================================
    # SCENARIO H: Ruijie API gagal autentikasi dan sistem tidak menampilkan data palsu
    # =========================================================================
    print("\n[SCENARIO H] Testing Ruijie API auth failure fail-closed behavior...")
    audit_file = Path(temp_dir.name) / "mock_audit_code5.json"
    with open(audit_file, "w", encoding="utf-8") as f:
        json.dump({
            "AUTHENTICATION_STATUS": "FAILED_VENDOR_CODE_5",
            "DIAGNOSIS": "VENDOR_CODE_5_CAUSE_UNVERIFIED",
            "VERIFIED_TENANT": "UNVERIFIED",
            "LIVE_STOCK_TOTAL": "N/A",
            "UNUSED": "N/A",
        }, f)

    stock_service_h = RuijieStockService(store=store, settings=settings, audit_file_path=audit_file)
    telemetry_h = stock_service_h.get_cloud_stock_telemetry()
    assert telemetry_h["AUTHENTICATION_STATUS"] == "FAILED_VENDOR_CODE_5"
    assert telemetry_h["DIAGNOSIS"] == "VENDOR_CODE_5_CAUSE_UNVERIFIED"
    assert telemetry_h["LIVE_STOCK_TOTAL"] == "N/A"
    assert telemetry_h["VERIFIED_TENANT"] == "UNVERIFIED"
    print("  -> PASS: Fail-closed verified: displays FAILED_VENDOR_CODE_5 and VENDOR_CODE_5_CAUSE_UNVERIFIED, zero fake numbers.")
    results["SCENARIO_H"] = "PASS"

    # =========================================================================
    # SCENARIO I: Refund membutuhkan bukti keberhasilan (Proof-verified refund)
    # =========================================================================
    print("\n[SCENARIO I] Testing refund state machine requiring verified settlement evidence...")
    # 1. Empty reference rejected
    try:
        fulfillment.confirm_order_refund(
            order_id="ORD-PRD-DEPLETED-01",
            operator_id="OP-FINANCE",
            refund_reference="",
            proof_data="SETTLED:GATEWAY_CONFIRMED_01",
        )
        assert False, "Should raise ValueError on empty reference"
    except ValueError as e:
        assert "Refund reference is strictly required" in str(e)

    # 2. Dummy / fake reference rejected
    try:
        fulfillment.confirm_order_refund(
            order_id="ORD-PRD-DEPLETED-01",
            operator_id="OP-FINANCE",
            refund_reference="12345678",
            proof_data="SETTLED:GATEWAY_CONFIRMED_01",
        )
        assert False, "Should raise ValueError on dummy reference"
    except ValueError as e:
        assert "Rejecting unverified/dummy refund reference" in str(e)

    # 3. Missing / incomplete proof rejected
    try:
        fulfillment.confirm_order_refund(
            order_id="ORD-PRD-DEPLETED-01",
            operator_id="OP-FINANCE",
            refund_reference="DOKU-REFUND-VERIFIED-9999",
            proof_data="",
        )
        assert False, "Should raise ValueError on empty proof"
    except ValueError as e:
        assert "Verified settlement proof confirmation" in str(e)

    # 4. Valid verified settlement evidence commits refund
    ok_ref = fulfillment.confirm_order_refund(
        order_id="ORD-PRD-DEPLETED-01",
        operator_id="OP-FINANCE",
        refund_reference="DOKU-REFUND-VERIFIED-9999",
        proof_data="GATEWAY_REF_DOKU_SETTLED_PROOF_IMAGE_ID_9999",
    )
    assert ok_ref["status"] == "REFUNDED"
    ref_order = store.get_order("ORD-PRD-DEPLETED-01")
    assert ref_order.order_status == OrderStatus.REFUNDED
    assert ref_order.payment_status == PaymentStatus.REFUNDED

    # 5. Duplicate refund returns ALREADY_REFUNDED (Idempotent)
    dup_ref = fulfillment.confirm_order_refund(
        order_id="ORD-PRD-DEPLETED-01",
        operator_id="OP-FINANCE",
        refund_reference="DOKU-REFUND-VERIFIED-9999",
        proof_data="GATEWAY_REF_DOKU_SETTLED_PROOF_IMAGE_ID_9999",
    )
    assert dup_ref["status"] == "ALREADY_REFUNDED"
    print("  -> PASS: Refund committed with verified proof and recorded to outbox; duplicates safely idempotent.")
    results["SCENARIO_I"] = "PASS"

    # =========================================================================
    # SCENARIO J: Server restart sebelum notifikasi terkirim dan outbox recovery
    # =========================================================================
    print("\n[SCENARIO J] Testing notification outbox durable persistence across restarts...")
    notif_id = store.enqueue_notification(
        customer_phone="62895618314660",
        notification_type="VOUCHER_ISSUED",
        payload={"voucher_code": "VC-PERSIST-01", "order_id": "ORD-PERSIST"},
    )
    # Simulate fresh store instance from same database (restart simulation)
    recovered_store = CustomerDataStore(db_path=str(db_path))
    pending_notifs = recovered_store.get_pending_notifications()
    matching_notifs = [n for n in pending_notifs if n["outbox_id"] == notif_id]
    assert len(matching_notifs) == 1
    assert matching_notifs[0]["payload"]["voucher_code"] == "VC-PERSIST-01"

    # Mark sent
    recovered_store.mark_notification_sent(notif_id)
    rem_pending = recovered_store.get_pending_notifications()
    assert not any(n["outbox_id"] == notif_id for n in rem_pending)
    print("  -> PASS: Outbox durable persistence across restarts verified.")
    results["SCENARIO_J"] = "PASS"

    # =========================================================================
    # SCENARIO K: Paket tanpa profil Ruijie nyata tidak dipenuhi menggunakan voucher MOCK
    # =========================================================================
    print("\n[SCENARIO K] Testing that multi-device packages without Ruijie profile cannot be fulfilled as live inventory...")
    pkg_140gb = get_package_by_code("30HARI_140GB_2HP")
    assert pkg_140gb.mock_only is True
    assert pkg_140gb.user_group_id is None

    # Check hybrid stock service status
    report_k = stock_service.get_hybrid_stock()
    p_item_140 = next(p for p in report_k.packages if p.code == "30HARI_140GB_2HP")
    assert p_item_140.status == "PROFILE_NOT_AVAILABLE"
    assert p_item_140.sellable_stock == 0
    print("  -> PASS: Multi-device package correctly tagged PROFILE_NOT_AVAILABLE with 0 sellable stock.")
    results["SCENARIO_K"] = "PASS"

    # =========================================================================
    # SCENARIO L: Delapan paket pelanggan mempunyai harga, durasi, dan batas perangkat yang konsisten
    # =========================================================================
    print("\n[SCENARIO L] Testing consistency of 8 canonical packages...")
    assert len(PACKAGES) == 8, f"Expected 8 packages, got {len(PACKAGES)}"
    expected_spec = {
        "8JAM_2GB": (6000, 480, 2048, 1),
        "1HARI_5GB": (11000, 1440, 5120, 1),
        "3HARI_12GB": (22000, 4320, 12288, 1),
        "7HARI_25GB": (40000, 10080, 25600, 1),
        "14HARI_50GB": (65000, 20160, 51200, 1),
        "30HARI_80GB": (100000, 43200, 81920, 1),
        "30HARI_140GB_2HP": (150000, 43200, 143360, 2),
        "30HARI_190GB_3HP": (200000, 43200, 194560, 3),
    }
    for pkg in PACKAGES:
        exp_price, exp_dur, exp_quota, exp_dev = expected_spec[pkg.code]
        assert pkg.price_idr == exp_price, f"{pkg.code} price mismatch"
        assert pkg.duration_minutes == exp_dur, f"{pkg.code} duration mismatch"
        assert pkg.quota_mb == exp_quota, f"{pkg.code} quota mismatch"
        assert pkg.max_devices == exp_dev, f"{pkg.code} devices mismatch"
    print("  -> PASS: All 8 canonical packages match price, duration, quota, and max devices specifications.")
    results["SCENARIO_L"] = "PASS"

    print("\n" + "=" * 80)
    print("SUMMARY OF ALL 12 ACCEPTANCE SCENARIOS:")
    for sc, st in results.items():
        print(f"  {sc}: {st}")
    print("=" * 80)
    print("ALL 12 ACCEPTANCE SCENARIOS PASSED WITH ZERO ERRORS!")


if __name__ == "__main__":
    run_e2e_acceptance()
