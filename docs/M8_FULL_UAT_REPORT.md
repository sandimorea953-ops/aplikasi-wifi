# M8 - Full local acceptance evidence

Verified 28 October 2026. Scope: isolated development PostgreSQL, fake payment/Meta/Ruijie, actual local FastAPI and Vite. No provider transaction, operational migration, deployment or commit.

## Reproducible evidence

From `backend`, run `.venv\Scripts\python.exe scripts\run_full_acceptance.py`.
Actual completed report: `backend/test-output/m8-20261028T014537Z/summary.json` (ignored local artifact). All 23 steps PASS_OFFLINE; production readiness BLOCKED.

| Check | Actual result |
| --- | --- |
| Full backend, including isolated PostgreSQL and old provider regressions | 555 passed, 0 failed, 0 skipped |
| M7 SQLite / PostgreSQL focused repetitions | 21 passed each; subsets, not additional unique tests |
| Admin unit / browser | 28 / 63 passed |
| Simulator unit / browser | 3 / 28 passed |
| Public website unit / browser | 4 / 48 passed |
| Actual backend + both frontend browser UAT | 2 passed, desktop/mobile |
| All three frontend typecheck, lint, production build, bundle audit | Passed |
| Public catalogue consistency | Passed |
| Latest M8 helper/scheduler/migration focused retest | 12 passed, including PostgreSQL, 0 skipped |

The full run preceded a final extension to the runtime UAT for synthetic gateway outage and stock alerts. Final rerun `backend/m8-runtime-final.log`: **2 passed in20.5s**, desktop/mobile, including OFFLINE and STOCK_ALERT assertions. An initial exact-label selector failed to find a select whose accessible name includes option text; changed to role/name-prefix selection. No application defect or false gateway telemetry was inferred from this locator failure.

## Customer acceptance

| Scenario | Evidence / result |
| --- | --- |
| Voucher-only purchase, no customer username/password/renewal | Existing purchase/conversation regression plus actual-runtime browser purchase |
| Eight catalogue entries, unchanged prices; larger mock-only entries labelled | Catalogue checks, simulator browser and actual runtime |
| Confirm -> mock payment -> allocation -> simulated delivery | Actual 50 GB purchase through FastAPI/PostgreSQL; PAID, voucher UNUSED |
| Stock allocation, empty-stock fallback, failure/retry and duplicate webhook | Existing inventory/payment/provisioning regression in 555-test suite |
| Explicit simulated activation; independent repurchase | M7 activation/repurchase tests; runtime UNUSED -> IN_USE via operator control |
| Usage UNKNOWN/null, no fabricated quota/expiry; ownership protection | M7 usage/forged context/cross-owner tests |
| H-1 consent, NOT_NOW, no unintended new order | Actual runtime plus M7 signed context/expiry tests |
| Help/handoff/support case | Actual runtime slow-internet case; support/preferences tests |

## Admin acceptance

The ordinary admin browser suite exercises response fixtures. The separate runtime harness proves real proxy/auth/API/database wiring; neither is represented as vendor LIVE evidence.

| Area | Evidence / boundary |
| --- | --- |
| Individual UI login, denied invalid auth | Admin browser and backend authorization tests |
| Overview / orders / details / payments | Existing 63 browser tests; actual order visible in Operations Voucher |
| Voucher inventory / ledger / package read-only views | Admin regression plus backend inventory/ledger constraints |
| Device modal / responsive masked fields | Admin browser viewport tests; no voucher-client association invented |
| Usage, activation and operational voucher view | Admin/M7 backend regressions; actual runtime order visible |
| Network devices / current clients / voucher devices separation | Contract and API regressions; no LIVE telemetry |
| Synthetic Gateway/AP/Switch outage and recovery | M7 transition tests; runtime extension creates clearly synthetic OFFLINE snapshot |
| Notification queue and audit | Actual runtime EXPIRY_H24 row and operational audit heading |
| Low stock, cooldown and dedup | M7 stock/network tests; runtime extension STOCK_ALERT |
| Read-only commands and customer-role denial | M7 command/auth tests |
| Error, loading, empty and mobile states | Admin browser suite |
| No raw password/ciphertext/secret projection | Existing DTO/bundle/security tests plus focused source scan |

## Reliability and failure evidence

`test_m8.py` verifies occupied-port refusal without terminating a process; unsafe database targets rejected; authenticated readiness and DB failure; 0014 downgrade/upgrade round trip in owned test resources; telemetry failure isolated from healthy notifications; unexpected send failure persisted without automatic resend; opt-out during retry; plain admin alerts independent of template availability.

M7 regressions additionally cover concurrent single send, expiry/consent recheck at execution, missing template, HTTP 429 cooldown/restart, timeout ambiguity, sent-versus-delivered distinction, signed receipt dedup, snapshot scope/budget, partial/stale/UNKNOWN telemetry, and independent voucher activation. These are fake-provider tests. Process restart resilience is tested through durable job/repository re-instantiation; no production supervisor failover claim is made.

## Environment and security limits

Existing ports 8000/5174/5176 were occupied; launcher correctly refused to take over. Main development schema was 0013, while required head is 0014. Tests use owned schemas/dynamic ports and clean up only those resources. Main schema was not upgraded.

`pip check` passed. Offline npm advisory audit returned no cached vulnerabilities, but freshness remains UNVERIFIED; it is not a current vulnerability certification. A Starlette/httpx deprecation warning remains non-fatal. No dependency upgrade was performed solely to silence it.

Real Sandbox credentials/entitlements were absent. No real Sandbox charge, Meta send, Ruijie request/token, account change or production migration was attempted. Staging restore, real delivery receipts, provider quotas/semantics and operational rollout remain outside this evidence.

Final read-only recheck after UAT: main schema still0013; listeners8000/5174/5176 still owned by the original PIDs29004/20488/38252. A focused scan of22 changed source/config/document files found0 high-confidence private-key/GitHub-token/AWS-key patterns. Template JSON and changed Python syntax validated. This complements bundle/DTO tests; it is not a guarantee against every possible secret format or a scan of private environment files.
