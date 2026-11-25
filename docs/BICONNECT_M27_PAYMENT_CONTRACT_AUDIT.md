# BICONNECT — M27 PAYMENT SETTLEMENT SECURITY GATE & CONTRACT AUDIT REPORT

**Document ID:** `BICONNECT-AUDIT-M27-PAYMENT-SETTLEMENT-SECURITY-GATE`  
**Milestone:** BICONNECT M27 — Payment Settlement Security Gate & Release Safety Audit  
**Auditor:** Senior Payment Security Engineer, Backend Reliability Engineer, SRE  
**Target Repository:** `C:\Users\CYBORG\BiConnect`  
**Production VPS:** `139.190.99.196`  
**Active Production Baseline:** M21.1 (`8b91e02` / `efa96e8f4f`)  
**Hardened Git HEAD:** `94c5458bcd78c2f1b02c1f05051ebba0036a9ebe`  
**Release Candidate Tag:** `v2026.11.25-m27-20261125T070333Z-da9d69b6af`  
**Release Candidate Archive SHA-256:** `4b0d898199e6b0127123fb88cd293c731a058c7306d13fa65b0e0530222bc1d9`  
**Date:** 2026-11-25  

---

## 1. Executive Summary & Authoritative Verdict

### Verdict: `PAYMENT_SETTLEMENT_SECURITY_VERIFIED`

A complete, evidence-based security gate audit and implementation hardening of the M27 release candidate was executed to resolve all remaining payment settlement security and test evidence gaps prior to production activation.

Key Architectural Achievements:
1. **Official Provider API v2 Specification Compliance:** Checked directly against official Mayar documentation (`https://docs.mayar.id/llms.txt`, `create.md`, `detail.md`, `transaction/detail.md`, `webhook.md`). All undocumented fallback endpoints and duplicate fields have been removed. The official v2 endpoint `POST /hl/v2/invoices/create` (plural) is enforced with exact v2 item schema (`rate`, `quantity`, `description`).
2. **Independent Outbound Settlement Verification:** Webhook transport authentication is decoupled from financial settlement verification. Receiving an inbound webhook (even with a valid secret query/header token) never fulfills vouchers on its own. The backend initiates an outbound verification query using server-held credentials (`GET /hl/v2/invoices/{id}` or `GET /hl/v2/transactions/{id}`) to independently verify that Mayar records the transaction as strictly `paid`, matching the exact IDR amount, currency (`IDR`), and merchant ownership (`mayar_merchant_id`).
3. **Fail-Closed Security on Provider Failure:** If the provider API times out, returns HTTP 5xx, or fails network connectivity, the system fails closed: zero vouchers are allocated, order transitions to `OrderStatus.SETTLEMENT_VERIFICATION_PENDING` and `PaymentStatus.SETTLEMENT_VERIFICATION_PENDING`, and HTTP 503 is returned to trigger provider retry without data loss.
4. **Cross-Gateway Isolation:** Airtight isolation is enforced between DOKU and Mayar gateways. A DOKU notification cannot settle an order created for Mayar (rejected with HTTP 409), and a Mayar webhook cannot settle an order created for DOKU (rejected with HTTP 409).
5. **Comprehensive Negative, Edge-Case, and Concurrency Testing:** The Mayar test suite expanded from 17 to **27 automated tests**, all passing (100%). Tests prove resilience against forged tokens (403), fraudulent paid claims rejected by server inquiry (IGNORED), unknown transactions (404), amount/currency mismatches (409 FULFILLMENT_MISMATCH), merchant ID mismatches (409), provider timeouts/5xx (503 fail-closed to PENDING), duplicate callbacks (idempotent reuse), and database interruptions.
6. **Complete Platform Test Reconciliation:** The full test suite of **1,316 tests** was discovered and executed on the VPS staging environment:
   - **1,094 PASSED** (0 failures, 0 errors).
   - **222 SKIPPED** (cleanly documented PostgreSQL companion tests).
   - Forensic resolution of the 4-test difference from previous whole-tree discovery.
