# BICONNECT — DOKU PAYMENT ENGINE & FINANCIAL READINESS

**Version:** 1.0.0-PROD-PAYMENT  
**Date:** 2026-11-04  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Payment Lead:** Payment Gateway & Application Security Engineer  
**Baseline Git Commit:** [`3a00408`](file:///c:/Users/CYBORG/BiConnect)  

---

## 1. INTEGRATION ARCHITECTURE

BiConnect integrates with DOKU Payment Gateway to support automated QRIS and Virtual Account payments:

```mermaid
sequenceDiagram
    participant Customer as Customer (WhatsApp)
    participant Router as CustomerSessionRouter
    participant Vault as CustomerDataStore
    participant DOKU as DOKU Gateway (Sandbox)

    Customer->>Router: Pilih "Beli Sekarang"
    Router->>Vault: Buat OrderSnapshot (Immutable, PENDING)
    Router->>DOKU: Generate Payment Request (HMAC-SHA256)
    DOKU-->>Router: URL Pembayaran / Simulasi QRIS
    Router-->>Customer: Kirim Tombol Bayar & Rincian Nominal
    Customer->>DOKU: Selesaikan Pembayaran di Simulator Sandbox
    DOKU->>Router: Webhook Notifikasi Pembayaran (Signed)
    Router->>Router: Validasi Signature & Exact Nominal IDR
    Router->>Vault: Kunci Order -> Status PAID
    Router->>Vault: Alokasikan VoucherSnapshot
    Router-->>Customer: Kirim Kode Voucher & Panduan Login
```

---

## 2. CRYPTOGRAPHIC INTEGRITY & INVARIANTS

1. **Strict HMAC-SHA256 Callback Verification:**
   - Callbacks must carry valid cryptographic signatures.
   - Timing-attack safe comparisons (`hmac.compare_digest`) are used for all signature validations.
2. **Exact Nominal IDR Matching:**
   - The amount paid in the callback must match the order snapshot down to the exact Rupiah value.
   - Any underpayment or overpayment halts the transaction and flags the order as `PAYMENT_AMOUNT_MISMATCH`.
3. **Immutable Order Snapshots:**
   - Once created, an order snapshot (`order_id`, `package_code`, `quota_mb`, `price_idr`, `max_devices`) cannot be modified.
   - If a customer switches packages, the old order is abandoned and a new order snapshot is generated.
4. **Zero Mock Text Bypass:**
   - Typing `"BAYAR"` or similar plain text is strictly rejected as proof of payment.
   - Only validated cryptographic gateway callbacks transition orders to `PAID`.
5. **Idempotency & Replay Prevention:**
   - Every transaction ID is recorded in the idempotency cache. Duplicate webhook deliveries from the gateway return HTTP 200 without issuing duplicate vouchers.

---

## 3. PRODUCTION READINESS CHECKLIST

| Gate Requirement | Sandbox Status | Production Action Required |
|---|---|---|
| Merchant Client ID | Configured (`MOCK-DOKU-CLIENT-ID`) | Replace with real Production Client ID |
| Shared Secret Key | Configured (`MOCK-SECRET-KEY`) | Replace with real Production Secret Key |
| Webhook Notification URL | `https://all-book-highlighted-sara.trycloudflare.com/doku/notify` | Configure authoritative production domain |
| Currency Validation | Enforced (`IDR`) | Enforced (`IDR`) |
| Real Financial Risk | **ZERO (Sandbox Simulator Only)** | Requires commercial merchant onboarding |

