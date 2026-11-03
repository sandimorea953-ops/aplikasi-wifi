# BiConnect M9 — complete conversation and mandatory eight-package catalog

Date: 31 October 2026 (WIB). Scope: existing BICONNECT_DEMO, voucher-only, offline/fake providers. The user's mandatory eight-package correction supersedes every six-package requirement in the attached M9 prompt. Historical milestone reports are not rewritten.

## Audit and implementation

The backend PACKAGES catalog, migration-managed InternetPackageCatalog mirror, simulator, public website JSON and admin package API already contained eight entries. Read-only checks against both development and existing DEMO schema found exactly eight rows matching code, integer price, quota, duration, capacity and existing profile IDs. No catalog migration, price change or new Ruijie mapping was needed. Public catalog consistency is verified by its existing check:catalog command.

| Existing catalog choice | Code | Quota | Duration | IDR integer | Devices | Ruijie userGroupId | Network status |
| --- | --- | --- | --- | ---: | ---: | --- | --- |
| 1 | 30HARI_80GB | 81920 MB / 80 GB | 43200 min / 30 days | 100000 | 1 | 430305 | Existing configured mapping; no LIVE activation in M9 |
| 2 | 14HARI_50GB | 51200 MB / 50 GB | 20160 min / 14 days | 65000 | 1 | 430316 | Existing configured mapping; no LIVE activation in M9 |
| 3 | 7HARI_25GB | 25600 MB / 25 GB | 10080 min / 7 days | 40000 | 1 | 430317 | Existing configured mapping; no LIVE activation in M9 |
| 4 | 3HARI_12GB | 12288 MB / 12 GB | 4320 min / 3 days | 22000 | 1 | 484370 | Existing configured mapping; no LIVE activation in M9 |
| 5 | 1HARI_5GB | 5120 MB / 5 GB | 1440 min / 1 day | 11000 | 1 | 436676 | Existing configured mapping; no LIVE activation in M9 |
| 6 | 8JAM_2GB | 2048 MB / 2 GB | 480 min / 8 hours | 6000 | 1 | 430324 | Existing configured mapping; no LIVE activation in M9 |
| 7 | 30HARI_140GB_2HP | 143360 MB / 140 GB | 43200 min / 30 days | 150000 | 2 | null | MOCK ONLY / LIVE BLOCKED |
| 8 | 30HARI_190GB_3HP | 194560 MB / 190 GB | 43200 min / 30 days | 200000 | 3 | null | MOCK ONLY / LIVE BLOCKED |

All packages remain 5 Mbps. Quota of the multi-device mock packages is shared. Their authProfileId remains null; no vendor profile or actual network capacity is claimed verified. Device limits 2/3 are the specified DEMO contract, enforced in order/inventory/voucher snapshots. Catalog ordering deliberately preserves the successful live `Paket → 2 → 14HARI_50GB` context. The main menu's numeric choices are separate from package choices.

### Conversation changes

- Added deterministic intent normalization for Halo min, Hi, Harga, Mau beli wifi, Ada paket 50gb?, Saya mau beli yang 14 hari, Status, Kuota, Bantuan, Kembali, claims of payment and buy-again aliases. No external AI or generated prices/statuses.
- Explicit quantity selects a unique existing package. Ambiguous duration (30 days) returns the catalog instead of guessing among 80/140/190 GB.
- Choosing a package retains CONFIRM and gives a summary. Beli repeats that selected summary without creating another order; Konfirmasi creates/reuses the existing idempotent checkout. Alias confirmation captures the same encrypted checkout context before transition, preserving crash/replay behavior.
- Numeric package choices require PACKAGE/CONFIRM; main MENU numbers retain the existing self-service mapping. Unknown choices get a guide, empty HTTP text is rejected by validation, whitespace cannot create orders.
- Voucher draft PACKAGE/CONFIRM TTL is now 10 minutes; expiration clears only the unconfirmed choice. Existing order/payment, voucher ownership and 24-hour simulator session capabilities are retained. Legacy account fixtures retain their separate 30-minute policy; account checkout is not enabled for new customers.
- Added paginated text history through existing owned history repository (`Riwayat 1`, `Riwayat 2`). Status now includes package and database price snapshot. Help reuses support-case audit/handoff; claims of payment never mark PAID.
- Catalog text explicitly marks multi-device MOCK/LIVE BLOCKED. Admin readiness mapping title is dynamic rather than saying six; null group IDs are shown as unverified rather than blank/zero.
- A regression exposed signed reminder payloads being lowercased by the new language parser. These opaque B_/N_ capabilities now preserve their exact case/bytes and still go through existing signature/ownership verification. Signature checks were not relaxed.

## Actual workflow and security boundaries

