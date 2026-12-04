# BiConnect M48 E2E Test Report

**Evidence captured:** 2026-12-03  
**Environment:** disposable Linux containers, network disabled for test execution, synthetic data only

## Two-process FastAPI + adapter MOCK flow

The isolated harness ran FastAPI and the Node adapter together with a temporary backend database and synthetic test identities.

| Scenario | Result | Observed |
|---|---|---|
| MOCK inbound `Halo` → adapter → authenticated backend webhook | PASS | Backend `MENU_REPLY`; adapter outbound status `DISPATCHED` |
| MOCK inbound catalog request | PASS | Backend `PACKAGES_REPLY`; adapter outbound status `DISPATCHED` |
| Identical inbound event replay | PASS | No second forward/response side effect |
| Same event ID with changed text | PASS | Payload conflict rejected |
| Emergency stop | PASS | Synthetic inbound event blocked after temporary test stop marker was enabled |

The E2E confirms bidirectional menu/catalog dispatch and safety behavior. It does **not** prove interactive rendering on a WhatsApp client and does not run the entire paid order lifecycle through these same two processes.

## Full backend journey coverage

The full backend suite passed **1,214 tests / 0 failures / 284 skips**, with 96 subtests and 2 warnings. Relevant pre-existing sandbox tests in that run cover:

- WhatsApp inbound menu, catalog, SKU selection, and simulated purchase/order creation.
- Authenticated DOKU sandbox success/failure callbacks and duplicate callback handling.
- Mock voucher fulfillment and prevention of duplicate voucher allocation.
- Outbox delivery through a mock adapter transport, including retry/idempotency checks.
- Customer order/voucher status responses and authorization boundaries.
- Canonical 10-package catalog and the 150 GB price assertions.

These are backend-level integration tests. They do not constitute a single combined FastAPI + Node process run from inbound message through DOKU callback, mock fulfillment, and voucher response.

## Recovery and failure behavior

- M46.1 targeted tests passed **5/5**, including exact cached-response replay after app/store restart, conflict rejection, retention cleanup, and a two-process SQLite claim race.
- Standalone adapter MOCK startup and health succeeded; SIGTERM handler logged complete shutdown and exited with code 0.
- A separate FastAPI MOCK probe returned HTTP 200 and logged complete application shutdown after SIGTERM, but the supervising shell observed exit code 143. This exit status is recorded as **not passed**; it is not masked as a successful graceful exit.
- The earlier combined harness tolerated child `wait` statuses during cleanup. Its shutdown line is not used as evidence; only the standalone adapter exit-0 probe is counted.
- The full backend suite exercises sandbox callback retry/idempotency and mock fulfillment. No production service, database, WhatsApp session, or network endpoint was used.

## Pricing and catalog

| Canonical package | Expected | Evidence |
|---|---:|---|
| `BOT_30HARI_150GB_1HP` | Rp135.000 | Full regression catalog/order tests |
| `BOT_2AKUN_150GB` | Rp150.000 | Full regression catalog/package integrity tests |
| Canonical BOT catalog size | 10 packages | Catalog and backend regression tests |

## Safety boundaries

- DOKU mode was sandbox in isolated test settings; payment callbacks used synthetic payloads.
- Ruijie fulfillment was mock; all generated orders/vouchers were synthetic.
- Emergency-stop behavior was explicitly tested using a temporary marker.
- No real WhatsApp messages, pairing, active credentials, payment transactions, voucher writes, or VPS changes occurred.

## E2E verdict

The two-process MOCK menu/catalog contract and backend-only customer/payment/fulfillment regressions pass. A single combined-process order-to-voucher flow remains unverified, and the FastAPI process exit-status probe is unresolved. E2E evidence is therefore **partial**, not production cutover evidence.