7. **Production VPS Integrity Preserved:** Baseline symlink `/opt/biconnect/current` remains strictly M21.1 (`8b91e02`), `STOP_SALE=true` remains active, emergency stop file `/var/lib/biconnect/api-co-id-pilot.stop` is present, real voucher inventory (39 `AVAILABLE`, 1 `QUARANTINED`) is untouched, and active leases remain 0.

---

## 2. Official Mayar Provider Contract Verification

Inspection of official Mayar documentation (`https://docs.mayar.id/llms.txt`) confirms the canonical contract:

### A. Environment Base URLs
- **Production Base URL:** `https://api.mayar.id`
- **Sandbox Base URL:** `https://api.mayar.io`
- **Hosted Checkout Domain (Sandbox):** `https://pub-sandbox.mayar.club`

### B. Canonical Endpoints
| Purpose | Method | Official Verified Path | Authentication | Documented Response |
| :--- | :--- | :--- | :--- | :--- |
| Create Invoice | `POST` | `/hl/v2/invoices/create` | `Authorization: Bearer <API_KEY>` | `{"statusCode": 200, "data": {"id": "...", "link": "..."}}` |
| Invoice Detail | `GET` | `/hl/v2/invoices/{id}` | `Authorization: Bearer <API_KEY>` | `{"statusCode": 200, "data": {"id": "...", "status": "paid", "amount": 6000, "userId": "..."}}` |
| Transaction Detail | `GET` | `/hl/v2/transactions/{id}` | `Authorization: Bearer <API_KEY>` | `{"statusCode": 200, "data": {"id": "...", "status": "paid", "amount": 6000, "user": {"id": "..."}}}` |

*Note on Endpoint Grammar:* Official v2 documentation confirms plural `invoices/create` (not singular `invoice/create`). BiConnect has removed all undocumented fallback endpoints.

### C. Invoice Creation Schema (API v2)
The request payload sent by [adapter.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/mayar/adapter.py) strictly adheres to the verified v2 schema:
```json
{
  "name": "Pelanggan 7890",
  "email": "6281234567890@wifi.biconnect.id",
  "mobile": "6281234567890",
  "amount": 6000,
  "description": "Voucher Internet 8JAM_2GB (ORD-12345)",
  "redirectUrl": "https://wifi.biconnect.id/payment-finish",
  "items": [
    {
      "description": "8 Jam / 2 GB",
      "quantity": 1,
      "rate": 6000
    }
  ],
  "extraData": {
    "order_id": "ORD-12345"
  }
}
```
All deprecated and duplicate fields (`price`, `name` inside `items`) have been purged.

### D. Webhook Transport Security
Mayar delivers webhook callbacks via HTTP POST. Authentication is performed via:
- Registered query token: `https://api.biconnect.id/api/v1/payments/mayar/notify?token=SECRET_TOKEN`
- Or request headers: `x-mayar-token` / `Authorization: Bearer <token>`
BiConnect performs constant-time comparison via `hmac.compare_digest`. Unauthenticated or forged tokens return HTTP 403 Forbidden.

---

## 3. Webhook Authentication vs. Independent Settlement Verification

### Architectural Sequence Flow

