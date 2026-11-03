# M4 - Voucher-only customer purchase (OFFLINE / MOCK)

The final business decision supersedes the historical account-mode draft below. M4 continues the existing implementation rather than rebuilding it.

## Current customer flow

WhatsApp simulator -> choose package -> confirmation -> backend order with catalogue price snapshot -> signed DOKU mock SUCCESS -> existing inventory allocation -> Ruijie mock fallback only when safe inventory checks confirm no allocatable stock -> simulated voucher-code delivery.

The customer never chooses a username/password. Account renewal is excluded. Existing technical UUID account bridges support voucher ownership/session recovery; they are not customer account purchases and remain for compatibility. Historical rows, migrations and recovery behavior are retained.

## Retained and corrected

- Reuse voucher_purchase.py, persistent idempotency, encrypted inventory, package locking, ledger, payment verification, provisioning jobs and delivery outbox.
- Retain mock CANCELLED mapping, protected read-only admin fulfillment metadata and failure visibility. Midtrans remains unchanged.
- Retarget the M4 terminal runner and current E2E tests to voucher sessions. Preserve earlier account tests in test_customer_purchase_legacy.py as historical regression fixtures.
- Disable legacy session creation and mutating account routes by default (410). The explicit legacy test flag works only with environment=test; it cannot enable development/production account purchasing. Authenticated historical snapshots remain readable.
- Record final notification failures as DELIVERY_FAILED on VoucherPurchase. Retry reuses the same allocation and outbox instead of creating a second voucher.
- No catalogue price changes, new migration or operational database mutation. Existing Alembic head remains 0013; test migrations run only in owned isolated schemas.

## Run locally

