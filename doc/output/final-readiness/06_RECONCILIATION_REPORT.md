# 06. RECONCILIATION REPORT — BICONNECT

**Date:** 2026-11-08  
**Scope:** Architecture and live verification of DokuReconciliationService.  
**Classification:** `[LIVE_VERIFIED]` & `[TESTED_SANDBOX]`

---

## 1. Reconciliation Architecture

The [`DokuReconciliationService`](file:///C:/Users/CYBORG/BiConnect/backend/app/services/doku_reconciliation.py) serves as BiConnect's second line of payment settlement defense.
When webhooks are delayed, dropped by ISP/network firewalls, or missed due to tunnel rotation, the reconciliation service reconciles directly against DOKU's authoritative ledger.

```mermaid
sequenceDiagram
    autonumber
    participant Customer as Customer / Bot
    participant Router as CustomerSessionRouter
    participant Rec as DokuReconciliationService
    participant DOKU as DOKU Sandbox API
    participant Vault as sandbox_test_vault.sqlite

    Customer->>Router: Click "Cek Status" (btn_check_payment)
    Router->>Rec: reconcile_order(order_id)
    Rec->>Vault: Check current order status
    alt Already PAID / FULFILLED
        Rec-->>Router: Return existing voucher (Idempotent)
    else Status is WAITING_PAYMENT
        Rec->>DOKU: GET /orders/v1/status/{invoice} (HMAC-SHA256 signed)
        DOKU-->>Rec: 200 OK (status: SUCCESS, amount: 11000)
        Rec->>Rec: Validate amount == order.price_idr
        Rec->>Rec: Validate invoice == order.payment_reference
        Rec->>Vault: Update order -> FULFILLED / PAID
        Rec->>Vault: Generate & save VoucherSnapshot (VC-5GB-1819)
        Rec-->>Router: Return SUCCESS + Voucher
        Router-->>Customer: Display "PEMBAYARAN BERHASIL" + Voucher Code
    end
```

---

## 2. Live Execution Record: `ORD-SBX-322546D3` (Rp11.000)

### Initial Order State in `sandbox_test_vault.sqlite`:
- **Order ID:** `ORD-SBX-322546D3`
- **Customer:** `6281200008792`
- **Package:** `1HARI_5GB` (5 GB / 1 Hari / 1 Device)
- **Snapshot Price:** `Rp11.000`
- **Order Status:** `WAITING_PAYMENT`
- **Payment Status:** `WAITING_CONFIRMATION`
- **Associated Vouchers:** `0`

### Reconciliation Invocation:
- **Target Invoice:** `INV-ORD-SBX-322546D3`
- **DOKU API Endpoint:** `https://api-sandbox.doku.com/orders/v1/status/INV-ORD-SBX-322546D3`
- **API Status:** `HTTP 200 OK`
- **Gateway Transaction Status:** `SUCCESS`
- **Gateway Amount:** `11000` (Exact match)
- **VA Number:** `1236260000173057` (Bank Rakyat Indonesia)

### Post-Reconciliation State:
- **Order Status:** `FULFILLED`
- **Payment Status:** `PAID`
- **Voucher Issued:** **`VC-5GB-1819`**
  - Quota: `5120 MB` (`5 GB`)
  - Duration: `1440 Minutes` (`1 Hari`)
  - Max Devices: `1`
  - Status: `ACTIVE`

---

## 3. Idempotency Proof (Replay Attack / Multiple Check Status Clicks)

To verify that multiple reconciliation triggers or late-arriving webhooks never generate duplicate vouchers:
1. **First Execution:**
   - Result: `voucher_created: True`, `reconciled: True`, `already_paid: False`
   - Voucher created: `VC-5GB-1819`
2. **Second Execution (Immediate Re-run):**
   - Result: `voucher_created: False`, `reconciled: False`, `already_paid: True`
   - Voucher returned: `VC-5GB-1819`
   - Database check: Total vouchers for order `ORD-SBX-322546D3` in `sandbox_test_vault.sqlite` = **1**.
   - Zero duplicate vouchers generated.

---

## 4. Negative Boundary Testing

The reconciliation engine was verified against all failure modes in `test_doku_reconciliation.py`:
- **Unknown Order ID:** Returns `ORDER_NOT_FOUND`, zero database modification.
- **DOKU Status Not SUCCESS (e.g. PENDING, FAILED):** Leaves order as `WAITING_PAYMENT`, zero vouchers issued.
- **Amount Mismatch (Order Rp11.000 vs DOKU Rp6.000):** Transitions order to `OrderStatus.FULFILLMENT_MISMATCH` with `PaymentStatus.FAILED`, zero vouchers issued.
- **Pilot Recipient Guard:** Blocks automated WhatsApp dispatch if customer is not in `BICONNECT_API_CO_ID_TEST_RECIPIENT`.
