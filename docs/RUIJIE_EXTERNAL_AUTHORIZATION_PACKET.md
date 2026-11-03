# BiConnect — Ruijie External Authorization Packet

Milestone: M3B-EXTERNAL-READINESS. Prepared: 2026-10-27.

> CURRENT CONTRACT-TO-PLAN AUDIT: see section 15; evidence history remains in section 14. The operator reports that APPID and SECRET KEY were received under CS261024-0020 on 2026-10-24; status CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED. Ticket/limit statements are USER_REPORTED_EVIDENCE of VENDOR_STATED information until original messages are reviewed. Earlier no-response/unknown-field notes describe the information available before this correction, not current credential issuance status. LIVE remains BLOCKED. Section 9 is now a follow-up draft, not a duplicate initial access application.


**DRAFT FOR OPERATOR REVIEW. OFFLINE ONLY. LIVE BLOCKED. NOT AN APPROVAL OR PERMIT.**

External readiness: packet prepared and vendor history reconciled. Previous operator/vendor correspondence is reported in section 14; no email has been sent by Codex. No network request or credential validation occurred in this milestone. Specific entitlement, account role, legal representation, tenant ownership and live device association remain unverified.

## 1. Status vocabulary and evidence rules

Readiness status and evidence confidence are separate:

| Readiness | Meaning |
| --- | --- |
| VERIFIED_OFFLINE | Inspected implementation or recorded mock/isolated-test evidence only; never vendor authorization or live verification |
| PENDING_VENDOR | Written confirmation/documentation/permission must come from an authorized Ruijie representative |
| PENDING_OPERATOR | BiConnect must identify an accountable person or approve an operational/privacy decision |
| PENDING_PRODUCTION_ROLLOUT | A reviewed control exists only offline or needs a separately authorized deployment/configuration change |
| BLOCKED | Operation cannot proceed until dependencies and explicit approvals are satisfied |

Every unconfirmed vendor assertion, entitlement or operational value is **UNVERIFIED**. Unknown values stay UNKNOWN/null; fixture settings are not estimates of vendor limits. A vendor answer must include document/version or ticket reference, responder authority, date, scope, constraints and any expiry. An ambiguous answer keeps the affected capability BLOCKED. Record a response without secrets; do not attach credentials or customer payloads.

## 2. Integration profile

| Item | Current evidence / proposed use | Status / confidence |
| --- | --- | --- |
| Project | BiConnect; hotspot Wi-Fi operations and internal monitoring | VERIFIED_OFFLINE: project/code context |
| Backend | FastAPI with PostgreSQL, existing admin dashboard | VERIFIED_OFFLINE |
| First API purpose | Authorized tenant/network identity, infrastructure inventory, current network-client monitoring for internal administrators | Proposed; PENDING_VENDOR / UNVERIFIED entitlement |
| Execution | No live Ruijie wire can be constructed in the current release; mock handlers only | VERIFIED_OFFLINE |
| Gateway reference | Configuration refers to EG310GH-P-E; model/serial/network association and firmware are NOT verified by a live response | PENDING_OPERATOR + PENDING_VENDOR / UNVERIFIED |
| Proposed network | Local code/configuration uses group ID 8141116, name BiConnect, timezone Asia/Jakarta | VERIFIED_OFFLINE configuration only; ownership/tenant mapping UNVERIFIED |
| Tenant/account identity | No authenticated production tenant identity established | PENDING_OPERATOR + PENDING_VENDOR / UNVERIFIED |
| Legal entity / authorized representative | Not supplied or verified; operator must complete before sending | PENDING_OPERATOR / UNVERIFIED |
| Support recipient / contact channel | Must be selected from an independently verified official Ruijie channel | PENDING_OPERATOR / UNVERIFIED |
| Credentials / device serials | APPID and SECRET KEY received according to operator; values intentionally excluded. No live validation or serial disclosure | CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED; provenance USER_REPORTED_EVIDENCE |

This is a read-only monitoring request, not a request for voucher provisioning, account administration, device configuration, payment integration or public customer access. Existing Midtrans/DOKU integrations are outside scope.

## 3. Minimum operation request and endpoint confirmation matrix

Candidate origin from the locally allowlisted integration: `https://cloud-as.ruijienetworks.com:443`. **Correct regional host, entitlement and current API version remain PENDING_VENDOR / UNVERIFIED.** No URL in this packet has been contacted for this milestone.

The paths/parameters below are implemented assumptions based on saved documentation notes. They are not a statement that this merchant is entitled to call them or that the current vendor service matches the fixtures. All LIVE authorization statuses are BLOCKED.

| ID / capability | Candidate HTTP method and path | Implemented request/response assumptions to confirm | Scope / authorization |
| --- | --- | --- | --- |
| A0 — prerequisite token acquisition | POST `/service/api/oauth20/client/access_token` | Query field `token`; JSON fields `appid`, `secret`; success envelope `code`, `accessToken`. Exact authentication protocol and error semantics need confirmation. | Separate credential-bearing auth permission required; not a business mutation permission. PENDING_VENDOR / UNVERIFIED; LIVE BLOCKED |
| R1 — tenant identity | GET `/service/api/org/account/info` | Query `access_token`; field `defaultTenant`. Confirm whether this identifies the active tenant, default tenant, account or something else. | May expose account-wide metadata. PENDING_VENDOR / UNVERIFIED; LIVE BLOCKED |
| R2 — network identity | GET `/service/api/group/single/tree` | Query `access_token`, `depth=BUILDING`; `groups` / recursive `subGroups`, `groupId`, `name`, `timezone`. No pagination is invented. | Confirm visibility across the tenant and how to restrict approved network scope. PENDING_VENDOR / UNVERIFIED; LIVE BLOCKED |
| R3 — Gateway/AP/Switch inventory | GET `/service/api/maint/devices` | Query `access_token`, `group_id`, `common_type` (`Gateway`, `AP`, `Switch`), `page`, `per_page`; envelope `deviceList`, `totalCount`. Local code interprets `page` as offset; vendor must confirm. | One approved network only. PENDING_VENDOR / UNVERIFIED; LIVE BLOCKED |
| R4 — current network clients | GET `/service/api/open/v1/dev/user/current-user` | Query `access_token`; array-like string values for `group_id` and `page_index`; `page_size`; response `list`, `totalCount`. Confirm wire serialization, index origin and field availability. | Network/client personal data; needs explicit privacy and API permission. PENDING_VENDOR / UNVERIFIED; LIVE BLOCKED |

R1+R2 constitute the identity capability; R3 the infrastructure capability; R4 the current-client capability. Authentication A0 is a separately authorized prerequisite. Request permissions only for these exact operations and approved scope, with no wildcard/admin/mutation permission. Ask whether a less sensitive identity endpoint or narrower tree query exists before accepting tenant-wide visibility.

### Implemented but outside this authorization request

| Candidate operation | Actual code support | Decision |
| --- | --- | --- |
| GET `/service/api/open/auth/voucher/getList/{groupId}` | Allowlist and safe metadata readers; raw payload may contain voucher credentials | Excluded from initial request; PENDING_VENDOR / UNVERIFIED contract; LIVE BLOCKED |
| GET `/service/api/intl/usergroup/list/{groupId}` | Allowlist and user-group reader; local `pageIndex`/`pageSize`, `data`/`count` assumptions | Excluded; no entitlement, units or device-profile meaning inferred |
| GET `/service/api/open/auth/account/getList/{groupId}` | Not dispatchable by new read-only channel; credential-bearing documented example | BLOCKED; do not request or test |
| POST `/logbizagent/logbiz/api/sta/sta_users` | Not dispatchable; history contract is not the initial current-client read | BLOCKED; do not request or test |
| Create/reset/update/delete accounts/vouchers, kick/unbind, provisioning and gateway configuration | Excluded/disabled production adapters | BLOCKED and explicitly outside scope |

The backend routes `/admin/network-devices`, `/admin/network-clients` and `/admin/ruijie-readiness` are BiConnect internal routes, not Ruijie endpoints. Their mock availability is not proof of any vendor entitlement. Voucher monitoring routes must not be used to claim a relationship between current clients and customer vouchers.

## 4. Data inventory and privacy controls

| Data potentially received | Purpose and minimization | Implemented control / outstanding decision |
| --- | --- | --- |
| Tenant/group IDs, names, topology, timezone | Verify authorized scope, reject mismatches | Scope checks offline; topology visibility/ownership PENDING_VENDOR and PENDING_OPERATOR |
| Device ID/serial, name, common type, raw product class, firmware | Infrastructure inventory and compatibility | Do not attach serials to the email; exact model semantics UNVERIFIED; internal access only |
| Device online-status value | Operational display | Raw vendor value kept separately; normalized device status UNKNOWN until enum meaning confirmed |
| Local IP, MAC, client hostname/user-name field, linked AP/gateway reference | Current network-client view only | MAC masked in admin response; IP/hostname are still sensitive and not anonymized; purpose/access approval PENDING_OPERATOR |
| Counts, pagination and timestamps | Interpret snapshot scope/freshness | Missing count stays null; partial snapshot labeled; fetched_at is local retrieval time; observed_at stays null unless supported by verified vendor evidence |
| App credentials / access tokens | Authentication only, if separately authorized later | Never in frontend, logs, audit packet or ordinary support email. No real token acquisition/storage enabled |
| Voucher/account identifiers or credentials | Not required for the three initial capabilities | Excluded; no correlation to voucher ownership inferred from MAC/IP/proximity |

Proposed raw network responses remain transient; no new persistent IP/MAC/hostname tracking is authorized by this packet. Existing audit metadata contains actor/reference IDs, action/outcome, scope, timing and correlation, not raw provider payloads. Offline test artifacts are not customer monitoring history.