From the workspace root, run a credential-free temporary-database rehearsal:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --sqlite
```

Use `--all` for all voucher scenarios; omit `--sqlite` to use configured development PostgreSQL with isolated test schemas. The runner rejects production mode and never prints its connection string. It does not create an operational customer purchase or send WhatsApp.

The browser simulator uses its existing local launcher described in [VOUCHER_PURCHASE.md](VOUCHER_PURCHASE.md). It already opens /bot/voucher-sessions and never prompts for account credentials.

## Verification scope

Current tests cover signed payment, stock-first allocation, empty-stock fallback, concurrent duplicate callbacks/process requests, invalid signature/amount/reference, terminal payment statuses, provisioning failure and retry, credential-delivery failure, final-notification failure, legacy route isolation, catalogue consistency and secret-free status/admin projections. Order remains PAID after verified mock payment; VoucherPurchase.stage=MOCK_DELIVERED reports completed simulated fulfillment. Mock payments never count as real revenue.

Voucher codes are encrypted at rest and passed privately to the mock recipient. The existing authenticated ownership-protected mock-code endpoint has no-store semantics. Codes never appear in admin projections, chat history or test logs. No live Ruijie, production payment, real WhatsApp, deployment, commit or push is performed.

Latest test evidence is recorded below after execution. The older draft and its test counts are historical only.

## Latest voucher-only verification

- Full backend regression: **467 passed, 0 failed, 0 skipped**, 320.711 seconds. PostgreSQL tests use owned isolated schemas; SQLite tests use temporary databases. Includes Midtrans, DOKU, Ruijie mock, inventory/recovery and authorization regressions.
- Focused PostgreSQL voucher E2E: **11 passed**, including four concurrent callbacks and four concurrent process requests producing one allocation/job/delivery.
- Credential-free SQLite terminal rehearsal: **1 passed**.
- Admin: **26 unit / 57 browser passed**. Typecheck, lint, production build and bundle audit passed.
- WhatsApp simulator: **3 unit / 22 browser passed** (desktop/mobile, local FastAPI and isolated PostgreSQL). Typecheck, lint, production build and bundle audit passed.
- Initial browser run had two fixture failures: a forged legacy session fetched a nonexistent backend snapshot. The fixture now mocks that snapshot as LEGACY; both viewport tests pass. No customer flow was reopened.
- Pattern scan: 19 M4 source/config files checked for common credential/private-key/password-bearing-URL patterns. The only match was the existing commented DEV_USER/DEV_PASSWORD placeholder in .env.example, not a credential. Both frontend bundle audits pass. Local secret files were not printed or copied.
- No new migration, production connection, real payment, real voucher, real WhatsApp, operational data mutation, deployment, commit or push.

## Superseded account-mode draft (historical only)

The following content records work before the voucher-only correction. Its account/renewal instructions are NOT supported customer instructions. Legacy behavior is now isolated behind test-only guards.

<details>
<summary>Historical M4 draft; superseded by the current voucher-only contract</summary>

# M4 - End-to-End Customer Purchase Integration (MOCK)

M4 proves a customer purchase using existing HTTP APIs/services and isolated persistence. It does not activate payment, WhatsApp or Wi-Fi providers. Ruijie M3A/M3B restrictions and vendor-evidence status are unchanged. Final test evidence is appended after verification below.

## Audit and reuse matrix

| Component | Existing implementation | Missing integration / defect | Required change |
| --- | --- | --- | --- |
| FastAPI/orders | Authenticated orders, backend snapshots, persistent scoped idempotency and DB constraints | No new order service needed | Reuse create_order, no enum/URL replacement |
| Catalogue | PACKAGES already has eight entries; migration 0009 seeds DB mirror, 0010 labels; public JSON mirror | Account prompt still said 1-6 | Dynamic count; validate all three sources in isolated tests |
| Bot account journey | /bot/sessions, username repository checks, ownership verification, persistent BotMessage/BotOrder/BotOutbox, PostgreSQL serialization | Confirm replay used current mutable draft after a crash; no draft timeout; account could change; unfinished order confusing | Encrypted checkout context, 30-minute draft inactivity expiry, persistent-account guard, Beli Paket alias |
| Bot voucher journey | Default browser uses /bot/voucher-sessions, inventory allocator/ledger/fallback and voucher ownership | Not the username flow requested for this M4 scenario | Preserve it; username scenario uses existing account API through the new terminal rehearsal |
| Midtrans | Sandbox adapter, signed webhook/status verification and regression tests | Not needed as a new fake provider | Unchanged; no network or production payment |
| DOKU | Stable mock intent/reference, signed notifications, atomic payment/event/job updates and terminal-status checks | Mock cancellation not represented in API/service | Add CANCELLED to mock-only contracts/mappings, using existing OrderStatus.CANCELLED |
| Ruijie mock provisioning | Paid-order guard, profile validation, six-character secure password, encrypted storage, one voucher/job/order and mock recipient | Account-flow failure stage not always clear at final message delivery | Reuse adapters; mark failed outbox delivery without duplicating credentials |
| Renewal | Persistent account, ownership proof, FIFO queue, explicit mock exhaustion event and immutable original voucher snapshot | active=false committed before checking references; delivered stage set before message success | Remove premature active write; RENEWAL_FAILED for missing references; complete delivery stage only after outbox success |
| Admin | Server-authenticated read-only order/payment/voucher/job/delivery views; simulation excluded from real revenue | Account worker/renewal stage not included in order detail | Add optional typed fulfillment metadata and small read-only UI section |
| Tests / migrations | SQLite/PostgreSQL isolated fixtures, mock adapters, browser runner and Alembic head 0013 | No named M4 terminal purchase scenario tying all assertions together | Add E2E suite/CLI; no new migration or broker |

This is an explicit account-mode compatibility slice, not a reversal of Milestone 12 voucher inventory. The browser simulator still opens voucher sessions and never asks for a username there. The existing deprecated account-session API is retained for the requested M4 username/renewal scenario. No second account service/provider architecture is created. The terminal runner below is the supported M4 reproduction path; there is no new account-mode browser UI.

## Catalogue authority and operational-data boundary

| Code | Quota | Validity | Price IDR | Devices |
| --- | --- | --- | --- | --- |
| 8JAM_2GB | 2 GB | 8 hours | 6000 | 1 |
| 1HARI_5GB | 5 GB | 1 day | 11000 | 1 |
| 3HARI_12GB | 12 GB | 3 days | 22000 | 1 |
| 7HARI_25GB | 25 GB | 7 days | 40000 | 1 |
| 14HARI_50GB | 50 GB | 14 days | 65000 | 1 |
| 30HARI_80GB | 80 GB | 30 days | 100000 | 1 |
| 30HARI_140GB_2HP | 140 GB shared | 30 days | 150000 | 2 |
| 30HARI_190GB_3HP | 190 GB shared | 30 days | 200000 | 3 |

All profiles remain 5 Mbps. Two multi-device entries remain mock_only with unverified/null cloud IDs; M4 does not invent IDs or enable real sales/provisioning.

Order pricing/snapshots come from app/domain/packages.py, not a client amount or the public website JSON. /bot/packages and admin reuse backend PACKAGES. The internet_package_catalog table and public-web/src/features/packages/catalog.json are existing mirrors, not additional payment-price authorities. Tests compare all eight prices across backend/bot/isolated DB/public JSON. M4 adds no duplicated price configuration or operational catalogue changes.

Operational DB contents were not queried or updated. Isolated migration fixtures contain eight packages; that is not a claim about operational database state. If a future business price changes, review backend authority, regenerate/validate mirrors in tests, assess immutable existing order snapshots and separately authorize the operational migration. No such update is needed now.

## Executable purchase workflow

The terminal scenario uses TestClient to invoke real FastAPI routes with test settings and a migrated owned schema/temporary database. No production credentials are used.

1. POST /bot/sessions creates a synthetic account-mode conversation with a private conversation capability.
2. Messages MENU -> Beli Paket -> 14HARI_50GB -> budi123 invoke the existing state machine and mock account/credential repositories. Invalid/taken usernames do not silently create another account; existing account renewal requires ownership proof.
3. konfirmasi uses the encrypted accepted message context and stable order idempotency key. Order snapshot is 65000 IDR, 51200 MB, 20160 minutes. DOKU mock creates one stable intent/reference. Repeated messages cannot create another order.
4. The E2E scenario signs a mock notification and POSTs /doku/mock/notifications. The backend verifies mock authentication and reference/order/amount/status, then atomically records Payment.SUCCESS, paid_at, Order.PAID, DokuMockEvent and one MockProvisioningRequest.
5. POST /bot/sessions/{id}/process rechecks payment eligibility and profile, calls MockVoucherProvisioner once on the successful path and persists encrypted credentials plus one delivery row. It never imports a live Wi-Fi transport.
6. Existing MockCredentialRecipient and BotOutbox deliver only simulation receipts. Passwords are not placed in chat or admin responses. The account remains budi123; retries reuse the voucher/job/outbox records.
7. Status is read from backend; the final account fulfillment stage is MOCK_DELIVERED. Admin detail labels the operation MOCK and shows whether manual attention is needed.

The synthetic customer identifier used internally by the old simulator is not a real WhatsApp number and is never used as account ownership evidence. All outbound adapters remain mock; no real recipient or charge is generated.

## Compatible state mapping

| Concept | Existing persisted representation |
| --- | --- |
| CREATED / waiting payment | Order.PENDING_PAYMENT, Payment.PENDING; BotOrder ORDER_CREATED/PENDING_PAYMENT |
| PAID_VERIFIED | Order.PAID, Payment.SUCCESS, paid_at and authenticated DokuMockEvent.SUCCESS; job MOCK_QUEUED |
| PROVISIONING_PENDING | Job MOCK_QUEUED, worker stage PROVISIONING |
| PROVISIONING_FAILED | Worker stage PROVISIONING_FAILED; payment stays verified; no completed voucher |
| ACTIVATED (simulation only) | Mock voucher exists, job MOCK_COMPLETED, account.active=true; stage MOCK_VOUCHER_READY |
| DELIVERY_PENDING | Existing credential delivery/outbox is pending; renewal stage DELIVERY_PENDING |
| Delivery failed | Stage DELIVERY_FAILED, attention required; same delivery/outbox is retried |
| COMPLETED (simulation only) | BotOrder MOCK_DELIVERED and mock delivery receipts; no real Wi-Fi activation claim |
| Renewal waiting / failed | BotRenewal WAITING_MOCK; stage RENEWAL_QUEUED or RENEWAL_FAILED |
| CANCELLED / EXPIRED / FAILED | Existing Order enum and corresponding mock payment terminal status/event |

Order.status intentionally remains PAID after simulated fulfillment, preserving existing API/tests. Do not reinterpret PAID alone as completed. Completion is the worker/delivery stage, not a new order enum. A direct payment webhook updates the payment/order/job; the bot's last worker stage can remain stale until processing, so order/payment verification is authoritative. This is not a full event-sourced lifecycle ledger.

Admin order detail adds optional fulfillment={mode,flow,stage,requires_attention,provisioning_status,delivery_status,renewal_status}. Existing responses without it remain compatible. Account and voucher flows are distinct; DATABASE provenance indicates storage, while mode MOCK identifies simulation. Provisioning/delivery/renewal failures show attention without a manual PAID action. No password, ciphertext or ownership key is included.

## Failure, retry and cancellation rules

- A duplicate message replays its encrypted reply or resumes the ORIGINAL encrypted checkout context after an interrupted confirmation. Payload conflict returns 409. This fixes post-order-commit/pre-binding crash recovery without replacing message/order idempotency.
- An unfinished account order must be handled before another package is selected. In the same account conversation, another username cannot replace the persistent account. New conversations still require ownership proof for an existing account; sender identity is not ownership.
- An unconfirmed ACCOUNT draft expires after 30 minutes without customer messages. This resets only draft choices, not payments, orders, vouchers or package validity. Duplicate accepted message IDs remain idempotent. This is a conversation policy, not an inferred Ruijie expiration.
- batal cancels choices before confirmation. Once an order exists, chat cancellation does not mutate payment/order; a trusted operator mock terminal notification may record CANCELLED. No public client can mark payment PAID.
- Bad signature, wrong amount/reference/order and unverified payment cannot queue provisioning. Terminal FAILED/EXPIRED/CANCELLED rejects a later SUCCESS. Accepted terminal events are durable; rejected notification authentication has an HTTP rejection receipt, not a newly implemented durable ledger of every hostile attempt.
- Mock provisioning failure preserves verified payment and sets actionable stage. Retry is explicit and bounded by the caller; no new background retry loop/broker exists. Provisioning job attempts currently count successful completion, not a complete history of every failed adapter invocation.
- Failed credential or final-message delivery uses the same rows. A final-message failure is not MOCK_DELIVERED. Secret values remain encrypted at rest and absent from chat/admin metadata.
- Payment callback success followed by worker failure is recoverable via the same order. Callback duplicates do not regress a completed fulfillment stage or create another job.

## Renewal behavior and limits

Renewal is the existing persistent-account path, separate from voucher inventory purchases. A verified owner purchases another package as a new immutable order; processing creates one WAITING_MOCK renewal. Active or UNKNOWN old entitlement does not automatically activate the new package. No date/quota inference or automatic timer is introduced.

Only the protected simulator endpoint /mock-exhaustion accepts explicit simulation_exhausted=true and a stable event ID as MOCK exhaustion evidence. It is not proof from Ruijie. The existing FIFO queue selects one renewal and reuses the original account/voucher; original password, quota/duration/package snapshot remain intact. New package details remain on the new order/renewal association. This proves logical simulated sequencing, not real router quota accounting.

Missing voucher/job/payment references leave the old account active and renewal waiting, with RENEWAL_FAILED visible to admin. A delivery failure after logical mock activation leaves DELIVERY_FAILED; replay resumes the same notification without another voucher or username. Duplicate exhaustion evidence cannot advance another queued package. Actual entitlement observation, verified expiration and vendor activation remain unavailable/blocked for production.

## Reproduce safely from workspace root

No credentials or local database required for the single SQLite scenario:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --sqlite
```

