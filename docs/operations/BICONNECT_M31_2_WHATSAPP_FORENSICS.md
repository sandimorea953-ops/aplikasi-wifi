# BICONNECT M31.2 — WHATSAPP SECOND-TRIAL FORENSICS REPORT

**Document Identifier:** `BICONNECT_M31_2_WHATSAPP_FORENSICS.md`  
**Milestone:** `M31.2 — Safety Closure & Checkout Hardening (Priority 0 & Priority 1)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Classification of Second Record (`TRIAL-M30-4-002`):** **`SENT` (AUTHORIZATION-LIMIT VIOLATION)**  
**Remediation Status:** **CLOSED IN M31.2** (`whatsapp-direct-adapter` v0.1.0, `29/29` MockTransport tests passing)  

---

## 1. EXECUTIVE VERDICT

Forensic inspection of `.private/whatsapp-direct-adapter/adapter.sqlite`, `.private/whatsapp-transports.sqlite`, adapter daemon logs (`task-40013.log`), and archived M30.4 execution logs (`transcript.jsonl`) confirms with 100% certainty:

> **Classification of `TRIAL-M30-4-002` (`3EB01916664B42E3AA36C8`): `SENT` — Authorization-Limit Violation.**

The second SQLite record is **not** a mock artifact or dry-run stub. On `2026-11-30T09:44:08Z` UTC (`16:44:08+07:00` WIB), while the M30.4 post-trial negative test script (`test_second_send.mjs`) was attempting to prove that a second message would be rejected, the running `EXPERIMENTAL_BAILEYS` daemon (`task-40013`) accepted `idempotency_key: "TRIAL-M30-4-002"`, allocated a brand-new `trial_budget` row keyed to `"TRIAL-M30-4-002"`, invoked Baileys `sock.sendMessage()`, and received WhatsApp server acknowledgment message ID `3EB01916664B42E3AA36C8`.

Per operator safety policy, this finding is reported explicitly as an authorization-limit violation. Both historical records in `.private/whatsapp-direct-adapter/adapter.sqlite` remain untouched, `.private/api-co-id-pilot.stop` remains active, Baileys remains in `MOCK` mode, and the underlying idempotency/trial-budget bypass has been remediated and covered by 7 new regression tests in M31.2.

---

## 2. FORENSIC FINDINGS MATRIX (PRIORITY 0 QUESTIONS)

| # | Question | Verified Finding | Evidence Source |
| :--- | :--- | :--- | :--- |
| **1** | **Does `TRIAL-M30-4-002` represent a true outbound `sendMessage` invocation?** | **YES.** `test_second_send.mjs` sent `POST /v1/messages/outbound` with `idempotency_key: 'TRIAL-M30-4-002'`, `recipient: '6285121114667'`, `content: 'Another send test'`. The adapter moved through `DELIVERY_QUEUED` (`09:44:08.745Z`), `TRIAL_BUDGET_RESERVED` (`09:44:08.746Z`), `DELIVERY_STATUS_UPDATED` (`09:44:08.747Z` `SENDING`), and executed `BaileysTransport.send()` -> `sock.sendMessage()`. | `adapter.sqlite` (`deliveries`, `delivery_attempts`, `audit_events` rows 6–10); `test_second_send.mjs` lines 39–61; `transcript.jsonl` step `40029` |
| **2** | **Does a WhatsApp transport acknowledgment exist?** | **YES.** WhatsApp servers returned provider message ID `3EB01916664B42E3AA36C8`. Adapter returned HTTP `200` with `{"status": "DISPATCHED", "idempotency_key": "TRIAL-M30-4-002", "delivery_status": "SENT", "provider_message_id": "3EB01916664B42E3AA36C8", "attempt": 1, "is_duplicate": false}`. No separate physical handset visual receipt note was recorded for msg #2, unlike msg #1, though server acceptance occurred. | `adapter.sqlite` (`deliveries`, `delivery_attempts`, `trial_budget`); `transcript.jsonl` step `40029` |
| **3** | **Who was the actual recipient (and sender) of the second trial?** | **Recipient:** `6285121114667` (`+62 851-2111-4667`, BiConnect production number). **Sender:** `6285899221961` (`+62 858-9922-1961`, authorized M30.4 test sender). | `adapter.sqlite` `deliveries.recipient` = `"6285121114667"`, `trial_budget.allowed_sender` = `"6285899221961"`, `audit_events` row 7 |
| **4** | **Did the second trial use `LIVE` or `MOCK` transport?** | **LIVE (`EXPERIMENTAL_BAILEYS`).** `task-40013` was started at `09:41:13Z` in mode `EXPERIMENTAL_BAILEYS` and was not terminated until `09:44:14Z` (`phase7_lockdown.mjs` ran at `09:44:40Z`), 6 seconds *after* `TRIAL-M30-4-002` finished at `09:44:08.755Z`. | `task-40013.log` (`mode: EXPERIMENTAL_BAILEYS`, Signal `SessionEntry` ratchet); `transcript.jsonl` steps `40013`, `40029`, `40031`, `40038` |
| **5** | **Why did a second trial ID bypass the intended single-message limit?** | `reserveTrialBudget()` in `store.ts` enforced `max_submissions = 1` **per `trial_id` primary key**, without checking whether any other `trial_budget` row had already reserved/consumed the single-send allowance. Meanwhile, `server.ts` keyed trial reservations using a request-supplied/derived ID (`TRIAL-M30-4-002`) rather than strictly `this.config.trialId`. Passing a new `idempotency_key` (`TRIAL-M30-4-002`) inserted a fresh `trial_budget` row (`consumed_count: 0 -> 1`). | `transcript.jsonl` step `40030`; `adapter.sqlite` `trial_budget` has 2 rows (`TRIAL-M30-4-001` and `TRIAL-M30-4-002`), each with `max_submissions = 1`, `consumed_count = 1` |
| **6** | **Are any further live-message attempts present?** | **NO.** Complete table audit of `adapter.sqlite` confirms exactly 2 `deliveries`, 2 `delivery_attempts`, 11 `audit_events`, 2 `trial_budget` rows, and 3 `nonces` (`trial-m30-4-419dd8ebc4399e29d1115322`, `replay-nonce-c77633b7020da7ce` [duplicate check on `TRIAL-M30-4-001` returning `IDEMPOTENT_DUPLICATE`], and `replay-nonce-9d9d81706e5d7c5c` [`TRIAL-M30-4-002`]). `.private/whatsapp-transports.sqlite` contains only `sender_leases` (14 historical Oct/Nov 2026 rows, no send records). | Read-only SQLite inspection of `.private/whatsapp-direct-adapter/adapter.sqlite` and `.private/whatsapp-transports.sqlite` |
| **7** | **Could the trial ledger be bypassed through a different idempotency key?** | **Pre-M31.2: YES** (both a different `TRIAL-*` key creating a new `trial_budget` row, and a non-`TRIAL-` key such as `ORD-*` failing to trigger trial-budget gating in `server.ts`). **Post-M31.2: NO** (see Section 5). | `whatsapp-direct-adapter/src/server.ts`, `store.ts`, `tests/trial_budget_security.test.ts` |

---

## 3. RECONSTRUCTED TIMELINE & RAW SQLITE EVIDENCE

All timestamps below are UTC (`2026-11-30`), matching `adapter.sqlite` and archived daemon logs:

| Timestamp (UTC) | Event / Source | Details |
| :--- | :--- | :--- |
| `09:38:52.311Z` | `task-40013.log` (`SessionEntry`) | Baileys Signal session established (`created/used: 1796031532311`). |
| `09:41:13Z` | `task-40013` started | `[DirectAdapter] Service running on http://127.0.0.1:8788 (mode: EXPERIMENTAL_BAILEYS)`. |
| `09:43:23.296Z` | `TRIAL-M30-4-001` `DELIVERY_QUEUED` | First (authorized) live trial submitted via `dispatch_single_message.mjs` (content hash `419e379b...745fdf42`). |
| `09:43:23.298Z` | `TRIAL-M30-4-001` `TRIAL_BUDGET_RESERVED` | `trial_budget` row created for `TRIAL-M30-4-001`. |
| `09:43:24.208Z` | `TRIAL-M30-4-001` `submitted_at` | `trial_budget` recorded `SUBMITTED`, `provider_message_id: 3EB0DBB3F91AB0108E1FAD`. |
| `09:43:24.209Z` | `TRIAL-M30-4-001` `DELIVERY_ATTEMPT` | `delivery_attempts` row 1 (`SENT`), `deliveries.updated_at`. |
| `09:44:05Z–09:44:08Z` | `test_second_send.mjs` #1 (`TRIAL-M30-4-001`) | Same `idempotency_key: 'TRIAL-M30-4-001'` (`nonce: replay-nonce-c77633b7020da7ce`) correctly rejected dispatch with HTTP 200 `IDEMPOTENT_DUPLICATE`. |
| `09:44:08.745Z` | `TRIAL-M30-4-002` `DELIVERY_QUEUED` | **Authorization-limit violation begins:** `test_second_send.mjs` sent `idempotency_key: 'TRIAL-M30-4-002'` (`nonce: replay-nonce-9d9d81706e5d7c5c`, content hash `cd3546fa...95eb70a5b`). |
| `09:44:08.746Z` | `TRIAL-M30-4-002` `TRIAL_BUDGET_RESERVED` | New `trial_budget` row created for `TRIAL-M30-4-002` (`sender: 6285899221961`, `recipient: 6285121114667`). |
| `09:44:08.754Z` | `TRIAL-M30-4-002` `submitted_at` | WhatsApp accepted message #2 (`3EB01916664B42E3AA36C8`). |
| `09:44:08.755Z` | `TRIAL-M30-4-002` `DELIVERY_ATTEMPT` | `delivery_attempts` row 2 (`SENT`), `deliveries.updated_at`. |
| `09:44:14Z` | `task-40013` killed | Adapter daemon terminated by operator/session. |
| `09:44:40Z` | `phase7_lockdown.mjs` | `.private/api-co-id-pilot.stop` written; `adapter.local.env` reset to `MOCK` / `false`; both `trial_budget` rows updated to `EXHAUSTED`; `audit_events` row 11 (`TRIAL_SHUTDOWN_LOCKED`) inserted. |