Requestor, approver and executor must be separate, server-validated identities. Shared Basic Auth is not approver evidence. Individual identity service is tested offline only: production enrollment, session exposure, role administration and assurance policy are not rolled out. Access to current clients must not be public or reused for customer ownership verification.

## 5. Authorization request and written response record

Ask the authorized Ruijie representative to confirm:

1. That the account owner may use the official OpenAPI for internal monitoring and whether additional agreements, enrollment, subscription or terms apply.
2. The exact regional origin, API version, operations A0/R1/R2/R3/R4 and least-privilege access scopes available to this account.
3. The approved tenant/network boundary and whether identity/tree reads reveal data beyond it; provide a narrower alternative if needed.
4. Whether Gateway/AP/Switch and current clients are supported for the actual account, EG310GH-P-E deployment/firmware and any AP/Switch inventory present. Do not assume devices exist based on a configuration reference.
5. Read-only credentials/scopes, IP allowlisting, issuance, rotation, emergency revocation and a secure credential delivery process. **Do not request credentials in email/chat.**
6. What separate sandbox/test environment or approved bounded verification procedure is available.
7. Approval validity period, conditions, revocation channel, incident contact and written limitations. A generic support response is not automatically an access grant.

| Response field | Current value | Responsible role |
| --- | --- | --- |
| Authorized BiConnect representative / account owner evidence | UNVERIFIED; not supplied | BiConnect operator, named person PENDING_OPERATOR |
| Authorized Ruijie responder / official channel | Kyrie reported in CS261024-0020; original sender/channel/authority not independently verified | Operator to verify original thread; vendor to confirm authority |
| Vendor case/reference, document version and response date | CS261024-0020 / CS261024-0021, 2026-10-24, manual V2.0.3; USER_REPORTED_EVIDENCE until originals reviewed | Operator evidence reviewer / Ruijie support |
| Granted operations, tenant/network/region and constraints | Specific entitlement remains UNVERIFIED; credential receipt is not a scope grant | Authorized vendor representative |
| Grant expiry / revocation / support escalation | UNVERIFIED | Vendor and operator |
| Internal scope/privacy approval and independent approver | UNVERIFIED; no operational approval recorded | BiConnect accountable operator/approver |
| LIVE execution approval | BLOCKED; not requested or issued by this packet | Separate future authorized review |

Record only non-secret evidence references here after operator review. Any serial/tenant document that is sensitive should be exchanged in an approved restricted channel and referenced, not copied into a public repository.

## 6. Contract clarification questionnaire

Most contract details remain **UNVERIFIED / PENDING_VENDOR**. The reported numeric limits and EG310 family statement in section 14 are partially supplied answers, not endpoint-specific authorization or independently validated limits. Reuse those cases instead of repeating an initial application.

| ID | Question / required evidence | Owner / readiness |
| --- | --- | --- |
| C01 | Confirm the regional origin, official API version, endpoint methods and support/deprecation policy for the five candidate calls. Which current official documents apply? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C02 | Confirm app identity fields, query marker semantics, credential type, required headers and transport authentication. Can secrets/tokens be supplied without URL-query exposure? Do not send a secret as the answer. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C03 | What are access-token TTL units, expiry field/clock, renewal margin, revocation behavior and simultaneous token limits? Does new issuance invalidate an older token? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C04 | Is refresh separate from issuance? Which method/path/parameters are authorized? What should happen after a timeout or 5xx when token issuance outcome is unknown? Current code does not automatically repeat uncertain token POST. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C05 | What is the documented distinction between 401, 403, API-level error code and expired/revoked token? Is one explicit renewal after an authentication rejection allowed? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C06 | What quotas apply per app/account/token/tenant/network/endpoint/IP, including bursts, concurrency and sustained windows? Are auth and failed calls counted? Operator reports vendor-stated 50 requests/second, 5,000/day and a 24-hour daily-limit restriction (CS261024-0020); confirm aggregation/reset/error semantics, not a new unknown numeric allowance. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C07 | For HTTP 429, is Retry-After present and in seconds or HTTP-date? Is there an account-wide cooldown, reset header, request cost or escalation rule? What should clients do when guidance is missing/invalid? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C08 | Are tenant/group identifiers numeric or opaque, and what does defaultTenant mean? How should tenant ownership and approved network membership be established without broad account access? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C09 | Confirm array serialization for current clients, index origin, offset versus page number, page-size limits, sorting, count meaning, snapshot consistency and behavior when data changes between pages. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C10 | Confirm success/error envelope and optional/missing/null fields, scalar types, device/client identity uniqueness and duplicate records. Can you provide sanitized response schemas/examples with no credential or customer identifiers? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C11 | Confirm timestamp units, timezone, server clock accuracy, meaning of last-seen versus last-online, update interval and stale/partial snapshots. No observation timestamp is inferred from fetched_at. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C12 | Define onlineStatus enums, productClass versus exact hardware model, common_type values, offline/absence semantics, and whether current clients means authenticated, associated or otherwise observed clients. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C13 | Does the client userName field contain a hostname, account identity or another value? Are IP/MAC/device references optional or masked, and what privacy/use restrictions apply? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C14 | Is there any officially supported proof linking a current client to a voucher/account? This initial request does NOT seek that capability and will keep ASSOCIATION_UNVERIFIED without separate evidence/authorization. | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C15 | What firmware/cloud/account limitations affect the actual gateway and any AP/Switch devices? Which fields can legitimately be UNKNOWN? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |
| C16 | What vendor security, retention, geographic processing, audit or incident-reporting requirements apply to these responses? | Ruijie API/support representative (name UNVERIFIED); PENDING_VENDOR |

## 7. Logging and retention policy worksheet

Implemented offline: credential/query redaction, sanitized errors, safe typed audit fields, masked admin MAC, no live socket constructor, audit rollback on failure, ambiguous-result default DENY. These controls have not been certified against production proxies/APM, real identity enrollment or vendor data.

Proposed policy for operator approval:

- Never log request URLs with credential queries, Authorization headers, passwords, session values, access tokens or raw provider bodies. No request/response capture in ordinary support tickets.
- Keep raw network telemetry transient and out of durable audit by default. Do not persist full MAC/IP/hostnames or export them to external analytics without a separate approved purpose and retention policy.
- Record only necessary scope, actor IDs, approval reference, operation ID, safe outcome/count/completeness and correlation/timestamps in restricted audit.
- Duration, access list, deletion/rotation, backup lifetime and incident exceptions are **UNVERIFIED / PENDING_OPERATOR**, subject to vendor/legal requirements. No arbitrary number of retention days is invented.
- Database owner/superuser can bypass local audit safeguards. Production least privilege, external integrity/anchoring decision, key lifecycle, backup protection and monitoring are **PENDING_PRODUCTION_ROLLOUT**, not solved by offline hash-chain tests.
- Real token-cache storage remains BLOCKED until vendor contract and secret-protection/metadata-binding design are reviewed. Fixture cache TTL, lease TTL and request budget are not production policy.

## 8. Evidence and dependency matrix

Owners are accountable roles, not invented named people. Assignment of actual people remains PENDING_OPERATOR.

| ID / requirement | Evidence or outstanding deliverable | Owner | Readiness / confidence |
| --- | --- | --- | --- |
| E01 — runtime socket block | http_transport.py rejects absent fake wire; boundary regression | BiConnect backend/security reviewer | VERIFIED_OFFLINE only |
| E02 — minimum plan | read_only_policy.py, preflight.py, network_readers.py | BiConnect integration engineer | VERIFIED_OFFLINE implementation; vendor contract UNVERIFIED |
| E03 — identity/RBAC | individual_identity.py and identity tests; test-only enrollment | BiConnect auth owner | VERIFIED_OFFLINE; actual onboarding PENDING_PRODUCTION_ROLLOUT |
| E04 — permit/audit/coordination | shared_offline.py, operational tests, migrations 0011–0013 | BiConnect backend/database owner | VERIFIED_OFFLINE; production grants PENDING_PRODUCTION_ROLLOUT |
| E05 — fake encrypted token cache | fake_token_cache.py and fencing tests | BiConnect security/backend owner | VERIFIED_OFFLINE; real protection BLOCKED |
| E06 — regression baseline | Recorded 419 backend / 25 unit / 54 browser passes; see provenance below | BiConnect test reviewer | VERIFIED_OFFLINE historical evidence, not new tests or live evidence |
| V01 — entitlement/terms/allowed scope | Written vendor decision and applicable terms | Authorized Ruijie API/support contact | PENDING_VENDOR / UNVERIFIED |
| V02 — authentication/token semantics | Responses C02–C05, secure issuance/revocation procedure | Ruijie API/security contact | PENDING_VENDOR / UNVERIFIED |
| V03 — quota/429 | Responses C06–C07 | Ruijie API contact | PENDING_VENDOR / UNVERIFIED |
| V04 — endpoint/schema/field semantics | Responses C01, C08–C15 | Ruijie API/product contact | PENDING_VENDOR / UNVERIFIED |
| V05 — privacy/retention constraints | Response C16 and any applicable terms | Ruijie contact + BiConnect privacy owner | PENDING_VENDOR / UNVERIFIED |
| O01 — representation/tenant ownership | Named representative, authorization to operate stated scope | BiConnect accountable operator | PENDING_OPERATOR / UNVERIFIED |
| O02 — operator/approver/executor assignment | Individual enrollment, permissions, revocation/session policy | BiConnect accountable operator/security owner | PENDING_OPERATOR / UNVERIFIED |
| O03 — data processing policy | Purpose, access, retention, backup and incident policy | BiConnect privacy/security owner | PENDING_OPERATOR / UNVERIFIED |
| O04 — approved vendor communication | Official recipient/channel, redacted packet and attachments reviewed | BiConnect authorized representative | PENDING_OPERATOR / UNVERIFIED |
| P01 — operational controls rollout | Reviewed identity exposure, DB roles/transitions, audit/key policy | BiConnect deployment/security owner | PENDING_PRODUCTION_ROLLOUT |
| P02 — real-token design | Verified vendor contract, secure key distribution/rotation and cache binding | BiConnect security/backend owner | BLOCKED by V02/V03/P01 |
| G01 — future LIVE smoke authorization | Independent explicit approval with scope/time/request limits | BiConnect operator/approver + vendor as required | BLOCKED; not issued |