All M4 cases against development PostgreSQL using owned migrated test schemas:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --all
```

The PostgreSQL command requires the existing non-production psycopg configuration and schema-creation permission. It does not run migrations on the operational/public schema, seed operational accounts, send WhatsApp or print secret values. --sqlite --all runs all scenarios in temporary SQLite. The default command without --all runs only the named purchase scenario. Output is a test/rehearsal summary, not credentials or a real payment receipt.

Existing browser simulator remains voucher-first. Its regression runner is npm test inside whatsapp-bot, using backend/scripts/run_bot_e2e.py and an isolated PostgreSQL schema. Existing local admin startup is documented in ADMIN_DASHBOARD.md; the new fulfillment detail is read-only. M4 does not start a persistent operational backend or expose a dashboard to the internet.

## Files and compatibility

Created: backend/tests/test_customer_purchase.py, backend/scripts/run_customer_purchase_e2e.py and this document.

Updated backend: app/services/bot.py, app/api/bot.py, app/api/doku.py, app/services/doku.py, app/services/voucher_purchase.py (mock cancellation mapping only), app/services/admin.py and app/domain/admin_contracts.py.

Updated admin frontend: src/App.tsx, src/lib/types.ts, src/lib/contracts.ts, unit/contracts.test.ts and tests/admin.spec.ts.

Existing DEVELOPMENT, WHATSAPP_SIMULATOR, ADMIN_DASHBOARD and DOKU_SANDBOX documents receive additive notes. Public website and WhatsApp UI/protocol source are unchanged. Midtrans, Ruijie production transport/security gate and M3A-M3B documentation are unchanged. No migration or new infrastructure is needed; existing Alembic head remains 0013 in tests.

## Remaining requirements and next step

Offline vertical slice has no external dependency: synthetic payment, provisioning and delivery are executable in isolated tests. Production remains unapproved: actual customer/ownership enrollment, real Meta delivery/consent, provider activation and webhook operational controls, business decision on account-versus-voucher sales, verified Ruijie entitlement/exhaustion/renewal semantics, safe delivery/key lifecycle and deployment readiness all require separate review. No user/customer operation is authorized merely by M4 passing.

Recommended next task: operator acceptance of the MOCK purchase/renewal policy using the supplied terminal rehearsal and existing voucher UI, explicitly deciding which sales flow should be exposed before any new customer-facing account UI or provider activation. No additional Ruijie security milestone or automatic LIVE rollout is implied.

</details>


## M4 continuation into M5-M6 (2026-10-28)

Voucher-only behavior, historical storage bridges and 410 legacy isolation remain. New history/redelivery/admin operations and fake WhatsApp contracts reuse this service. The named runner keeps --sqlite compatibility; --all now includes M4-M6 acceptance. A concurrency defect in mock DOKU replay after SQLite unique-key races is corrected by rereading the committed event: identical payload succeeds, conflicting payload stays denied. No Midtrans changes. Latest complete evidence supersedes earlier counts in [consolidated report](M4_M5_M6_FINAL_ENGINEERING_REPORT.md); production remains blocked.