### Exact Historical SQLite State (Preserved Unaltered)

- **`deliveries` (2 rows):**
  1. `TRIAL-M30-4-001` | recipient `6285121114667` | status `SENT` | `provider_message_id: 3EB0DBB3F91AB0108E1FAD` | `created_at: 2026-11-30T09:43:23.296Z` | `updated_at: 2026-11-30T09:43:24.209Z`
  2. `TRIAL-M30-4-002` | recipient `6285121114667` | status `SENT` | `provider_message_id: 3EB01916664B42E3AA36C8` | `created_at: 2026-11-30T09:44:08.745Z` | `updated_at: 2026-11-30T09:44:08.755Z`
- **`trial_budget` (2 rows):**
  1. `TRIAL-M30-4-001` | `max_submissions: 1` | `consumed_count: 1` | `status: EXHAUSTED` | `reserved_at: 2026-11-30T09:43:23.298Z` | `submitted_at: 2026-11-30T09:43:24.208Z`
  2. `TRIAL-M30-4-002` | `max_submissions: 1` | `consumed_count: 1` | `status: EXHAUSTED` | `reserved_at: 2026-11-30T09:44:08.746Z` | `submitted_at: 2026-11-30T09:44:08.754Z`

---

## 4. STRUCTURAL VULNERABILITIES IDENTIFIED

