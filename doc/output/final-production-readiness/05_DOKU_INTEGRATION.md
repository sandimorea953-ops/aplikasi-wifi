# 05. DOKU Payment Gateway Complete Integration Specification

## 1. DOKU Non-SNAP Checkout Integration
- **Merchant Client ID:** `BRN-0263-1794073426178`
- **Environment:** Sandbox (`https://api-sandbox.doku.com`)
- **Checkout Inception Endpoint:** `POST /checkout/v1/payment`
- **Check Status Endpoint:** `GET /orders/v1/status/{invoice_number}`
- **Notification Webhook Endpoint:** `POST /api/v1/payments/doku/notify`

---

## 2. Signature Calculation & Verification

### Inception Signature (BiConnect -> DOKU Checkout)
Each outbound request is signed with HMAC-SHA256:
- Digest: Base64(SHA256(request_body))
- Component string:
  `Client-Id: <CLIENT_ID>\nRequest-Id: <REQUEST_ID>\nRequest-Timestamp: <TIMESTAMP_ISO>\nRequest-Target: /checkout/v1/payment\nDigest: <DIGEST>`
- Signature: `HMACSHA256=<Base64(HMAC-SHA256(SecretKey, ComponentString))>`

### Notification Signature (DOKU Webhook -> BiConnect)
Inbound notifications are verified against the notification path and payload digest using the shared secret key. If the signature is missing or does not match, the request is immediately rejected with `HTTP 403 Forbidden`.

---

## 3. Persistent Checkout URL Handling
When DOKU Checkout returns `payment.url` (or `checkout_url`), BiConnect:
1. Validates the URL scheme is HTTPS and belongs to a trusted DOKU domain (`pay-sandbox.doku.com` or `pay.doku.com`).
2. Persists the URL in the `customer_orders` table under column `payment_url`.
3. Displays the clickable link directly to the customer on WhatsApp with clear instructions.
4. If DOKU does not return a valid URL, the system logs an error and refuses to display fabricated payment links.

---

## 4. DOKU Active Reconciliation Service (`DokuReconciliationService`)
Located in `backend/app/services/doku_reconciliation.py`:
- Triggered on:
  1. Customer clicking "Cek Status Bayar" (`btn_check_payment`).
  2. Late webhook recovery or server restart.
  3. Scheduled audit worker.
- Workflow:
  1. Queries `GET /orders/v1/status/{invoice_number}` with official DOKU HMAC signature.
  2. Verifies `transaction.status == "SUCCESS"`.
  3. Validates exact invoice and exact IDR nominal matching.
  4. Authoritatively triggers `VoucherFulfillmentService.fulfill_order(order)`.
  5. Dispatches WhatsApp confirmation to the customer.
