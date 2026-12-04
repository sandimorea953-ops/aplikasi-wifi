# BiConnect M46.1 — Blocker Remediation and MOCK E2E Verification

## Verdict

**`M46_1_READY_FOR_CUTOVER_PLANNING`**

All requested local MOCK validation gates completed successfully. This verdict permits planning only; it is not approval to configure the production backend-adapter connection, alter the VPS, activate Baileys, send WhatsApp messages, process real payments, or issue real vouchers. No production service or VPS configuration was changed.

## Python test environment investigation

| Check | Observation |
|---|---|
| Existing `backend/.venv` interpreter | Windows Defender real-time protection is enabled. Defender has detection records for the exact `backend/.venv/Scripts/python.exe` path (Threat IDs `2147982296` and `2147981337`). Authenticode inspection of that file was itself blocked with “file contains a virus or potentially unwanted software.” No restore, exclusion, allow-list, or security-policy change was attempted. |
| Official Windows Python | Installed Python Install Manager and its managed Python 3.12.10 runtime. The manager verified the installer hash; the runtime file reports a valid Authenticode signature and `python.exe --version` returned `Python 3.12.10`. A fresh temporary venv was created, but launching its interpreter returned a file-in-use error. The blocked project venv was never executed again. |
| WSL | Existing Ubuntu 26.04 WSL has `/usr/bin/python3` 3.14.4. `ensurepip` and pip are absent; `python3.14-venv` has no apt candidate. No WSL package or security setting was changed. |
| Test environment used | Official `python:3.12-slim` and `node:24-slim` images, run ephemerally. Source was copied into the container without `.private`, `.env`, Windows virtualenvs, SQLite databases, or `node_modules`. The image digests used were `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` and `sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f`. |

The exact Defender classification text was not retrieved; therefore this report records the detection evidence without asserting whether the file is malicious or a false positive. Testing proceeded only in isolated official containers.

## Remediation implemented

| File | Change |
|---|---|
| [`backend/app/domain/customer_store.py`](../../backend/app/domain/customer_store.py) | Added durable `direct_adapter_inbound_events` identity, payload fingerprint, atomic SQLite claim, response cache, processing lease, ambiguous state, 30-day retention, and expiry cleanup. Added ownership-checked completion and ambiguous-failure marking. |
| [`backend/app/api/direct_adapter_webhook.py`](../../backend/app/api/direct_adapter_webhook.py) | Uses the durable claim before business processing; returns cached responses for identical completed requests; rejects event-ID/payload conflicts; returns retryable in-progress responses; fails closed for ambiguous or malformed cached outcomes. |
| [`whatsapp-direct-adapter/src/store.ts`](../../whatsapp-direct-adapter/src/store.ts) | Persisted inbound payload fingerprints and status update timestamps; added safe migration for existing adapter databases. |
| [`whatsapp-direct-adapter/src/server.ts`](../../whatsapp-direct-adapter/src/server.ts) | Retries only identical backend-forward failures or stale interrupted processing; rejects changed payload under an existing inbound ID; persists `BACKEND_RETRYING` and supports bounded recovery. |
| [`whatsapp-direct-adapter/src/types.ts`](../../whatsapp-direct-adapter/src/types.ts) | Added the explicit `INBOUND_IDENTITY_CONFLICT` result status. |
| [`backend/scripts/migrate_customer_vault_to_postgres.py`](../../backend/scripts/migrate_customer_vault_to_postgres.py) | Added the event table to PostgreSQL DDL and source inventory. The legacy data exporter still blocks when this table contains rows rather than silently dropping them. |
| [`backend/tests/test_m46_1_inbound_dedup.py`](../../backend/tests/test_m46_1_inbound_dedup.py) | Added route replay-after-store-restart, payload conflict, concurrent claim, stale ambiguous event, bounded retention, and canonical catalog parity coverage. |
| [`backend/tests/test_m32_complete_e2e_and_pilot.py`](../../backend/tests/test_m32_complete_e2e_and_pilot.py) | Updated duplicate-webhook expectation to require replay of the original response instead of a response-less duplicate acknowledgement. |
| [`backend/tests/test_whatsapp_direct_adapter.py`](../../backend/tests/test_whatsapp_direct_adapter.py) | Added inbound payload boundary and invalid-type validation coverage. |
| [`whatsapp-direct-adapter/tests/mock_flow.test.ts`](../../whatsapp-direct-adapter/tests/mock_flow.test.ts) | Added adapter restart/retry, duplicate suppression, and conflicting inbound-ID tests. |

### Event state and safety behavior