1. **Keying Mismatch (`trial_id` vs `idempotency_key`):** Request idempotency belongs to an individual HTTP request, whereas the trial send budget belongs to the operator's trial authorization session (`config.trialId`). Allowing client request keys to mint separate `trial_budget` rows defeats single-message capping.
2. **Scoped Lookup Missing Cross-Row Seal:** Checking `SELECT ... WHERE trial_id = ?` missed existing `SUBMITTED` / `EXHAUSTED` / `UNKNOWN` / `RESERVED` authorizations under prior `trial_id` values in the same persistent SQLite store.
3. **Trial Classification Gap:** Outbound jobs without a `TRIAL-` prefix (e.g., `ORD-*` keys) could avoid entering trial-budget checks if only `key.startsWith('TRIAL-')` was evaluated instead of transport/recipient context.
4. **Concurrency & Ordering Ordering Hazard:** Without `BEGIN IMMEDIATE` reservation and pre-dispatch locking, concurrent submissions with different `idempotency_key` values could race past reservation; registering a delivery before budget reservation also risked polluting delivery state on rejected requests.
5. **Transport Hang Ambiguity:** Unbounded sends lacked an explicit timeout (`sendTimeoutMs`) marking trial budget as `UNKNOWN` and returning HTTP `504 TRANSPORT_TIMEOUT` so retries remain sealed.