Evidence provenance: internal notes cite a saved Ruijie Cloud API manual V2.0.3 with section references 2.1.1, 2.1.3, 2.2.1, 2.6.1.1 and 3.0. Its current applicability was NOT revalidated through a website or API for this milestone. Local source and [readiness history](RUIJIE_READ_ONLY_READINESS.md), [data contracts](DATA_CONTRACTS.md), [development guide](DEVELOPMENT.md) were inspected. The saved backend `m3b-identity-regression.log` ends with 419 tests / OK; frontend counts are historical recorded results. No tests/rehearsal were rerun here, because this is a documentation-only milestone with no permit issuance or database activity.

## 9. Context follow-up draft - NOT SENT (current concise draft in section 15)

Historical context draft; use only the current concise follow-up in section 15 after reviewing originals, not two separate emails. This supersedes the initial access-request wording. Do not duplicate the October 24 application or October 26 questions. Use only after the operator reviews originals, confirms recipient/authority and removes questions already answered. All vendor statements below are based on USER_REPORTED_EVIDENCE; no secrets are reproduced.

**To:** [Verified official contact for the existing cases - operator to confirm]

**Subject:** Follow-up on CS261024-0020 / CS261024-0021 - BiConnect read-only scope and contract clarification

Dear Kyrie / Ruijie Support Team,

Thank you for your assistance on October 24, 2026. Our records, pending operator reconciliation with the original correspondence, indicate that APPID and SECRET KEY and the Ruijie Cloud API Reference Manual V2.0.3 were provided under CS261024-0020. We are not requesting duplicate credentials or a new initial application. Please do not include secret values in an ordinary email reply.

We understand the reported limits to be a "50 concurrent requests per second" and a maximum of 5,000 requests per day, with a 24-hour restriction after reaching the daily limit. These are vendor-stated limits; we have not independently validated them against the live API. We also understand CS261024-0021 to state that the EG310 family supports the functionality documented in the reference manual, not that every desired operation is separately authorized.

For context:

- **Project:** BiConnect, the software project preparing internal read-only monitoring.
- **Original request context / Customer Name:** Satuan Brimob Polda Riau was the context of the earlier application; the operator must confirm the exact account holder and authority to use these credentials for BiConnect. These identities are not assumed interchangeable.
- **Cloud Email:** sandimorea953@gmail.com (operator-supplied account submitted in the earlier application).
- **Country:** Indonesia (operator supplied).
- **Application contact:** Sandi Morea (operator supplied; authorized signatory/delegation still requires review).
- **User Role:** Not yet verified; we need to confirm the actual Ruijie Cloud role and scope of account-owner authorization.
- **Device model:** Reyee EG310GH-P-E (operator supplied; actual network association and firmware not live verified).
- **API Purpose:** Only tenant/network identity, one page each of Gateway/AP/Switch inventory, and one page of current network clients within a specifically authorized network. No voucher/client ownership association will be inferred.

Before any live test, could you help us resolve only the remaining points not already answered in these cases?

1. Confirm whether the existing account/credential grant covers these three capabilities for BiConnect and the exact permitted tenant/network/region. Please clarify the relationship to the original application context and whether new account-owner consent is needed. Any previous temporary project-sharing access must not be assumed active.
2. Confirm current host/method/schema applicability for GET /service/api/org/account/info, GET /service/api/group/single/tree, GET /service/api/maint/devices and GET /service/api/open/v1/dev/user/current-user. Authentication is a separate prerequisite; please confirm POST /service/api/oauth20/client/access_token without requesting credential reissuance.
3. Clarify token expiry/units, refresh versus reissuance, concurrency/invalidation, revocation and what to do after uncertain timeout/5xx. Our implementation does not automatically repeat an uncertain token POST.
4. Clarify whether the stated limits aggregate by app/account/tenant/network/IP and whether authentication, retries and failed requests count; daily reset/timezone/rolling-window rules; and exactly when the 24-hour restriction starts/ends, which calls it blocks and how it is indicated. Confirm 429/Retry-After behavior; please do not treat offline fixture budgets as vendor quota.
5. Clarify pagination origin and offset/page semantics, array serialization, count consistency, optional/null fields, status enums, timestamp units/freshness, product-model fields and current-client semantics. Sanitized schemas are sufficient; no secrets/customer identifiers are needed.

Our October 26 follow-up separately asked about EG310GH-P-E Voucher Management compatibility, Kick Offline and MAC unbinding without resetting quota, usage history or expiry. Those questions remain pending unless the original thread contains specific answers. They are NOT part of the proposed first read-only smoke test and must not imply permission for reset, kick, unbind, provisioning or account changes.

No live Ruijie calls or production token validation have been performed by this integration. The runtime socket boundary remains disabled. Please respond through the existing verified support channel with the case/document reference, exact scope/conditions and any authorization expiry or revocation process. We will provide necessary ownership evidence through an approved restricted channel after operator review, without sending secrets, serials or customer records in this draft.

A written clarification will be reviewed with the account owner; it will not automatically activate LIVE. We will still require a separate explicit internal authorization and an approved runtime release before a bounded test.

Kind regards,

Sandi Morea - application contact (operator-reported)

[Authorized signatory / delegation and business contact to be confirmed before sending]

**Review state:** existing ticket history must be checked; Cloud Email/Country/contact are USER_REPORTED_EVIDENCE, not independently verified originals. Customer/legal owner, actual Cloud role, credential applicability and recipient/authority remain PENDING_OPERATOR/PENDING_VENDOR. This draft has not been sent by Codex. No API credential value is included.

## 10. Future LIVE smoke-test GO / NO-GO checklist

All items below are currently unchecked. Unchecked, expired, contradictory or unverified mandatory items mean NO-GO. Offline tests alone cannot change this decision.

- [ ] Operator has reviewed the packet, named an authorized representative and independently verified the official vendor contact.
- [ ] Vendor entitlement/terms, exact origin/API version, permitted A0/R1/R2/R3/R4 scope and permission for tenant-wide identity metadata are evidenced in writing.
- [ ] Real tenant/network ownership, gateway/firmware applicability and all required identifiers are verified via an approved channel.
- [ ] Token issuance/expiry/refresh/revocation and ambiguous-outcome policy are confirmed; a safe credential-handling procedure is approved without sharing secrets in chat/email.
- [ ] Vendor quotas, request concurrency, Retry-After/cooldown and conservative operational ceilings are confirmed and reviewed. Fixture values are not reused as vendor facts.
- [ ] Pagination/schema/status/timestamp questions affecting the first page are resolved or explicitly excluded with UNKNOWN/null handling; client-to-voucher association remains unverified/excluded.
- [ ] Client-data purpose, restricted access, retention/backups, logging/APM/proxy redaction and incident handling are approved.
- [ ] Individual operator/approver/executor enrollment, role revocation, separation of duties and session assurance are operationally verified.
- [ ] Runtime database roles/transitions, durable audit, key lifecycle and real-token cache design are reviewed and separately authorized for rollout.
- [ ] A separately reviewed release provides a non-bypassable real executor; the current socket block is NOT removed merely by setting flags or receiving this document.
- [ ] Fresh relevant offline regressions and explicit no-secret/denied-before-token evidence are reviewed for that exact release.
- [ ] A separate signed/recorded internal execution decision identifies named requestor/approver/executor, exact plan, scope, host, short TTL, request/deadline limits, audit destination, abort/revocation conditions and execution window.
- [ ] The operator explicitly authorizes ONE bounded run after all gates above, with no wildcard scope, no mutation and no automatic retry of ambiguous work.

Only after a future authorized release and explicit decision: identity first; then one first page each of Gateway/AP/Switch; then one current-client page if privacy permission covers it. Stop on any failed identity/scope, revoked/expired authorization, audit/storage failure, unresolved schema or rate/uncertain outcome. Do not expand pages, enable polling, publish data or infer voucher associations automatically.

**Current decision: GO for operator review and permission/document collection only. NO-GO for live smoke test, token acquisition, permit issuance, rollout or any network request.**

## 11. Concrete handoff

1. Operator fills only verified representative/recipient/ownership references and reviews redaction; leave all other unknowns explicitly UNVERIFIED.
2. Operator chooses whether to manually send the section 9 FOLLOW-UP through the existing verified case channel; do not repeat an initial application. This document does not send or authorize an automatic message.
3. Reconcile the existing cases and October 26 thread first; record only unanswered/new vendor clarifications against C01–C16 and V01–V05, including evidence reference, responder authority and any limits/expiry. An answer is not automatically a permission grant.
4. Resolve operator and rollout dependencies O01–O04/P01–P02 offline; review any proposed implementation changes separately.
5. Reassess the checklist; request a distinct execution decision only when every mandatory prerequisite is satisfied. Until then, retain LIVE BLOCKED.


## 12. Documentation-only completion evidence

Four documentation files were checked locally. All five minimum candidate path strings (authentication plus identity/network/inventory/current clients) matched the inspected local policy; all five readiness categories were present; relative Markdown links resolved with zero missing targets; known credential-pattern scanning found zero findings. No credential/private environment file was read by this check. This is a limited pattern/content check, not proof of vendor contract validity or complete secret-detection coverage.

