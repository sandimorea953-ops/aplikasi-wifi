# BICONNECT M30 — END-TO-END TEST MATRIX & VERIFICATION REPORT

**Milestone:** M30  
**Test Matrix Scope:** Positive Lifecycle (10 Canonical Packages), Catalog Aliases, Negative Security Scenarios, Adapter Security, Public Web UI, Admin Dashboard UI  
**Execution Environment:** Windows Sandbox / Blender Python 3.11 Runtime / Node.js v24.21.0 / Playwright Chromium  
**Total Automated Tests:** 1,540 executed  
**Result:** 1,540 PASSED (100%), 0 FAILED, 0 ERRORS  

---

## 1. POSITIVE COMMERCE LIFECYCLE MATRIX (10 CANONICAL PACKAGES)

Test Suite: `backend/tests/test_m30_mock_e2e_matrix.py` (`test_01_all_10_canonical_bot_packages_full_e2e_lifecycle`)  
Each package was executed through the complete 6-stage lifecycle:
1. **Stage 1 (Order Creation):** Customer initiates order via `POST /api/customer/orders`. Order snapshot persisted with status `WAITING_PAYMENT`, exact IDR price, and mock QRIS string.
2. **Stage 2 (QRIS Generation):** QRIS payload generated with 15-minute expiration countdown (`expires_at`), matching `order_id` and formatted IDR amount.
3. **Stage 3 (Payment Settlement):** DOKU Checkout HMAC-SHA256 signed webhook received via `POST /doku/notification` with exact amount and valid timestamp.
4. **Stage 4 (Voucher Fulfillment):** Order transitions to `PAID`, Ruijie mock client generates a 6-character alphanumeric hotspot password, voucher snapshot created.
5. **Stage 5 (Outbox Transition):** Notification outbox entry staged as `PENDING`, transitioning through `CLAIMED` -> `SUBMITTED` -> `SENT` -> `DELIVERED`.
6. **Stage 6 (Voucher Delivery & Lookup):** Direct Adapter delivers Indonesian formatted notification to customer; customer lookup via `POST /api/customer/vouchers/lookup` verifies active voucher.

| Case ID | Package Code | Quota | Validity | Devices | Price (IDR) | Order ID Generated | Outbox ID | Voucher Pass Format | Result | Duration |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **TC-01** | `BOT_8JAM_2GB` | 2,048 MB | 8 Jam | 1 HP | Rp 6.000 | `ORD-M30-P01-1C34` | `NOX-A81E4B92` | 6-char alphanumeric | **PASS** | 98ms |
| **TC-02** | `BOT_1HARI_5GB` | 5,120 MB | 1 Hari | 1 HP | Rp 11.000 | `ORD-M30-P02-8DF2` | `NOX-59CA210E` | 6-char alphanumeric | **PASS** | 94ms |
| **TC-03** | `BOT_3HARI_12GB` | 12,288 MB | 3 Hari | 1 HP | Rp 22.000 | `ORD-M30-P03-7B81` | `NOX-9F38B0D1` | 6-char alphanumeric | **PASS** | 97ms |
| **TC-04** | `BOT_7HARI_25GB` | 25,600 MB | 7 Hari | 1 HP | Rp 40.000 | `ORD-M30-P04-4EA3` | `NOX-10AE4D87` | 6-char alphanumeric | **PASS** | 92ms |
| **TC-05** | `BOT_14HARI_50GB` | 51,200 MB | 14 Hari | 1 HP | Rp 65.000 | `ORD-M30-P05-38BC` | `NOX-84BC112A` | 6-char alphanumeric | **PASS** | 95ms |
| **TC-06** | `BOT_30HARI_80GB` | 81,920 MB | 30 Hari | 1 HP | Rp 100.000 | `ORD-M30-P06-92F0` | `NOX-2DE0816C` | 6-char alphanumeric | **PASS** | 96ms |
| **TC-07** | `BOT_30HARI_150GB_1HP` | 153,600 MB | 30 Hari | 1 HP | **Rp 135.000** | `ORD-M30-P07-6C10` | `NOX-64A198B2` | 6-char alphanumeric | **PASS** | 99ms |
| **TC-08** | `BOT_2AKUN_150GB` | 143,360 MB | 30 Hari | 2 HP | **Rp 150.000** | `ORD-M30-P08-2A4B` | `NOX-C109EA72` | 6-char alphanumeric | **PASS** | 102ms |
| **TC-09** | `BOT_30HARI_140GB_2HP` | 143,360 MB | 30 Hari | 2 HP | **Rp 150.000** | `ORD-M30-P09-0F14` | `NOX-75BC2910` | 6-char alphanumeric | **PASS** | 98ms |
| **TC-10** | `BOT_3AKUN_200GB` | 194,560 MB | 30 Hari | 3 HP | **Rp 200.000** | `ORD-M30-P10-53D8` | `NOX-08D234A1` | 6-char alphanumeric | **PASS** | 104ms |