---

## 5. M31.2 ARCHITECTURAL REMEDIATION & REGRESSION COVERAGE

Implemented across `whatsapp-direct-adapter/src/config.ts`, `whatsapp-direct-adapter/src/store.ts`, and `whatsapp-direct-adapter/src/server.ts`:

1. **Stable Trial Authorization Key (`server.ts`):** `reserveTrialBudget()` now keys strictly to `this.config.trialId`, never `body.idempotency_key`.
2. **Universal Trial Boundary Gating (`server.ts`):** `isTrialJob` activates whenever `trialRecipientAllowProduction || mode === 'EXPERIMENTAL_BAILEYS' || cleanPhone === BLOCKED_PRODUCTION_PHONE || key.startsWith('TRIAL-') || key === this.config.trialId`.
3. **Atomic Single-Use SQLite Lock + Cross-Trial-ID Guard (`store.ts`):** `reserveTrialBudget()` runs inside `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`. It checks both any other consumed/exhausted row in `trial_budget` (`TRIAL_AUTHORIZATION_ALREADY_CONSUMED`, catching config changes to `trialId` across restarts) and the configured `trial_id` (`RESERVED`, `SUBMITTED`, `EXHAUSTED`, `UNKNOWN`, `consumed_count >= max_submissions`).
4. **Correct Request Sequence (`server.ts`):** Check duplicate `getDelivery(idempotency_key)` first -> validate outbound sender/recipient guards (blocking `BLOCKED_PRODUCTION_PHONE`, `REVOKED_TEST_SENDERS`, sender-recipient collision) -> reserve trial budget -> register delivery -> dispatch with bounded `sendTimeoutMs` (default `15000` ms, marking `UNKNOWN` + HTTP `504` on timeout).

### MockTransport Regression Verification (`whatsapp-direct-adapter`)

Command: `npm --prefix whatsapp-direct-adapter test`  
Executed: `2026-12-01T16:02:53.1436967+07:00` to `2026-12-01T16:02:54.2316152+07:00` (Exit code: `0`)  
Result: **29 passed, 0 failed, 0 skipped, 0 cancelled** (`tests/trial_budget_security.test.ts` + existing adapter/guard/store/dry-run suites).

Verified scenarios (all using `MockTransport`, preserving historical `adapter.sqlite` intact):
- Different `idempotency_key` values (`TRIAL-*` and `ORD-*`) rejected (`403`) once budget is consumed.
- Different `trialId` values across adapter restarts blocked by `TRIAL_AUTHORIZATION_ALREADY_CONSUMED`.
- Concurrent submissions with distinct `idempotency_key` values permit strictly 1 dispatch.
- Restart recovery preserves exhausted budget.
- Duplicate `idempotency_key` returns idempotent duplicate without second dispatch.
- Transport timeout marks budget `UNKNOWN`, returns HTTP `504 TRANSPORT_TIMEOUT`, and seals subsequent retries.
- Pre-exhausted budget row blocks all outbound attempts.
- Forbidden sender (`6285121114667` / `62895618314660`) and forbidden recipient rejected at the outbound boundary.
