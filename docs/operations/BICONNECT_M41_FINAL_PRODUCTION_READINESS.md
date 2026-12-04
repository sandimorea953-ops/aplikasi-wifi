# BiConnect M41 Final Production Readiness

**Project:** BiConnect  
**Assessment date:** 2026-12-03  
**Verdict:** `M41_PARTIAL_WITH_BLOCKERS`

## Executive decision

The codebase has passing local/mock evidence for the interactive catalog flow, DOKU Checkout request handling, signed payment callback checks, expired-order rejection, and Ruijie mock fulfillment. The adapter is currently connected in the **local** environment and its read-only health endpoint reports successful backend sync. These results do not establish that WhatsApp interactive controls render for customers, that an external DOKU sandbox accepts the request, or that a persistent VPS deployment is operating.

Production readiness is **not approved**. No live WhatsApp message, external payment request, real voucher issuance, native catalog publication, VPS change, or production deployment was performed. The emergency stop was not disabled.

## Current acceptance dashboard

| Requirement | State | Evidence |
|---|---|---|
| WhatsApp socket | `CONNECTED_LOCAL` | Current adapter health: `EXPERIMENTAL_BAILEYS`, `CONNECTED`, socket connected; authenticated identity displayed only as `628***4667` |
| Correct test recipient | Not exercised live | Local health shows masked recipient `628***1961`; no live message was sent |
| Inbound/outbound conversation | `MOCK_VERIFIED`; live exchange unverified | Backend and adapter mock tests pass; emergency stop currently active blocks live outbound |
| Interactive buttons | `UNVERIFIED_ON_CLIENT` | Baileys 7.0.0-rc14 WAProto serialization and parser tests pass; no live send/render/reply test |
| Text fallback | `IMPLEMENTED_AND_TESTED` | Default configuration is `text_only`; numbered text behavior and fallback are covered by adapter tests |
| Conversational catalog | `VERIFIED_IN_TESTS` | Ten canonical package entries and navigation covered by M33/M35 tests |
| Native WhatsApp Business Catalog | `OPERATOR_ACTION_REQUIRED` | Manifest says `COMMERCE_NOT_ELIGIBLE`; hosted image URLs are not verified |
| DOKU Checkout | `MOCKED_SANDBOX_RESPONSE_VERIFIED` | Synthetic response tests check exact order, amount, HTTPS URL, and future expiry; no external DOKU call |
| Payment callback | `MOCK_VERIFIED` | Local HMAC-signed synthetic success, invalid signature, replay, amount/order validation, and expired-order rejection tests |
| Ruijie | `MOCK_VERIFIED` | Mock fulfillment and customer status queries pass; no real Ruijie write |
| Local backend | `LIVENESS_OK` | `http://127.0.0.1:8000/health` returned HTTP 200 / `ok`; this endpoint is liveness only |
| Adapter/backend sync | `OK_LOCAL` | Adapter health reported `last_backend_sync_ok=true`, queue depth 0, emergency stop active |
| VPS deployment | `NOT_VERIFIED` | No remote VPS connection or deployment was performed |
| Automatic restart / recovery | `SIMULATED_TESTS_PASS` | Existing M34.3/M34 lifecycle and adapter restart/reconciliation tests pass; no production process was restarted |
| Production authorization | `NOT_AUTHORIZED` | No separate authorization was provided for live messaging, production payments, real vouchers, or deployment |

The listener on port 8000 is not the port declared by `deploy/systemd/biconnect-backend.service` (8792). Ports 8792, 8795, and 8787 did not answer during this read-only check. Docker showed a local healthy PostgreSQL 17 container; this is not evidence that a VPS or its services are healthy. The production Compose file contains PostgreSQL, backend, and gateway, but no Baileys adapter service. The inspected systemd directory has no persistent direct-adapter unit.

## Implementation carried forward from M35-M40

No prior milestone work was discarded or rebuilt. Relevant work in the existing tree includes:

- Adapter fail-closed configuration, text-only interactive default, Baileys NativeFlow/List payload construction, bounded payload validation, interactive reply extraction, and mock inbound action forwarding in `whatsapp-direct-adapter/src/config.ts`, `whatsapp-direct-adapter/src/transport/baileys_transport.ts`, `whatsapp-direct-adapter/src/server.ts`, and `whatsapp-direct-adapter/src/transport/mock_transport.ts`.
- Adapter WAProto serialization, reply parser, fallback, M34 recovery, and safety regression tests in `whatsapp-direct-adapter/tests/`.
- Conversational menu, catalog, package details, navigation, persistent customer session, customer-scoped deduplication, and text commands in `backend/app/services/whatsapp_catalog_bot.py` and `backend/app/services/baileys_catalog_lifecycle.py`.
- Atomic pending-order reuse in `backend/app/domain/customer_store.py`, including `UNPAID` and `WAITING_CONFIRMATION` states to prevent duplicate payment intents.
- DOKU sandbox checkout response validation in `backend/app/integrations/doku/checkout_adapter.py`: invoice match, exact integral amount, valid HTTPS URL, and valid future expiry.
- DOKU callback expiration enforcement in `backend/app/api/doku_webhook.py`; expired orders become `CANCELLED` / `EXPIRED` and are not fulfilled.
- Mock end-to-end coverage in `backend/tests/test_m35_interactive_mock_e2e.py` and checkout response/callback regression in `backend/tests/test_doku_checkout_url_flow.py`.
- Isolated-suite accounting and environment-dependent test skips in `backend/scripts/run_all_backend_tests.py` and related M15/M32/M34 tests.