```mermaid
flowchart TD
    A[Halo or Menu] --> B[Paket: eight-package catalog]
    B --> C[Contextual choice or explicit package code]
    C --> D[Selected package summary]
    D -->|Beli: review only| D
    D -->|Konfirmasi| E[Idempotent order and DOKU MOCK intent]
    D -->|Batal or draft expiry| A
    E --> F[Operator signs MOCK notification]
    F --> G[Verify amount, reference, signature and state]
    G --> H[PAID in isolated MOCK database]
    H --> I[Coordinated inventory allocation]
    I -->|Verified empty stock| J[Ruijie MOCK fallback]
    I --> K[Encrypted voucher and owned delivery outbox]
    J --> K
    K --> L[MOCK_DELIVERED in simulator]
    L --> M[Owned history, status and admin projections]
```

No payment is accepted from a customer text or screenshot. No username/password selection, account renewal, silent voucher replacement or reset of old quota/expiry. The safe buy-again flow creates an independent voucher after another verified MOCK payment. Telemetry UNKNOWN/null remains UNKNOWN, not invented remaining quota. Existing session recovery, inventory ledger/locking, idempotency, encrypted secrets and admin authorization are unchanged.

The DEMO uses the existing MockTransport and services. The API.CO.ID real pilot router stays informational and disabled outside separately authorized sessions; this milestone does not connect MOCK voucher delivery to a real phone. The previous M8.9 permission is exhausted and cannot authorize continuous operation. Polling/webhook simultaneous real operation remains blocked until a shared ingress deduplication/operational policy is approved; no webhook is enabled here.

## Launcher and storage

Schema revision stays 0014. No new migration file or development/customer schema alteration was required. Existing data/key/private profiles are preserved. UAT creates separate uniquely named demo schemas and retains synthetic evidence.

The existing DEMO launcher lock was global and blocked isolated UAT while the owner's DEMO was running. Locks are now per private profile; the default profile deliberately keeps the old lock filename so an existing default instance remains protected. Different profiles use different hashed lock names; the same profile cannot start twice. A preliminary argument parser uses allow_abbrev=false so --demo cannot be mistaken for --demo-profile. Duplicate profile startup produces a safe error rather than a confusing traceback.

Start/stop commands and URLs remain in [the hands-on guide](BICONNECT_HANDS_ON_GUIDE.md). The existing live transport is never started by DEMO. Test-BiConnect-E2E.ps1 now runs the old regression selection plus --m9; its PostgreSQL selection passed 33 cases during implementation. Additional pure intent tests run in the full regression suite.

## End-to-end evidence

Focused PostgreSQL M9 execution passed 8 integration cases with no skipped tests: all eight complete journeys, natural intent/cancellation/TTL behavior, and 1/5/20/50 simulated customers. Each load group runs up to five concurrent fake-client journeys; 76 total orders/vouchers are isolated by capability. This is a correctness test, not a production throughput claim.

Actual FastAPI/Vite/PostgreSQL UAT passed eight order/payment/voucher/delivery journeys with the real launcher-owned MOCK worker and admin projection. Total simulation revenue was Rp594.000; real revenue stayed zero. It fetched voucher MOCK codes only through authorized no-store customer routes, without printing the code, and verified restart plus duplicate payment after restart did not change the eight-row counts.

Final runtime evidence retained privately: backend/.private/biconnect-demo-uat-9213d8c567294990bc6edd0a6bd4ce55/result.json. Example synthetic identifiers (internal UUIDs, not usable voucher codes):

- 140 GB: order `f174818b-5e4f-473c-a97c-23546b1b6805`, voucher `14c193f1-f5d6-4ba0-b78e-8d1d25b664ae`.
- 190 GB: order `db237285-201e-4ce3-a271-630241081aab`, voucher `5c32a6e3-66c2-4bfb-88df-16488706e32e`.

Observed synthetic conversation: Halo min → menu → Paket → 7 or 30HARI_140GB_2HP → selected 140GB/Rp150.000/2-device summary → Beli → summary → Konfirmasi → PENDING_PAYMENT → signed operator MOCK SUCCESS → one allocated MOCK voucher → MOCK_DELIVERED → Status/Riwayat. Code retrieval is an authorized customer operation, never printed in this document or admin tables.

## External and operational limits

- No new WhatsApp LIVE session or outbound is authorized by M9. Real full-order routing and continuous operation require new consent/operational approval, budgets, supervision and reconciliation policy; informational M8.9 success is historical evidence only.
- 140/190 GB actual Ruijie groups/auth profiles, live quota and device semantics remain vendor-unverified. No guessed IDs or network calls to provision/reset/unbind.
- Midtrans integration is retained. Actual Sandbox/production transactions require the real merchant entitlement/credentials and separately approved test/release; no manual customer-triggered PAID or real refund implemented.
- Admin remains authenticated, read-only by default; sensitive mock operational actions require additional local capability. Customer phone alone never authorizes risky account/network actions.
- No production mutation, deployment, DNS change, commit/push, system installation or credential replacement.

