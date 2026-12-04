# BICONNECT M29 — WHATSAPP DIRECT ADAPTER PROOF OF CONCEPT REPORT
## Architectural Audit, Transport Abstraction, Authenticated Loopback Protocol, Mock-First End-to-End Verification & Baileys Safety Gates

**Document ID:** `DOC-BICONNECT-M29-DIRECT-ADAPTER-01`  
**Milestone:** M29 — WhatsApp Direct Adapter Proof of Concept  
**Date:** 2026-11-29  
**Roles:** Principal Backend Engineer, Node.js Engineer, WhatsApp Integration Architect, Security Engineer, QA Automation Engineer  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**New Service Directory:** `whatsapp-direct-adapter/`  
**Execution Mode:** Isolated Proof of Concept • Mock-First • Strict Fail-Closed Containment  

---

## 1. Executive Summary & Core Architectural Principle

Milestone M29 develops and validates an isolated, experimental WhatsApp transport adapter based on Baileys, using the legacy bridge implementation as an architectural reference while enforcing modern security and reliability standards.

### Fundamental Invariants Enforced:
1. **Decoupled Delivery Semantics:** Provider acceptance (`HTTP 200 OK` or `ACCEPTED`) **does not guarantee recipient handset delivery**. Handset delivery is only confirmed via asynchronous terminal status callbacks (`DELIVERED` or `READ`).
2. **Authoritative Backend Boundary:** FastAPI remains the sole authoritative source of truth for catalog definitions, package pricing, order state machines, QRIS payment verification, and voucher inventory allocation. **Node.js never duplicates business logic**.
3. **Strict Payment Gate:** Vouchers are **never released or transmitted** prior to cryptographically verified payment confirmation. Unpaid or pending orders trigger an immediate `UnverifiedPaymentBypassError`.
4. **Baileys Experimental Safety Controls:** The Baileys transport is **disabled by default** behind `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`. The production business number (`+62 851-2111-4667`) is **permanently hard-coded in the blocklist**. All testing is strictly restricted to an authorized sandbox/mock environment and single approved test recipient (`62895618314660`).

---

## 2. Phase 1 — Repository & Legacy Bot Audit Findings

An exhaustive audit of the existing BiConnect repository and the legacy `whatsapp-bot/bridge` service was conducted:

| Architectural Domain | Legacy Implementation Inspection | M29 Direct Adapter Modernization |
| :--- | :--- | :--- |
| **Baileys Initialization** | `makeWASocket` with custom SQLite `DatabaseSync` signal credentials store (`baileys.ts`). | Modularized under `WhatsAppTransport` interface; dynamically resolved via `createRequire` without external network installation. |
| **Incoming Messages** | `socket.ev.on('messages.upsert')` filtered to approved tester JID, stored in SQLite queue (`engine.ts`). | Normalized `InboundMessageEvent` abstraction decoupled from Baileys wire structures; testable via `MockTransport.simulateInbound()`. |
| **Outbound Messaging** | Monolithic send function with 10-reply budget and lease acquisition (`engine.ts`). | Decoupled into `OutboundDeliveryRequest` with explicit `idempotency_key`, attempt history tracking, and durable retry limits. |
| **Session Management** | AES-256-GCM encryption at rest in `Store.seal()` / `Store.open()`. | Isolated database path (`.private/whatsapp-direct-adapter/adapter.sqlite`); zero import of historical session keys or credentials. |
| **Connection Recovery** | Jittered exponential backoff capped at 5 reconnects; stops on `loggedOut`. | Preserved in `BaileysTransport.handleDisconnect()`: bounded at max 5 attempts with exponential backoff + jitter, then halts. |
| **Order & Payment Logic** | Separate endpoints in FastAPI (`/bot/voucher-sessions`, `/sessions/...`). | **Strict separation of concerns**: Node.js adapter acts purely as a transport layer; FastAPI handles QRIS verification and voucher fulfillment. |

> [!CAUTION]
> **Zero Credential Import:**  
> The legacy session store was treated as untrusted. No session files, pairing codes, or auth credentials from prior pilots were imported or reused.

---

## 3. Phase 2 — WhatsApp Direct Adapter Transport Architecture

The direct adapter is organized as an independent Node.js service under `whatsapp-direct-adapter/`:

```
whatsapp-direct-adapter/
├── package.json               # Node.js 22+ ESM package manifest
├── src/
│   ├── index.ts               # Service lifecycle & signal trap entrypoint
│   ├── config.ts              # Fail-closed configuration loader & safety constants
│   ├── types.ts               # Domain interfaces (DeliveryRecord, Attempt, Request)
│   ├── security.ts            # Timing-safe HMAC, replay tracker, masking utilities
│   ├── store.ts               # SQLite durable store with AES-256-GCM encryption
│   ├── server.ts              # Loopback HTTP server (127.0.0.1) & route handlers
│   └── transport/
│       ├── interface.ts       # Unified WhatsAppTransport interface
│       ├── mock_transport.ts  # Socket-free hermetic mock transport
│       └── baileys_transport.ts # Experimental Baileys adapter behind feature flag
└── tests/
    ├── security.test.ts       # Cryptographic & timing-safe security tests
    ├── store.test.ts          # Storage encryption & idempotency tests
    ├── mock_flow.test.ts      # Complete end-to-end voucher dispatch flow tests
    └── baileys_guard.test.ts  # Feature flag & production blocklist guard tests
```

### Transport State Machine
```
[OUTBOUND REQUEST] ──> [STORE: QUEUED] ──> [TRANSPORT: SENDING]
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
           [TRANSPORT ACCEPTED]    [TRANSPORT FAILED]
                    │                   │
         (Asynchronous Callback)        ▼
                    ▼            [EMERGENCY STOP]
            [DELIVERED / READ]
```

---

## 4. Phase 3 — Authenticated Internal Communication

FastAPI and the Node.js Direct Adapter communicate over a private, loopback-only authenticated interface:

```mermaid
sequenceDiagram
    autonumber
    participant F as FastAPI Backend (Python)
    participant C as DirectAdapterClient
    participant N as Node.js Server (127.0.0.1:8788)
    participant S as NonceTracker & Store
    participant T as WhatsApp Transport (Mock/Baileys)

    F->>C: deliver_voucher_notification(order, voucher)
    Note over C: Validate order.payment_status == PAID
    Note over C: Compute HMAC-SHA256(ts + "." + nonce + "." + body)
    C->>N: POST /v1/messages/outbound<br/>Headers: X-Service-Auth, X-Timestamp, X-Nonce, X-Signature
    Note over N: 1. Host == 127.0.0.1<br/>2. Verify Bearer token<br/>3. Verify HMAC signature (timing-safe)<br/>4. Verify timestamp drift <= 60s
    N->>S: checkAndRecord(nonce)
    alt Replay Attack Detected
        S-->>N: Replay detected (nonce seen)
        N-->>C: HTTP 409 Conflict
    else Fresh Request
        S-->>N: Nonce accepted
        N->>S: registerOrGet(idempotency_key)
        alt Idempotent Duplicate
            S-->>N: Already sent/delivered
            N-->>C: HTTP 200 (is_duplicate: true)
        else New Request
            N->>T: send(request)
            T-->>N: provider_id, status: ACCEPTED
            N->>S: recordAttempt(1, ACCEPTED, provider_id)
            N-->>C: HTTP 200 (status: DISPATCHED)
        end
    end
```

### Authentication & Replay Protection Guarantees:
1. **Service Token Authentication:** Constant-time comparison (`timingSafeEqual`) on `X-Service-Auth`.
2. **Cryptographic Request Signing:** Header `X-Signature` contains HMAC-SHA256 of canonical payload string `${timestamp}.${nonce}.${body}` using shared secret.
3. **Timestamp Drift Limit:** Requests with timestamps drifting more than 60 seconds from current UTC time are rejected (`HTTP 403 TIMESTAMP_OUT_OF_BOUNDS`).
4. **Replay Protection:** In-memory `NonceTracker` with sliding window cache ensures nonces cannot be re-used within a 5-minute TTL.
5. **Secret Redaction:** `maskPhone()` and `maskSecret()` prevent sensitive credentials, passwords, or customer phone numbers from leaking into standard logs.

---

## 5. Phase 4 — Mock-First Implementation & Complete Customer Journey

The entire customer journey was implemented and verified end-to-end without real transactions or external socket connections:

```mermaid
flowchart TD
    S1["Stage 1: Package Selection\n(BOT_30HARI_150GB_1HP @ Rp 135.000)"] --> S2["Stage 2: Order Creation\n(Immutable OrderSnapshot ORD-SBX-...)"]
    S2 --> S3["Stage 3: Customer QRIS Sandbox Payment\n(Amount: Rp 135.000 / Channel: QRIS)"]
    S3 --> S4["Stage 4: Backend Payment Verification\n(Matches order price & provider ref -> PAID)"]
    S4 --> S5["Stage 5: Mock Ruijie Voucher Allocation\n(VoucherFulfillmentService -> FULFILLED)"]
    S5 --> S6["Stage 6: Transport Adapter Voucher Delivery\n(Idempotency Key: ORD-SBX-... -> ACCEPTED)"]
    S6 --> S7["Stage 7: Delivery Audit & Receipt Progression\n(Terminal status updated to DELIVERED)"]
```