Only this packet and additive references in RUIJIE_READ_ONLY_READINESS.md, DATA_CONTRACTS.md and DEVELOPMENT.md were written. Runtime code, configuration, migrations and operational data were not changed. No tests, fake-permit rehearsal, network request, token acquisition, permit issuance, email sending, deployment, commit or push were performed. Historical test counts remain explicitly historical.

External readiness at handoff: PENDING_OPERATOR review/identity/channel decisions and PENDING_VENDOR entitlement/contract response. Production prerequisites remain pending rollout; future LIVE smoke test is BLOCKED / NO-GO.


## 13. M3B-VENDOR-AUTHORIZATION-PREPARATION (historical preparation; superseded where corrected by section 14)

Status: PENDING_OPERATOR / PENDING_VENDOR. LIVE BLOCKED. This is a documentation-only revision of section 9, not a new security milestone, API request or email send. Five application fields below are required by the current task; their presence does not assert that a current vendor form has been independently verified.

### Completeness audit and field verification

Historical audit before operator correction: the prior email described the read-only purpose, candidate endpoints and vendor questions, but omitted an explicit Customer Name / Cloud Email / Country / User Role block. Section 9 now contains all five fields and separates locally established project intent from unconfirmed account identity and vendor permissions. A read-only search of project Markdown documentation did not establish verified values for the four account fields. No private environment, cloud session or credential source was accessed.

| Field | Verified information available | Required operator action / evidence | Current status |
| --- | --- | --- | --- |
| Customer Name | BiConnect is the software project; original request context Satuan Brimob Polda Riau is USER_REPORTED_EVIDENCE, not established legal account-holder identity | Verify the account holder and delegation for BiConnect against the original application | PENDING_OPERATOR; legal/account identity UNVERIFIED |
| Cloud Email | sandimorea953@gmail.com; submitted account reported by operator | Review original submitted application and disclosure authority | USER_REPORTED_EVIDENCE / PENDING_OPERATOR |
| Country | Indonesia, supplied explicitly by operator | Reconcile against the original application; not inferred from timezone | USER_REPORTED_EVIDENCE / PENDING_OPERATOR |
| User Role | No verified actual Ruijie Cloud account role or delegated API-request authority | Confirm actual Cloud role and account-owner authorization. This is NOT the internal operator/approver/executor RBAC role and must not be inferred from dashboard access | UNVERIFIED / PENDING_OPERATOR |
| API Purpose | User-approved task scope: internal tenant/network identity, device inventory and current network-client monitoring | Approve final purpose wording, tenant/network scope and privacy use; vendor must separately confirm entitlement | Purpose established locally; operator sign-off PENDING_OPERATOR; entitlement UNVERIFIED / PENDING_VENDOR |

Do not add guessed values to make the draft look complete. Account details can be completed by the operator in a private send copy; the repository may retain placeholders and non-sensitive verification references. Cloud Email is account information, not a password, but still must not be published or disclosed without review.

### Pre-send document and attachment checklist

No attachments have been collected or automatically selected. Include only the minimum required by an official recipient and approved by the operator.

- [ ] Verified official recipient/channel and representative/signatory are recorded; do not invent a vendor email address.
- [ ] All five fields are reviewed; Customer Name/Cloud Email/Country/User Role match the appropriate account records and no placeholder remains in the send copy.
- [ ] Internal authorization to represent the account owner is available. Supply a sanitized ownership/registration reference or delegated authority statement only if required, through the approved channel.
- [ ] If account evidence is requested, prepare a cropped/redacted account-profile record showing only needed fields. No password, token, QR login, session cookie, secret key, full browser headers or unrelated personal data may be included.
- [ ] Provide a concise purpose/scope summary of only the three initial capabilities. A sanitized extract from sections 3/4/6 may be used; do not attach the full internal packet by default.
- [ ] Tenant/network ownership evidence is checked internally. Supply only verified necessary identifiers after explicit disclosure review; local configured group IDs are not ownership evidence.
- [ ] Gateway model/firmware evidence is included only if requested and verified. No invented serial or unreviewed inventory export; serial disclosure requires an appropriate restricted channel.
- [ ] Privacy/logging/retention summary is accurately labeled implemented offline versus proposed/pending; no unsupported compliance or legal assertion.
- [ ] Any offline-test summary is explicitly historical MOCK evidence, not a vendor authorization or successful live API result. Do not attach raw logs.
- [ ] Recipient authenticity, file metadata, redaction, attachment names and final body are reviewed by the authorized operator.
- [ ] Operator explicitly decides whether/when to send manually. This milestone does not send email or authorize API execution.

Never include .env files, source secrets, DB connection strings, token-cache ciphertext, encryption keys, customer voucher codes/passwords, client IP/MAC/hostname exports or payment/customer records. Do not submit identity documents or contracts unless a genuine vendor requirement and safe handling process have been established.

### Vendor response record template - copy per response/question

Leave every unknown blank as UNVERIFIED; no response has been received in this milestone.

| Record field | Value to complete |
| --- | --- |
| Record ID / related questions | [UNVERIFIED - link to C01-C16 and V01-V05 as applicable] |
| Official case/ticket reference | [UNVERIFIED] |
| Response received date/time and timezone | [UNVERIFIED] |
| Responder name, role and verified official channel | [UNVERIFIED] |
| Authority to grant access versus provide documentation | [UNVERIFIED - documentation guidance is not an access grant] |
| Sanitized answer / document title, version, section | [UNVERIFIED - no credentials or raw customer payload] |
| Approved customer/account scope reference | [UNVERIFIED - restricted evidence reference only] |
| Exact host/region, method/path and permission scopes | [UNVERIFIED] |
| Token/expiry/refresh or rate/quota/429 semantics | [UNVERIFIED - record only supported answers, units and conditions] |
| Pagination/schema/status/timestamp semantics | [UNVERIFIED] |
| Restrictions, conditions, grant expiry and revocation | [UNVERIFIED] |
| Gaps / contradictions / follow-up questions | [UNVERIFIED] |
| BiConnect reviewer, review date and evidence location | [UNVERIFIED - operator assigns named reviewer] |
| Requirement disposition | PENDING_VENDOR until evidence is reviewed; no automatic status upgrade |
| Internal operator decision / next action | PENDING_OPERATOR; LIVE remains BLOCKED |

For each statement distinguish: written access grant; documentation clarification; conditional/pending approval; rejected/unsupported capability; or unanswered question. Verify the responder's authority before marking entitlement confirmed. Preserve original evidence in a restricted location, reference it without secret values, and record superseded answers/expiry. A positive vendor response alone does not satisfy the existing live GO/NO-GO checklist.

### Operator decisions required before sending

1. Fill and verify Customer Name, Cloud Email, Country and actual Cloud User Role; confirm representation authority.
2. Approve the precise three-capability API Purpose and intended tenant/network/data use.
3. Verify recipient, signatory, business contact and any requested supporting documents.
4. Approve disclosure/redaction and choose the manual sending channel/time.
5. Assign an owner to record vendor answers and follow up on missing contract details. Keep LIVE BLOCKED and PENDING_VENDOR while awaiting reviewed evidence.


Documentation validation for this revision: five mandatory fields present; three-operation scope preserved; attachment checklist and vendor-response template present; local links resolved; known credential-pattern scan found zero matches. Account identity values were not invented. Only this Markdown packet changed. No application code/configuration, security feature, database, migration, network request, token, email, deployment, commit or push was involved. Status remains PENDING_OPERATOR / PENDING_VENDOR, LIVE BLOCKED. Existing historical test counts were not rerun or re-certified for this documentation-only task.


## 14. Vendor evidence reconciliation and next technical handoff (current)

This section supersedes outdated initial-application/no-credentials/no-numeric-limits assumptions above while preserving their historical decision context. Current status: CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED; specific permission PENDING_OPERATOR/PENDING_VENDOR; operational rollout PENDING_PRODUCTION_ROLLOUT; LIVE BLOCKED / NO-GO. Receipt is not validation, entitlement for all endpoints or proof of delegated authority.

### Evidence vocabulary

| Label | Exact meaning here |
| --- | --- |
| VERIFIED_IN_REPOSITORY | The specified source code, document or historical local log was inspected; never proof of a vendor grant |
| USER_REPORTED_EVIDENCE | Supplied in the latest operator instruction; original messages not available in the reviewed repository |
| VENDOR_STATED | Reported vendor assertion, with source provenance stated separately; not independently measured in production |
| CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED | APPID and SECRET KEY reported as delivered; neither value read, reproduced or tested here |
| PENDING_OPERATOR | Named owner/operator must verify representation, scope or an operational decision |
| PENDING_VENDOR | A specific clarification/grant remains unanswered or original proof must be reconciled |
| PENDING_PRODUCTION_ROLLOUT | Offline control exists, but real deployment/configuration/identity/key handling has not been authorized or implemented |
| BLOCKED | No action crossing the live boundary is permitted |

### Corrected vendor evidence register

