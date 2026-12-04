# BICONNECT M31 — SECURITY ACCEPTANCE REPORT

**Document ID:** `BICONNECT-DOC-M31-SEC-001`  
**Milestone:** `M31 — Final Commerce Integration, Reliability & Operational Readiness`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Date:** `2026-11-30T17:12:00+07:00`  
**Auditor:** Principal Security Engineer & Integration Architect  
**Evaluation Scope:** Complete Commerce Pipeline, WhatsApp Direct Adapter, Webhook Authentication, Secrets Hygiene, and Anti-Abuse Boundaries  
**Security Verdict:** `PASS — STAGING SECURITY APPROVED (FAIL-CLOSED INVARIANTS ACTIVE)`

---

## 1. IDENTITY & SENDER/RECIPIENT ISOLATION

### 1.1 Permanent Production Number Protection
* **Protected Number:** `+62 851-2111-4667` (BiConnect Official Production Handset)
* **Invariant:** Under NO circumstances may `+62 851-2111-4667` be registered, linked, paired, or used as an outbound Baileys sender socket.
* **Implementation:** Hardcoded fail-closed check in `whatsapp-direct-adapter/src/guard/baileys_guard.ts`:
  ```typescript
  if (cleanPhone === '6285121114667' || cleanPhone.endsWith('85121114667')) {
    throw new Error('CRITICAL_SECURITY_VIOLATION: Official production number 6285121114667 cannot be used as Baileys sender socket!');
  }
  ```
* **Test Verification:** `Baileys Guard - Strictly forbids production number as sender or recipient` PASSED.

### 1.2 Revoked Sender Isolation
* **Revoked Identity:** `+62 895-6183-14660`
* **Status:** PERMANENTLY REVOKED and blocked from active allowlists.
* **Test Verification:** `Baileys Guard - Rejects revoked sender (62895618314660) on creation and pairing` PASSED.

### 1.3 Trial Recipient Override Governance
* **Scoped Exception:** The production number `+62 851-2111-4667` was permitted to receive exactly ONE synthetic test notification during the authorized M30.4 trial.
* **Guard Conditions:**
  1. `BICONNECT_ENVIRONMENT` MUST NOT be `production`.
  2. `BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION` must be explicitly set to `"true"`.
  3. Sender and recipient identities must be strictly distinct.
* **Current Post-Trial State:** Budget is `EXHAUSTED`. Zero further dispatches are authorized.

---

## 2. ADAPTER TRANSPORT & PROTOCOL SECURITY

### 2.1 Direct Adapter Interservice Authentication
Communication between FastAPI backend (`DirectAdapterClient`) and `whatsapp-direct-adapter` is authenticated via multi-header cryptographic verification:

| Header | Specification | Security Mechanism |
|---|---|---|
| `X-Service-Token` | 32+ byte cryptographically random token | Timing-safe comparison via `crypto.timingSafeEqual` prevents side-channel timing attacks. |
| `X-Timestamp` | ISO 8601 UTC timestamp | Rejects requests with clock drift `> 60 seconds` to limit replay window. |
| `X-Nonce` | UUIDv4 / random hex | Tracked by in-memory and persistent `NonceTracker`. Duplicate nonces return HTTP 409 Conflict. |
| `X-Signature-SHA256` | Hex HMAC-SHA256 over `timestamp + nonce + body` | Guarantees message integrity and authenticity against man-in-the-middle tampering. |

### 2.2 Payment State Authorization Gate
* Direct Adapter enforces the invariant that an outbound notification for a voucher order CANNOT be dispatched unless the order is cryptographically verified as `PAID` in the backend database.
* Supplying a synthetic or client-tampered payload without verified payment raises `UnverifiedPaymentBypassError`.

### 2.3 Emergency Kill-Switch
* Outbound transport monitors `.private/api-co-id-pilot.stop`. If this file exists, all outbound dispatch attempts fail closed immediately with HTTP 503 (`Outbound dispatch halted by emergency stop file`).