### The 7 Verified Stages:
1. **Stage 1 — Package Selection:** Customer selects `BOT_30HARI_150GB_1HP` (150 GB quota, 1 device limit, 30-day validity, canonical price Rp 135.000).
2. **Stage 2 — Order Creation:** FastAPI creates an immutable `OrderSnapshot` (`ORD-SBX-...`) in `OrderStatus.WAITING_PAYMENT` with `PaymentStatus.UNPAID`.
3. **Stage 3 — QRIS Sandbox Payment:** Customer completes payment via sandbox QRIS for exact amount Rp 135.000.
4. **Stage 4 — Payment Verification:** Backend validates incoming webhook amount and reference, transitioning order to `PaymentStatus.PAID`.
5. **Stage 5 — Ruijie Voucher Fulfillment:** `VoucherFulfillmentService` confirms payment status, allocates voucher with cryptographically secure 6-character password (`generate_secure_hotspot_password()`), and marks order `OrderStatus.FULFILLED`.
6. **Stage 6 — Transport Adapter Voucher Delivery:** `DirectAdapterClient.deliver_voucher_notification()` validates `payment_status == PAID`, formats customer voucher message, signs request, and dispatches via adapter.
7. **Stage 7 — Delivery Audit:** Adapter registers idempotency key, records attempt #1, transmits via `MockTransport`, transitions to `ACCEPTED`, and updates to `DELIVERED` on handset callback. Repeat calls return `is_duplicate: true` without double sends.

> [!IMPORTANT]
> **Strict Negative Test Verified:**  
> When an unpaid order (`PaymentStatus.UNPAID` or `PENDING`) is submitted to `deliver_voucher_notification()`, execution is immediately halted with:
> `UnverifiedPaymentBypassError: Cannot release voucher for order ORD-SBX-... with unverified payment status: UNPAID`

---

## 6. Phase 5 — Baileys Experimental Transport & Safety Invariants

The Baileys direct adapter was implemented with hard safety gates to prevent policy violations, account bans, or accidental live socket connections:

1. **Explicit Feature Flag Required:** Defaults to `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`. Initializing `BaileysTransport` without this flag throws `EXPERIMENTAL_BAILEYS_DISABLED`.
2. **Permanent Production Number Blocklist:** Setting `testSenderE164` or `testRecipientE164` to `6285121114667` immediately throws `PRODUCTION_NUMBER_BLOCKED`.
3. **Strict Allowlisted Test Recipient:** Outbound messages can only be sent to the configured `testRecipientE164` (`62895618314660`). Any attempt to message another number throws `UNAUTHORIZED_RECIPIENT_BLOCKED`.
4. **No Automatic Pairing on Startup:** The adapter starts in `PAIRING_REQUIRED`. Pairing requires an authenticated API call with explicit operator consent.
5. **Bounded Reconnect Loop:** If the connection drops, reconnect attempts are limited to a maximum of 5 attempts using exponential backoff with jitter (`min(30000, 1000 * 2^(attempt-1)) + jitter`). Once exceeded, it transitions to `DISCONNECTED` and halts.
6. **No Anti-Ban or Fingerprint Evasion:** The adapter strictly conforms to RFC standards and standard Baileys semantics; no undocumented bypass mechanisms or header forging are implemented.

---

## 7. Phase 6 — Payment, Catalog Pricing & Voucher Integrity

The authoritative catalog pricing established and confirmed in M27/M28 is strictly preserved:

| Package Identifier | Official Quota | Device Limit | Validity Period | Authoritative Price | Verified in M29 Tests |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`BOT_30HARI_150GB_1HP`** | **150 GB** | **1 HP** | **30 Hari** | **Rp 135.000** | ✅ VERIFIED |
| **`BOT_2AKUN_150GB`** | **150 GB** | **2 HP** | **30 Hari** | **Rp 150.000** | ✅ VERIFIED |
| **`BOT_8JAM_2GB`** | 2 GB | 1 HP | 8 Jam | Rp 5.000 | ✅ VERIFIED |
| **`BOT_24JAM_6GB`** | 6 GB | 1 HP | 24 Jam | Rp 10.000 | ✅ VERIFIED |
| **`BOT_30HARI_80GB`** | 80 GB | 1 HP | 30 Hari | Rp 80.000 | ✅ VERIFIED |

