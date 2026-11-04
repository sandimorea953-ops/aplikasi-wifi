# BICONNECT — PAYMENT FLOW & FULFILLMENT AUDIT

**Document ID**: `BICONNECT-DOC-PAYMENT-01`  
**Date**: 4 November 2026  
**Auditor**: Payment Gateway & Application Security Engineer  
**Status**: AUDITED & SANDBOX VERIFIED  

---

## 1. PAYMENT & ORDER LIFECYCLE STATE MACHINE

```mermaid
stateDiagram-v2
    [*] --> CATALOG: Pelanggan Buka Menu Beli (menu_buy)
    CATALOG --> PACKAGE_SELECTED: Pilih Paket dari 8 Pilihan
    PACKAGE_SELECTED --> ORDER_CREATED: Server Generate OrderSnapshot
    ORDER_CREATED --> PAYMENT_PENDING: Terbitkan Link / Instruksi Bayar
    PAYMENT_PENDING --> PAYMENT_VERIFIED: DOKU Callback Valid HMAC + Exact Amount Match
    PAYMENT_PENDING --> CANCELLED: Pelanggan Batal / Timeout Order
    PAYMENT_VERIFIED --> FULFILLMENT_PENDING: Validasi Invariant OrderSnapshot
    FULFILLMENT_PENDING --> VOUCHER_ISSUED: Provisi Voucher Ruijie Sesuai Paket
    VOUCHER_ISSUED --> COMPLETED: Dispatch WhatsApp Native Voucher Card
    COMPLETED --> [*]
    
    PAYMENT_VERIFIED --> FULFILLMENT_MISMATCH: Terdeteksi Ketidakcocokan Kuota / Durasi
    note right of FULFILLMENT_MISMATCH: Hentikan! Alert Admin, Lindungi Pelanggan.
```

---

## 2. STRICT PAYMENT INVARIANTS

### 2.1. Immutability of Order Price
- `OrderSnapshot.price_idr` is frozen at order creation from the canonical package catalog.
- User-supplied amounts or altered callback amounts are rejected with `FulfillmentMismatchError`.

### 2.2. Rejection of WhatsApp Text as Payment Proof
- Inbound WhatsApp messages like `"BAYAR"`, `"SUDAH BAYAR"`, or `"TRANSFER BERHASIL"` **do not** trigger order state transition to `PAID`.
- In test/demo simulation mode, payment transitions are strictly isolated within simulated sandbox adapters.

### 2.3. DOKU Sandbox Verification
- **Integration**: DOKU Checkout & SNAP.
- **Environment**: `DOKU_MODE=sandbox`.
- **HMAC Verification**: Callbacks verify client ID, request timestamp, and HMAC-SHA256 signature against `doku_checkout_secret_key` or `doku_mock_webhook_secret`.
- **Production Guard**: Live merchant activation requires explicit owner authorization.

### 2.4. Cross-Validation Before Voucher Provisioning
Function `validate_order_voucher_match(order, voucher)` in [`backend/app/domain/order_snapshot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/order_snapshot.py) checks:
1. `order.package_code == voucher.package_code`
2. `order.quota_bytes == voucher.quota_bytes`
3. `order.duration_seconds == voucher.duration_seconds`
4. `order.max_devices == voucher.max_devices`
5. `order.price_idr == catalog.price_idr`

If any invariant fails:
1. Voucher provisioning is immediately aborted.
2. Order status is set to `OrderStatus.FULFILLMENT_MISMATCH`.
3. An audit record is written to `.private/api_co_id_live_audit.jsonl`.
4. The customer is alerted politely without internal system leakage.