For milestone-level design and evidence, see [M35 backend recovery](./BICONNECT_M35_BACKEND_RECOVERY.md), [M36 interactive UX](./BICONNECT_M36_INTERACTIVE_UX.md), [M37 business catalog](./BICONNECT_M37_BUSINESS_CATALOG.md), [M38 transaction E2E](./BICONNECT_M38_TRANSACTION_E2E.md), [M39 deployment](./BICONNECT_M39_24_7_DEPLOYMENT.md), and [M40 final acceptance](./BICONNECT_M40_FINAL_ACCEPTANCE.md).

## WhatsApp interactive compatibility

Installed Baileys is pinned at `7.0.0-rc14`. The implementation constructs `quick_reply` and `single_select` NativeFlow messages through WAProto and parses native-flow, list, and legacy quick-reply IDs. Automated checks prove local serialization and parsing only:

| Compatibility step | Result |
|---|---|
| Payload construction and local WAProto serialization | PASS |
| Stable selection-ID parsing and backend mock forwarding | PASS |
| Fallback after interactive-send failure | PASS in tests |
| WhatsApp server acceptance | NOT TESTED |
| Delivery to the requested handset | NOT TESTED |
| Actual rendering and button selection by customer | NOT TESTED |

The repository default is `text_only`, and this is the selected safe customer experience until a new scoped pilot is approved. A connected socket does not prove that the recipient has received or rendered an interactive control. The exhausted M34.4 authorization must not be reused.

## Catalog audit

Canonical values come from the backend registry; `BOT_30HARI_150GB_1HP` is explicitly **Rp135.000**. Ten product images were previously checked as readable 1080 x 1080 PNGs and mapped to the ten canonical SKUs. Product descriptions and asset mapping are in the catalog feed and [native catalog manifest](../../integrations/meta_catalog/catalog_manifest.json).

| Product display name | SKU | Quota | Validity | Devices | Price |
|---|---|---:|---|---:|---:|
| 2 GB · 8 Jam | `BOT_8JAM_2GB` | 2 GB | 8 hours | 1 | Rp5.000 |
| 5 GB · 24 Jam | `BOT_1HARI_5GB` | 5 GB | 1 day | 1 | Rp10.000 |
| 15 GB · 3 Hari | `BOT_3HARI_15GB` | 15 GB | 3 days | 1 | Rp20.000 |
| 30 GB · 7 Hari | `BOT_7HARI_30GB` | 30 GB | 7 days | 1 | Rp30.000 |
| 50 GB · 14 Hari | `BOT_14HARI_50GB` | 50 GB | 14 days | 1 | Rp50.000 |
| 80 GB · 30 Hari | `BOT_30HARI_80GB` | 80 GB | 30 days | 1 | Rp80.000 |
| 100 GB · 30 Hari | `BOT_30HARI_100GB` | 100 GB | 30 days | 1 | Rp100.000 |
| 150 GB · 1 HP · 30 Hari | `BOT_30HARI_150GB_1HP` | 150 GB | 30 days | 1 | **Rp135.000** |
| 150 GB · 2 HP · 30 Hari | `BOT_2AKUN_150GB` | 150 GB shared | 30 days | 2 | Rp150.000 |
| 200 GB · 3 HP · 30 Hari | `BOT_3AKUN_200GB` | 200 GB shared | 30 days | 3 | Rp200.000 |

All registry entries use a maximum speed profile of 5 Mbps. The native Commerce catalog is not active/verified: the manifest marks the items `COMMERCE_NOT_ELIGIBLE` and `hosted_image_urls_verified=false`. Baileys conversational catalog functionality is not native Commerce Manager publication.

## Transaction flow and payment safety

The tested mock path is:

`Halo -> catalog -> package detail -> purchase -> mocked DOKU sandbox response -> signed synthetic callback -> Ruijie mock fulfillment -> order/voucher status`

Coverage includes canonical server-side price, atomic same-customer/SKU pending-order reuse, one mocked checkout request under concurrent clicks, rejection of mismatched response invoice/amount, missing/invalid/expired checkout response, invalid callback signature, exact callback amount/order validation, callback replay, payment expiry, mock voucher fulfillment, status lookup, and customer isolation.

The DOKU adapter was not allowed to contact an external service in the test run (`docker --network none`); checkout HTTP responses were mocked and callback signatures were generated locally. Therefore this is **mocked sandbox-contract evidence**, not proof of DOKU sandbox merchant acceptance or a real hosted checkout. No payment URL is fabricated when DOKU fails to return a valid one.

## Deployment, monitoring, recovery, and rollback