### Fulfillment Integrity Rules:
- **Zero Voucher Release on Unverified Payment:** Enforced at both router and client levels.
- **Exactly-Once Allocation:** Order ID serves as the global idempotency key across SQLite vault, inventory pool, and direct adapter queue.
- **Credential Protection:** Hotspot passwords and customer numbers are masked in audit logs and encrypted with AES-256-GCM in adapter storage.

---

## 8. Verification & Test Evidence

All unit and integration test suites were executed across both Node.js and Python runtimes:

### 8.1 Node.js Direct Adapter Test Suite (`whatsapp-direct-adapter/`)
Executed via `node --experimental-strip-types --test tests/*.test.ts`:
```text
✔ Baileys Guard - Fails closed when experimental flag is false (1.18ms)
✔ Baileys Guard - Strictly forbids production number as sender or recipient (0.18ms)
✔ Baileys Guard - Enforces single allowlisted test recipient (0.28ms)
✔ Baileys Guard - Blocks sends when socket is not connected (0.15ms)
✔ Baileys Guard - Pairing requires explicit operator consent (0.36ms)
✔ Mock Flow - Full End-to-End Voucher Outbound Delivery with Idempotency (68.42ms)
✔ Security - HMAC Signature Verification valid case (1.53ms)
✔ Security - HMAC Signature rejects tampered body (0.29ms)
✔ Security - HMAC Signature rejects expired timestamp drift (>60s) (0.16ms)
✔ Security - NonceTracker rejects replay attack (0.18ms)
✔ Security - Service token timing-safe verification (0.15ms)
✔ Security - Masking and redaction (0.28ms)
✔ Store - AES-256-GCM encryption and decryption at rest (14.85ms)
✔ Store - Idempotent delivery registration and status updates (16.10ms)

Total Tests: 14 | Passed: 14 | Failed: 0 | Duration: 244ms
```

### 8.2 Legacy WhatsApp Bridge Regression Suite (`whatsapp-bot/bridge/`)
Executed via `npm test`:
```text
✔ installed Baileys crypto/auth codec works offline without a socket (362ms)
✔ MOCK default rejects missing configuration and no TEST authorization (8ms)
✔ encrypted session and queue never persist raw message or credential (10ms)
✔ dedup rejects conflicting content and processes one backend reply (22ms)
✔ restart preserves pending work and ambiguous outbound becomes UNKNOWN (12ms)
✔ backend errors have bounded retry without losing durable message (9ms)
✔ input validation, rate limit and stopped engine fail closed (12ms)
✔ sender lease excludes second provider holder and fences expired owner (17ms)
✔ reconnect uses bounded backoff and never retries logged-out state (7ms)
✔ logout failure still closes socket, releases sender and forbids reconnect (13ms)
✔ real TEST rejects business number, absent consent, expired authorization (9ms)
✔ delivery ACK is monotonic, unknown receipt does not claim delivery (10ms)
✔ real information adapter uses signed fixed local endpoint, never customer APIs (8ms)
✔ ambiguous TEST send is not replayed and never claims delivered (18ms)

Total Tests: 14 | Passed: 14 | Failed: 0 | Duration: 628ms
```

### 8.3 FastAPI Backend WhatsApp Regression Suite (`backend/tests/`)
Executed via Python 3.11 test runner across 6 modules:
- `test_api_co_id.py`
- `test_api_co_id_durable_pilot.py`
- `test_api_co_id_webhook_endpoint.py`
- `test_m27_meta_waba_recovery.py`
- `test_m27_4_live_retest_forensics.py`
- `test_whatsapp_direct_adapter.py`

```text
Ran 64 tests in 2.225s — OK (0 failures, 0 errors, 0 skipped)
```

$$\mathbf{Total \ Test \ Cases: \ 92 \ \bullet \ Passed: \ 92 \ (100\%) \ \bullet \ Failures: \ 0 \ \bullet \ Errors: \ 0}$$

---

## 9. Sign-Off & Architecture Summary

1. **Phase 1 to Phase 6 Complete:** All requirements of Milestone M29 have been autonomously engineered, verified, and integrated into the BiConnect repository.
2. **Separation of Integrations:** The existing API.CO.ID integration (`backend/app/integrations/whatsapp/api_co_id.py`) was **completely untouched and unmodified**.
3. **Safety & Containment:** The experimental Baileys transport is isolated, fails closed, and cannot interact with the production phone number or real customer traffic without explicit operator intervention.
4. **Delivery Transparency:** Acceptance by the transport adapter is tracked strictly as `ACCEPTED`, with terminal status reserved for verified handset receipts (`DELIVERED` / `READ`).

---
*Report produced autonomously with 100% test verification and strict adherence to BiConnect platform invariants.*
