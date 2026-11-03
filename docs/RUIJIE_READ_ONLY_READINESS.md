# Ruijie Read-Only Transport Readiness (M3A)

> CURRENT VENDOR EVIDENCE CORRECTION: APPID and SECRET KEY are reported received under CS261024-0020 (2026-10-24), CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED. Reported vendor wording: "50 concurrent requests per second", 5,000/day and a 24-hour restriction on reaching the daily limit. These are VENDOR_STATED via USER_REPORTED_EVIDENCE, not live measurements. CS261024-0021 provides only the reported EG310-family/manual statement. Specific scope, role, token contract and October 26 voucher/kick/unbind answers remain pending. Earlier absence-of-information notes are historical, not current issuance status. See [current evidence and plan](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#14-vendor-evidence-reconciliation-and-next-technical-handoff-current). LIVE remains BLOCKED.


Status: implemented for offline validation. LIVE is inactive, with no permit issuer or activation endpoint. No live credential validation, provisioning, migrations, operational data changes or deployment occurred.

## Contract evidence

Evidence: saved vendor manual `Ruijie Cloud Document Center.html`, API manual V2.0.3. The public documentation shell is https://cloud.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c . Documented capability does not establish merchant permission or successful live execution.

| Capability | Manual / method / path | Pagination and fields | Status |
| --- | --- | --- | --- |
| Authentication | 2.1.1 POST `/service/api/oauth20/client/access_token` | Query token marker; JSON appid/secret; accessToken | Separate token-only channel |
| Tenant identity | 2.1.3 GET `/service/api/org/account/info` | access_token; defaultTenant | Prepared; tenant semantics need confirmation |
| Network identity | 2.2.1 GET `/service/api/group/single/tree` | depth=BUILDING; recursive groups | Prepared |
| AP/Switch/Gateway | 2.6.1.1 GET `/service/api/maint/devices` | group_id, common_type, page=offset, per_page; deviceList/totalCount | Prepared |
| Current clients | 3.0 GET `/service/api/open/v1/dev/user/current-user` | group_id/page_index arrays of strings, page_size; list/totalCount | Prepared; association unverified |
| Voucher metadata | 2.3.3 GET `/service/api/open/auth/voucher/getList/{groupId}` | start offset/pageSize; voucherData.code/count/list | Prepared safe projection |
| User groups | 2.7.1 GET `/service/api/intl/usergroup/list/{groupId}` | pageIndex described as offset/pageSize | Allowlisted; no unit assumptions |
| Account metadata | 2.4.3 GET `/service/api/open/auth/account/getList/{groupId}` | start described as Start page; response example includes password | BLOCKED; pagination, credential exposure and scope unresolved |
| Client history | 2.5.1 POST `/logbizagent/logbiz/api/sta/sta_users` | Different POST contract | BLOCKED by GET-only data channel |

All data operations require access_token. Create/update/delete, reset (2.4.5), kick, unbind, provisioning and device configuration are excluded. No internal endpoints are used. GET token refresh with credentials in URL is not implemented here. Token acquisition POST requires separate explicit permission and cannot pass through the data channel.

## Architecture and security

The original mock-only client, token manager, payments and voucher simulators remain intact. RuijieReadOnlyHttpClient composes AuthenticationHttpTransport, ReadOnlyHttpTransport, endpoint policy and typed network readers. Only httpx.MockTransport may be injected. Its source always remains MOCK, even when exercising authorized LIVE configuration in a test.

Real HTTPTransport construction requires mode LIVE, the read-only flag, complete server configuration and a trusted LiveReadOnlyAuthorization. Environment flags alone cannot authorize I/O. No application permit issuer exists in M3A. A future server-only permit must expire within one hour and match approval reference, tenant, network, operation list and official host. Tenant semantics and token acquisition need explicit permission. Authorization is rechecked before dispatch and retries. Missing or conflicting configuration fails closed before live transport construction.

HTTPS is restricted to cloud-as.ruijienetworks.com:443, fixed documented paths and query allowlists. Redirects, arbitrary hosts, encoded paths, userinfo and proxy environment settings are denied. Current scope is pinned to the existing group 8141116, name BiConnect, timezone Asia/Jakarta. Identity is checked before inventory reads; contradictory tenant/group IDs in responses fail closed. Scope is not customer-selectable.

Credentials are server-only SecretStr settings. MOCK uses fixture-only values rather than configured real credentials. Authentication values must match approved server configuration. Known secrets and URL-encoded variants are redacted from transport/httpx/httpcore logs; query values are scrubbed; raw error bodies and exception URLs are not returned. Data responses strip credential fields recursively, then pass through allowlisted DTOs. Review external HTTP tracing, APM and proxy logging separately before LIVE.

TLS verification is enabled. Timeout defaults to five seconds per phase, maximum 15. Each dispatch has at most two attempts for timeouts/5xx with backoff; 401 allows one token renewal; 403 is not retried. HTTP 429 honors Retry-After, including HTTP dates: waits are bounded to two seconds, longer delays become a cooldown/error. Tenant/network cooldown survives client reconstruction within one process. Distributed multi-worker rate coordination and actual vendor quotas remain M3B prerequisites. Responses are capped at 1 MiB. These routes hold no database transaction during transport calls.

## API and provenance

- GET `/admin/network-devices?common_type=Gateway&start=0&page_size=20`
- GET `/admin/network-clients?page_index=0&page_size=20`
- Existing GET `/admin/ruijie-readiness` adds inactive transport state and capability evidence.

Inventory routes use existing server-side admin authentication, no-store behavior, validated pagination/filters and typed responses. LIVE requested without a permit returns 503, without fixture fallback. Frontend runtime validation accepts inactive MOCK snapshots only in M3A. Network devices, network clients and voucher devices remain distinct concepts. No network-client-to-voucher association endpoint is introduced.

Pagination includes offset/size, returned count, nullable total count and completeness. Partial/unknown snapshots are not complete inventories; missing counts are not zero. RUIJIE_READ_ONLY is derived only from an actual HTTP wire response. fetched_at records retrieval time; observed_at remains null until vendor timestamp units are established. Raw productClass is product_class, not a verified product model. Raw vendor onlineStatus is separate from normalized UNKNOWN until enum evidence is verified. Current-client rows represent returned online clients; absence does not prove OFFLINE. MACs are masked; remote voucher/account/profile references remain null and ASSOCIATION_UNVERIFIED.

## Environment configuration

All names below use prefix `BICONNECT_`. Existing local .env values were not changed.

| Setting | Default / requirement |
| --- | --- |
| RUIJIE_OPEN_API_TRANSPORT_MODE | MOCK |
| RUIJIE_OPEN_API_READONLY_ENABLED | false |
| RUIJIE_OPEN_API_APPROVAL_REFERENCE | Empty; non-secret approval identifier, matched to a future server permit |
| RUIJIE_OPEN_API_APP_ID / SECRET / BOOTSTRAP_MARKER | Empty; secure server configuration only |
| RUIJIE_OPEN_API_EXPECTED_TENANT_ID | Empty; requires confirmed identity semantics |
| RUIJIE_OPEN_API_GROUP_ID / GROUP_NAME / REGION | Existing approved scope; changes require review |
| RUIJIE_OPEN_API_TIMEOUT_SECONDS | 5; positive and at most 15 |
| RUIJIE_OPEN_API_TOKEN_TTL_SECONDS | Existing setting; vendor lifetime still needs confirmation |

Legacy base URL settings cannot bypass the new transport origin allowlist. Do not paste credentials into chat, frontend settings or source code.

## Offline tests

From backend: `.venv\Scripts\python.exe scripts/run_postgres_tests.py` runs regressions using development PostgreSQL and isolated owned test schemas. It does not call Ruijie. Focused suite: `.venv\Scripts\python.exe -m unittest discover -s tests -p test_read_only_transport.py`.

From admin-dashboard: npm run typecheck, npm run lint, npm run test:unit, npm run build, npm run check:bundle and npm test. Browser tests use fixtures. Final actual counts are recorded in DATA_CONTRACTS.md.

Coverage includes timeouts, invalid credentials, 401/403/429, retry, origin/method restrictions, default-disabled LIVE, no outbound transport construction, missing configuration, invalid scope, malformed schemas, partial pagination, null preservation, redaction and MOCK/LIVE isolation. An API test was corrected to avoid blocking Windows asyncio's internal local socketpair; synchronous transport tests still forbid socket.connect.

## LIVE prerequisites and M3B sequence

1. Obtain explicit read-only approval with tenant/network/region, permitted operations and expiry. Confirm official host and credential issuance channel with Ruijie.
2. Resolve defaultTenant versus voucher tenantId, token lifetime, rate quotas, pagination, status enums, product model and timestamp units. Keep account metadata BLOCKED until its credential-bearing contract is resolved.
3. Review a server-only permit issuer/revocation mechanism, distributed rate coordination, audit logging and tracing redaction. No frontend credential delivery.
4. Separately authorize bounded M3B smoke tests: identity first, then one small inventory page, then current clients. Record actual provenance and partial pagination without logging credentials.
5. Enable a trusted frontend LIVE capability contract only after evidence review. Require independent proof before associating clients with vouchers; MAC/IP proximity is insufficient.
6. Keep mutations, provisioning, payments, gateway changes and production rollout outside this milestone. M3A never automatically activates LIVE.

## File inventory

Created:

- backend/app/integrations/ruijie_open_api/read_only_policy.py
- backend/app/integrations/ruijie_open_api/http_transport.py
- backend/app/integrations/ruijie_open_api/read_only_client.py
- backend/app/integrations/ruijie_open_api/network_readers.py
- backend/app/services/network_inventory.py
- backend/tests/test_read_only_transport.py
- docs/RUIJIE_READ_ONLY_READINESS.md

Updated:

- backend/app/core/config.py
- backend/.env.example
- backend/app/api/admin.py
- backend/app/domain/admin_contracts.py
- backend/app/services/ruijie_readiness.py
- backend/tests/test_admin.py
- admin-dashboard/src/App.tsx
- admin-dashboard/src/lib/types.ts
- admin-dashboard/src/lib/contracts.ts
- admin-dashboard/unit/contracts.test.ts
- docs/DATA_CONTRACTS.md
- docs/RUIJIE_OPEN_API_INTEGRATION.md
- docs/DEVELOPMENT.md
- docs/ADMIN_DASHBOARD.md

Local validation also generates backend/m3a-regression.log and existing ignored build/browser test output directories. These are test artifacts, not runtime source or credentials.


## M3B-PREFLIGHT - audit and offline procedure (2026-10-27)

This is an additive checkpoint; earlier M3A statements are historical validation records. No LIVE activation or verification is claimed. The implementation was re-read, including read_only_policy.py, http_transport.py, read_only_client.py, the legacy token manager, network_readers.py, the admin routes and M3A test source/results. The saved M3A log records 354 tests OK; current results are recorded separately below and in DATA_CONTRACTS.md.

### Actual audit findings

- The default factory injects MockTransport. Configuring LIVE without an explicit server capability fails before HTTPTransport construction. No application permit issuer or activation route exists. The offline runner does not even read environment/.env and cannot accept a permit or real credentials.
- Data dispatch is GET-only and allowlists exact HTTPS host/path/query/scope; authentication is a separate POST-only token channel. Redirects and ambient proxy configuration are disabled. Account metadata and POST history cannot pass through the data channel.
- Token cache/lock is in-process memory; token lifetime uses a local configured TTL minus 30 seconds, not a verified vendor expiration response. A 401 permits one re-acquisition. Authentication dispatch itself may retry once after timeout/5xx: ambiguous token issuance and vendor policy need approval before live use.
- Operation authorization in the current client is enforced at data dispatch, after token acquisition; an operation-denied call may already have obtained a token. Before LIVE, pre-authorize the full operation plan (including identity bootstrap and token) before constructing any client. M3B-PREFLIGHT does not alter or activate this transport path.
- Scope bootstrap checks defaultTenant then one exact group ID/name/timezone. It caches the result within the client. Tenant/group contradictions in returned inventory are rejected, but missing row identities are not independently verified. Identity/tree calls can expose tenant-wide metadata: permission must cover this, not just one inventory query.
- Timeout is per phase/attempt, not a total smoke-test deadline. Retry is bounded per dispatch, while 401 renewal and identity bootstrap add calls. HTTP 429 cooldown is only shared within a process; it is not proactive vendor rate limiting or distributed quota enforcement. The mock rehearsal adds a total 12 fake-attempt ceiling and stops rather than expanding scope.
- Known secrets, encoded variants and query values are scrubbed from the covered loggers; provider bodies/exception strings are not sent to clients. This does not certify third-party tracing/APM/proxy handlers. Credential-bearing account APIs remain excluded. Response sanitization plus DTO allowlists are both necessary.
- There is no persistent authorization/revocation ledger in the live transport. The new rehearsal has timestamped allowlisted audit events inside its JSON report, not a production durable audit sink. Permit objects are in-process capabilities, not signed approvals or proof of external authorization.
- UNKNOWN/null, incomplete snapshots and unverified associations remain explicit. Raw device status and productClass are not treated as validated normalized status/model. Current network clients cannot establish voucher ownership or association.

### Endpoint readiness and authorization matrix

Every operation below is DENY for live execution in this checkpoint. PREPARED describes code/fixture readiness only. Group scope G means the existing reviewed BiConnect network 8141116; T means a future confirmed tenant. Access-token query parameters must never be logged.

| Operation / official method and path | Scope / sensitivity | Pagination | Current authorization / smoke inclusion |
| --- | --- | --- | --- |
| POST /service/api/oauth20/client/access_token | App credentials and bootstrap marker; token is secret | None | DENY; separate permission needed; mock only |
| GET /service/api/org/account/info | T; tenant identity, potentially broader metadata | None documented | DENY; first identity step in mock |
| GET /service/api/group/single/tree | T; network topology, depth=BUILDING | Recursive groups, no page invented | DENY; second identity step in mock |
| GET /service/api/maint/devices | G via group_id; serials, local IP/MAC, firmware | page offset=0, per_page=5; deviceList/totalCount | DENY; one page each Gateway, AP, Switch in mock |
| GET /service/api/open/v1/dev/user/current-user | G via array group_id; client IP/MAC, hostnames, personal/network data | page_index=['0'], page_size=5; list/totalCount | DENY; one mock page after inventory |
| GET /service/api/open/auth/voucher/getList/{groupId} | G; credential-bearing raw voucher data, safe projection only | start offset/pageSize; voucherData.list/count | DENY; supported reader but OUTSIDE smoke scope |
| GET /service/api/intl/usergroup/list/{groupId} | G; business profile configuration | pageIndex described as offset/pageSize | DENY; allowlisted, OUTSIDE smoke scope |
| GET /service/api/open/auth/account/getList/{groupId} | Account credentials in example | start semantics unresolved | BLOCKED; never dispatched |
| POST /logbizagent/logbiz/api/sta/sta_users | Client history / personal data | Not approved for this transport | BLOCKED; never dispatched |

Official method/shape evidence remains the local vendor manual sections in the earlier table. Nothing in this matrix verifies tenant-specific authorization, data accuracy, field units or actual service availability.

### Offline rehearsal available now

From workspace root, run:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\verify_ruijie_preflight.py
```

No --live flag exists. The script does not load .env, connect to PostgreSQL, create a permit, call httpx.HTTPTransport or contact Ruijie. All seven successful fake exchanges use MockTransport: one token, tenant identity, network tree, Gateway page, AP page, Switch page, current clients. Only five stage summaries and allowlisted audit events are printed; no raw device/client payload or token is included. One page is not a complete inventory. PASS means the rehearsal succeeded, not LIVE verification or complete pagination. Invalid identity, malformed schema, unavailable/denied data or exhausted budget stops subsequent stages. No account/history/voucher endpoint is used. fetched_at is preserved from successfully parsed snapshots; identity has no invented snapshot timestamp. observed_at remains null.

The maximum 12 fake HTTP attempts includes token/bootstrap and retries. Retry-After is still respected by the underlying transport; long cooldowns stop the rehearsal. No loop fetches further pages automatically.

### Proposed explicit authorization and audit design - NOT activated

Default decision is DENY. Before any future client construction, validate the entire requested plan against a server-side approval record with:

- Approval ID, authenticated approver identity, operator identity, approval evidence reference and purpose; never a browser-supplied permit.
- Exact official host/region, confirmed tenant/network ID/name/timezone and GET operation list: tenant_identity, network_identity, network_devices, network_clients. Exclude vouchers/user groups/accounts/history/mutations from the initial smoke run.
- Separate token-acquisition permission, secure credential reference, confirmed vendor token policy and tenant-tree scope. Store references rather than credential values.
- Issued/not-before/expiry UTC timestamps, proposed ten-minute TTL (existing transport upper bound one hour), synchronized clock, single-use run ID, revocation state and atomic request budget. Fail closed on expired/revoked/missing approval or unavailable audit sink.
- Proposed single worker, no parallel requests, page size five, one page per device class/client list, at most 12 wire attempts and 120-second total deadline. Vendor rate rules override these ceilings; do not retry merely to exhaust budget. These total-deadline/approval-record controls are design prerequisites, not implemented LIVE controls.
- Durable restricted-access append-only audit sink: run/event IDs, timestamps, approver/operator references, permission decision, operation ID, approved scope, start/end/outcome, attempt number, safe HTTP status/error category, pagination counts/completeness, provenance and stop reason. Do not record URLs with queries, auth headers, tokens, raw responses, IP/MAC/hostnames, voucher codes or passwords. Define retention and access rules before activation.
- Audit approval/denial, started/completed, revocation/expiry, timeout/rate-limit and unexpected-schema outcomes. A scope mismatch halts the run and invalidates cached identity; no fallback to MOCK as evidence of live success.

No issuer, revocation store, durable live audit sink or live execution command is added by this checkpoint. A future reviewed executor must implement these controls before permission to execute LIVE is requested.

### Ready-to-review future M3B runbook

1. Operator presents the exact plan, code revision, test evidence, allowed host/scope, data sensitivity, limits and audit destination. User/vendor approvals are reviewed; obtain credentials securely outside chat. Confirm permission for token acquisition and tenant-wide identity/tree metadata.
2. Run the mock command and regression checks first. Review output as MOCK. A passing rehearsal is a prerequisite, not authorization.
3. Implement/review the issuer, full-plan preauthorization, revocation/budgets/deadline, durable audit and vendor quota policy in a separately authorized change. Keep admin LIVE snapshots rejected until a trusted capability contract is separately approved.
4. Only after a distinct explicit LIVE execution approval: verify TLS/host, acquire token via the approved auth channel, validate tenant and network. On mismatch, 401 after one renewal, 403, 429 cooldown, timeout, malformed schema or permission expiry, STOP and produce a safe audit summary.
5. If identity passes, fetch exactly one first page each of Gateway, AP and Switch, serially, retaining partial/unknown pagination. Do not assert raw product/status fields have normalized meaning without vendor evidence.
6. Fetch one current-client page only if separately covered by privacy approval. Mask MAC in admin output, keep observation time unknown where unverified and retain ASSOCIATION_UNVERIFIED. No matching against vouchers or customer identity.
7. Revoke/expire the one-run permit, close transports and token memory scope, record sanitized results/limits. Review evidence before requesting another page or any further capability. Never expand scope or enable frontend LIVE automatically.

### Blockers and user decisions before LIVE

- Confirm authorized account owner/operator and written vendor read-only entitlement; no current permission is inferred from local credential presence.
- Confirm official regional host, tenant identifier semantics, network ownership/scope and permission to list tenant topology.
- Approve token issuance/retry/lifetime policy, secure server credential source and revocation procedure. No real credential validation is performed in preflight.
- Confirm pagination origin/offset semantics, field units/status/model/timestamp semantics and vendor rate quotas. Missing semantics remain UNKNOWN; account metadata stays BLOCKED.
- Approve the narrow operation list, client-data/privacy access, run TTL, request/time ceilings, stop conditions and audit retention/destination.
- Review implementation of the authorization/audit design above and frontend capability isolation before any live activation. The current checkpoint does not ask for or assume LIVE approval.


### M3B-PREFLIGHT actual validation - 2026-10-27

- Backend full PostgreSQL regression runner: **362 passed, 0 failed, 0 skipped** (209.417 seconds). Includes all 354 M3A tests and eight new preflight tests; test databases use isolated owned schemas, not operational transactions.
- Final focused preflight rerun: **8 passed**. The CLI also exited 0 with status PASS, source MOCK, live_authorized=false, live_verified=false, network_requests=0 and fake_http_attempts=7. Socket-connect and real HTTPTransport construction are forbidden in the rehearsal test.
- Admin frontend: **25 unit passed**, **54 browser passed** across desktop/mobile/tablet. Typecheck, lint, production build and bundle audit passed. Four public text bundle artifacts scanned without credential findings. Frontend source was not changed.
- Six changed source/test/documentation files scanned for known credential patterns: zero findings. No actual environment secrets were read by the rehearsal or printed in reports. Fixture values are explicitly synthetic and do not represent credentials issued by Ruijie.
- The first CLI display attempt was piped through Select-Object -First, which truncated stdout and returned nonzero. The command was rerun with complete output captured before summarizing and exited 0; this was an output-pipeline issue, not a live request or successful result assumed from truncation.
- No live API calls, credential validation, provisioning, Midtrans changes, database migration, operational data changes, commit, push or deployment. TLS/vendor behavior is still unverified.

M3B-PREFLIGHT status: **PASS (offline preparation only)**. LIVE execution remains **BLOCKED** pending the explicit approvals and implementation prerequisites in the runbook.


### M3B-PREFLIGHT file changes

Created:

- backend/app/integrations/ruijie_open_api/preflight.py
- backend/scripts/verify_ruijie_preflight.py
- backend/tests/test_ruijie_preflight.py

Appended existing documentation:

- docs/RUIJIE_READ_ONLY_READINESS.md
- docs/DATA_CONTRACTS.md
- docs/DEVELOPMENT.md

No transport runtime, auth gate, admin API, frontend or environment configuration was changed. backend/m3b-preflight-regression.log is a local test artifact, not an operational audit ledger.


## M3B-GATE - authorization and audit hardening (OFFLINE ONLY)

This section supersedes only the offline-control gaps noted in M3B-PREFLIGHT; historical results above remain intact. LIVE is still BLOCKED. The actual read_only_policy, HTTP transport, token manager, network reader, preflight runner and existing tests were inspected before implementing a separate offline executor. The existing M3A client and API contracts have not changed; callers using the old preflight still run the old mock rehearsal. The new gated command is the authorization rehearsal and cannot enable the old LIVE path.

### Implemented control matrix

| Control | Offline enforcement | LIVE / remaining gap |
| --- | --- | --- |
| Plan-first | Complete immutable six-read plan, host, method, exact path/query, tenant/network and limits checked before client/token-manager creation | Future real executor must invoke this equivalent control; old transport has no new production gate wiring |
| Default DENY | Missing/unknown/forged/expired/revoked/used permits and mismatched plan/scope denied before any token call | No real approval issuer exists |
| Minimal permissions | Identity then Gateway/AP/Switch first pages and current clients only; separate token permission; no wildcards | Account/history/voucher/usergroup reads excluded from initial plan |
| Actor identity | Fixed fixture-admin/fixture-operator role registry, not caller-supplied role flags | NOT real identity verification; requires authenticated approver/operator registry and approval evidence |
| TTL/revocation | Ten-minute issued/expiry interval, rechecked before each fake dispatch and completion; revocation events persisted | Revocation registry is process-local; restart invalidates all permits, never resumes approvals |
| Replay/budget | Single-use permit, per-run correlation, atomic claim within authority; 7..12 total fake attempts, first page size five | Distributed budget/replay protection not implemented |
| Deadline | At most 120 seconds, checked before dispatch and at completion | Cannot interrupt an already in-flight request; future real executor needs end-to-end cancellation/deadline policy |
| Audit persistence | JSONL append with hash chain, fsync and per-path thread lock, typed event allowlist | Not multi-process safe, WORM, cryptographically signed or externally anchored |
| Audit failure | Append, fsync or integrity failure prevents dispatch; authority becomes unhealthy | Requires production durable sink availability policy and monitoring |
| Production isolation | Authority/executor accept only environment=test and mode=MOCK, exact httpx.MockTransport; no environment loading | FakePermit is incompatible with LiveReadOnlyAuthorization and rejected by actual LIVE client |
| Provenance | Existing DTOs preserve MOCK, null/UNKNOWN, pagination and unverified associations | No LIVE evidence, no vendor field semantics inferred |

Plan authorization happens before even creating the rehearsal client/token manager. The wrapper then checks authorization again before every fake auth or data exchange. An invalid operation at the END of a plan therefore denies the ENTIRE plan: no identity bootstrap or token call occurs. Runtime dispatch must exactly match an approved method/path/query; an operation cannot be added after approval. Separate auth POST is admitted only for the documented token path and remains bounded by permit/budget/audit checks. All business POSTs remain denied.

### Persistent local audit design and guarantees

`AppendOnlyAudit` writes a private, caller-selected local JSONL file through O_APPEND and fsync. Event fields are restricted to event ID, timestamp, fixture actor, action, permit ID, outcome, approved fixture tenant/network/host and correlation ID. No arbitrary reason/URL/provider payload is accepted. Plan denial, grant, revocation, token/data allowance and finish outcome are auditable. A completed run is correlated across its PLAN/TOKEN/DATA/FINISH events; approval/revocation are linked by permit ID. An unavailable sink cannot be logged to itself, but fails closed rather than allowing traffic.

Each append validates the existing sequence/hash chain. No update/delete API exists. Tampered/malformed contents deny execution. This detects corruption and uncoordinated edits, but is NOT immutable evidence: a filesystem owner could delete a file, remove a valid suffix, or recompute the chain; there is no external anchor or signing key. Parent directory protection, retention, backups, Windows ACLs and trusted time are operator prerequisites. The cooperating-process assumption is explicit: path locks coordinate threads in one process only. Do not share this sink between workers. Fake issuer state is memory-only; persisted audit does not restore permits. No database schema, Alembic migration or operational transaction data is touched.

Granting fixture permits is deliberately labeled ISSUE_TEST_ONLY. It is not a vendor/user approval, not a production issuer and not a production authenticated identity. Development/production Settings are rejected; arbitrary approver/operator identities and custom transport implementations are denied. The actual LIVE authorization checker rejects FakePermit by type before constructing HTTPTransport. This code is not exposed through admin endpoints and cannot be activated with environment flags.

### Multi-worker audit: unresolved by design

Existing token cache, token lock, scope cache and 429 cooldown are process-local. They are NOT safe as a global quota/approval coordination mechanism. Multiple workers can independently issue tokens, race quota consumption or reuse stale identity/token state. Do not declare this solved by Redis being available elsewhere in the project.

Before a real deployment, choose one controlled worker/executor with durable approval/audit authority, or implement shared storage. Proposed shared design: PostgreSQL approval/revocation records with transactionally claimed single-run IDs and append-only audit rows; Redis atomic per-tenant/network quota/budget/deadline coordination with a verified durable source of approval truth. Token coordination requires a short-lived distributed lock/fencing, expiration derived from confirmed vendor rules and encrypted access-controlled storage if tokens are shared; alternatively keep tokens in a single dedicated executor's memory. Storage unavailability defaults to DENY. Define revocation propagation, clock drift, TTL, retention, backup and audit permissions, then test multi-process races/failures before use. Any future schema migration requires separate explicit instruction; none is supplied here.

### Offline gated rehearsal

From workspace root:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\verify_ruijie_gate.py --audit-log .\backend\m3b-gate-audit.log
```

Choose a private local path with an existing protected parent directory. The .log artifact is ignored by Git. The command constructs test-only MOCK configuration without .env, issues an explicitly synthetic fixture permit, checks the whole plan, runs the existing fake-transport sequence and appends safe audit events. It has no LIVE flag, cannot read production credentials, does not access the database, and does not contact Ruijie. Existing preflight command remains compatible. PASS means offline enforcement/rehearsal only. Audit failure prints a generic BLOCKED outcome without path/exception/secret details.

### Blockers before LIVE

1. Obtain real user/vendor permission covering token acquisition, tenant topology, exact host/tenant/network and client-data privacy. None is inferred from fixture approvals.
2. Implement reviewed real actor authentication/authorization, approval evidence validation, revocation and single-run grants. No real issuer is added here.
3. Wire a separately approved real executor to plan-first authorization and mandatory durable audit; the old LIVE class is not certified by offline wrapper tests. Prohibit un-gated construction in the production composition root.
4. Confirm vendor token issuance/retry/lifetime policy, rate quota, scope/tenant semantics, pagination and status/model/timestamp fields. Account credential and history POST remain BLOCKED.
5. Implement single-executor or shared-storage coordination, audit integrity/retention/ACL policy, and total request deadline behavior; independently review redaction in APM/proxy/tracing.
6. Only then request a separate explicit LIVE smoke-test approval. Keep current clients unrelated to vouchers, preserve UNKNOWN/null, and do not automatically enable frontend LIVE.

### File changes

Created offline_gate.py, scripts/verify_ruijie_gate.py and tests/test_ruijie_gate.py under backend. Appended docs/RUIJIE_READ_ONLY_READINESS.md, docs/DATA_CONTRACTS.md and docs/DEVELOPMENT.md. No existing transport/client/admin/frontend contract was changed. Local audit/regression .log files are generated test artifacts, not operational data.


### M3B-GATE targeted evidence

Nineteen focused gate tests passed. The negative-plan probe additionally patched token-manager get and live HTTPTransport construction, supplied a counting fake wire and submitted an unapproved host: denied=True, token calls=0, fake wire calls=0, live transport constructions=0. A socket-forbidden success test proves the complete approved rehearsal stays offline. An invalid LAST operation/POST invalidates the plan before identity/token bootstrap.

The gated CLI ran successfully with source MOCK, status PASS, seven fake HTTP attempts, zero network requests, live_authorized=false and live_verified=false. It persisted ten allowlisted audit events (fixture grant, plan allowance, one token allowance, six data allowances, completion) to the ignored local m3b-gate-audit.log. Negative tests use temporary audit files; no operational audit history is fabricated.

Frontend verification: 25 unit and 54 browser tests passed; typecheck, lint, production build and bundle audit passed. The bundle audit scanned four public text artifacts. A known-credential-pattern scan of all six changed source/test/documentation files found zero matches; secret values were not printed. No frontend source was modified.


### M3B-GATE final validation - 2026-10-27

- Full backend PostgreSQL regression rerun: **381 passed, 0 failed, 0 skipped** in 208.458 seconds. Baseline 362 retained plus 19 offline gate tests. Midtrans, DOKU, Ruijie mock, inventory, recovery and bot regressions remain passing. Runner uses isolated owned test schemas; no operational migration or data changes were performed.
- Focused gate: **19 passed**; frontend unit **25 passed**, browser **54 passed**. Typecheck, lint, production build and bundle audit passed.
- Fake gated rehearsal: **PASS**, source MOCK, seven fake exchanges, zero network requests. Denied-plan probe: zero token-manager calls, zero fake/data wire calls, zero live transport constructions.
- Six changed source/test/docs files scanned: zero known credential-pattern findings. Test fixtures contain no issued production credentials.
- Status **PASS for M3B-GATE offline scope**. LIVE remains **BLOCKED**, with no real issuer, no live requests, no production token, no provisioning, no Midtrans change, no deployment, no commit or push.


## M3B-PRODUCTION-BOUNDARY - current runtime boundary (OFFLINE ONLY)

Status: PARTIAL for production readiness; runtime socket denial and offline shared-storage foundation are implemented. LIVE remains BLOCKED. Historical M3A/GATE records above are retained, but their descriptions of a potentially constructible real HTTPTransport no longer describe the current release.

### Audit of actual paths

- Legacy RuijieClient has no implemented transport. RuijieOpenApiClient accepts only MockTransport; fixture builders supply explicitly synthetic handlers. Production provisioning/recovery adapters remain disabled.
- RuijieReadOnlyHttpClient constructs separate auth/read channels and a token manager. The data channel formerly contained an HTTPTransport constructor reachable by manually constructing the legacy capability. This release REMOVES that constructor: an absent injected fake wire always raises LIVE_DISABLED. AuthenticationHttpTransport inherits the same hard boundary. A complete hand-built legacy capability plus all settings therefore cannot create a socket transport or acquire a production token.
- Factory/admin network routes still receive fixtures or a generic unavailable response; no admin/request parameter can supply a transport or permit. Existing get/path/scope and DTO contracts remain compatible. Mock-only legacy fixtures remain usable without introducing real approval claims.
- Gated execution validates the entire immutable plan before creating the rehearsal client/token manager. The optional PostgreSQL coordinator consumes a registered test-only permit before that construction; every fake auth/data dispatch reserves a persisted attempt before calling the delegate. Rejected plans do not bootstrap identity or fetch tokens. Missing shared storage or an unavailable audit transaction denies the shared run.
- No LIVE issuer or executor exists. This is a hard release stop, not an environment flag. Future reintroduction of a real transport must be reviewed together with mandatory plan-first execution, approver identity and shared coordination. These tests do not sandbox malicious Python code or untrusted callback implementations; injected test handlers remain trusted code.

### Identity boundary and approval design

Existing require_admin validates Basic Auth against server settings, enforces HTTPS in production and loopback in development, and applies an in-process failed-login limiter. It returns a generic administrator string. It does NOT establish an individually authenticated approver, role assignments, MFA, approval evidence or separation of duties. Its login limiter is not distributed.

The additive authenticated_admin_principal dependency derives a read-only server principal only after require_admin succeeds. It grants admin:read with individual_identity_verified=false. No production route is changed. require_ruijie_approver always denies, including a manually constructed object claiming ruijie:approve: there is no trusted approver integration. Identity cannot be upgraded by a client header/body/subject/role string. Fake identities remain test fixtures only.

Future approval policy requires a trusted server session/IdP with validated issuer/audience/expiry, unique subject, revocation and appropriate assurance/MFA; roles/permissions must come from a reviewed server authority. Separate requestor (submits a fixed scope plan), approver (permission ruijie:read-plan:approve; cannot approve own request), and executor (service identity with execute permission, no approval permission). Bind approval evidence, plan hash, environment, scope, time limits and single-run ID. Human/vendor authorization remains required. No real approver, role assignment source or issuer is invented here; this integration is BLOCKED.

### PostgreSQL durable coordination foundation

Revision 0011 adds ONLY new offline tables:

- ruijie_offline_permits: test_only constraint, immutable plan hash, expiry, consumed/revoked state, attempts/budget and fixture-only requestor/approver/executor identities.
- ruijie_offline_scope_budget: fixed fixture tenant/network scope, window end, reserved request allowance and shared cooldown.
- ruijie_offline_security_audit: restricted actor/action/outcome/scope, DB timestamp, permit FK and correlation UUID. No token, password, URL query, device/client payload or arbitrary metadata column.

The corresponding SQLAlchemy metadata is recorded in app/db/models.py. Alembic is the schema source; create_all is not used. The migration is tested only against owned temporary schemas through the existing test runner (both legacy SQLite regressions and PostgreSQL tests). It is NOT applied to the operational/public schema or production. Do not run alembic upgrade head on an operational database as part of this milestone.

SharedOfflineCoordinator is restricted to test environment, MOCK and PostgreSQL. It registers synthetic fixture records, not real permits. The optional shared argument to execute_offline_gate preserves compatibility with earlier local-only fake rehearsals. Without shared coordination local tests may still run, but no LIVE path is available in either case. PostgreSQL records are NOT wired into admin production routes or a production issuer.

### Atomicity, locking and limits actually implemented

Consumption locks one scope row and then one permit row. It checks persisted expiry/revocation/consumed state and the plan hash, reserves the permit's full maximum request allowance, marks consumed and inserts audit in the SAME transaction. Audit/commit failure rolls back both state and allowance; no token call follows. Pessimistic reservation is intentionally conservative: unused allowance is not refunded until the window resets. Default fixture capacity is 12 attempts per 60-second window.

Per-attempt checks use the same scope-then-permit lock order, check shared cooldown and increment attempts with an audit event atomically. Revocation locks only the permit and inserts audit in its transaction. Cooldown updates share the scope-row lock via SQL UPDATE, so other independent connections observe the committed deadline. Revocation/consume races have linearizable outcomes: consume may precede revocation, but once revocation commits, later attempt reservations fail. An already authorized/in-flight operation cannot be recalled; a real executor would need to define cancellation and revocation propagation explicitly. No transaction spans a vendor/mock HTTP call.

This foundation uses PostgreSQL's row locks across separate connections/coordinator instances, not Python process locks for correctness. Tests use concurrent threads with independent connections and fresh coordinators to simulate workers; a separate multi-process/container/replica failover campaign has NOT been run. Schema initialization and fixture issuance are not exposed to concurrent production callers.

Audit rows reject UPDATE, DELETE and TRUNCATE via a PostgreSQL trigger (SQLite regressions cover the corresponding update/delete protection). Consumption/revocation/attempt audit is committed with state, unlike independent JSONL writes. This is durable transactional storage and logical append-only enforcement, NOT WORM or cryptographic proof against a DB owner: privileged users could disable triggers or alter the database. External signed checkpoints/anchoring, least-privilege runtime roles, backup/retention, restricted audit readers and DBA threat model remain BLOCKED decisions. The old local JSONL hash chain remains supplementary offline evidence and is not safe for concurrent processes. Successful shared transitions are audited in PostgreSQL; denied plans are still recorded by the restricted local gate audit. A unified durable denial ledger is not yet implemented.

### Remaining multi-worker limitations

The shared fixture permit, request reservation and cooldown coordination are implemented and tested against real development PostgreSQL. Production token cache/renewal lock and identity cache remain per process. Vendor 429 responses are NOT automatically wired into the new shared cooldown; only the coordinator operation is tested. No production token is cached/shared, and no distributed token lock/fencing or secret store is implemented. Vendor quotas/token lifetime remain unknown. A coordinator cannot make these problems solved by itself; LIVE stays hard-disabled.

### Security control matrix

| Control | Current evidence | Production status |
| --- | --- | --- |
| Direct transport/token bypass | No Ruijie HTTPTransport constructor remains; manual legacy capability denied before token | LIVE hard-blocked |
| Plan-first/method/path/scope | Existing negative gate tests plus shared consume before client construction | Offline enforced |
| Authenticated approver | Server read principal only; forged permissions always denied | BLOCKED: individual identity/roles/approval evidence |
| Single use/revocation | PostgreSQL row locks and state+audit transaction | Fixture-only foundation |
| Rate reservation/cooldown | Atomic shared scope row, request attempt count | Fixture-only; vendor policy/wiring missing |
| Audit failure | SQL rollback and no token call | Tested offline |
| Durable/tamper evidence | PG append-only trigger, local JSONL hash chain | No external integrity anchor or privileged-role hardening |
| Token/scope cache | Existing per-process memory only | BLOCKED for multi-worker LIVE |
| Client provenance | Existing MOCK/null/UNKNOWN/masked MAC/unverified association contracts retained | No live association claim |
| Real issuer/transport/deployment | Not supplied | BLOCKED |

### Files and local verification

Created:

- backend/alembic/versions/0011_ruijie_offline_coordination.py
- backend/app/core/approver_identity.py
- backend/app/integrations/ruijie_open_api/shared_offline.py
- backend/tests/test_ruijie_production_boundary.py

Updated:

- backend/app/integrations/ruijie_open_api/http_transport.py
- backend/app/integrations/ruijie_open_api/offline_gate.py
- backend/app/db/models.py
- docs/RUIJIE_READ_ONLY_READINESS.md
- docs/DATA_CONTRACTS.md
- docs/DEVELOPMENT.md

Run the existing gated mock command for a database-free rehearsal. The full `.venv\Scripts\python.exe scripts/run_postgres_tests.py` command from backend tests migration 0011 and shared coordination in isolated owned schemas using development PostgreSQL. It does not apply migrations to operational/production schema or contact Ruijie. Focused evidence is in m3b-boundary-focused.log; full regression results are recorded below after completion. Logs are ignored local artifacts.

Recommended next milestone: offline identity-policy and audit-operations review, then a separately authorized implementation of real principal verification, durable denial audit, least-privilege DB roles/external anchoring and shared token/rate policy. Define multi-process/failover tests and cancellation semantics. Do not request or run a LIVE smoke test until these blockers and user/vendor approvals are resolved.


### M3B-PRODUCTION-BOUNDARY actual evidence - 2026-10-27

- Full backend PostgreSQL regression: **392 passed, 0 failed, 0 skipped** in 217.488 seconds, preserving all 381 previous tests and adding 11 boundary/storage tests. Migration 0011 ran in isolated owned PostgreSQL schemas and the existing SQLite test databases only. Operational/production schema was not upgraded. A final focused rerun after SQLAlchemy metadata updates passed all 11 boundary tests.
- Concurrent independent PostgreSQL connections/coordinator instances: four contenders for one permit -> exactly one consumption/audit; two distinct permits sharing capacity -> exactly one reservation; concurrent revocation/consumption -> later attempts denied; audit insertion failure -> consumed state and scope reservation rolled back. These are connection-concurrency tests, not a multi-process/container/failover certification.
- Manual legacy LIVE capability with complete fixture credentials cannot construct read/auth/client socket transport: live HTTPTransport constructor count zero and token-manager get count zero. Shared storage/cooldown rejection also occurs before token-manager get. Prior missing/expired/revoked/reused/wrong scope/host/path/method/forged permit and audit-failure negative tests remain passing.
- Gated mock CLI exited 0: status PASS, source MOCK, network_requests=0, fake_http_attempts=7, live_verified=false. The shared PostgreSQL rehearsal likewise recorded seven attempts without a Ruijie socket call.
- Admin frontend: **25 unit tests passed, 54 browser tests passed**; typecheck, lint, production build and bundle audit passed (four public text artifacts). Frontend source is unchanged.
- Ten changed source/migration/test/docs files scanned for known credential patterns: zero findings. No secrets, production credentials or customer voucher codes printed. Existing TestClient deprecation warning remains non-failing.
- Status **PARTIAL** for the requested production boundary: offline enforcement/storage foundation validated, LIVE **BLOCKED**. No real approver/permit issuance, production token, Ruijie request, provisioning, account change, Midtrans change, production/operational migration, deployment, commit or push.


## M3B-OPERATIONAL-HARDENING - OFFLINE ONLY

Status: PARTIAL; LIVE remains BLOCKED. This checkpoint adds measured offline operational controls without repeating or enabling the previous runtime boundary. Actual code audited: admin_auth.py, approver_identity.py, offline_gate.py, read_only_policy.py, read_only_client.py, both HTTP/token clients, shared_offline.py, DB metadata, migration 0011 and existing negative/concurrency tests. Earlier milestone results remain historical records.

### Architecture and identity decision

No individual identity provider, account lifecycle, server role-assignment authority, revocation source or MFA proof is configured. Shared Basic Auth remains a read-only admin credential, never evidence of an individual approver. The server principal adapter and require_ruijie_approver remain default-DENY. Client-supplied subject/role/permission objects cannot authorize approval. Operator/requestor, approver and executor are explicitly distinct concepts; fixture-requestor, fixture-admin and fixture-operator remain synthetic test identities only.

Implementing a new authentication server or pretending fixture subjects prove individual identity would exceed the initial three read-only capabilities. Individual production identity is therefore explicitly BLOCKED, as permitted by acceptance criteria. Before resolving it, the operator must select/confirm a trusted individual identity source, server-owned permission assignments, subject lifecycle/revocation, approval evidence and separation-of-duties policy. No LIVE issuer, production credential validation or authenticated LIVE permit is supplied.

### Migration and storage

Revision 0012 adds nullable per-event previous_hash/entry_hash fields and a test-only refresh-lease table with owner UUID, monotonic fence, DB lease/cache expiry and a mock generation counter. It also persists the scope budget window length. SQLAlchemy metadata is kept aligned. Migrations run ONLY in isolated owned PostgreSQL schemas and temporary SQLite databases through tests; no operational or production migration is run.

For PostgreSQL, a BEFORE INSERT trigger serializes per-permit chains by locking the permit row and calculates SHA-256 using built-in PostgreSQL bytea hashing, without requiring pgcrypto or new infrastructure. UTC timestamp formatting and JSONB canonical arrays define the hashed event representation. Client-supplied hashes are overwritten. Existing rows remain null/unverified: no historical hash or stock balance is fabricated. SQLite preserves nullable fields for compatibility but has no claim of equivalent hash enforcement.

verify_audit_integrity verifies every linked event against recomputed content and predecessor. Legacy null-hash events are counted separately as unverified. Shared permit consumption invokes verification BEFORE taking any token. A bad chain or unavailable integrity query denies the run. Audit insertion/commit failure continues to roll back state and request reservations. Verification is snapshot-based; a privileged attacker racing it remains outside the guaranteed model.

Owner/superuser can disable triggers, truncate/delete a valid suffix, modify hashing functions or recompute all hashes. The chain is not an external integrity anchor or WORM storage. Negative tests deliberately disable the mutation trigger as owner inside an isolated schema, corrupt a digest and confirm detection plus zero token access. No external anchoring infrastructure is introduced for this scope. Decide retention, privileged-insider threat model and any signed/offline checkpoints before production; do not describe DB-owner resistance as solved.

### Database privilege separation

Migration owner and application executor must be different roles. grant_test_executor provides a test-scoped GRANT recipe restricted to names test_<uuid> / test_ruijie_<uuid> and test/MOCK configuration. It never creates roles or changes production permissions. Tests create a NOSUPERUSER/NOCREATEROLE/NOCREATEDB/NOLOGIN role INSIDE a transaction, switch with SET LOCAL ROLE and roll back the entire role/grant setup afterwards. No persistent cluster role or password is created.

The executor receives schema USAGE; SELECT and narrow UPDATE columns for consumption/attempts, scope window/cooldown, refresh lease state; restricted lease initialization INSERT; audit SELECT and INSERT only on approved event columns; audit sequence USAGE; and execution of required hashing/trigger functions. It has no audit UPDATE/DELETE/TRUNCATE, no schema ownership, no ALTER/TRIGGER-disable capability, no permit INSERT or approval/revocation field update. Function PUBLIC access is revoked by the isolated test recipe; real role provisioning remains a separate reviewed operations change, never implicit in migration.

Actual negative tests prove the role can append a valid hashed audit event but cannot update/delete/truncate audit, disable its triggers, alter approver or clear revocation. The recipe is NOT a complete hostile-application state-transition API: direct writable consumption columns are still mutable by a compromised executor. Before real grants, use reviewed constrained transition functions or equivalent server authority and define a separate approver/revoker role. Existing application DB credentials are NOT rotated or granted these privileges here. Production privilege rollout therefore remains BLOCKED.

### Shared coordination and conservative policy

Existing PostgreSQL single-use consumption, scope-first lock ordering, transactional audit and pessimistic reservation remain intact. The coordinator now accepts validated TEST-ONLY quota_capacity/window_seconds configuration (defaults 12 request allowances / 60 seconds, not a claim about vendor quotas). The scope row holds the authoritative capacity/window; permits reserve their full maximum before execution. No unknown vendor rate is guessed and LIVE remains hard-DENY.

A fake HTTP 429 now commits shared cooldown before returning to the transport, including parsed Retry-After. Missing Retry-After uses the existing conservative transport fallback; malformed/excessive (>3600 seconds) Retry-After revokes the mock run. Failure to persist cooldown/revocation closes the response and fails closed. Other workers check the same cooldown before consumption and attempts. Reservation capacity is not refunded automatically after uncertain outcomes.

FencedMockRefresh uses PostgreSQL row locks with explicit scope -> permit -> lease ordering. Acquisition requires an already consumed, unexpired, non-revoked fixture permit and an inactive lease/cache. The owner is a UUID; leases are bounded 1..30 seconds using DB time. A new acquisition increments a fencing counter. Completion requires exact owner/fence and an unexpired lease, checks permit revocation again, increments only a non-secret MOCK generation, and sets a short synthetic cache validity. Concurrent contenders cannot complete twice; a dead owner can be replaced after expiry; stale owners cannot commit. No transaction remains open during any HTTP call.

This is a refresh-contention simulator, NOT a real distributed token cache. No real access token or credential is stored in audit, lease rows or generation counter. The existing RuijieTokenManager remains process-local; real distributed secret storage, vendor expiry interpretation and cache integration remain BLOCKED. Introducing encrypted shared token storage without verified vendor/token requirements would be premature.

### Ambiguous outcomes and recovery

Every coordination method fails closed on connection/commit failure and does not retry a database transaction automatically. If a commit succeeded but acknowledgment was lost, the caller gets DENY, the permit stays consumed and replay is rejected after restart. The operator must inspect durable state; do not reset consumption or repeat network work automatically. Before-commit connection termination rolls back permit and reserved quota. An already committed lease survives process death until its actual DB TTL expires; fencing rejects the old owner after recovery.

AuthenticationHttpTransport now refuses automatic repetition of a token POST after timeout/transport failure or HTTP 5xx, returning TOKEN_OUTCOME_UNCERTAIN. The legacy mock client likewise allows automatic retry only for GET, never POST. Bounded retry for documented read GETs remains compatible; read retries are not permission to repeat an uncertain token/approval/DB operation. HTTP 401 still permits one explicit token renewal for an authentication rejection. A budget test fixture was adjusted to exercise GET retries rather than expecting ambiguous token POST retries.

### Runtime and data boundary

No Ruijie HTTPTransport constructor has been reintroduced. Manual capabilities, fake approval in production, missing coordination and denied plans remain blocked before token acquisition or real transport. Gated mock executions continue to use plan-first scope validation. UNKNOWN/null, fetched_at versus observed_at, MAC masking, secret redaction and ASSOCIATION_UNVERIFIED remain unchanged. Network clients are not mapped to vouchers. Payment, provisioning, account and gateway operations are outside this milestone.

### Recovery evidence and limitations

New tests use owned schemas, independent connections and Windows spawn processes. They cover separate-process simultaneous consumption and restart/replay denial; one refresh owner among contenders; committed-lease process death, actual expiry and fenced recovery; revocation and storage failure regressions; connection termination during transaction; simulated lost commit acknowledgment; shared HTTP 429 cooldown; restricted executor role; audit integrity corruption and rollback; uncertain token POST without replay. The lease recovery uses real elapsed DB time, not invented expiration data. DB termination targets only the test connection's own backend PID.

This proves local process/connection recovery against development PostgreSQL, not HA replica promotion, network partitions across data centers, power-loss durability or a production failover certification. Production identity, external audit trust, real token policy and least-privilege transition endpoints remain BLOCKED. All schema cleanup targets only newly created owned test schemas.

### Files

Created:

- backend/alembic/versions/0012_ruijie_offline_operations.py
- backend/app/integrations/ruijie_open_api/operational_offline.py
- backend/tests/test_ruijie_operational.py

Updated:

- backend/app/db/models.py
- backend/app/integrations/ruijie_open_api/shared_offline.py
- backend/app/integrations/ruijie_open_api/offline_gate.py
- backend/app/integrations/ruijie_open_api/http_transport.py
- backend/app/integrations/ruijie_open_api/client.py
- backend/tests/test_ruijie_gate.py
- docs/RUIJIE_READ_ONLY_READINESS.md
- docs/DATA_CONTRACTS.md
- docs/DEVELOPMENT.md

### Security readiness / next step

| Area | Offline status | LIVE blocker |
| --- | --- | --- |
| Plan first, scope, default DENY | Existing negative regressions retained | No live executor/issuer |
| Individual approver | Shared Basic cannot approve; forged identity denied | Trusted individual auth/roles/revocation not configured |
| Durable audit | DB trigger hash chain, verification before consumption, transactional rollback | Owner can bypass; role rollout/retention/anchoring decision pending |
| Least privilege | Transactional test-role GRANT/negative tests | Real app/owner roles and constrained transitions not rolled out |
| Quota/cooldown | Atomic shared reservations, fixture-configurable policy, 429 persistence | Actual vendor limits unknown |
| Refresh contention | Mock DB lease, TTL, fencing and recovery | No real encrypted token cache/vendor expiry integration |
| Failure/replay | Before-commit rollback, ambiguous-commit DENY, restart single-use enforced | HA/failover campaign not performed |
| Source and association | MOCK, null/UNKNOWN, masked MAC, unverified associations | No live evidence or client/voucher association |

Recommendation: further OFFLINE identity-policy and production-privilege/token design work, NOT M3B-LIVE-AUTHORIZATION yet. Before any LIVE request, obtain user/vendor permission and resolve the blocked identity, grants, token lifetime/rate policy, audit trust/retention and cancellation/failover requirements. No credential should be pasted into chat.


### M3B-OPERATIONAL-HARDENING actual validation - 2026-10-27

- Full backend regression: **403 passed, 0 failed, 0 skipped** in 230.090 seconds (392 baseline + 11 operational tests). Includes isolated PostgreSQL migrations through 0012, legacy SQLite tests, Midtrans/DOKU/Ruijie mock, bot, inventory and session recovery regressions. A final focused rerun after the token-uncertainty/legacy assertion and role-grant refinements passed all **11 operational tests** in 7.844 seconds.
- Windows spawn: two separate processes consumed one persistent permit with outcomes ALLOW/DENY; a fresh coordinator rejected replay. A child acquired and committed a one-second mock refresh lease, then exited without release; after actual expiry a new owner obtained a larger fence and completed, while the old owner was rejected. Refresh contention with four owners allowed one winner.
- Connection termination inside the transaction rolled back consumption/quota. Simulated commit acknowledgment loss returned DENY even though DB state committed; no token-manager call occurred and replay was rejected. No automatic retry was performed. Audit failure rolled back lease/state; corrupt audit verification blocked before token. These tests are local process/connection recovery, not HA/replica failover certification.
- Transactional NOLOGIN/NOSUPERUSER executor role could append/read audit but not update/delete/truncate, disable triggers, alter approver or clear revocation. Role/grants were rolled back, leaving no persistent role. Owner tampering was detectable in the tested corruption case, but resistance to owner/superuser is NOT claimed.
- Shared mock HTTP 429 persisted a future cooldown; later attempts were denied. Both token transports stopped after one uncertain token POST (timeout/5xx), with no automatic replay.
- Admin frontend: **25 unit passed**, **54 browser passed** (42.4 seconds); typecheck, lint, production build and bundle audit passed. Four public text artifacts scanned. Frontend source was not changed.
- CLI rehearsal exited 0: PASS, MOCK, network_requests=0, fake_http_attempts=7, live_authorized=false, live_verified=false. Previous rejected-plan tests retained zero token access/zero Ruijie wire construction; runtime socket boundary remains hard-blocked.
- Credential-pattern scan of 12 changed source/migration/test/docs files: **zero findings**. No secret/customer-code values printed. Existing TestClient deprecation warnings remain non-failing.
- Migration 0012 ran ONLY in owned isolated test schemas / temporary test databases. No operational or production migration, account/gateway changes, real voucher provisioning, real payment, live token/request, deployment, commit or push.

Final status: **PARTIAL; LIVE BLOCKED**. Individual production approver identity is explicitly BLOCKED. Recommended next step is additional OFFLINE identity-policy/least-privilege transition and real token-cache design, not M3B-LIVE-AUTHORIZATION. Vendor permissions, verified token lifetime/rate limits, audit retention/privileged-insider policy and a trusted individual identity source are still required.


## M3B-IDENTITY-READINESS - OFFLINE ONLY

Status is PARTIAL overall. The individual-authentication implementation, RBAC policy and fake shared-token contract are now executable and testable offline. Production onboarding, authentication exposure, runtime privilege rollout and real token contract remain BLOCKED. No earlier LIVE boundary is relaxed. Existing admin Basic Auth/dashboard remain compatible and cannot issue LIVE approval.

### Audit and architecture decision

Actual sources were read before changes: previous milestone records in this document/DATA_CONTRACTS/DEVELOPMENT, admin_auth and approver_identity, migration 0011/0012, SQLAlchemy metadata, PostgreSQL coordinator, gate, token transports, refresh leases and existing security tests. Basic Auth has a reusable PBKDF2 verifier but only a shared identity. The minimal implementation reuses hash_admin_password/verify_admin_password, PostgreSQL transactions and the existing gate; no JWT/OIDC server, new infrastructure or replacement dashboard is introduced.

IndividualIdentity implements distinct per-user logins against server-owned password hashes/role/scope rows. It starts with ZERO users and has no user-creation, role-grant or default-password API. Only isolated tests insert generated usernames and random passwords. Configuration must be test + MOCK; construction in production is denied. This is not an assertion that a real person's identity has been verified. No local/production account was created or changed.

There is deliberately no newly exposed HTTP login endpoint, auth UI, production session cookie or live issuer. Service-level login/RBAC behavior is implemented, but a real deployment still needs approved individual enrollment, credential delivery/reset, login rate limiting, secure session transport/CSRF policy and assurance/MFA decisions. Existing shared Basic Auth is NOT upgraded into an approver and require_ruijie_approver still always denies. Those exposure/onboarding tasks remain BLOCKED pending operational policy; they must not be inferred from passing fixture logins.

### Identity and RBAC matrix

| Server role | Allowed service operations | Explicit denial |
| --- | --- | --- |
| operator / requestor | Individual login, own-session inspection/logout, request fixed scoped mock read plan | Approve, execute, grant roles |
| approver | Individual login, approve another operator's matching request, revoke another identity within same tenant/network | Self-approval, requestor/executor role escalation, cross-scope actions |
| executor | Individual login, consume an approved mock plan and execute through gated fake transport | Approve, request, grant roles |
| shared Basic administrator | Existing admin read access | Individual approval / LIVE issuance |

Each identity has one server-owned role and scope, active state and auth_epoch. Session tokens are cryptographically random opaque values returned as SecretStr; only SHA-256 digests are stored. Sessions expire after ten minutes by DB time. Approval requests expire after five minutes. All role/active/epoch/session-expiry checks are refreshed from PostgreSQL, including before every fake auth/data dispatch and completion. Logout, deactivation or server-side role/epoch change invalidates existing approval execution immediately on the next check. An already in-flight operation cannot be recalled.

Approval requires three distinct subject IDs. Changing an operator's role to approver does not permit self-approval because the original requester must STILL authenticate as operator. Subject/permission dictionaries returned to a caller have no authority. Execution receives only a server-created IdentityExecution context; the client cannot submit a Python principal to an HTTP route. Forged session tokens or the shared administrator string cannot resolve to an individual.

The optional identity argument to execute_offline_gate performs identity approval consumption BEFORE client/token-manager construction and rechecks on each dispatch. It does not change the legacy fake-only CLI. Identity approval consumption and its identity audit are atomic. PostgreSQL fixture permit consumption and its Ruijie audit remain atomic separately. These two ledgers are not one distributed transaction: a failure between them burns an approval/permit conservatively, never restores it or repeats uncertain work. No production approval or real Ruijie permit is issued. Optional omission is allowed only for compatible fake rehearsals, with LIVE still unconditionally blocked.

Identity audit stores timestamp, subject UUID, fixed action/outcome and request/approval reference UUID. No username, password, session token, digest or provider token is copied to audit. Unknown/unauthenticated denial events use null subject instead of a claimed client identity. Identity audit is append-only by trigger and intentionally separate from the existing per-permit SHA-256 Ruijie audit chain. It is not claimed to inherit that chain or be owner-proof. Denial audit attempts fail closed if unavailable; an unavailable sink cannot log to itself. Approval audit failure rolls back consumption before token access.

### Migration and reproducible privilege recipe

Migration 0013 adds server-owned individuals, digest-only sessions, mock approval state, append-only identity audit and an encrypted fake-token cache table. Identity records have a test_only=true constraint; migration seeds no accounts. Models match migration metadata. It is applied only by tests to owned isolated schemas / temporary SQLite databases, never operational/production schema.

The reusable SQL recipe is backend/sql/ruijie_offline_executor.sql, rendered only after grant_test_executor validates test schema/role names and test/MOCK configuration. It separates owner-only DDL/grants from the NOLOGIN, non-superuser executor. The recipe grants only existing required table/column operations and audit append/read; no access to password, session, identity or approval tables. A cache grant permits encrypted fake entries, not plaintext secrets. Actual role tests prove denied identity/password/session reads, historical audit UPDATE/DELETE/TRUNCATE and trigger changes. Test role/grants are created in transactions and rolled back; no production role is provisioned.

This remains a reproducible TEST recipe, not production installation instructions. Production still needs separate identity-service, approver/revoker, executor and migration roles, reviewed constrained state-transition authority and explicit deployment grants. The previously documented writable consumption-column / DB-owner risks are not magically solved. A DB owner/superuser can change roles, data, triggers or chains. Runtime DB credentials remain unchanged. Do not run the recipe against production or reuse owner credentials as the deployed executor.

### Shared token-cache contract and boundaries

FakeSharedTokenCache composes the existing PostgreSQL fenced refresh lease. acquire is coordinated by FencedMockRefresh; a single owner gets a bounded TTL and increasing fence. publish requires the exact owner/fence, active lease and non-revoked permit; lease completion, mock generation, encrypted cache write and audit commit in the SAME transaction. A stale owner cannot overwrite the new owner's published value. get revalidates permit consumption/revocation and DB cache expiry.

Cache API:

- acquire(permit, owner_uuid, ttl_seconds) -> fencing integer, or DENY/cache-valid;
- publish(permit, owner_uuid, fence, FakeAccessToken) -> atomic publication or DENY;
- get(permit) -> FakeAccessToken or cache miss; missing/wrong key/decrypt failure -> DENY.

Only explicitly synthetic SIMULATION_ values are accepted. FakeAccessToken uses SecretStr and is not connected to RuijieTokenManager, HTTP client, frontend or a real provider response. Encryption uses Fernet with a REQUIRED injected key, generated in memory for tests; no default, hardcoded or environment-enabled production key exists. Raw token values are absent from DB ciphertext/audit. Synthetic cache TTL is 60 seconds; it is NOT a vendor token TTL. Separate workers must receive the same protected key through a future reviewed secret-management design; tests do not establish production key distribution, rotation, metadata replay protection or cache-poisoning resistance against a compromised executor.

No production token storage is activated. A real implementation would need a validated secret store, key ownership/rotation, tenant/host/app/environment cache namespace, authenticated metadata/expiry/fence binding, vendor TTL/refresh semantics and measured quota policy. Existing ambiguous token POST and ambiguous DB commit policies remain DENY with no automatic retry. Unknown vendor values are UNKNOWN/BLOCKED, never copied from fixture TTLs or rate capacity.

### Integrated test scope and readiness

New isolated PostgreSQL tests exercise individual logins; forged/shared identity denial; role escalation/self-approval denial; server role and active/epoch revocation; authentication expiry/logout; tenant/network isolation; identity audit rollback; concurrent identity single-use consumption; integrated gated rehearsal and replay; unavailable DB; production construction denial; reproducible restricted-role grants; concurrent encrypted fake cache publication; stale-owner takeover; missing key and audit failure. Each gate rejection helper patches token-manager get, counts fake wire requests and patches live HTTPTransport: all must stay zero. Existing baseline tests continue to cover runtime socket denial, independent-process permit/lease recovery, ambiguous commit and connection termination.

| Component | Offline status | Production status |
| --- | --- | --- |
| Individual login/RBAC | Implemented with real password verification and server sessions over test users | PARTIAL: onboarding/endpoint/session operational policy absent |
| Gate identity binding | Implemented; pre-token check and per-dispatch revalidation | No LIVE issuer or real execution |
| DB privilege recipe | Reproducible isolated role tests | PARTIAL: production roles/constrained transitions not installed |
| Token cache design | Encrypted fake publication, TTL/fencing, atomic audit tested | BLOCKED: real secret protection/vendor contract not validated |
| Current clients/provenance | Prior MOCK/null/UNKNOWN/MAC masking/unverified contract retained | No live observation or voucher association |

### External prerequisites: decisions still needed

GO for collecting documentation/permissions only, with no credential validation or API call. NO-GO for LIVE execution/permit issuance. Collect from Ruijie: written read-only entitlement; correct region/host and tenant/network identity semantics; permission for identity/topology/inventory/current clients; token issuance/expiry/refresh and ambiguous-outcome policy; real quota/429 guidance; pagination origin/offset and field units/status/timestamps; gateway/firmware capability limitations. Do not assume voucher-client association. Do not request credentials through chat.

Internally confirm named operators/approvers/executors and independent enrollment, role/revocation administration, session transport/MFA policy, production DB role/transition design, audit retention/owner threat model and secret/key lifecycle. Recommended next step is this external-prerequisite and operational-policy review in parallel with remaining OFFLINE exposure/security design, not an automatically enabled M3B-LIVE-AUTHORIZATION.

### File manifest

Created:

- backend/alembic/versions/0013_ruijie_identity_readiness.py
- backend/app/core/individual_identity.py
- backend/app/integrations/ruijie_open_api/fake_token_cache.py
- backend/sql/ruijie_offline_executor.sql
- backend/tests/test_identity_readiness.py

Updated:

- backend/app/db/models.py
- backend/app/integrations/ruijie_open_api/offline_gate.py
- backend/app/integrations/ruijie_open_api/operational_offline.py
- docs/RUIJIE_READ_ONLY_READINESS.md
- docs/DATA_CONTRACTS.md
- docs/DEVELOPMENT.md

Local m3b-identity-*.log files are ignored test artifacts. No frontend, Midtrans, provisioning or existing admin login endpoint was changed.


### M3B-IDENTITY-READINESS actual validation - 2026-10-27

- Full backend: **419 passed, 0 failed, 0 skipped** in 262.932 seconds (403 retained + 16 new identity/cache/privilege tests). Isolated PostgreSQL and existing SQLite migrations through 0013 succeeded in owned test schemas only. No operational/production migration was run.
- Focused identity readiness: **16 passed** in 25.986 seconds. Three generated per-test subjects authenticated individually with reused PBKDF2 password verification; roles and scopes came from server rows. No default/operational account or credential was created.
- Integrated denied contexts (forged/shared Basic, missing approval, invalid role, self-approval, role revocation, expired/revoked authentication, cross-scope, audit/storage failures and replay) retained zero token-manager calls, zero fake wire requests and zero HTTPTransport construction. Login/session expiry is additionally tested directly. Existing independent-process permit/lease recovery and ambiguous commit/socket-denial regressions remain passing.
- Concurrent identity approval consumption allowed one of three contenders. Concurrent fake cache refresh/publication allowed one of four contenders. Stale-owner publication after takeover was rejected; encrypted cache content remained the new owner's value. Cache publication audit failure rolled back cache/lease completion. No plaintext token was present in ciphertext or audit.
- Reproducible SQL recipe was exercised with transactional isolated roles: identity/password/session access and historical audit mutation denied. Roles/grants were rolled back. Privileged-owner resistance and production role rollout are not claimed.
- Frontend: **25 unit passed, 54 browser passed** (32.2 seconds). Typecheck, lint, production build and bundle audit passed; four public text artifacts scanned. No frontend source changed.
- CLI rehearsal: **PASS**, source MOCK, seven fake exchanges, network_requests=0, live_authorized=false, live_verified=false. The individually authenticated gated test also completed in MOCK, with subsequent replay denied.
- Known credential-pattern scan across 11 changed source/migration/test/recipe/docs files: zero findings; no secrets printed. Existing TestClient deprecation warnings remain non-failing.
- Component outcome: individual-auth/RBAC and gate binding PASS offline / PARTIAL for deployment; database recipe PASS offline / PARTIAL for real rollout; shared fake-cache contract PASS offline / BLOCKED for real tokens. Overall **PARTIAL**, Ruijie LIVE **BLOCKED**.
- GO for external prerequisite DOCUMENT/PERMISSION collection only; NO-GO for API access, credential validation, LIVE permit issuance or execution. No Midtrans change, provisioning, operational account change, deployment, commit or push.


## M3B-EXTERNAL-READINESS - documentation only

The [external authorization packet](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md) consolidates the proposed three read-only capabilities, candidate endpoint contracts, vendor questionnaire, privacy/retention decisions, accountable roles and readiness dependencies. It includes an English email DRAFT only; no email was sent. All vendor entitlement/contract assertions remain UNVERIFIED / PENDING_VENDOR, and named operator/production decisions remain pending. Existing code and the saved 419-test backend result were inspected; tests were not rerun and no permit, token, request or migration was executed in this documentation milestone.

Current decision: GO for operator review and document/permission collection only; NO-GO for API access, LIVE smoke execution, real tokens, permit issuance or rollout. The future checklist requires separate vendor evidence, operational readiness, an approved release and explicit execution authorization. Offline validation never implies permission. LIVE remains BLOCKED. No runtime, environment, operational data, Midtrans, provisioning or deployment changes.


## Vendor evidence reconciliation - current continuation

The operator reports credentials/manual delivery and limits in CS261024-0020, and EG310-family manual-based API support in CS261024-0021, both 2026-10-24. Source emails were not found in the reviewed repository; use USER_REPORTED_EVIDENCE / VENDOR_STATED, not verified endpoint access. Record receipt as CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED, not 'awaiting issuance'. The submitted Cloud email/country/contact and original Satuan Brimob Polda Riau application context are recorded in the packet; the BiConnect project, legal owner, operator and account role are not interchangeable. Temporary project-sharing access is not presumed active.

No runtime defect requiring a safe immediate code change was demonstrated. Existing 12-request fixture windows and one-hour mock cooldown handling do not implement a 5,000/day / 24-hour vendor restriction. Actual daily aggregation, reset, error/recovery and token semantics must be clarified before a targeted future delta. No configuration, code, credentials, database, migration, permit, test, email or network operation occurred in this documentation task.

See [section 14](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#14-vendor-evidence-reconciliation-and-next-technical-handoff-current) for evidence/owner distinctions, per-operation smoke plan, work classification, GO/NO-GO and next contract-to-plan acceptance criteria. Section 9 is a follow-up on existing cases, not a duplicate initial application. Historical 419 backend / 25 unit / 54 browser passes and seven fake exchanges are not fresh test evidence. LIVE remains NO-GO until evidence, rollout and explicit operator approval are satisfied.


## M3B Contract-to-Plan Reconciliation - current decision

See [current contract-to-code audit and evidence matrix](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#15-m3b-contract-to-plan-reconciliation-current-audit). The five unique minimum candidate paths occur in a saved local manual, but this is not live entitlement, exact schema certification or a current role/scope grant. Gateway/AP/Switch are separate planned operations on the same device endpoint. The new reader preserves observed_at=null; the legacy milliseconds interpretation of updateTime is not authority for a live timestamp.

Use the exact operator-reported vendor wording "50 concurrent requests per second"; do not assume an algorithm. 5,000/day and 24-hour restriction remain VENDOR_STATED via USER_REPORTED_EVIDENCE, pending original Gmail correspondence and reset/accounting clarifications. No Gmail access was attempted; credential receipt is not disputed and no reissuance is requested. Existing fixture 12/60, local token TTL, 60-second fake cache and one-hour mock cooldown are separate internal policies.

No concrete immediate code fix was justified for the blocked offline runtime. A configuration/daily-budget/token/schema delta is specified conditionally with acceptance criteria, awaiting exact evidence. No source/configuration, operational database, migration, test/rehearsal, permit, network, email or deployment action occurred. Historical 419 backend / 25 unit / 54 browser results are not fresh. Status PARTIAL; LIVE BLOCKED / NO-GO. Next action is a sanitized original-evidence bundle and review of only unanswered existing-case questions, not another open-ended security milestone.


## M4-M6 offline consumer integration handoff (2026-10-28)

Existing Ruijie gates, vendor-evidence classification, read-only DTOs and LIVE socket denial remain unchanged. Voucher operations use only mock inventory/provisioning; operator read intents delegate to existing network reader and fail closed when unavailable. No real token, permit, account operation or credential validation occurred. See [M6 boundaries](M6_EXTERNAL_INTEGRATION_READINESS.md); this note does not supersede pending vendor/operator evidence or grant LIVE permission.
