# Meta pilot actual test report

Date28 October2026. **Real pilot NOT ATTEMPTED.** No real token/Graph request, public tunnel, account verification/subscription or WhatsApp delivery evidence exists from this execution.

## Current external prerequisites

Primary local Settings audit: provider modeMOCK, PILOT_ENABLEDfalse, eligibilityUNVERIFIED, senderUNVERIFIED. AppID/AppSecret/WABAID/PhoneID/AccessToken/VerifyToken/GraphVersion/pilot database/encryption+identity keys/approval+consent references absent; recipient count0. Owner name Sandi Morea is USER_REPORTED only; actual Meta account registration/independent eligibility not verified.

ngrok3.39.11 is installed and its help/version inspected with no tunnel/start/authentication. HTTP ingress URL/path prepared: loopback8020 + `/bot/meta/webhook`. **Actual public HTTPS callback: UNCONFIGURED.** No hostname, sender ID, recipient, approval or credential invented.

## Actual offline evidence

Final focused security retest **35passed/0failed/0skipped**, both SQLite and isolated PostgreSQL (`backend/meta-pilot-final-security.log`,15.391s), including strict fake/test versus real/development transport separation. Main Alembic remains0014; separate pilot contextp0001 migration tested only in owned schema/database. No operational or lasting pilot database migration executed.

Coverage: raw HMAC, invalid/forged signature, sender/WABA/phone mismatch, default-deny/no socket, duplicate and conflicting event, interactive reply, unsupported type fallback, status ordering, persistent outbox/restart, timeout/network/auth errors,429cooldown, explicit opt-out/no auto-reconsent, reply window/TTL, bounded shared budget/concurrent claim, ingress rollback and lost send-result persistence. No mock order/payment/voucher created by pilot flow. Real template sender deliberately blocked.

Complete existing acceptance **23/23PASS_OFFLINE**. Actual report: `backend/test-output/m8-20261028T063355Z/summary.json`, progress `backend/meta-pilot-full-acceptance.log`. Backend **594passed/0fail/0errors/0skipped**(468.074s); admin28unit/63browser, simulator7unit/44browser, public4unit/48browser; totals39unit/155browser plus4actual-runtime customer/admin browser tests. Typecheck/lint/build/bundle for all3frontends and catalogue checkPASS. Focused repeated SQLite/M7 and PostgreSQL/M7 each21passed (subsets, not additional unique tests).

Final isolated pilot-only deltas after the full runner started were independently covered by the35-test security retest and explicit CLI rehearsal; no unrelated full rerun. CLI `--migrate/--check/--report` passed against a new randomly named test database; unsafe main target denied before migration, masked report labelled OFFLINE_FIXTURE, database cleaned up. Log `backend/meta-pilot-cli-rehearsal.log`.

Actual **loopback HTTP** smoke passed: webhook-only FastAPI -> encrypted durable inbox -> worker -> MockTransport Graph -> signed **fake** delivered receipt; non-webhook paths404 and owned server/schema cleaned up. Log `backend/meta-pilot-http-smoke.log`. This is not HTTPS, actual Meta acceptance or actual WhatsApp delivery. No offline success is a Meta-delivery result. Main0014/readiness remains compatible; private `.env.meta-pilot.local` still absent.

Final source review18files:0confirmed credential findings; one existing explicit placeholder DSN in `.env.example` classified (does not match configured password, value not printed). Python syntax and local documentation linksPASS. Main public schema still0014 with0pilot tables; no owned CLI test database remains. No dependency or frontend source changed. Existing non-fatal Starlette/httpx deprecation warning remains.

## Real pilot evidence fields

| Evidence | Actual |
| --- | --- |
| Eligible registered business/account approval | NOT_VERIFIED |
| HTTPS verification/subscription | NOT_CONFIGURED |
| Authorized inbound from operator-controlled recipient | NOT_OBSERVED |
| Verified real Meta webhook | NOT_OBSERVED |
| Real Graph API acceptance/reference | NONE |
| Signed real delivered/read status | NONE |
| Recipient confirmation in WhatsApp app | NONE |
| Duplicate suppression on actual provider | NOT_VERIFIED; offline tests only |
| Financial/provisioning side effects | NONE |

## Capability status

| Capability | Current status |
| --- | --- |
| OFFLINE_INTEGRATION_READY | PASS_OFFLINE;35focused +594full regression; fake HTTP/CLI rehearsalsPASS |
| HTTPS_WEBHOOK_READY | BLOCKED/UNCONFIGURED |
| META_TEST_MESSAGE_PASS | NOT_RUN/BLOCKED |
| META_BUSINESS_NUMBER_READY | BLOCKED/NOT_VERIFIED |
| LIVE_CUSTOMER_MESSAGING_READY | BLOCKED; test-number-only bounded code |
| LIVE_PAYMENTS_READY | BLOCKED; no production commerce |
| LIVE_RUIJIE_READY | BLOCKED; unchanged |
| PRODUCTION_READY | NO_GO |

## Required operator actions

Use [single setup guide](META_WHATSAPP_OPERATOR_SETUP.md). Truthfully verify business/Meta eligibility; configure the actual approved app/test sender and one consenting recipient privately; provision isolated pilot DB/role and migration; obtain actual HTTPS callback and messages subscription; enable bounded TTL/attempts explicitly. Then initiate Halo and retain both accepted-provider and actual-recipient-delivery proof. Stop/revert after test. No secrets or full recipient identity in chat. Never call fake data a real voucher/payment or treat technical connectivity as policy eligibility.