| ID / date / reference | Reported fact | Provenance and current disposition |
| --- | --- | --- |
| VE01 / 2026-10-24 / CS261024-0020 | Ruijie representative Kyrie provided APPID, SECRET KEY and API Reference Manual V2.0.3 | USER_REPORTED_EVIDENCE; credential state CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED. Do NOT request duplicate issuance; no credential value belongs in this packet |
| VE02 / same case | Vendor wording "50 concurrent requests per second" and maximum 5,000 requests/day; 24-hour restriction after reaching daily limit | VENDOR_STATED, provenance USER_REPORTED_EVIDENCE. Not independently validated. Aggregation, reset/timezone, which attempts count, enforcement response and restriction start/end remain PENDING_VENDOR |
| VE03 / 2026-10-24 / CS261024-0021 | EG310 family supports APIs according to functionality in the official reference manual | VENDOR_STATED, provenance USER_REPORTED_EVIDENCE. Not specific confirmation of every EG310GH-P-E endpoint, firmware or permission |
| VE04 / 2026-10-26 / follow-up | Questions sent about Voucher Management compatibility, Kick Offline and MAC unbinding without resetting quota/usage/expiry | USER_REPORTED_EVIDENCE of questions sent. Specific answers PENDING_VENDOR; all three are outside the first monitoring smoke plan |
| VE05 / submitted application | Cloud Email sandimorea953@gmail.com; Country Indonesia; application contact Sandi Morea; model Reyee EG310GH-P-E | USER_REPORTED_EVIDENCE. Record supplied facts, but original submitted application and actual account/network association still need review |
| VE06 / application context | Prior request concerned Satuan Brimob Polda Riau; software project is BiConnect | USER_REPORTED_EVIDENCE. Legal/customer/account-owner/authorized-operator relationship and credential applicability PENDING_OPERATOR/PENDING_VENDOR; do not describe the project as interchangeable with or owned/endorsed by that organization |
| VE07 / actual Cloud User Role, scope and project sharing | Account role not verified; no verified current temporary sharing grant or complete production authorization scope | PENDING_OPERATOR/PENDING_VENDOR. Do not infer ownership, delegation or active sharing from credential delivery |
| VE08 / local repository | Offline sources, test-only guards and historical backend log ending 419 tests OK are present | VERIFIED_IN_REPOSITORY only. This task ran no tests, permit fixture, token manager, migration or API |

The repository search found no original .eml/.msg vendor correspondence or matching case evidence in reviewed project documents before reconciliation. Existing docs reference a saved local V2.0.3 HTML manual outside the project; this is not the original delivery email or proof of access scope. No Gmail/other mailbox, cloud session, private environment file or credential store was accessed. The absence of mail files is a search limitation, not a claim that the operator lacks the original messages.

Required source evidence to attach/reference securely, without publishing secrets:

1. Original 2026-10-24 CS261024-0020 response with sender/header/date/case context, delivered-credential fact and rate-limit wording. REDACT all APPID/SECRET/access-token values before repository use; preserve originals only in an operator-controlled restricted store.
2. Original 2026-10-24 CS261024-0021 EG310-family statement and its exact manual/firmware/capability qualifiers.
3. Original submitted application identifying customer context, account email, country, actual applicant and authority; role/owner evidence if available.
4. 2026-10-26 outgoing follow-up and every subsequent answer, if any. Do not resend questions already specifically answered.
5. Any project-sharing/delegation approval, expiry/revocation record and current ownership evidence. Historical temporary access is not current access.
6. The delivered manual's version/file provenance and relevant sections; sanitize examples rather than copying sample credential/customer data.

### Account, project and identity separation

| Concept | Current recorded information | What is NOT established |
| --- | --- | --- |
| Software project | BiConnect | Legal/customer identity or ownership of a third-party cloud account |
| Earlier request context | Satuan Brimob Polda Riau (USER_REPORTED_EVIDENCE) | Interchangeability with BiConnect; endorsement; legal authority to reuse a grant |
| Application contact | Sandi Morea (USER_REPORTED_EVIDENCE) | Account-owner status, legal signatory authority or Cloud role |
| Submitted Cloud account | sandimorea953@gmail.com (USER_REPORTED_EVIDENCE) | Current role, tenant identity, network delegation or current shared-project access |
| Country / device model | Indonesia / Reyee EG310GH-P-E (USER_REPORTED_EVIDENCE) | Current firmware, active inventory membership or universal API compatibility |
| Internal approver/executor | Offline role/session implementation exists | Named production role assignments or authorization from the Cloud account owner |

### Actual implementation readiness versus corrected evidence

| Component / source | Inspected current behavior | Classification / next dependency |
| --- | --- | --- |
| http_transport.py / legacy client.py | Socket constructor absent; only injected mock wire; authentication/data channels separated; uncertain token POST is not auto-retried | VERIFIED_IN_REPOSITORY. Preserve boundary; no code correction needed now |
| read_only_policy.py / read_only_client.py | Fixed candidate host and GET path/query allowlist; scope bootstrap checks configured network plus defaultTenant | VERIFIED_IN_REPOSITORY assumptions. Vendor must confirm host/tenant semantics; operator must confirm real approved scope. No flag change now |
| offline_gate.py / individual_identity.py | Plan-first gate, test-only individual sessions/RBAC, distinct identities, TTL/revocation/single use; no LIVE issuer | VERIFIED_IN_REPOSITORY. Production enrollment/exposure and real operator approval PENDING_PRODUCTION_ROLLOUT |
| shared_offline.py / audit migration 0011-0013 | Transactional fixture permit consumption, request reservations, audit/hash chain verification and shared cooldown | VERIFIED_IN_REPOSITORY. Real constrained state-transition roles/retention and rollout pending |
| Rate policy | Default fixture reservation capacity 12 per 60-second window; configurable only in test coordinator. No 5,000/day counter exists | Reported 50/second and 5,000/day are NEW vendor evidence, not implemented production limits. Daily aggregation/uncertain request accounting need clarified contract before targeted future changes |
| 429 handling | Shared mock cooldown; parser persists delays up to 3,600 seconds, larger/invalid values revoke the mock run | Fail-closed offline, but not a 24-hour restriction/resume mechanism. Future persistence of a daily lockout requires verified semantics; do not silently raise limits or claim solved |
| RuijieTokenManager / fake_token_cache.py | Real manager is process-local; fixture cache encrypted with required injected test key, DB TTL/fencing and simulated values | Credential receipt does not verify token lifetime or enable cache. Real token TTL/refresh/cache secret/namespace/rotation design PENDING_VENDOR / PENDING_PRODUCTION_ROLLOUT |
| network_readers.py | Typed inventory/current-client shapes; masked MAC; missing counts/times remain null/UNKNOWN; vendor online enum not guessed | Schema exists offline. Live schema/status/pagination/observation semantics PENDING_VENDOR |
| API response provenance | Actual fake wire yields MOCK; current clients remain ASSOCIATION_UNVERIFIED with no voucher/account reference | VERIFIED_IN_REPOSITORY; credential receipt does not upgrade any source or association |

No directly necessary implementation defect was demonstrated for an OFFLINE, hard-blocked release. Code changes and configuration changes are unnecessary in this task. The missing daily quota/restriction behavior is an identified future live-readiness gap, not a reason to speculate about contract semantics or activate transport now.

### Minimal future controlled plan - NOT EXECUTABLE / NO-GO

Common proposed envelope, requiring future approvals: one operator-controlled run, no polling, concurrency one; one first page of size five for each inventory class and current clients. The base success path is seven wire exchanges: one auth, tenant identity, network tree, three inventory pages, one client page. The historical mock ceiling of 12 attempts / 120 seconds is a planning reference, NOT an approved vendor or operational budget. Every auth/read/retry must count toward the final verified budget. Do not assume unused daily allowance when other applications or uncertain prior outcomes may count. Unknown budget or daily lockout state means NO-GO. No implementation or test of a live quota occurs here.

A0 - authentication prerequisite:

- Candidate method/path: POST /service/api/oauth20/client/access_token, approved regional host only. Existing code uses query marker and JSON appid/secret; fields/protocol need original manual plus vendor confirmation. Credential values remain server-only and are not read in this task.
- Scope/sensitivity: authorized app/account, explicit permission to acquire token; highest secret sensitivity, no query/header/body logging.
- Expected shape/budget: candidate code/accessToken success envelope; one acquisition in base seven-call plan, no automatic uncertain retry. TTL/cache lifetime stays UNKNOWN until verified.
- Approval/success: credential applicability to BiConnect, actual account role, secure secret handling and independent operator/approver/executor authorization established; result parsed without logging token. Credential receipt alone is insufficient.
- Failure/recovery: stop on auth rejection, missing schema, storage/audit failure, expired approval or uncertain outcome. Do not reacquire repeatedly, reset permits or assume rollback of a vendor-side issuance. Inspect safe audit/state only; new attempt needs a separately reviewed decision.

R1/R2 - tenant/network identity:

- GET /service/api/org/account/info and GET /service/api/group/single/tree, access_token per candidate contract, depth=BUILDING for tree. No invented pagination; two base calls.
- Scope/sensitivity: confirmed tenant plus approved network; tree may expose wider topology, requiring separate permission or a narrower official alternative. Local group 8141116/name BiConnect/timezone Asia/Jakarta is a configured expectation, NOT ownership evidence.
- Expected schema: defaultTenant and groups/subGroups with groupId/name/timezone; defaultTenant-to-active-tenant meaning remains PENDING_VENDOR.
- Success: match an explicitly approved tenant/network using confirmed identifier semantics. Required approval: cloud owner/delegate, operator scope decision, vendor entitlement. Missing/ambiguous identity blocks every subsequent read.
- Failure/recovery: mismatch, unexpected schema, permission failure or partial scope proof -> stop, preserve restricted audit and invalidate the run; never auto-switch network or broaden permissions. Reads have no intended data rollback; their quota and permit consumption must not be reversed as if no request happened.

R3 - one first page each of Gateway/AP/Switch inventory:

- GET /service/api/maint/devices; candidate access_token, group_id, common_type Gateway/AP/Switch, page=0, per_page=5. Three base calls; page-as-offset and maximum size PENDING_VENDOR, no automatic next page.
- Scope/sensitivity: one approved network; serial/name/local IP/MAC/firmware are sensitive operational data. Keep raw responses transient, mask admin MAC, exclude raw values from audit.
- Expected schema: deviceList and nullable totalCount; rows may contain serialNumber/name/commonType/groupId/productClass/onlineStatus/softwareVersion/localIp/mac. Exact types/enum/model meanings need official evidence.
- Success: valid scoped shape and honest pagination/completeness; unknown optional status/model fields remain UNKNOWN/null if allowed by the reviewed contract. EG310-family support does not prove actual AP/Switch existence or each row's device compatibility.
- Required approval/dependencies: vendor endpoint/scope applicability, actual inventory authorization, retention/access policy, verified quota accounting. A schema/scope/auth/429/budget/audit failure stops the run; no fallback to mock as live evidence, no mutation or deletion to recover.

