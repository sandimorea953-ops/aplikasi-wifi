# 10. Security Audit & Threat Modeling Report

## 1. Threat Modeling (STRIDE Analysis)

| Threat Category | Potential Attack Vector | BiConnect Mitigation Mechanism | Audit Status |
|---|---|---|---|
| **Spoofing** | Attacker fakes API.CO.ID webhook callback | HMAC-SHA256 signature enforcement on raw payload using `X-Webhook-Signature` | **SECURED (PASS)** |
| **Spoofing** | Attacker fakes DOKU payment notification | DOKU asymmetric/symmetric HMAC check on `Request-Id`, path, timestamp, digest | **SECURED (PASS)** |
| **Tampering** | Attacker alters price IDR in order payload | Server-side validation against immutable catalog snapshot; `validate_order_voucher_match` | **SECURED (PASS)** |
| **Repudiation** | Dispute over payment status | Audit ledger records transaction ID, VA number, timestamp, merchant order ID | **SECURED (PASS)** |
| **Information Disclosure** | Credentials leaked in logs | `SecretStr` masking, phone number masking (`_mask_phone`), voucher code masking | **SECURED (PASS)** |
| **Denial of Service** | Webhook flooding / burst attacks | Rate limiting zones (15r/s API, 30r/s webhooks), single-dispatch semaphore | **SECURED (PASS)** |
| **Elevation of Privilege** | Regular customer runs admin commands | `ADMIN_COMMANDS` gate checks sender phone against verified operator whitelist | **SECURED (PASS)** |

---

## 2. Cryptographic Controls
1. **Constant-Time Comparison:** All HMAC evaluations use `hmac.compare_digest` to prevent timing attacks.
2. **Password Entropy:** Hotspot passwords utilize `secrets.choice` across alphanumeric alphabet `[a-z0-9]`, providing $36^6 \approx 2.17 \times 10^9$ combinations.
3. **Bounded Buffer Reading:** FastAPI endpoints utilize `read_bounded_body` limiting inbound payload sizes to 256 KB to mitigate memory exhaustion.

---

## 3. Vulnerability Test Results
- Fake Webhook without Signature: **HTTP 403 Forbidden** (Verified).
- Fake Webhook with Invalid Signature: **HTTP 403 Forbidden** (Verified).
- Amount Mismatch Injection: **HTTP 409 Conflict & FULFILLMENT_MISMATCH** (Verified).
- Replay / Duplicate Webhook Callback: **HTTP 200 Idempotent (0 duplicate vouchers)** (Verified).
- Customer Isolation Bypass: **Denied (0 cross-customer access)** (Verified).