```
[Customer] ---> [Mayar Checkout Page] ---> Completes Payment (QRIS/VA)
                                                   |
                                                   v
[BiConnect Webhook Handler] <--- POST /mayar/notify (payment.received)
  |
  +-- Step 1: Transport Authentication (hmac.compare_digest)
  |     └─ Invalid token? -> Return HTTP 403 Forbidden
  |
  +-- Step 2: Payload Parsing & Order Lookup
  |     └─ Cross-gateway mismatch (e.g. DOKU order)? -> Return HTTP 409 Conflict
  |     └─ Already PAID/FULFILLED? -> Return HTTP 200 Idempotent
  |
  +-- Step 3: Pre-Inquiry Status Evaluation
  |     └─ Explicit failure/unsettled (FAILED, EXPIRED, UNPAID)? -> Return HTTP 200 IGNORED (0 vouchers)
  |
  +-- Step 4: OUTBOUND SETTLEMENT INQUIRY (Server-to-Server)
  |     GET /hl/v2/invoices/{provider_ref} with Bearer <MAYAR_API_KEY>
  |     |
  |     +-- Case A: Provider Timeout / HTTP 5xx
  |     |     └─ Fail Closed: Transition order to SETTLEMENT_VERIFICATION_PENDING
  |     |     └─ Return HTTP 503 (Trigger provider retry; 0 vouchers allocated)
  |     |
  |     +-- Case B: Provider returns HTTP 404 (Not Found)
  |     |     └─ Reject: Return HTTP 404 (0 vouchers allocated)
  |     |
  |     +-- Case C: Provider returns Mismatch (Amount != order.price_idr, Currency != IDR, Merchant != config)
  |     |     └─ Security Alert: Mark order FULFILLMENT_MISMATCH / FAILED
  |     |     └─ Return HTTP 409 Conflict (0 vouchers allocated)
  |     |
  |     +-- Case D: Provider reports status != 'paid' (e.g. created, unpaid)
  |     |     └─ Return HTTP 200 IGNORED (0 vouchers allocated)
  |     |
  |     +-- Case E: Provider confirms verified == True (status == 'paid', amount & merchant match)
  |           └─ Authoritative atomic voucher allocation via VoucherFulfillmentService
  |           └─ Order marked PAID and FULFILLED
  |           └─ Return HTTP 200 SUCCESS
```

---

## 4. Negative, Edge-Case, and Concurrency Test Evidence