R4 - current network clients:

- GET /service/api/open/v1/dev/user/current-user; candidate access_token, group_id=['approved group'], page_index=['0'], page_size=5. One base call; array serialization and pagination origin PENDING_VENDOR.
- Scope/sensitivity: one approved network, client IP/MAC/hostname or userName and linked AP/gateway; explicit privacy approval required. Never infer voucher ownership or customer account association.
- Expected schema: list plus nullable totalCount; linkedDevice/deviceName/ip/mac/userName are optional candidate fields. Vendor must define associated versus authenticated/current semantics, identity uniqueness and timing.
- Success: typed scoped snapshot, masked MAC, ASSOCIATION_UNVERIFIED, fetched_at as retrieval time, observed_at null unless a verified vendor timestamp is supplied. Missing records do not prove OFFLINE; partial page is not total active-client count.
- Failure/recovery: stop on schema/role/scope/privacy/quota uncertainty; do not follow history POST, query accounts or correlate vouchers to compensate. No data rollback is needed for a successful read, but quota/approval consumption and uncertain outcomes remain recorded. No automatic replay/resume after ambiguity.

For ALL operations, reported daily restriction is a stop condition requiring clarified vendor recovery/reset rules, not permission to probe the API repeatedly. Device reset, session kick, MAC unbinding, account changes, voucher creation and provisioning are absent from this first plan.

### Outstanding work classification

| Item | Classification | Action now / boundary |
| --- | --- | --- |
| Reconcile ticket/identity/limit wording; follow-up draft; per-operation plan | Can be completed offline now | Completed in documentation; no feature/security milestone added |
| Review redacted originals and relevant manual sections | Can be completed offline when supplied; requires operator disclosure approval | Obtain restricted non-secret evidence references; no mailbox or live API access by Codex |
| Confirm app/account/tenant/network entitlement and token/schema contract | Requires vendor clarification | Existing-case follow-up, not a duplicate initial API application |
| Clarify 50/s, 5,000/day, 24-hour restriction semantics | Requires vendor clarification | Record as VENDOR_STATED via USER_REPORTED_EVIDENCE; do not treat as tested production behavior |
| Confirm named owner/delegation/user role and original organization versus project | Requires operator approval; vendor clarification if grant is scoped to another entity | No inference from contact email, APPID receipt or temporary sharing |
| Production identity/session/role deployment, secret injection, DB grants, real-token cache | Requires production configuration and reviewed rollout | PENDING_PRODUCTION_ROLLOUT; no config change or migration now |
| Daily usage ledger, cross-worker daily stop/resume and 24-hour lockout | Requires clarified vendor contract, then targeted code work offline | Record exact blocker; do not start another generic hardening milestone |
| Real tenant matching, actual device/current-client response and credential functionality | Requires LIVE access and separate explicit approval | BLOCKED; cannot resolve with fixtures |
| Voucher creation, account mutation, kick/unbind and quota-preserving recovery | Not necessary for initial read-only monitoring | PENDING_VENDOR for separate questions; remain outside this smoke plan |

### Current GO / NO-GO and next justified milestone

- [ ] Redacted CS261024-0020/0021 originals and October 26 thread are reviewed and linked to exact assertions; receipt status is not downgraded to 'not issued'.
- [ ] Original customer context, legal/account owner, Sandi Morea's delegated authority, actual Cloud role, active sharing and applicability to BiConnect are confirmed.
- [ ] Exact A0/R1/R2/R3/R4 host/method/tenant/network permission and required schema/identity semantics are confirmed in authoritative evidence.
- [ ] Rate aggregation/reset/accounting and 24-hour restriction/recovery rules are understood; unknown current daily budget stops the plan.
- [ ] Token TTL/refresh/revocation/uncertainty and secret/key controls are reviewed without a live credential test.
- [ ] Operator approves privacy/retention and named independent identities; production roles and non-bypassable executor have a reviewed rollout plan.
- [ ] Any contract-driven implementation delta is completed offline and fresh relevant tests reviewed for that release.
- [ ] A separate explicit operator execution approval specifies one bounded run, scope/window/limits/audit/abort policy. None is issued here.

Current decision: NO-GO LIVE technically AND operationally; GO only for evidence reconciliation and operator-reviewed follow-up on existing cases. Credential delivery improves receipt evidence but does not resolve permission, implementation/rollout or operational authorization.

Next milestone: **Ruijie Contract-to-Plan Reconciliation (OFFLINE)**. Acceptance: redacted original ticket facts and relevant manual sections linked to every A0/R1/R2/R3/R4 assumption; owner/role/scope distinction recorded; token and daily restriction semantics resolved or individually BLOCKED; an exact configuration/code delta and reviewed request budget specified; no live calls/credentials printed; only demonstrated contract gaps receive minimal offline tests. If originals or answers are unavailable, complete the remaining matrix and stop with PENDING_OPERATOR/PENDING_VENDOR rather than fabricate a contract or repeat credential issuance.


### Reconciliation completion / validation record

Current workspace audit: C:/Users/CYBORG/BiConnect is not a Git repository; git status returned that fact. No .git initialization, staging, commit or push occurred. No immediate child project repository was found in the inspected top-level directories. docs/AI_AGENT_HANDOVER.md does not exist; no replacement was created. Repository baseline is therefore recorded by inspected files/logs, not an unverified branch/commit hash.

Four existing documents were updated. Relative links and current section-14 anchors resolved with zero missing targets; all five minimum candidate endpoint references matched local read_only_policy constants; required provenance states and corrected case/limit facts were present; known credential-pattern scanning returned zero findings. Contradictions were reviewed by distinguishing current correction notices from historical notes and replacing the active initial-application draft with an existing-case follow-up. No credential value or private environment was read for these checks.

Source audit covered transport/token/auth/plan/scoping, test-only identity RBAC, PostgreSQL permit/audit/quota/cooldown, fake encrypted cache and typed inventory/client normalization. No specific runtime defect needing an immediate safe fix was demonstrated; code/configuration changes were unnecessary. No runtime tests or rehearsals were executed. 419 backend, 25 frontend unit, 54 browser and seven fake exchanges remain HISTORICAL evidence, not fresh validation. There were zero Ruijie requests/token acquisitions/permits/email sends, no operational DB access/migration, and no deployment or operational account/voucher/payment changes in this task.

Handoff: evidence reconciliation documentation COMPLETE; original-message verification, legal/account-role/scope decisions PENDING_OPERATOR/PENDING_VENDOR; rollout PENDING_PRODUCTION_ROLLOUT; controlled LIVE smoke test remains NO-GO technically and operationally. Stop before live boundary.


## 15. M3B Contract-to-Plan Reconciliation (current audit)

Status: PARTIAL. Safe offline reconciliation is complete; exact vendor/operator-dependent contract acceptance remains BLOCKED. No new generic security milestone is proposed. This section is the current handoff, with section 14 retained as the preceding evidence reconciliation.

### Audit baseline and source register

- S1: the four existing readiness documents were read. The workspace was searched recursively for .git directories/files, excluding dependency/build/cache trees; none was found. No repository was initialized. This does not claim inspection inside excluded third-party directories or of an external publication checkout.
- S2: saved local `C:/Users/CYBORG/Downloads/Ruijie Cloud Document Center.html` was available and read as static data only. SHA-256: `be22bc98dd233c2eeee57ae552085c05b76abd6c72554511a3459457f35e946d`. The five unique minimum candidate paths and relevant field labels occur in the saved material. The saved page includes script-embedded text: script execution was NOT used. Path/label presence is not exact response-schema validation, current applicability, entitlement or proof that the delivered attachment is the same file.
- S3: [policy](../backend/app/integrations/ruijie_open_api/read_only_policy.py), [read-only client](../backend/app/integrations/ruijie_open_api/read_only_client.py), [network readers](../backend/app/integrations/ruijie_open_api/network_readers.py), [legacy models](../backend/app/integrations/ruijie_open_api/models.py), [token manager](../backend/app/integrations/ruijie_open_api/client.py), [HTTP transport](../backend/app/integrations/ruijie_open_api/http_transport.py), [gate](../backend/app/integrations/ruijie_open_api/offline_gate.py), [coordinator](../backend/app/integrations/ruijie_open_api/shared_offline.py), [identity service](../backend/app/core/individual_identity.py), [lease/integrity helper](../backend/app/integrations/ruijie_open_api/operational_offline.py) and [fake cache](../backend/app/integrations/ruijie_open_api/fake_token_cache.py) were inspected as source, without importing/running the application.
- S4: relevant source tests were inspected: [transport](../backend/tests/test_read_only_transport.py), [boundary](../backend/tests/test_ruijie_production_boundary.py), [identity](../backend/tests/test_identity_readiness.py); historical local backend log still records 419 tests / OK. No tests, rehearsal, permit issuance or database access occurred in this task. Prior 25 frontend unit / 54 browser and seven fake exchanges remain historical, not fresh results.
- S5: operator reports originals are stored in Gmail, not in the repository. No Gmail connector/browser/mailbox was accessed; approved mailbox access is NOT inferred from knowing its email address. CS261024-0020/0021 and the October 26 thread remain USER_REPORTED_EVIDENCE until redacted original text/headers or an approved evidence reference is supplied. No new credential application is needed.

### Exact reported vendor wording and remaining uncertainty