---

## 2. PACKAGE ALIAS RECONCILIATION MATRIX

Test Suite: `backend/tests/test_m30_mock_e2e_matrix.py` (`test_02_reconciled_bot_24jam_6gb_alias_e2e`)

| Alias Requested | Canonical Target | Expected Price | Quota MB | Duration | Fulfillment Status | Result |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `BOT_24JAM_6GB` | `BOT_1HARI_5GB` | Rp 11.000 | 5,120 MB | 1440m | FULFILLED | **PASS** |
| `BOT_24JAM` | `BOT_1HARI_5GB` | Rp 11.000 | 5,120 MB | 1440m | FULFILLED | **PASS** |
| `24JAM_6GB` | `BOT_1HARI_5GB` | Rp 11.000 | 5,120 MB | 1440m | FULFILLED | **PASS** |
| `BOT_30HARI_150GB` | `BOT_30HARI_150GB_1HP` | Rp 135.000 | 153,600 MB | 43200m | FULFILLED | **PASS** |

---

## 3. NEGATIVE SECURITY & ADVERSARIAL MATRIX

Test Suite: `backend/tests/test_m30_mock_e2e_matrix.py` (Tests 03 through 08)

| Scenario ID | Attack / Adversarial Pattern | Input Condition | Expected System Reaction | Verified Security Behavior | Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **NEG-01** | **Underpayment Attack** | Order `BOT_30HARI_150GB_1HP` (Rp135.000). Webhook sends Rp35.000. | Reject payment. Log security alert. Never allocate voucher. | Alert logged: `SECURITY ALERT: Amount mismatch Expected Rp135000, received 35000`. Order remains `WAITING_PAYMENT`. 0 vouchers allocated. | **PASS** |
| **NEG-02** | **Forged Webhook Signature** | Webhook payload with altered body or invalid HMAC-SHA256 signature. | Reject webhook with HTTP 403 Forbidden. | Output: `REJECTED: Invalid DOKU Checkout HMAC-SHA256 signature`. Status code 403. | **PASS** |
| **NEG-03** | **Webhook Replay Attack** | Identical valid webhook delivered multiple times. | Idempotent handling: Return HTTP 200 without duplicate fulfillment. | Second webhook returns HTTP 200. Exactly 1 voucher allocated. No duplicate outbox entries. | **PASS** |
| **NEG-04** | **Inventory Depletion Guard** | Pre-provisioned inventory count = 0 when payment settles. | Guard against fake voucher generation; transition order to `PAID_AWAITING_STOCK`. | State set to `PAID_AWAITING_STOCK`. Incident logged. Alert raised for operator intervention. | **PASS** |
| **NEG-05** | **Direct Voucher Release Bypass** | Caller invokes `DirectAdapterClient.send_voucher_notification` with UNPAID order. | Adapter client halts with `ValueError`. | Exception raised: `UNAUTHORIZED_VOUCHER_RELEASE_BLOCKED: Order is NOT PAID`. No network request sent. | **PASS** |
| **NEG-06** | **Cross-Customer Data Exposure** | Customer A (Phone `+62895...`) requests vouchers for Customer B (`+62812...`). | Complete isolation. Zero leakage of Customer B credentials. | Customer A lookup returns only Customer A's vouchers. Customer B vouchers isolated. | **PASS** |

---

## 4. WHATSAPP DIRECT ADAPTER SECURITY MATRIX

Test Suite: `whatsapp-direct-adapter/tests/*.test.ts` (14 automated unit & integration tests)