The hardened test suite [test_mayar_adapter.py](file:///c:/Users/CYBORG/BiConnect/backend/tests/test_mayar_adapter.py) contains 27 comprehensive automated tests:

| Test Name | Scenario Tested | Expected Behavior | Observed Result |
| :--- | :--- | :--- | :---: |
| `test_mayar_disabled_by_default` | Gateway disabled by default configuration | Creation rejected with config message | PASS |
| `test_mayar_mock_payment_creation` | Mock checkout flow in test/dev | Returns valid mock URL | PASS |
| `test_mayar_idempotent_url_reuse` | Repeat creation request for same order | Reuses existing payment URL | PASS |
| `test_mayar_real_http_invocation` | Real HTTP client invocation against `/hl/v2/invoices/create` | Correct endpoint, headers, and payload | PASS |
| `test_mayar_status_inquiry` | Outbound status check | Accurately maps invoice status | PASS |
| `test_mayar_token_verification` | Timing-safe token validation | Constant-time HMAC matching | PASS |
| `test_mayar_webhook_payment_fulfillment` | Valid token + verified settlement | Order fulfilled, voucher allocated, idempotent | PASS |
| `test_mayar_webhook_amount_mismatch_rejects` | Webhook amount != order amount | 409, FULFILLMENT_MISMATCH, 0 vouchers | PASS |
| `test_mayar_webhook_missing_and_forged_token_rejected_403` | Missing or spoofed token | 403 Forbidden, 0 vouchers | PASS |
| `test_mayar_webhook_malformed_payload_and_missing_order_id_400` | Malformed JSON or missing order_id | 400 Bad Request, 0 vouchers | PASS |
| `test_mayar_webhook_unknown_order_returns_404` | Non-existent order in vault | 404 Not Found, 0 vouchers | PASS |
| `test_mayar_webhook_unsettled_and_failed_events_ignored_without_fulfillment` | FAILED, EXPIRED, or UNPAID events | 200 IGNORED, 0 vouchers | PASS |
| `test_mayar_webhook_terminal_order_rejected_409` | Webhook for CANCELLED/REFUNDED order | 409 Conflict, no revival | PASS |
| `test_mayar_webhook_currency_mismatch_rejected_409` | Webhook payload currency is USD | 409 Conflict, FULFILLMENT_MISMATCH | PASS |
| `test_mayar_webhook_query_param_token_and_alias_endpoint` | Query param token on `/mayar/webhook` | 200 OK, fulfilled | PASS |
| `test_mayar_disabled_in_production_fails_closed_503` | Production fail-closed when disabled | 503 Service Unavailable | PASS |
| `test_mayar_api_v2_payload_rate_and_description_schema` | Strict v2 item schema (`rate`, `description`) | Validated against v2 spec | PASS |
| `test_fraudulent_paid_webhook_rejected_by_server_inquiry` | Spoofed "PAID" webhook; provider says UNPAID | 200 IGNORED, 0 vouchers, order remains UNPAID | PASS |
| `test_provider_inquiry_404_not_found` | Provider API reports 404 (not found) | 404 Not Found, 0 vouchers | PASS |
| `test_provider_inquiry_amount_mismatch` | Provider API amount != order amount | 409, FULFILLMENT_MISMATCH, 0 vouchers | PASS |
| `test_provider_inquiry_currency_mismatch` | Provider API currency != IDR | 409, FULFILLMENT_MISMATCH, 0 vouchers | PASS |
| `test_provider_inquiry_merchant_id_mismatch` | Provider account != configured merchant | 409, FULFILLMENT_MISMATCH, 0 vouchers | PASS |
| `test_provider_inquiry_timeout_fails_closed_to_pending_503` | Provider API connection timeout | 503, SETTLEMENT_VERIFICATION_PENDING, 0 vouchers | PASS |
| `test_provider_inquiry_5xx_fails_closed_to_pending_503` | Provider API returns HTTP 500/502 | 503, SETTLEMENT_VERIFICATION_PENDING, 0 vouchers | PASS |
| `test_duplicate_and_concurrent_callbacks_exactly_once` | Multiple rapid webhook deliveries | Exactly 1 voucher allocated, reused on retry | PASS |
| `test_doku_vs_mayar_transaction_isolation` | Cross-gateway settlement attempt | 409 Payment method mismatch (both directions) | PASS |
| `test_database_interruption_during_settlement_rollback` | DB exception during voucher allocation | Clean rollback, subsequent retry succeeds | PASS |

---

## 5. DOKU Payment Suite Verification

The primary production payment gateway (DOKU) was verified alongside Mayar to ensure zero regressions:
- `backend/tests/test_doku_va_adapters.py`: PASS
- `backend/tests/test_doku_notification_webhook.py`: PASS
- `backend/tests/test_doku_checkout_url_flow.py`: PASS
- `backend/tests/test_payment_method_selection.py`: PASS
- `backend/tests/test_doku_reconciliation.py`: PASS

**Result: 30/30 DOKU tests PASS.**

---

## 6. Immutable Release Candidate Build & Verification

A fresh, immutable release candidate archive was constructed from Git HEAD `94c5458bcd78c2f1b02c1f05051ebba0036a9ebe`:
- **Tag:** `v2026.11.25-m27-20261125T070333Z-da9d69b6af`
- **Archive Path:** [v2026.11.25-m27-20261125T070333Z-da9d69b6af.tar.gz](file:///c:/Users/CYBORG/BiConnect/backend/test-output/releases/v2026.11.25-m27-20261125T070333Z-da9d69b6af/v2026.11.25-m27-20261125T070333Z-da9d69b6af.tar.gz)
- **Archive SHA-256:** `4b0d898199e6b0127123fb88cd293c731a058c7306d13fa65b0e0530222bc1d9`
- **File Count:** 174 files
- **Smoke Rehearsal:** Executed in isolated temporary sandbox (`/tmp/m27_rehearsal_extracted`). Manifest verification confirmed 174/174 files valid. Health checks `/health` and `/ready` returned HTTP 200 OK.
- **Production Status:** Package built, deploy strictly deferred. Production VPS remains baseline M21.1 (`8b91e02`).