CS261024-0020 (2026-10-24): credentials/manual received, CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED. Numeric statements are VENDOR_STATED via USER_REPORTED_EVIDENCE: **"50 concurrent requests per second"**, maximum **5,000/day**, **24-hour restriction after the daily limit is reached**. Do NOT turn the first phrase into a confirmed requests-per-second algorithm, 50 simultaneous in-flight calls, per-IP quota or burst allowance. Reset boundaries, shared accounting, restriction response/start/end and counting of retries/auth/failed/uncertain calls remain PENDING_VENDOR.

CS261024-0021 supplies only the reported EG310-family/module statement. It does not establish endpoint-specific support/authorization for the actual Reyee EG310GH-P-E network or firmware. The October 26 Voucher Management/Kick Offline/MAC Unbinding questions have already been sent; answers are not supplied here and those operations are outside the initial plan.

### Endpoint contract-to-code matrix

Host H = candidate `https://cloud-as.ruijienetworks.com:443`, fixed in policy but not newly confirmed for this account/region. Every data operation below uses candidate `access_token` query authentication acquired through a separately authorized token POST. Token values are never documented. Scope G = locally configured group 8141116 / BiConnect / Asia/Jakarta, not ownership proof. All LIVE rows remain BLOCKED.

| ID / purpose | HTTP method, host and path | Scope / sensitive data | Request contract in code | Contract/code evidence and gap |
| --- | --- | --- | --- | --- |
| I1 tenant identity | GET H `/service/api/org/account/info` | App/account-wide identity; account/tenant metadata | access_token only | Local manual path; earlier manual section 2.1.3; code scope bootstrap reads defaultTenant. Active/default tenant meaning and actual grant PENDING_VENDOR |
| I2 network identity | GET H `/service/api/group/single/tree` | Tenant topology; potentially broader than G | access_token, depth=BUILDING | Local manual path/labels and section 2.2.1 notes; recursive groups/subGroups expected. Whole-tenant visibility permission/narrow alternative PENDING_VENDOR |
| D1 Gateway inventory | GET H `/service/api/maint/devices` | G; serial/name/IP/MAC, firmware and infrastructure state | group_id=G, common_type=Gateway, page=0, per_page=5 in proposed plan | Local manual path and section 2.6.1.1 notes; new reader supports category. Exact account/device/firmware applicability and pagination/schema pending |
| D2 AP inventory | GET H `/service/api/maint/devices` | G; AP identifiers/IP/MAC/firmware; AP existence not assumed | group_id=G, common_type=AP, page=0, per_page=5 | Same candidate endpoint, distinct category. Do not infer AP inventory from a gateway-family response; support/schema pending |
| D3 Switch inventory | GET H `/service/api/maint/devices` | G; switch identifiers/IP/MAC/firmware; switch existence not assumed | group_id=G, common_type=Switch, page=0, per_page=5 | Same candidate endpoint, distinct category. Category casing and availability require confirmation; support/schema pending |
| C1 current network clients | GET H `/service/api/open/v1/dev/user/current-user` | G; client IP/MAC/userName and linked infrastructure; personal/network information | group_id=[str(G)], page_index=['0'], page_size=5; httpx emits a single key/value for each singleton list | Local manual path/labels, section 3.0 notes; singleton array encoding and origin/meaning pending. Client presence is not voucher identity |

The actual HTTP query contains the numeric configured group, not a literal G. Proposed first pages are internal planning choices, not verified vendor page-size/index rules. For I1/I2, identity bootstrap itself may expose more than G; do not pretend the local group check scopes the vendor's whole response.

| Operation | Response schema EXPECTED BY CODE, not certified vendor contract | Pagination | Timestamp / status behavior | Rate assumptions / compliance conclusion |
| --- | --- | --- | --- | --- |
| I1 | Top-level numeric code=0; defaultTenant converted to string and compared with expected tenant | No pagination invented | No vendor observation time derived; no status mapping | One base call; pre-token authorization plus separate identity grant required. Structural assumption implemented; semantic match UNVERIFIED |
| I2 | code=0; groups list, recursive subGroups; exactly matching groupId/name/timezone in bootstrap | Recursive tree, no auto-page request | Model timezone is not proof of data freshness or cloud region | One base call. Matches local/manual notes, broader visibility and actual tree schema not authorized/verified |
| D1 | code=0, deviceList list; nullable integer totalCount; rows projected to serialNumber/name/commonType/groupId/localIp/mac/productClass/onlineStatus/softwareVersion | page interpreted as OFFSET in current code; per_page size; no automatic next page | product_class remains raw; product_model null; normalized status UNKNOWN, raw vendor_online_status separate; observed_at null | One base call. UNKNOWN counts never become zero; exact schema/offset/enum must be confirmed |
| D2 | Same deviceList/totalCount shape, requested_device_type=AP | Same offset interpretation; independent first page | Same UNKNOWN/null rules; absence of a returned AP is not a general outage diagnosis | One base call. No AP-specific live proof |
| D3 | Same deviceList/totalCount shape, requested_device_type=Switch | Same offset interpretation; independent first page | Same UNKNOWN/null rules; no model/capacity guesses | One base call. No Switch-specific live proof |
| C1 | code=0, list; nullable totalCount; optional ip/mac/userName/deviceName/linkedDevice are parsed/projected | Code converts page_index * page_size to normalized offset; index origin and request encoding need vendor confirmation | Returned current-client rows labeled ONLINE, not a verified authenticated-voucher session. New reader keeps observed_at null and ASSOCIATION_UNVERIFIED; absence never proves OFFLINE | One base call. userName meaning, current/associated/authenticated distinction, timestamp units and count consistency UNVERIFIED |

A0 authentication prerequisite: POST H `/service/api/oauth20/client/access_token`, candidate query marker plus JSON appid/secret field names, expected code/accessToken envelope. Path is in saved manual/local policy, not proof of account entitlement or token contract. No request is executed. One nominal call; timeout/transport failure/5xx yields an uncertain outcome and no automatic POST replay. No supported live refresh path is enabled.

Concrete compatibility observations:

- Legacy mock RuijieOpenApiClient does not allow the inventory path; the NEW RuijieReadOnlyHttpClient / RuijieNetworkInventoryReader implements D1/D2/D3. A future approved executor must choose the intended client rather than assuming all legacy readers have inventory support.
- New current-client projection deliberately ignores inferred vendor observation time. Legacy ClientPresence.observed_at assumes updateTime milliseconds; that legacy computation must not be reused as evidence for a future live timestamp without contract proof. No change is needed to current blocked/new-route null behavior.
- Allowlisting a path means code will consider a fake request, not that the API is entitled/supported. Credential receipt, saved-manual text and successful mocks are three distinct evidence categories.

### Token and budget reconciliation

| Item | Evidence / value | Actual implementation | Decision / dependency |
| --- | --- | --- | --- |
| Vendor limit phrase | "50 concurrent requests per second"; VENDOR_STATED via USER_REPORTED_EVIDENCE | Not modeled as a production vendor algorithm | Clarify concurrency versus time-window counting and aggregation; do not change limiter now |
| Daily limit | 5,000/day, same provenance | No daily request ledger/counter | Reset clock/window, other consumers, auth/retry/failure counting and uncertain prior calls PENDING_VENDOR/PENDING_OPERATOR |
| Daily restriction | 24 hours after threshold, same provenance | No durable 24-hour restriction lifecycle | Start/end and affected operations/response/recovery PENDING_VENDOR. Reaching unknown allowance is NO-GO, not permission to probe |
| Internal fixture scope budget | 12 allowances/60-second window by default; source inspected | PostgreSQL reserves each permit's full maximum atomically; configurable test capacity/window; no refund after uncertainty | VERIFIED_OFFLINE policy, NOT a vendor quota; do not translate 60 seconds into daily reset rules |
| Gate plan budget | Base seven calls = A0 + I1 + I2 + D1 + D2 + D3 + C1; ceiling <=12 fake attempts, deadline <=120s | Entire plan validated before token; run is sequential; actual fake attempts counted before delegate | VERIFIED_OFFLINE. Fresh operational max, quota headroom and other consumers need approval; do not assert seven remaining calls are available |
| Shared HTTP 429 | Vendor Retry-After semantics PENDING_VENDOR | Fixture wrapper persists parsed cooldown up to 3,600 seconds; invalid/longer delays revoke the mock run; transport can retry a known rejection only with bounded short delay | Offline fail-closed, NOT vendor daily reset/recovery support. No automatic resume after daily restriction |
| Token lifetime | Actual tenant token expiry UNKNOWN | Local RuijieTokenManager configured TTL 3,600s, margin 30s, process lock/cache; these are implementation settings | Prior manual/default references are not tenant-specific proof; confirm expiry field/units/renewal before changing configuration |
| Refresh | Actual issuance/refresh/invalidation semantics UNKNOWN | One explicit renewal after auth rejection; no enabled credential-bearing GET refresh endpoint; uncertain POST never auto-replayed | Vendor must confirm which mechanism is authorized and the error/retry contract |
| Fake cache | Synthetic values encrypted under a required injected test key, TTL 60s | Publication/lease completion/audit atomic; no vendor-token integration | VERIFIED_OFFLINE; real namespace/key/TTL/metadata protection PENDING_PRODUCTION_ROLLOUT and vendor contract |
| Lease/fencing | Mock lease 1..30s; increasing fence; recovery tested historically | Stale owner cannot publish after takeover; bounded DB transactions, no network while locked | VERIFIED_OFFLINE only; does not prove safe real token reissuance after an uncertain provider outcome |

### Requirement evidence matrix

