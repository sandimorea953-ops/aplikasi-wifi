# BICONNECT — DOKU PAYMENT SYSTEM ARCHITECTURE

**Document Version:** 1.0.0-PROD  
**Author:** Senior Payment Gateway Engineer & Backend Architect  
**Date:** 2026-11-07  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Baseline Git Commit:** [`2429ef7`](file:///c:/Users/CYBORG/BiConnect)  

---

## 1. ARCHITECTURAL OVERVIEW

BiConnect provides an automated, self-service hotspot voucher vending platform. The payment subsystem bridges asynchronous WhatsApp interactions (via `API.CO.ID`) with **DOKU Payment Gateway** and Bank Indonesia **SNAP** payment networks.

```mermaid
sequenceDiagram
    autonumber
    actor Customer as Customer (WhatsApp)
    participant WA as API.CO.ID Webhook (Port 8792)
    participant Router as CustomerSessionRouter (FSM)
    participant Registry as PaymentAdapterRegistry
    participant Vault as SQLite Customer Vault
    participant DOKU as DOKU Gateway / Sandbox
    participant Callback as DOKU Webhook Handler

    Customer->>WA: Pilih Paket (misal 12 GB - Rp22.000)
    WA->>Router: process(text, "pkg_3HARI_12GB")
    Router->>Vault: Stage OrderSnapshot (STATUS=PENDING)
    Router-->>Customer: Tampilkan Konfirmasi Pesanan
    Customer->>WA: Klik "Beli Sekarang"
    WA->>Router: process(text, "btn_buy_now")
    Router->>Registry: get_eligible_payment_adapters(order)
    Registry-->>Router: [QRIS, BRI_VA, BJB_VA]
    Router-->>Customer: Pilihan Metode Pembayaran (Interactive Buttons)
    Customer->>WA: Pilih Metode (misal "Bayar BRI VA")
    WA->>Router: process(text, "btn_pay_briva")
    Router->>Registry: BriVirtualAccountAdapter.create_payment()
    Registry-->>Router: PaymentResult (VA=99981299991111, ExpiredAt)
    Router->>Vault: Update Order (WAITING_PAYMENT, BRI_VA, va_number)
    Router-->>Customer: Nomor BRIVA & Panduan Transfer BRImo

    Note over Customer,DOKU: Pelanggan melakukan transfer via BRImo / Simulator Sandbox

    DOKU->>Callback: POST /api/v1/payments/doku/snap-va/notify (Signed)
    Callback->>Callback: Verifikasi Symmetric HMAC-SHA512
    Callback->>Vault: Ambil OrderSnapshot & Validasi Exact Nominal
    alt Nominal Cocok (Exact Match)
        Callback->>Vault: Kunci Order -> Status PAID
        Callback->>Vault: Alokasikan VoucherSnapshot
        Callback-->>DOKU: HTTP 200 {"responseCode": "2002500", ...}
    else Nominal Mismatch
        Callback->>Vault: Flag Order -> FULFILLMENT_MISMATCH
        Callback-->>DOKU: HTTP 409 Conflict
    end

    Customer->>WA: Klik "Cek Status Bayar" (atau pesan otomatis)
    WA->>Router: process(text, "btn_check_payment")
    Router->>Vault: Periksa Status Order
    Router-->>Customer: "PEMBAYARAN BERHASIL!" + Kode Voucher Resmi
```

---

## 2. DOMAIN MODEL & IMMUTABILITY GUARANTEES

The system enforces strict immutability on financial data:

### 2.1. `OrderSnapshot`
- **Fields:** `order_id`, `customer_phone`, `package_code`, `quota_mb`, `price_idr`, `duration_minutes`, `max_devices`, `order_status`, `payment_status`, `payment_method`, `va_number`, `payment_reference`, `payment_expired_at`, `created_at`.
- **Invariants:**
  - `OrderSnapshot` instances are frozen after creation.
  - State transitions return a **new instance** via `with_status(...)` or `with_payment(...)`.
  - The nominal amount `price_idr` cannot be mutated after initial staging.

### 2.2. `VoucherSnapshot`
- **Fields:** `code`, `package_code`, `quota_mb`, `duration_minutes`, `max_devices`, `created_at`, `status`.
- **Cross-Validation Invariant:**
  Before issuance, `validate_order_voucher_match(order, voucher)` guarantees:
  1. `voucher.package_code == order.package_code`
  2. `voucher.quota_mb == order.quota_mb`
  3. `voucher.duration_minutes == order.duration_minutes`
  4. `voucher.max_devices == order.max_devices`

---

## 3. FINITE STATE MACHINE (FSM) & PAYMENT BOUNDARIES

```mermaid
stateDiagram-v2
    [*] --> MENU
    MENU --> CATALOG: Beli Voucher
    CATALOG --> PACKAGE_DETAIL: Pilih Paket
    PACKAGE_DETAIL --> PURCHASE: Beli Sekarang
    PURCHASE --> WAITING_PAYMENT: Pilih Metode (QRIS/VA)
    WAITING_PAYMENT --> PURCHASE: Ganti Metode
    WAITING_PAYMENT --> PAYMENT_CONFIRMED: Authoritative Callback (PAID)
    WAITING_PAYMENT --> WAITING_PAYMENT: Cek Status (Belum Lunas)
    PAYMENT_CONFIRMED --> MENU: Selesai / Menu Utama
```

### Security Boundary: Zero Plain-Text Bypass
1. In `production` (`ENVIRONMENT=production`):
   - Texts like `"bayar"`, `"lunas"`, `"ok"` **NEVER** mark an order as `PAID`.
   - Interactive buttons like `btn_simulate_pay` or `btn_confirm_pay` **CANNOT** trigger voucher issuance.
   - Only authoritative HTTP callbacks (`POST /api/v1/payments/doku/notify` or `/snap-va/notify`) with cryptographically verified signatures can transition an order to `PaymentStatus.PAID` and `OrderStatus.FULFILLED`.

---

## 4. DYNAMIC PAYMENT METHOD ELIGIBILITY

The 8 canonical BiConnect packages have immutable prices:
1. **2 GB / 8 Jam:** Rp6.000 (1 HP)
2. **5 GB / 1 Hari:** Rp11.000 (1 HP)
3. **12 GB / 3 Hari:** Rp22.000 (1 HP)
4. **25 GB / 7 Hari:** Rp40.000 (1 HP)
5. **50 GB / 14 Hari:** Rp65.000 (1 HP)
6. **80 GB / 30 Hari:** Rp100.000 (1 HP)
7. **140 GB / 30 Hari:** Rp150.000 (2 HP)
8. **190 GB / 30 Hari:** Rp200.000 (3 HP)

### Channel Constraint Handling
- **Bank Indonesia SNAP Virtual Account (BRI & BJB):** Requires minimum transaction nominal of **Rp10.000**.
- **Architecture Rule:** Under no circumstances is the 2 GB package price raised from Rp6.000 to Rp10.000.
- **Dynamic Adapter Filtering:**
  - Package 2 GB (Rp6.000): Ineligible for BRI VA and BJB VA. Registry returns `[QRIS]` only.
  - Packages 5 GB to 190 GB (Rp11.000 to Rp200.000): Eligible for all payment channels. Registry returns `[QRIS, BRI_VA, BJB_VA]`.
