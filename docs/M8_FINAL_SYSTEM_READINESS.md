# M8 - Final system readiness

28 October 2026. **Local isolated MOCK acceptance PASS; operational instance PARTIAL; staging not deployed; production NO-GO.**

## 1. Executive summary

Existing M4-M7 voucher-only flow retained. A single command now checks prerequisites, executes backend/frontend regressions and rehearses real local FastAPI/PostgreSQL plus both frontends with fake providers. Existing operator processes and data were preserved. Root development schema still requires an operator-approved 0013 -> 0014 upgrade and controlled restart; health200 alone does not establish feature readiness.

## 2. Exact change manifest

Created:

- `backend/app/core/local_runtime.py`: safe local DB/config/port/schema preflight.
- `backend/app/api/runtime.py`: protected MOCK readiness endpoint.
- `backend/tests/test_m8.py`: runtime/migration/scheduler failure tests.
- `backend/scripts/run_full_acceptance.py`: one-command acceptance/report.
- `backend/scripts/verify_local_runtime.py`: isolated actual-server/browser harness.
- `whatsapp-bot/playwright.m8.config.ts`, `whatsapp-bot/uat/full-system.spec.ts`: desktop/mobile real-runtime UAT.
- `deploy/staging.env.example`: private MOCK staging placeholders.
- `deploy/meta_template_drafts.json`: review-only template definitions, not submission payload.
- `docs/M8_PROVIDER_INTEGRATION_MATRIX.md`, `docs/M8_STAGING_AND_GO_LIVE_RUNBOOK.md`, `docs/M8_OPEN_BLOCKERS.md`, `docs/M8_FULL_UAT_REPORT.md`, `docs/M8_FINAL_SYSTEM_READINESS.md`.

Modified:

- `backend/app/main.py`: mount readiness router.
- `backend/scripts/run_bot_local.py`: check before startup, no implicit migration, owned process cleanup.
- `backend/app/services/notifications.py`: isolate bad telemetry and ambiguous send failures; template-independent plain admin alert.
- `admin-dashboard/vite.config.ts`: loopback-only test backend override.
- `whatsapp-bot/src/App.tsx`: require backend MOCK readiness before entering simulator.
- `whatsapp-bot/tests/simulator.spec.ts`: readiness failure browser coverage.
- `.gitignore`: ignore acceptance output.
- `docs/DEVELOPMENT.md`: current run instructions and evidence links.

## 3. Bugs corrected

Launcher previously could migrate before discovering occupied ports and start frontend before backend readiness. It now refuses safely, validates config/schema, starts backend first and checks authenticated readiness. Frontend now shows actionable readiness failure rather than presenting a usable simulator against an incompatible schema. One malformed telemetry record no longer aborts all healthy reminders. Unexpected provider send errors persist FAILED/AMBIGUOUS_PROVIDER_OUTCOME without automatic resend. Missing customer template no longer blocks plain admin alerts. An additional UAT locator was corrected; this was a test issue, not a device status defect.

## 4-5. Customer and admin UAT

See [full scenario/evidence report](M8_FULL_UAT_REPORT.md). Actual customer purchase reaches PAID -> simulated voucher delivery -> UNUSED -> explicit MOCK activation -> H-1 NOT_NOW without creating another order. Admin sees the same database order, notification queue and audit. Regular admin fixtures remain clearly separate from actual-runtime proof. Inventory locking, ledger, duplicate events and failure/retry regressions remain intact.

## 6-8. Provider readiness

WhatsApp: simulator/fake signed webhook/templates PASS offline. Meta WABA/phone permissions, token loader, real inbound/outbound, template category/approval and delivery evidence remain pending. No real send.

Ruijie: existing read-only authorization controls and fake transport regressions retained; LIVE socket remains blocked. Vendor entitlement, token lifetime/refresh/quota, scope, activation/usage units and timestamps remain unresolved. No token acquisition or provisioning.

