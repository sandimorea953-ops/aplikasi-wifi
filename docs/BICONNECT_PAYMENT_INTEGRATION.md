# BICONNECT — PAYMENT GATEWAY INTEGRATION (DOKU & MIDTRANS)
## Master Financial & QRIS Integration Reference

---

## 1. Executive Payment Architecture

BiConnect integrates with licensed Indonesian Payment Gateways to provide frictionless, instant QRIS payments for prepaid WiFi vouchers.

- **Primary Gateway:** DOKU (PT Nusa Satu Inti Artha)
- **Secondary / Fallback Gateway:** Midtrans (PT Midtrans)
- **Settlement Mode:** QRIS Dinamis (Dynamic QRIS per order)
- **Current Production Mode:** `BICONNECT_DOKU_MODE=sandbox` (Safe Mode, `BICONNECT_STOP_SALE_ENABLED=true`)

---

## 2. DOKU QRIS Checkout Flow

```mermaid
sequenceDiagram
    autonumber
    actor Customer as Customer (WhatsApp)
    participant Backend as BiConnect Backend
    participant Vault as SQLite Vault
    participant DOKU as DOKU Checkout API
    actor BankApp as Mobile Banking / E-Wallet

    Customer->>Backend: Select Package (e.g. 1 Hari 2 GB - Rp6.000)
    Backend->>Vault: Create Order (status=PENDING, amount=6000)
    Backend->>DOKU: POST /checkout/v1/payment (Invoice, Amount, HMAC Signature)
    DOKU-->>Backend: HTTP 200 (QRIS URL, Invoice Number)
    Backend-->>Customer: Return QRIS Image & Direct Payment Link
    Customer->>BankApp: Scan QRIS & Pay Rp6.000
    BankApp->>DOKU: Confirm Settlement
    DOKU->>Backend: POST /payments/doku/notifications (Webhook + HMAC)
    Backend->>Backend: Verify HMAC Signature & Amount Match
    Backend->>Vault: Mark Order PAID & Allocate Voucher
    Backend-->>DOKU: HTTP 200 {"status": "PROCESSED"}
    Backend->>Customer: Send Voucher Credentials via WhatsApp
```

---

## 3. Cryptographic Signature & Security Contracts

### 3.1 Outbound Request Signature Generation
Every outbound call to DOKU includes headers calculated as:

$$\text{Component} = \text{Client-Id} + \text{Request-Id} + \text{Request-Timestamp} + \text{Request-Target} + \text{Digest}$$

Where:
- $\text{Digest} = \text{Base64}(\text{SHA-256}(\text{RequestBody}))$
- $\text{Signature} = \text{HMAC-SHA256}(\text{SecretKey}, \text{Component})$

Header layout:
```http
Client-Id: BRN-0263-1794073426178
Request-Id: REQ-20261115-A1B2C3D4
Response-Timestamp: 2026-11-15T12:00:00Z
Signature: HMACSHA256=...
Content-Type: application/json
```

### 3.2 Inbound Notification Signature Verification
BiConnect recalculates the incoming signature using the registered Secret Key:
- If the signature is invalid or tampered with: Immediate `HTTP 401 Unauthorized`, transaction rejected, security audit logged.
- If the invoice amount does not match the stored order amount: Immediate `HTTP 400 Bad Request`, order marked `PAYMENT_MISMATCH_REJECTED`.

---

## 4. Idempotency & Financial Safety Boundaries

1. **Strict Idempotency:** Duplicate webhook notifications for an already fulfilled order (`status=FULFILLED`) return `HTTP 200 OK` with existing voucher credentials, preventing duplicate voucher allocations.
2. **Minimum Amount Compliance:** Supports transactions from Rp 1 to Rp 10.000.000, accommodating entry-level packages (e.g., Rp 6.000 for 2 GB).
3. **Audit Ledger:** Every payment event is logged in `payments` and `admin_audit_logs` with provider transaction ID, timestamp, and signature digest.
4. **Production Safeguard:** Live checkout is strictly gated behind `BICONNECT_DOKU_PRODUCTION_ENABLED=true` and `BICONNECT_STOP_SALE_ENABLED=false`. Both remain disabled in safe staging mode.