- A new event is claimed under a SQLite `BEGIN IMMEDIATE` transaction.
- Same ID plus same sender and canonical payload returns the exact cached JSON response after completion.
- Same ID with different sender or payload returns HTTP 409 and does not enter business processing.
- A concurrent request receives a retryable in-progress response.
- A processing claim that exceeds the five-minute backend lease becomes `AMBIGUOUS`; it is never automatically reprocessed.
- Exceptions after claiming mark the event ambiguous and are re-raised. They are not converted into success-shaped responses.
- Completed and ambiguous rows expire after 30 days; cleanup runs during claim operations.
- Adapter retry requires the same stable payload fingerprint. A completed adapter event remains suppressed; a previous failed or stale backend delivery can be forwarded again, allowing the backend response cache to recover a lost reply.
- A redelivery older than the bounded retention period could be treated as new. Such very late replay remains a documented limitation.

## Test evidence

### Actual final regression totals

| Suite | Result |
|---|---|
| Full backend pytest suite | **1,213 passed / 0 failed / 284 skipped**; 96 subtests passed; 2 warnings; completed in 204.44 seconds. |
| Full Node adapter suite | **55 passed / 0 failed / 0 skipped**. |
| Production TypeScript build | **PASS** — `npm run build`. |
| Strict TypeScript test-source check | **PASS** — all 15 adapter test files. |
| Isolated two-process adapter ↔ FastAPI MOCK E2E | **PASS** — Node 24.23.0 adapter and FastAPI ran together in one isolated container with a temporary database. |
| Canonical catalog consistency | **PASS** — all 10 public package entries match the backend BOT registry for SKU, price, quota, duration, and devices. |
| Schema parity | **PASS** — the initial full run found two missing PostgreSQL DDL parity entries for the new table; the DDL and inventory were added, and the final full run passed. |

### Two-process MOCK E2E observations

The isolated adapter was configured as `MOCK`, loopback-only, with `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, DOKU sandbox, Ruijie mock, experimental Baileys disabled, and live outbound authorization false. The backend used a synthetic SQLite database and synthetic service credentials.

| Step | Observed result |
|---|---|
| Adapter `simulate-inbound` → authenticated FastAPI webhook, `Halo` | **PASS** — `MENU_REPLY`; adapter mock delivery status `ACCEPTED`. |
| `Katalog` through the same adapter/backend path | **PASS** — backend catalog reply returned and mock outbound dispatched. |
| Repeat the same inbound ID | **PASS** — `DUPLICATE_IGNORED`; no second backend processing or delivery. |
| Reuse the ID with changed text | **PASS** — `INBOUND_IDENTITY_CONFLICT`; rejected before forwarding. |
| Create emergency-stop file in the disposable container and send another mock inbound | **PASS** — `REJECTED_EMERGENCY_STOP`. |
| Adapter and FastAPI shutdown | **PASS** — both received graceful termination; no process was left running. |

The backend regression also passed `test_02_full_mock_pilot_rehearsal_inbound_to_doku_to_fulfill_to_outbox_to_adapter_and_status`: authenticated direct-adapter webhook conversation, synthetic order, signed DOKU sandbox callback, mock voucher fulfillment, outbox-to-adapter mock delivery, no duplicate second tick, and customer order/voucher status query. The M35 interactive sandbox test passed as part of the full suite as well.

These are synthetic local tests. No real DOKU transaction, Ruijie voucher, WhatsApp session, or customer message was created.

## Safeguards and production boundary

- `STOP_SALE=true`; `LIVE_WRITES_DISABLED=true`.
- `DOKU_MODE=sandbox`; `RUIJIE_MODE=mock`.
- `BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`; experimental Baileys disabled.
- Emergency-stop behavior was explicitly tested in the disposable integration environment.
- No pairing request, credential/session read or migration, WhatsApp live send, production payment, real voucher, VPS write, service restart, or reboot occurred.
- The previous M46 read-only VPS observations were not re-run during M46.1. M46.1 made no VPS connection or production change; prior observations are not claimed as new runtime evidence.

## Remaining risks and next approval gate

1. The backend’s five-minute stale claim becomes `AMBIGUOUS` by design. An operator must reconcile it before any new event can be processed under that ID; automatic replay could duplicate business side effects.
2. The 30-day retention window bounds database growth but means an extremely late duplicate after expiry can be treated as a new event.
3. If the event table contains rows, the current SQLite-to-PostgreSQL exporter reports `BLOCKED_UNSUPPORTED_TABLES`. Add and verify a row migration before any future database cutover; do not bypass the guard.
4. Production backend-adapter credentials and enablement remain absent/disabled on the VPS per the previous M46 read-only check. Configure them only after a separate operator approval for a MOCK-only integration.
5. Any live Baileys use, session transfer, WhatsApp messaging, production payment, real voucher issuance, or VPS change requires separate explicit approval and a reviewed cutover/rollback plan.

**Next gate:** prepare a separately reviewed, MOCK-only cutover plan. This report does not authorize applying it.