## Final verification — M9_FULL_CONVERSATION_READY, OFFLINE VERIFIED

| Final category | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Complete backend/PostgreSQL regression | 731 | 0 | 0 |
| Frontend/bridge unit tests | 54 | 0 | 0 |
| Browser cases, including combined actual-runtime UAT | 164 | 0 | 0 |
| Unique total | 949 | 0 | 0 |

Backend final log: backend/test-output/m9-final-backend.log, 786.692 seconds. Discovery found 731 distinct test IDs. M9-specific cases are a subset (two intent cases plus four integration cases on each SQLite/PostgreSQL); their 76-customer subjourneys are not counted as additional unittest cases. Provider93, repeated M7 selections, the PowerShell33 selection and standalone runtime assertions are not added again. Browser breakdown: admin66, simulator44, website48, combined runtime6. Unit breakdown: admin29, simulator7, website4, bridge14.

The first full acceptance execution intentionally remains recorded as FAIL: its loaded pre-fix backend found eight signed-reminder regressions and one standby startup readiness timeout; admin browser found three encoding-related label failures. The signed payload and encoding issues were corrected. No test assertion was removed or weakened. Standby's HTTP response was not available inside its original test polling window on that run; the exact scheduling cause was not established. Its unchanged seven-case suite and the unchanged startup test in the final full backend run passed. Encoding was restored to UTF-8 after an edit had used Windows-1252 defaults.

The final complete backend rerun passed all731, and rebuilt admin typecheck/lint/build/bundle plus all66 browser tests passed. All other27 checks from the original29-step matrix passed, including the existing actual runtime/bridge/launcher rehearsals. **backend/test-output/m9-final-verification.json** is a transparent composite PASS_OFFLINE_AFTER_CORRECTIONS referencing the final rerun logs; original m8-20261030T171534Z/summary.json and its failures are retained, not relabeled as a clean single run.

No new Python lint/typechecker configuration exists; Python syntax/AST was checked, not misrepresented as typechecking. Existing frontend typechecks/lint/build/bundle checks and public check:catalog passed. Private-config secret-value scans on changed source/guide found zero matches; fixture voucher codes were never printed. Existing deprecation warnings remain, and no dependency/security architecture rewrite was attempted.

### Real-channel read-only readiness

At **31 October 2026 00:45:43 WIB**, fresh official GET phone-numbers/webhooks/inbound checks returned200, matched the configured sender and connected state, and validated complete scoped inbound pagination (12 historical messages). Webhook remained Disabled. Root sender mode remained MOCK, polling OFF, no new live permission was issued, and M9 actual outbound=0. Previous worker state remains STOPPED/BUDGET_EXHAUSTED, lifetime attempts5, ambiguous queue0. Evidence: backend/.private/m9-readonly-preflight.json. This is readiness for a separately authorized session, not LIVE operation or a new REAL_MESSAGE_PASS.

### Default DEMO maintenance and operator access

The owner's old default DEMO instance did not respond to its verified stop-file despite matching PID/path. It was not claimed to stop gracefully: recovery terminated only the verified old Python chain and its two owned Vite children, then restarted the same private profile. Exact cause of the old instance's nonresponse was not proven. PostgreSQL, keys, audit and data were not reset.

The fresh M9 default instance was then stopped through the normal script: all three ports closed, and it logged BICONNECT_DEMO STOPPED. It was started again with the same profile for hands-on use, without interactive credential replacement. Logs retained in backend/.private/biconnect-demo/m9-start.* and m9-ready.*. Backend8012, simulator5186 and admin5184 returned200; authenticated MOCK readiness200 and unauthenticated admin401. The simulator/dashboard were left running in DEMO only; no API.CO.ID LIVE worker was left running.

Open http://127.0.0.1:5186 and http://127.0.0.1:5184 using the same operator/admin credentials. Do not start a duplicate instance. Restart with the existing Stop/Start PowerShell scripts when desired. The full guide includes all eight menu choices and the existing transaction lifecycle.

### Files changed

- backend/app/domain/conversation_intents.py (new)
- backend/app/services/voucher_purchase.py and backend/app/services/bot.py
- backend/app/core/demo_runtime.py and backend/scripts/run_bot_local.py
- backend/scripts/verify_demo_runtime.py and backend/scripts/run_customer_purchase_e2e.py
- backend/tests/test_m9_conversation.py (new) and backend/tests/test_demo_runtime.py
- admin-dashboard/src/App.tsx
- Test-BiConnect-E2E.ps1
- docs/BICONNECT_HANDS_ON_GUIDE.md and this M9 report
- Existing completion/development/pilot documents receive links/status notes; their history remains intact.

No local blocker remains for the eight-package DEMO journey. Continuous real WhatsApp, real commerce routing, real merchant payments, actual Ruijie activation/telemetry, manual production fulfillment/refunds and public deployment remain separately gated and are not represented as completed production capabilities.