---

## 3. PAYMENT & WEBHOOK TAMPER RESISTANCE

### 3.1 DOKU Checkout Webhook Verification
* **Algorithm:** HMAC-SHA256 using merchant secret key.
* **Component Signature String:** `Client-Id + Request-Id + Request-Timestamp + Target-Path + Digest(SHA256(body))`
* **Digest Verification:** Base64-encoded SHA-256 hash of raw request body is verified before signature check.
* **Replay Protection:** Unique `invoice_number` / `order_id` lookup in SQLite vault. Replayed webhooks return idempotent HTTP 200 without duplicate voucher issuance.

### 3.2 Exact IDR Settlement Guard
* Sub-decimal currency manipulation or underpayment is rejected.
* Example: An order for `BOT_1HARI_5GB` (Rp10.000) receiving a callback with amount `Rp9.000` is immediately flagged as `FULFILLMENT_MISMATCH`, status set to `FAILED`, and voucher issuance is strictly aborted.

---

## 4. CREDENTIAL PRIVACY & RETRIEVAL TOKEN SECURITY

### 4.1 Order Retrieval Token (`X-Order-Retrieval-Token`)
* At checkout, an unpredictable, cryptographically random URL-safe token (32 bytes entropy) is generated and returned to the customer session.
* Public status polling (`GET /api/customer/orders/{order_id}/status`) WITHOUT this token returns masked credentials:
  ```json
  {
    "visual_state": "COMPLETED",
    "voucher": {
      "authorized": false,
      "voucher_code": "VCH-***",
      "hotspot_password": null,
      "security_note": "Detail voucher dilindungi. Gunakan tautan dari perangkat pemesanan atau masukkan token pengambilan."
    }
  }
  ```
* Presenting the valid token in header `X-Order-Retrieval-Token` or query parameter unlocks full hotspot credentials.
* Token guessing is mitigated with constant-time verification and expiration TTL (24 hours).

### 4.2 Hotspot Password Complexity Policy
* All generated voucher passwords are strictly 6 alphanumeric characters (`[A-Za-z0-9]`), conforming to Ruijie hotspot controller requirements while maintaining adequate entropy against guessing.

---

## 5. SECRETS HYGIENE & REPOSITORY AUDIT

A recursive regex scan across the repository confirmed:
* **Zero Private Keys:** No RSA, EC, or OpenSSH private keys exist in tracked source files.
* **Zero Hardcoded API Keys:** DOKU secrets, Ruijie tokens, and adapter keys are resolved exclusively from environment variables or ignored `.private/` paths.
* **Build Artifact Verification:** `deploy/scripts/build_m31_release.py` enforces strict assertion guards rejecting any `.env`, `.private`, or secret patterns from entering the release tarball.

---

## 6. SECURITY VERDICT MATRIX

| Boundary | Control Mechanism | Status |
|---|---|---|
| Sender Identity | Hardcoded Baileys guard against production number `6285121114667` | **ENFORCED** |
| Revoked Sender | Revocation of `62895618314660` across configuration & tests | **ENFORCED** |
| Live Budget | Single-message trial budget marked `EXHAUSTED`, 0 live sends permitted | **ENFORCED** |
| Adapter Mode | `MockTransport` active, live Baileys sockets offline | **ENFORCED** |
| Interservice Auth | HMAC-SHA256 + Service Token + Timestamp Window + Nonce Tracking | **ENFORCED** |
| Payment Gateway | DOKU HMAC signature verification, exact amount match, replay protection | **ENFORCED** |
| Concurrency | SQLite atomic order locking preventing double issuance | **ENFORCED** |
| Customer Privacy | Unauthenticated status polling credential masking | **ENFORCED** |
| Secrets Hygiene | Zero credentials in release artifact, strict `.gitignore` enforcement | **ENFORCED** |

**Final Security Assessment:** **`APPROVED FOR STAGING DEPLOYMENT`**