- Production Compose has a persistent PostgreSQL volume and backend/gateway services, but lacks a Baileys service and its persistent restricted session volume.
- The inspected systemd backend and worker units use restart policies and restricted service settings, but do not supervise the direct adapter.
- Local adapter health currently reports socket connected, masked bot identity `628***4667`, successful backend sync, queue depth 0, emergency stop active, and production blocked. This is a point-in-time workstation check, not a VPS health check.
- Existing lifecycle/recovery tests cover simulated adapter restart, state/budget persistence, reconnect/reconciliation, and duplicate protection. No production service restart, network outage, host restore, or uptime measurement was performed.
- Production monitoring/alert delivery and backup restore for the linked-device session have not been certified.

### Rollback plan

1. Keep or activate the emergency stop; do not reset historic pilot budgets.
2. Record the deployment architecture and exact release/image digest from the approved change record.
3. If the target is the versioned systemd release layout, use the same release tag's saved deployment-state snapshot and reviewed `deploy/scripts/rollback.sh`. This script restores release links/configuration and leaves the database untouched.
4. If the target is Docker Compose, roll back only to the previously approved immutable image digests using the operator-approved Compose procedure; the current repository does not include a deployed Baileys service or certified adapter rollback for that stack.
5. Restore data only from a verified backup under the host recovery procedure. Do not overwrite or replace active Baileys credentials with an unvalidated copy.
6. Validate backend/database health, adapter ownership/session health, queue reconciliation, and safety flags. Leave outbound stopped until separately reauthorized.

Neither rollback procedure was executed against production.

## Regression results

| Validation | PASS | FAIL | SKIP | Detail |
|---|---:|---:|---:|---|
| Full Python backend suite | 1,201 | 0 | 226 | 137 modules; 1,427 discovered |
| Python `compileall` (`app`, `tests`, `scripts`) | 1 | 0 | 0 | Passed in isolated Linux Docker |
| Node direct-adapter suite | 49 | 0 | 0 | Includes M34 recovery/safety and M35 payload/parser |
| Scoped strict TypeScript check | 1 | 0 | 0 | Adapter source plus M35 test |
| Focused M33/M34/M35/DOKU regressions | 16 | 0 | 0 | Earlier focused run after integration |
| Latest focused M35/DOKU tests | 8 | 0 | 0 | Includes malformed response guard |

The latest full backend run exited successfully with 1,201 passes, no failures/errors/import errors, and 226 skips. Skips are not counted as passes: 222 PostgreSQL companion skips plus four checks requiring private historical state or Git omitted from the sanitized test workspace. The test container ran with networking disabled. No protected pilot database, live credential, or Baileys authentication material was used by the isolated suite.

## Security state

- Runtime health reported `emergency_stop_active=true` and `production_blocked=true`; no outbound message route was called.
- Test configuration asserted STOP_SALE, disabled live writes, DOKU sandbox, Ruijie mock, and unauthorized live Baileys outbound.
- M34.4 pilot budget, live linked-device credentials, and WhatsApp link were not reset, deleted, or replaced.
- No production environment file or credential value is reproduced here.
- No external sandbox call, production payment, real voucher write, native catalog publication, or production deployment occurred.

## Remaining blockers and operator actions

1. **VPS architecture and adapter service:** select the authoritative Compose or systemd deployment and approve a change window. Add one supervised adapter instance with a persistent least-privilege auth volume, exclusive session ownership, restart/backoff, startup policy, readiness checks, and safe secret injection. Verify backend/adapter routing and database health on the actual VPS.
2. **Recovery and monitoring:** test adapter/backend restart and network loss on an isolated deployment; prove no duplicate sockets, outbound sends, or voucher fulfillment; test secure backups and restore without replacing active credentials; configure approved, redacted error alerts.
3. **Interactive client pilot:** issue a new pilot ID and approve the exact consenting customer, command/message scope, outbound cap, duration, operator, and stop procedure. Only then verify Halo, catalog, rendered controls, reply IDs, navigation, and text fallback. M34.4 approval/budget is exhausted.
4. **DOKU sandbox acceptance:** through approved secret management, have the operator authorize a bounded sandbox checkout against the actual merchant account and verify the returned link and callback. Keep production credentials and transactions disabled.
5. **Native catalog:** verify current account eligibility in the official WhatsApp Business/Meta tooling. If eligible, use the official Business catalog workflow or authorized Commerce Manager integration; import/update each SKU, canonical price, description, and matching hosted HTTPS image. Verify all ten products in the official client. If the account UI reports ineligibility, retain `OPERATOR_ACTION_REQUIRED` and do not claim publication.
6. **Production transactions and deployment:** require separate explicit approvals for production payments, real Ruijie issuance, and production deployment after all acceptance gates pass.

## Final verdict

`M41_PARTIAL_WITH_BLOCKERS`

The local adapter currently reports a connected socket, and automated mock regressions pass. However, the VPS deployment, live customer exchange, actual interactive rendering, actual DOKU sandbox acceptance, native catalog activation, production backup/restore, and host-level restart/network recovery are not verified. These are critical acceptance criteria; therefore `M41_READY_FOR_CONTROLLED_PRODUCTION` is not justified.