| Requirement | Source | Evidence Status | Code Status | Gap | Owner | Next Action |
| --- | --- | --- | --- | --- | --- | --- |
| Credentials delivered | Operator, CS261024-0020 | USER_REPORTED_EVIDENCE / VENDOR_STATED | No live secret use | Original delivery evidence absent | Operator evidence owner | Supply a REDACTED reference, never credential values; no reissuance request |
| Family support | Operator, CS261024-0021 | USER_REPORTED_EVIDENCE / VENDOR_STATED | Mock readers only | Specific operation/account/firmware grant absent | Vendor API team / operator | Reconcile original qualification and per-operation support |
| I1 tenant identity | S2, section 2.1.3 notes, S3 | VERIFIED_OFFLINE path/code; PENDING_VENDOR semantics | Bootstrap implemented | defaultTenant and actual tenant authority | Vendor / account owner | Resolve identifier semantics and approved tenant |
| I2 network identity | S2, section 2.2.1 notes, S3 | VERIFIED_OFFLINE path/code; PENDING_VENDOR | Recursive check implemented | Tree visibility/ownership/region | Vendor / account owner | Confirm narrow scope or approved broader identity read |
| D1 Gateway | S2, section 2.6.1.1 notes, S3 | VERIFIED_OFFLINE; PENDING_VENDOR | New category reader implemented | Exact shape/offset/support for deployment | Vendor / integration owner | Map sanitized response contract to fields and type rules |
| D2 AP | Same local sources | VERIFIED_OFFLINE; PENDING_VENDOR | AP category implemented | Actual inventory/support not established | Vendor / network owner | Confirm AP endpoint/category semantics, do not infer existence |
| D3 Switch | Same local sources | VERIFIED_OFFLINE; PENDING_VENDOR | Switch category implemented | Actual inventory/support not established | Vendor / network owner | Confirm Switch category and allowed visibility |
| C1 current clients | S2 section 3.0 notes, S3 | VERIFIED_OFFLINE; PENDING_VENDOR | Masked/unverified projection implemented | Array encoding, status/time/count semantics | Vendor / privacy owner | Confirm sanitized schema and client-data purpose |
| 50 wording / 5,000 daily / 24h | Operator, CS261024-0020 | VENDOR_STATED via USER_REPORTED_EVIDENCE | Fixture quota/cooldown only | Aggregation/reset/accounting/recovery | Vendor / integration owner | Resolve exact policy before any daily-limiter delta |
| Token expiry / refresh | S2 notes and S3; original ticket not available | PENDING_VENDOR | Process-local manager; fake cache only | Tenant TTL/invalidations/uncertain issuance | Vendor / security owner | Confirm authoritative contract and then specify configuration |
| Owner versus software project | Latest operator correction / section 14 | USER_REPORTED_EVIDENCE / PENDING_OPERATOR | Role implementation cannot prove legal delegation | Brimob request context not interchangeable with BiConnect | Account owner / operator | Verify legal/account holder, user role and current sharing |
| Named production identity / DB grants | S3, section 14, historical S4 | VERIFIED_OFFLINE / PENDING_PRODUCTION_ROLLOUT | Test-only and hard-disabled | Actual enrollment/grant/secret policy | Operator/security owner | Review operational rollout, not another generic security feature |
| Actual response and credential validity | No live source | BLOCKED | Socket denied | Needs authorized external execution | Operator/approver / vendor | No action until all contract and execution gates clear |
| Voucher/Kick/MAC questions | October 26 follow-up, operator | USER_REPORTED_EVIDENCE / PENDING_VENDOR | Out of initial plan | Specific answers absent | Vendor | Do not duplicate or include in initial smoke plan |

Original Gmail messages needed: (1) CS261024-0020 original sender/date/case and rate-limit wording plus REDACTED delivery fact; (2) CS261024-0021 exact module/support statement; (3) submitted account/application/authority context; (4) October 26 sent questions and subsequent answers, if any; (5) any current sharing/delegation evidence with expiry. Operator must provide sanitized copies or approve a specific access mechanism; this task neither accesses Gmail nor requests secret values.

### Minimal implementation delta and acceptance criteria

1. KEEP UNCHANGED now: runtime hard denial, method/host/path allowlist, pre-token plan checks, per-request identity/scope validation, masking/redaction, UNKNOWN/null provenance, single-use audit transactions and fake lease/cache. No concrete defect requiring a safe immediate code change was demonstrated for this OFFLINE release.
2. CONFIGURATION ONLY, after proof: approved tenant/network/name/timezone/region and server credential references, verified token-cache lifetime and operational limits. Accept only exact evidence-linked values, no guessed Cloud role or reused fixture constants. If the fixed network/host differs from the approved scope, a reviewed code-policy delta is needed, not just flags.
3. UNSUPPORTED production behavior: daily shared counter and durable 24-hour restriction/reset; full real-token cache and operator rollout. These are real gaps, but their exact implementation waits for reset/accounting/token semantics. Acceptance of a later targeted change: independent workers cannot exceed confirmed budget or clear a restriction early; ambiguous outcomes spend/hold budget without automatic replay; tests use isolated DB and fake time/transport and cover day-boundary/restart cases.
4. CONDITIONAL schema/pagination delta: change only a documented mismatch in response fields, types, category values, singleton-array wire encoding or offset/index rules. Acceptance: exact sanitized vendor/manual evidence linked to each rule; incomplete/duplicate/unknown data rejected or marked honestly; relevant tests pass without live traffic. Current source registrations alone do not establish a mismatch.
5. LIVE boundary: a future executor change must REQUIRE identity, shared coordination, scope plan and audit rather than rely on optional fake-rehearsal parameters. Real deployment, secret lifecycle, role policy and explicit short-lived operational authorization remain required. Acceptance is reviewed release evidence, not simply setting LIVE=true or obtaining credentials.

No code, configuration, migrations or existing operational data is changed in this milestone. All safe document work is complete; unresolvable contract/authority dependencies stop further implementation.

### Current concise follow-up - DRAFT ONLY / NOT SENT

To: [Operator-verified existing Ruijie case channel]

Subject: CS261024-0020 / CS261024-0021 - remaining read-only contract questions

Dear Kyrie / Ruijie Support Team,

Thank you for the credentials/manual and guidance already provided on October 24. We are reconciling the existing cases and are not submitting a new credential application. Before sending this follow-up, our operator will check the original threads and remove any question already answered.

For BiConnect's proposed initial read-only checks only (tenant/network identity, Gateway/AP/Switch inventory and current network clients), could you clarify the remaining points, with the applicable manual section or case reference?

1. Token expiry units/lifetime and refresh versus reissuance, concurrent-token invalidation, revocation and handling of uncertain token POST completion.
2. Exact pagination/index origin and singleton-array encoding, success/error schema, optional/null fields and timestamp/status semantics for the identity, devices and current-user endpoints listed in our existing packet. Please confirm individual endpoint/account/firmware applicability, not only family-level API support.
3. We recorded the wording "50 concurrent requests per second", maximum 5,000/day and a 24-hour restriction. Does the first phrase limit in-flight calls, time-window requests or both? How are usage scope, auth/retries/errors, reset/timezone/rolling window and restriction start/end/error/recovery handled?
4. The precise account role and tenant/network/region permission covered by the existing credential grant, and whether the prior Satuan Brimob Polda Riau request context/delegation authorizes the BiConnect software project. We do not assume prior temporary sharing is still valid.

Our October 26 voucher/kick/unbind questions remain a separate thread outside this first read-only scope; we are not repeating them here or requesting those actions. No live API or token test has been performed. Please do not include credential values, raw customer data or serial numbers in the reply; approved scope and sanitized documentation are sufficient.

We will review your response with the account owner. It will not automatically authorize or activate LIVE.

Kind regards,
Sandi Morea - application contact (operator reported; authorized signatory/delegation to be reviewed)

Send state: PENDING_OPERATOR. All supposedly unanswered items remain PENDING_VENDOR because originals are not available here; review them first to avoid duplicate follow-ups. No email was sent.

### GO / NO-GO and stop point

LIVE remains NO-GO. Mandatory checks: original evidence reviewed; actual account role/owner/delegation and active scope verified; exact A0/I1/I2/D1/D2/D3/C1 contract accepted; token expiry/refresh and daily/concurrency/restriction rules resolved; budget across other consumers known; named independent identities/privacy/secret/DB rollout reviewed; any evidence-driven code delta tested offline; approved non-bypassable runtime release; and separate explicit operator approval for one bounded run. Credential receipt, a documented family capability and historical 419/25/54 tests do not satisfy those checks.

ONE next action: operator provides a redacted source-evidence bundle for CS261024-0020/0021 and the October 26 thread (or explicitly approves a specific mailbox access mechanism), so the matrix can be closed against originals and only truly unanswered points followed up. Do not begin another generic milestone or speculative rate/token implementation while that evidence is unavailable.


### Contract-to-plan validation and completion

Four documentation files were updated, preserving historical decisions and identifying section 15 as current. Static validation found zero missing relative links, source-file targets or section anchors and zero known credential-pattern matches. The matrix contains six focused read-operation rows and five unique minimum path references including auth, checked against local policy. Exact requested evidence columns and all required status labels were verified. Code/model/test sources and historical logs were inspected, but no application module, runtime test, fake permit/rehearsal, Gmail, network/API, operational DB, migration or email action was executed. No source/configuration/security control changed; no secret values were printed.

The saved local HTML document was read as data, including static embedded text, without running scripts. Its path/label presence does not certify exact endpoint schema, current entitlement or the original vendor email. The first text-only extraction omitted script-embedded content; no absence-of-contract conclusion was taken from that extraction. Source evidence remains scoped as documented above.

Milestone outcome: PARTIAL because original vendor/authority evidence and semantic contract remain unavailable, not because unbounded new security work is required. Documentation/code audit and conditional minimal implementation plan are complete. LIVE remains BLOCKED / NO-GO; stop here until operator/vendor evidence is provided. Historical 419 backend / 25 unit / 54 browser passes are unchanged claims about previous runs, not this task's validation.