Payment: Midtrans and DOKU mock regressions retained. Sandbox implementations available but local credentials/product entitlement absent; no real Sandbox verification. Production/refund/chargeback readiness not established. Exact environment names and provider questions are in [provider matrix](M8_PROVIDER_INTEGRATION_MATRIX.md).

## 9. Database readiness

Head0014 verified with migrations and downgrade/upgrade in isolated SQLite/PostgreSQL tests, not `create_all`. No new migration introduced. Main development database observed0013; do not auto-upgrade or treat it as fully ready. Operator backup/review/approval and controlled restart are described in [runbook](M8_STAGING_AND_GO_LIVE_RUNBOOK.md). No operational or production migration executed.

## 10. Security review

Readiness requires existing operator authentication. Secrets stay server-side; no raw voucher credential in new DTO or screenshot. Test credentials are ephemeral and fake; UAT traces are off. Dynamic loopback ports avoid takeover. Unknown data stays unknown, no network-client/voucher association is inferred. Unsafe/LIVE configuration is rejected. Existing gate/RBAC/DB coordinator tests remain in full regression. Offline advisory scan is not fresh CVE evidence. No production readiness claim follows from passing fake-provider tests.

## 11. Actual validation

Full report `backend/test-output/m8-20261028T014537Z/summary.json`: backend555, frontend unit35, browser139 plus actual-runtime2 passed; no failures/skips in full backend. All three frontend typecheck/lint/build/bundle and catalogue check passed. Focused final M8 retest12 passed. Additional runtime extension passed2 desktop/mobile tests in20.5s, recorded separately in `backend/m8-runtime-final.log`. See detailed report for repeated subsets and limits.

## 12-13. Local commands and provider configuration

PowerShell from workspace root:

```powershell
Set-Location C:\Users\CYBORG\BiConnect\backend
.venv\Scripts\python.exe scripts\run_full_acceptance.py
```

This uses isolated test schemas and dynamic runtime ports; it does not fix/restart the existing operator instance. After operator-approved schema/config readiness, `.venv\Scripts\python.exe scripts\run_bot_local.py --check` checks without prompting/writing/migrating; normal `--with-admin` starts localhost8000/5174/5176 only when free. See runbook for exact manual sequence. Never paste keys into chat. Use [provider matrix](M8_PROVIDER_INTEGRATION_MATRIX.md) and `deploy/staging.env.example`; no production credentials are supplied.

## 14. Go/no-go matrix

| Area | Status | Boundary |
| --- | --- | --- |
| DEVELOPMENT_READINESS | PASS isolated / PARTIAL operator instance | Main schema0013 and occupied services |
| LOCAL_UAT_READINESS | PASS isolated MOCK | Actual local backend and browsers |
| DATABASE_READINESS | PASS isolated / BLOCKED rollout | Approved operational migration pending |
| CUSTOMER_FEATURE_READINESS | PASS MOCK | Voucher-only, no real provider proof |
| ADMIN_FEATURE_READINESS | PASS MOCK | Read-only/masked projections |
| NOTIFICATION_READINESS | PASS offline / PARTIAL real | Durable/retry tests; real approval pending |
| META_LIVE_READINESS | BLOCKED | Credentials, permissions, templates, evidence |
| RUIJIE_LIVE_READINESS | BLOCKED | Vendor contract and authorization |
| PAYMENT_PRODUCTION_READINESS | BLOCKED | Merchant/product/financial approval |
| STAGING_READINESS | PREPARED / NOT VERIFIED | No deployed infra or restore rehearsal |
| PRODUCTION_READINESS | NO-GO | External and operational prerequisites |

## 15-16. Blockers and smallest next actions

See [owner/action/capability blockers](M8_OPEN_BLOCKERS.md). Operator first reviews local report and backs up/authorizes development schema upgrade/restart; then supplies approved Sandbox configuration through local secret custody; completes Meta template/permission review and Ruijie contract clarifications; prepares private staging with restore rehearsal, current dependency scan and explicit rollout approval. No additional speculative security milestone is required. Do not enable LIVE automatically. No deployment, commit, push, real payment or WhatsApp send occurred.
