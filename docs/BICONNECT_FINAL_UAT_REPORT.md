# BiConnect — final local UAT report

28 October 2026. Evidence covers **OFFLINE/MOCK**, not real WhatsApp, real payment, real Wi-Fi or Ruijie LIVE.

## Execution record

- Initial actual-runtime run: 4 passed / 2 failed. Both failures were the new MAC admin page refusing missing provenance metadata. Corrected typed backend envelopes/timezones; frontend validation remained strict.
- Corrected actual-runtime run: **6 passed, 0 failed, 0 skipped** (desktop/mobile), 54.8 seconds. Actual FastAPI, isolated PostgreSQL and both Vite proxies; fake payment/Ruijie/delivery only.
- Dedicated Node bridge runtime: **PASS**. Real Node process + FastAPI + isolated PostgreSQL; signed simulated payment replay, one order/one voucher, hard process restart using the same encrypted store and deduplicated message, no pairing.
- Bridge focused tests: **13 passed, 0 failed, 0 skipped**, including installed Baileys offline crypto/auth codec, fake socket ambiguity, encryption, restart, dedup, bounded retries, sender leases/fencing, rate limit, consent/TTL and monotonic receipts.
- Master text-command tests: **6 passed, 0 failed, 0 skipped**, SQLite + PostgreSQL. Numbered menu/package selection, owned MAC request/replay, cross-owner denial, UNKNOWN preservation.
- Full regression attempt: initial backend **614 passed / 1 failed / 0 skipped**. A timestamp-sensitive pre-existing Meta receipt fixture produced a conflicting repeated READ. Fixed the fixture to repeat the original timestamp; strict backend replay checking was retained. Corrected complete backend rerun and remaining acceptance gates are recorded below once finished.

## Scenarios A–L

| Scenario | Evidence | Scope |
|---|---|---|
| A Purchase | Existing M4 tests, actual simulator/runtime and bridge UAT | Package → confirm → signed mock payment → inventory/fallback → code delivery; voucher-only |
| B Failed/expired payment | DOKU/Midtrans/M4 regression and simulator browser tests | No fulfilled voucher from unverified/terminal payment |
| C Duplicate payment | PostgreSQL idempotency/concurrency; bridge runtime replay | One allocation/voucher despite repeated notifications/messages |
| D Activation | M7 and actual runtime | UNUSED until explicit verified MOCK fixture; no real activation inferred |
| E Quota | M7/unit/browser, session recovery invariants | UNKNOWN retained; verified MOCK total/used/remaining shown |
| F Expiry | M7 and browser | Aware timestamps/WIB; no made-up real expiry |
| G H-1 | Scheduler consent/opt-out/duplicate tests and actual runtime | Buy-new-voucher vs not-now; no legacy renewal |
| H Offline MAC bound | SQLite/PG MAC tests and two actual browser UAT cases | Separate ownership/online/binding checks; admin MOCK unbind; accounting unchanged |
| I WhatsApp interruption | Fake socket tests and actual Node restart UAT | Bounded reconnect, dedup, ambiguous send quarantined; no real WhatsApp outage tested |
| J Admin | Existing dashboard/auth tests and actual MAC approval | Read-only default; explicit capability/confirmation for MOCK decisions |
| K Recovery | Worker persistent attempt tests, bridge encrypted hard-restart UAT | Same IDs/data after restart; no duplicate voucher |
| L Security | Existing gate/webhook/IDOR tests plus new boundary/lease tests | Unauthorized/forged/cross-owner/replay denied; no real token/socket |

## Runtime and migration boundaries

No main/pilot migration or operational data sweep was performed. Main head remains0014; pilot p0001 unchanged. MAC workflow/worker reuse the encrypted existing PostgreSQL outbox and recovery receipts. Bridge has separate private host-local SQLite storage. Test resources are isolated/owned and cleaned without touching the root database/volume or an existing operator process.

The actual runtime harness uses spare ports so an existing operator server is not terminated. Interactive launcher credentials and default-port availability remain operator prerequisites; no default password is invented. Real pairing is a manual external action and was not part of UAT.

## Final validation

All currently applicable local gates have passed after corrections. The failed first run is retained, not rewritten. Evidence is composed of the full regression and targeted final reruns after changes:

| Gate | Actual final result | Evidence |
|---|---|---|
| Complete backend, including isolated PostgreSQL | **621 passed / 0 failed / 0 skipped**, 553.903s | `backend/master-backend-final.log` |
| Final provider/MAC/ownership/recovery security regression | **82 passed / 0 failed / 0 skipped**, 67.153s; native exit0 | `backend/master-security-final.log`; subset, not added again to621 |
| Frontend unit | **40 passed**: admin29, simulator7, public4 | Acceptance logs and final-quality admin unit log |
| Bridge unit / installed auth codec | **14 passed / 0 failed / 0 skipped** | `backend/test-output/master-bridge-final/test.log`; includes failed-logout cleanup/fencing |
| Regular browser | **158 passed**: admin66, simulator44, public48 | Final-quality admin browser log; acceptance simulator/public logs |
| Actual browser/PostgreSQL UAT | **6 passed / 0 failed / 0 skipped**, latest57.2s; native exit0 | `backend/master-mac-security-runtime.log` |
| Actual encrypted Node bridge restart UAT | **PASS**, native exit0 | Final-quality `verify_bridge_runtime.log` |
| Actual launcher/automatic worker/proxies/shutdown | **PASS**, native exit0 | Final-quality `verify_launcher_runtime.log` |
| Typecheck/lint/build/bundle/catalogue | **PASS** for all relevant apps; bridge typecheck/lint/build PASS | Acceptance + final-quality logs |
| npm dependency advisories | **0** in all four npm projects | Fresh registry audit outputs |
| Python environment | `pip check` PASS | Console evidence; no Python dependency changes |

First acceptance directory: `backend/test-output/m8-20261028T125920Z`. Its summary correctly remains PARTIAL (historical backend fixture and mobile navigation failures). Corrected components were rerun; do not present that historical summary as a fresh all-green run. Final-quality summary: `backend/test-output/master-final-quality/summary.json`, **13/13 current rerun gates PASS**, plus final82 security and6 MAC runtime cases. The complete acceptance command now includes the actual launcher UAT as its29th gate. Existing SQLite21/PostgreSQL21 M7 focused acceptance subsets also passed and are not counted twice.

Latest bridge-specific verification after shutdown hardening: `backend/test-output/master-bridge-final/summary.json`, **6/6 gates PASS**, native exit0 throughout. Failed logout closes the socket/releases the sender lease in a finally block, suppresses reconnect, and a stopped engine cannot reclaim the real sender lease. Actual Node restart and launcher/worker UAT were repeated successfully after that change.

Additional defect corrected: added sidebar links made the final mobile navigation item unreachable. Scrollable bounded navigation fixed it; all66 admin browser tests pass. Final security review also separated admin MAC execution keys from customer-controlled idempotency keys; the attack regression proves a customer-created ALREADY_OFFLINE receipt cannot falsely complete admin unbind.

Source credential scan and final consolidated status are recorded in `backend/test-output/master-final-verification.json`. No original PRD/SPEC/feature or legacy ZIP was available; completeness against those documents remains blocked. No external provider test is claimed.

## Final decisions

| Status | Decision |
|---|---|
| REQUIREMENTS_AUDIT | BLOCKED for missing original PRD/SPEC/feature/ZIP; available documents audited |
| IMPLEMENTATION_COMPLETE | PASS for documented local MOCK scope; no whole-PRD completeness certification |
| LOCAL_RUNTIME_READY | PASS on tested spare ports with operator credentials; no unsafe defaults |
| OFFLINE_E2E_READY | PASS |
| BAILEYS_BRIDGE_READY | BLOCKED for actual pairing/compatibility; offline implementation and transport preparation pass |
| REAL_WHATSAPP_TEST | BLOCKED; not attempted |
| PAYMENT_INTEGRATION_READY | BLOCKED externally; MOCK passes, no new real Sandbox/production evidence |
| RUIJIE_INTEGRATION_READY | BLOCKED externally; MOCK passes, LIVE unchanged/disabled |
| SECURITY_READY | PASS for tested local scope; production assessment remains NO_GO |
| PRODUCTION_READY | NO_GO |
