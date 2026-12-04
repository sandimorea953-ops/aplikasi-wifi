# BiConnect M46 — Integration and Cutover Readiness

## Updated verdict

**`M46_1_READY_FOR_CUTOVER_PLANNING`**

M46.1 closed the M46 local blockers: durable inbound replay and payload-conflict handling are implemented, the complete backend suite passes in an isolated official Python container, the adapter suite and strict TypeScript checks pass, and a two-process MOCK adapter ↔ FastAPI conversation and outbound reply succeeded. The transaction regression also verifies signed DOKU sandbox callback, Ruijie mock fulfillment, outbound notification idempotency, and customer status queries.

This verdict permits **planning only**. It is not approval for production configuration, VPS changes, live Baileys, live WhatsApp messages, production payments, or real voucher issuance. No VPS changes or live activity occurred.

For detailed evidence, security-environment investigation, test totals, and remaining gates, see [BICONNECT_M46_1_BLOCKER_REMEDIATION.md](./BICONNECT_M46_1_BLOCKER_REMEDIATION.md).

## M46.1 change summary

- Added durable inbound identity and atomic event claims in [customer_store.py](../../backend/app/domain/customer_store.py).
- Added exact cached-response replay, conflict detection, in-progress handling, lease expiry, and fail-closed ambiguous state in [direct_adapter_webhook.py](../../backend/app/api/direct_adapter_webhook.py).
- Added adapter-side payload fingerprints, status timestamps, safe failed-forward retry, and identity-conflict rejection in [store.ts](../../whatsapp-direct-adapter/src/store.ts), [server.ts](../../whatsapp-direct-adapter/src/server.ts), and [types.ts](../../whatsapp-direct-adapter/src/types.ts).
- Added backend and adapter regressions for concurrency, replay after restart, conflicts, ambiguity, retention, adapter restart/retry, and catalog parity.
- Added PostgreSQL DDL parity for the new event table. The legacy migration still blocks if it finds rows it cannot copy.

## Current validation

| Validation | Actual result |
|---|---|
| Full backend pytest | **1,213 PASS / 0 FAIL / 284 SKIP**; 96 subtests passed; 2 warnings |
| Full Node adapter suite | **55 PASS / 0 FAIL / 0 SKIP** |
| Strict production TypeScript build | **PASS** |
| Strict TypeScript checks for adapter test sources | **PASS** — all 15 files |
| Adapter ↔ FastAPI two-process MOCK E2E | **PASS** — greeting, catalog reply, mock outbound, duplicate suppression, payload conflict rejection, emergency-stop enforcement, graceful shutdown |
| DOKU/Ruijie transaction regression | **PASS** — signed sandbox callback, mock fulfillment, outbox delivery, duplicate-send protection, customer status lookup |
| Catalog consistency | **PASS** — 10 public package records match canonical BOT SKU, price, quota, duration, and device count; 150 GB/30-day/1-device = Rp135,000 and 2-device = Rp150,000 |
| PostgreSQL schema parity | **PASS** after adding the inbound event DDL and source inventory |

Python tests ran using official, ephemeral containers and sanitized source copies; the blocked Windows project virtualenv and all private/session/database files were excluded. No production DB or WhatsApp session was mounted into the E2E harness.

## Reliability behavior

- Same inbound ID and same payload: returns the stored response without rerunning business logic.
- Same ID with changed sender or payload: HTTP 409; no order or voucher side effect.
- Concurrent processing: only one atomic claim wins; other calls receive an in-progress response.
- Stale claim or processing exception: becomes `AMBIGUOUS`; automatic reprocessing is denied.
- Completed and ambiguous records expire after 30 days. Extremely late duplicates beyond retention may be considered new.
- Current SQLite-to-PostgreSQL migration intentionally blocks if inbound event rows are present because the legacy exporter does not migrate them. A verified data-transfer path is required before any such database cutover.

## Production and operator gates

- The previous M46 read-only VPS observation showed adapter `MOCK`, loopback binding, backend integration disabled, and no adapter credentials. Those facts were **not re-verified during M46.1**.
- No VPS configuration or service was changed in M46.1.
- Keep `STOP_SALE`, `LIVE_WRITES_DISABLED`, DOKU sandbox, Ruijie mock, emergency stop, and `BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`.
- Before any MOCK-only VPS integration, obtain separate approval for the exact config files, credentials-handling method, service impact, validation, and rollback.
- Live session migration, live WhatsApp messaging, production payments, real voucher issuance, and VPS restart/deployment each remain separate approval gates.

**Status:** local MOCK integration and regression evidence support cutover planning; production cutover and live operation are not approved or verified.
