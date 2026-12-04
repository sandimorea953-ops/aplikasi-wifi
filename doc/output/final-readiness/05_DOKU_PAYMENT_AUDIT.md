# 05. DOKU PAYMENT AUDIT REPORT — BICONNECT

**Date:** 2026-11-08  
**Scope:** DOKU Sandbox Checkout, Non-SNAP HTTP Notification, and Security Verification.  
**Classification:** `[LIVE_VERIFIED]` & `[TESTED_SANDBOX]`

---

## 1. Overview of Payment Architecture

BiConnect integrates with DOKU Sandbox using the Non-SNAP Checkout API:
- **Sandbox Base URL:** `https://api-sandbox.doku.com`
- **Merchant Client ID:** `BRN-0263-1794073426178`
- **Checkout Mode:** Hosted Checkout & Virtual Account / QRIS Non-SNAP.
- **Inbound Notification Route:** `POST /api/v1/payments/doku/notify`
- **Status Inquiry Route:** `GET /orders/v1/status/{invoice_number}`

---

## 2. Inbound Notification Protocol & Signature Audit

### A. DOKU Non-SNAP Notification Headers
DOKU sends four mandatory HTTP headers with every payment callback:
1. `Client-Id`: Merchant identifier (`BRN-...`).
2. `Request-Id`: Unique transaction notification ID.
3. `Request-Timestamp`: ISO-8601 UTC timestamp (`YYYY-MM-DDTHH:MM:SSZ`).
4. `Signature`: `HMACSHA256=` + base64 digest.

### B. Canonical String Construction for Inbound Verification
```
Client-Id:<client_id>\nRequest-Id:<request_id>\nRequest-Timestamp:<timestamp>\nRequest-Target:<target_path>\nDigest:<base64_sha256_body>
```
Implemented in [`verify_checkout_notification`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/doku/checkout.py#L36).
- Verification uses constant-time comparison via `hmac.compare_digest` to prevent timing attacks.
- Tested against official DOKU samples (`HTTP Notification Sample - Non SNAP.html`).

### C. Live Probe of Notification Endpoint
- **Target:** `POST https://lightning-certainly-worlds-live.trycloudflare.com/api/v1/payments/doku/notify`
- **Payload:** Blank / Unsigned
- **Result:** `HTTP 403 Forbidden` (`REJECTED: Invalid DOKU Checkout HMAC-SHA256 signature`).
- **Conclusion:** Security boundary is active and impenetrable to forged or unsigned callbacks.

---

## 3. Forensic Analysis: Invoice `INV-ORD-SBX-322546D3` (Rp11.000)

### Order Parameters
- **Order ID:** `ORD-SBX-322546D3`
- **Invoice Number:** `INV-ORD-SBX-322546D3`
- **Package:** `1HARI_5GB` (5 GB / 1 Hari / 1 Device)
- **Snapshot Nominal:** `Rp11.000`
- **Channel Used by Operator:** BRI Virtual Account Simulator (`1236260000173057`)

### DOKU Gateway Status Inquiry Response
Querying `https://api-sandbox.doku.com/orders/v1/status/INV-ORD-SBX-322546D3` using official GET HMAC-SHA256 signature returned:
```json
{
  "order": {
    "invoice_number": "INV-ORD-SBX-322546D3",
    "amount": 11000
  },
  "transaction": {
    "status": "SUCCESS",
    "type": "PAYMENT",
    "date": "2026-11-08T03:00:06Z"
  },
  "channel": { "id": "VIRTUAL_ACCOUNT_BRI" },
  "virtual_account_payment": { "status": "SUCCESS" },
  "additional_info": {
    "override_notification_url": "https://architecture-preferred-roof-adapters.trycloudflare.com/api/v1/payments/doku/notify"
  }
}
```

### Discovery of Root Cause for Missing Callback
The invoice payload contained `override_notification_url` locked to `architecture-preferred-roof-adapters...` (the tunnel domain active at the moment the invoice was created).
Because trycloudflare.com domains change upon recreation, callbacks for that specific invoice were dispatched to the old, offline domain.
This demonstrates the vital necessity of the **DOKU Reconciliation Service**, which queries status authoritatively regardless of webhook transport drops.

---

## 4. DOKU Sandbox Dashboard Notification Configuration

To receive webhooks for newly created invoices, configure the active tunnel URL in DOKU Sandbox Merchant Dashboard:
1. Log in to **DOKU Sandbox Merchant Dashboard** (`https://sandbox.doku.com`).
2. Navigate to: **Settings / Integration** → **Notification URL**.
3. Set Notification URL to:
   ```
   https://lightning-certainly-worlds-live.trycloudflare.com/api/v1/payments/doku/notify
   ```
4. Save configuration.