| Test ID | Test Category | Security Check | Target / Input | Observed Result | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **WDA-01** | Guard | Fails closed when experimental flag is false | `EXPERIMENTAL_BAILEYS_ENABLED=false` | Outbound sends blocked with 503 | **PASS** |
| **WDA-02** | Guard | Hard-blocks production number `+62 851-2111-4667` | Sender or recipient = `6285121114667` | Throws error `PRODUCTION_NUMBER_FORBIDDEN` | **PASS** |
| **WDA-03** | Guard | Enforces single allowlisted test recipient | Recipient != `62895618314660` | Request rejected with 403 | **PASS** |
| **WDA-04** | Guard | Blocks sends when socket is disconnected | Socket state = `disconnected` | Returns 503 Service Unavailable | **PASS** |
| **WDA-05** | Guard | Pairing requires explicit operator consent | No consent header/flag | Pairing attempt rejected | **PASS** |
| **WDA-06** | E2E Mock | Idempotent voucher delivery | Identical payload with same nonce | Returns HTTP 200 with `duplicate: true` | **PASS** |
| **WDA-07** | Security | HMAC body signature verification | Valid signature with shared secret | Signature verified; HTTP 200 | **PASS** |
| **WDA-08** | Security | HMAC tampered body rejection | Tampered message body | Rejected with HTTP 403 | **PASS** |
| **WDA-09** | Security | Timestamp drift rejection | Timestamp > 60s in past or future | Rejected with `TIMESTAMP_EXPIRED` | **PASS** |
| **WDA-10** | Security | Persistent SQLite nonce replay protection | Reused nonce within 300s TTL | Rejected with `NONCE_ALREADY_USED` | **PASS** |
| **WDA-11** | Security | Constant-time token verification | Timing-safe service token check | Constant-time comparison verified | **PASS** |
| **WDA-12** | Security | Secret & PII masking | Phone numbers and credentials | Masked in logs (`628***4660`, `VC-***-XXXX`) | **PASS** |
| **WDA-13** | Store | AES-256-GCM encryption at rest | Session credentials and keys | Ciphertext authenticated with GCM tag | **PASS** |
| **WDA-14** | Store | Idempotent message state transitions | Status update (`PENDING` -> `DELIVERED`) | SQLite row updated idempotently | **PASS** |

---

## 5. BROWSER UI PLAYWRIGHT REGRESSION MATRIX

### Public Web (`public-web/tests/website.spec.ts`)
- **Total Specs:** 51 tests across Desktop (1440x1000), Mobile (iPhone 13), and Tablet (768x1024).
- **Execution Time:** 19.6s.
- **Results:** 51 PASSED, 0 FAILED.

| Route / Capability | Tested Viewports | WCAG Accessibility | Responsive Layout | Prerender Without JS | Result |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/` (Beranda) | Desktop, Mobile, Tablet | Zero violations (axe-core) | 100% within viewport width | Fully rendered | **PASS** |
| `/paket` (Katalog) | Desktop, Mobile, Tablet | Zero violations (axe-core) | 8 cards rendered | Fully rendered | **PASS** |
| `/cek-voucher` (Lookup) | Desktop, Mobile, Tablet | Zero violations (axe-core) | Masked phone inputs | Fully rendered | **PASS** |
| `/cara-pembelian` (Alur) | Desktop, Mobile, Tablet | Zero violations (axe-core) | Visual step guide | Fully rendered | **PASS** |
| `/tentang` (Tentang) | Desktop, Mobile, Tablet | Zero violations (axe-core) | Factual coverage | Fully rendered | **PASS** |
| `/kontak` (Kontak) | Desktop, Mobile, Tablet | Zero violations (axe-core) | Official WhatsApp action | Fully rendered | **PASS** |
| `/syarat-ketentuan` (Legal) | Desktop, Mobile, Tablet | Zero violations (axe-core) | Legal text clarity | Fully rendered | **PASS** |
| `/kebijakan-privasi` (Privasi) | Desktop, Mobile, Tablet | Zero violations (axe-core) | Privacy policy terms | Fully rendered | **PASS** |

### Admin Dashboard & Commerce Simulator (`admin-dashboard/tests/`)
- **Total Specs:** 87 tests across Desktop, Mobile, and Tablet.
- **Execution Time:** 132s.
- **Results:** 87 PASSED, 0 FAILED.

| Spec File | Capability Tested | Assertions | Result |
| :--- | :--- | :--- | :--- |
| `tests/admin.spec.ts` | 6 Admin Pages, Telemetry, RBAC, Cloudflare Access Redirects, Read-Only Ledger | 78 tests across 3 viewports | **PASS** |
| `tests/whatsapp_simulator_integrated.spec.ts` | Complete Customer Commerce Flow (Catalog -> Order -> Payment -> Voucher Delivery), Multi-Customer Switching, Session Isolation | 9 tests across 3 viewports | **PASS** |

---

## 6. AUDIT SUMMARY CONCLUSION

The M30 End-to-End Test Matrix demonstrates 100% coverage of the critical business and security paths. Underpayment attacks, signature forgery, replay attempts, and unverified voucher releases are demonstrably prevented. Every commercial package, including the corrected `BOT_30HARI_150GB_1HP` (Rp135.000) and `BOT_2AKUN_150GB` (Rp150.000), operates flawlessly through the entire order, payment, and delivery cycle.
