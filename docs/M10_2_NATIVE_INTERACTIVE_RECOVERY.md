# M10.2 — Native interactive integration recovery

M10.3 follow-up: [dedicated webhook integration and capture guide](M10_3_WEBHOOK_INTEGRATION.md). The operator now reports provider confirmation of native entitlement and webhook-only Meta raw replies. The inner parser, signed durable inbox and isolated capture preparation are added; full raw envelope/context evidence and new operational authorization remain pending. M10.2's1001-test outcome below is preserved, not relabeled as LIVE verification.

**M10_2_PROVIDER_PENDING**. Local validation is **M10_2_OFFLINE_PASS**, all29checks passed; no LIVE worker, real send, production webhook change or permit issuance is authorized/performed by this milestone. M10/M10.1 evidence is preserved.

## Audit and verified boundaries

Repository uses Chat API `chat.api.co.id/api/v1/public`, Bearer credentials and the configured phone-number ID, matching [Messages](https://docs.api.co.id/chat-api/messages/). Outbound list/button fields and limits remain validated by M10's typed wire contract. Current [Webhooks](https://docs.api.co.id/chat-api/webhooks/) and [Conversations](https://docs.api.co.id/chat-api/conversations/) examples do not establish the native selected-ID envelope. No official native Postman/support payload or locally stored native selection evidence was found in the inspected integration/tests/docs. Existing persisted pilot content was not decrypted to search for unrelated customer data.

Account Connected and GET authorization do not establish native entitlement. `PendingProviderContract` supports documented TEXT and fails closed for native selections. No Meta envelope is substituted. Internal LIST_REPLY/BUTTON_REPLY fixtures are explicitly labeled NOT_VENDOR_ENVELOPE. This is **INBOUND_CONTRACT_PENDING**, not proof of provider rejection or lack of capability.

GET-only preflight at **2026-10-31T02:11:29.345395Z** confirmed account HTTP200, approved sender/identity match and Connected, configured tester match, webhook list HTTP200/Disabled, and12historical inbound messages with complete pagination. Root sender mode staysMOCK, pollingOFF and native_enabled false. Evidence: `backend/.private/m10-2-readonly-preflight.json`. Native entitlement remains UNVERIFIED: those GET results do not prove interactive send permission. Official-domain searches for list_reply/button_reply and a Chat API Postman collection returned no further evidence; absence in that search is not proof no vendor resource exists.

The official [Account contract](https://docs.api.co.id/chat-api/account/) distinguishes record `id` (used as `whatsapp_phone_number_id` when sending) from Meta's `phone_number_id`. A further GET at02:24:22UTC confirmed configuration uses the Chat API record ID, not the Meta ID; only booleans were recorded in `backend/.private/m10-2-phone-id-check.json`. No identifier value was printed. The inspected account contract does not establish native entitlement.

## Implemented architecture

`native_information.py` is a pure navigation allowlist with no direct payment, order, provisioning or transaction-database imports. It composes the same typed native list/button wire shape used by the provider adapter. Main menu has eight services; catalog uses all eight authoritative PACKAGES. Detail includes correct integer price, duration, device cap and 5Mbps; 140/190GB remain MOCK ONLY for fulfillment. Numeric fallback retains the saved legacy catalog ordering: Paket →2→14HARI_50GB. Native actions use a separate context-bound `ni.` namespace, so a simulator purchase button cannot be replayed into LIVE.

Allowed: greeting/menu, package list/detail, back/menu, informational help. Beli Paket and purchase-related main-menu choices return an informational refusal without creating anything. Confirm/payment/refund/reset/unbind/free text outside scope are denied server-side. Context TTL is ten minutes; reply type, allowed ID and current context are checked. No quota/activation/device values are invented.

`api_co_id_native_pilot.py` prepares a real HTTP path by specializing the existing native adapter, preserving the official POST payload, Bearer auth, recipient check, wire limits, window validation, timeout and no automatic retry. All exercised HTTP requests use MockTransport. The real branch is present but cannot pass the installed runtime gate while provider evidence is pending. Runtime rejects fake contracts/transports, requires development environment, modePILOT, explicit native enablement and a valid fresh scoped permit. An environment flag alone cannot authorize sending. No production credential/token validation was performed.

`NativePilotSender.send_native()` cannot be called directly. A claim must be atomically reserved, then consumed exactly once by `send_claim()` before the HTTP call. No database transaction is held across HTTP. HTTP200 gives only PROVIDER_ACCEPTED; delivered/read remain unknown until an authenticated scoped receipt is reconciled. Receipt updates are an internal tested hook, not a claim that native provider delivery mapping is verified. Parent text transport and its safe pre-attempt fallback remain unchanged; the native pilot never issues an automatic text fallback after a send attempt.

## Permit and worker scope

Scope: `NATIVE_INTERACTIVE_INFORMATION_ONLY`. Private envelope contains a UUID, starts_at/expires_at (aware timestamps, maximum1200seconds), max_outbound exactly8, sender/recipient/phoneID, current approval and consent references. Envelope has HMAC-SHA256 over canonical sorted JSON, purpose-separated with `native-permit-v1:`, using the existing private queue key. This is a private operator control, not a new remote login/approval service. No permit issuer or real signed permit is provided/executed. References must match private server configuration and must document a new actual authorization; M10.1/M8.9 are not reused.

`BICONNECT_API_CO_ID_NATIVE_ENABLED=false` is added only to `.env.example` and defaults false. Actual `.env`, Fernet key and historical permit/checkpoint are unchanged. CLI requires a private permit path and explicit start flag. With current installed contract, it fails before creating a real client/store or arming anything.

The worker is bounded by both the permit's absolute expiry and a maximum1200second duration. Poll interval15–60seconds, cooldown10seconds. Session start fence is persisted once, not refreshed by restart; historical events at/before fence are ignored. Budget counts every reserved attempt, including rejection, pre-send uncertainty and ambiguous outcomes, conservatively at most8. Normal stop, operator stop, opt-out, budget exhaustion and failure persist terminal state. A closed permit cannot be rearmed; an interrupted nonterminal session retains its fence/state/budget. No automatic next session.

Legacy PollStore/launcher retain their three-attempt limit unchanged. Native CLI uses the same host-local worker lock plus existing cross-provider sender lease. Separate native SQLite storage is used, not historical polling tables or operational PostgreSQL. This is local-host coordination, not a multi-host production guarantee.

## Durable store and routing

`native_sessions`, `native_messages`, `native_audit`, `native_meta` are created only when the isolated store is explicitly instantiated. There is no Alembic/main database migration. Sender/recipient/key binding is HMAC-protected. State, outbound wire, inbound ID/type/selected-ID metadata and provider receipt IDs are Fernet-encrypted; audit stores UTC time, permit ID, safe action and message HMAC, never message body/credential. SQLite triggers reject normal UPDATE/DELETE of audit; this is logical append-only, not tamper-proof against a database owner or filesystem administrator.

Reservation/state/audit commit atomically before network. A crash after transport consumption leaves SENDING/UNKNOWN held for reconciliation, not resent. Failure to persist acceptance also leaves the reservation held. Concurrent duplicate claims produce one ticket and one HTTP request. Only one active native session is allowed per store. STOP opt-out persists across new permits.

Polling: existing authenticated GET with recipient and sender scope → pending/verified contract normalization → internal Inbound → shared store dedup → context/navigation → reservation → native sender → audit. Reader requires a complete bounded page; incomplete pagination is a blocker, not an empty-success snapshot. Cooldown defers unreserved messages until the next reread. It does not use the problematic conversation channel filter.

Webhook: raw-body HMAC check and customer/channel validation → adapter must prove actual sender scope/canonical ID → same store/claim path. `route_webhook` is an unmounted future hook; no public endpoint/webhook is activated. The pending adapter rejects because public examples do not prove native sender scope/ID semantics. Fake tests use identical internal canonical IDs to prove journal behavior; real webhook/polling ID equivalence still requires vendor evidence.

## Fixture and test evidence

Fixtures under `backend/tests/fixtures/native_pilot/`: documented text, internal-only list/button, invalid, unknown, duplicate and stale. They are distinct from real provider fixtures; pending JSON is not represented as vendor proof.

Focused final implementation:24 tests passed with0failures/errors/skips. Full regression completed:774backend,54Node unit and173browser cases,0failed/0skipped. The native subset was rerun after final hardening and is not counted twice. Coverage includes navigation/eight packages, Rp65.000/one device, legacy numbering, invalid/forged/stale/type mismatch, expiry, duplicate/concurrent inbound, ticket reuse, persistent restart/budget8, exhausted/expired permission, HTTP400/401/403/429/500/timeout, UNKNOWN hold, scope/key changes, STOP, audit rollback before/after HTTP, receipt distinction and fake-contract runtime rejection. Fixture instances and SQLite writes are temporary test-only; no real worker is started by these tests.

## Local rehearsal and future pilot

Safe offline commands from root (tested with the backend virtual environment):

```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_native_information_pilot.py -v
```

Do not use the runtime launcher to manufacture a permit or reuse old permission.

Future CLI shape, **not executable successfully with the current pending contract**:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_native.py --permit <private-new-approved-permit.json> --worker --approve-native-session --stop-file <private-stop-file>
```

Prerequisites: vendor entitlement and full native polling/webhook examples; sanitized fixtures and canonical ID/sender/time mapping; reviewed registered adapter replacing the pending contract; fresh operator authorization/owner consent; matching private references; signed new scope permit; GET identity/window preflight; no other worker; healthy durable store; no unresolved send; stop path and outbound budget review. Do not simply flip evidence booleans. Missing one prerequisite is NO-GO. Template/out-of-window sending, real purchases and multi-host production are outside scope.

Send the [support draft](API_CO_ID_INTERACTIVE_SUPPORT_REQUEST.md) manually after operator review. No support message was sent automatically.

## Files

New: `backend/app/integrations/whatsapp/native_information.py`, `api_co_id_native_pilot.py`; `backend/scripts/run_api_co_id_native.py`; `backend/tests/test_native_information_pilot.py`; seven JSON fixtures; this report and support draft. Updated: `backend/app/core/config.py`, `backend/.env.example`, M10 and M10.1 documentation (additive follow-up notes). No frontend source, existing payment/provider, purchase FSM, gateway or operational schema changes.


## Final validation and security evidence

| Category | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Backend/SQLite/PostgreSQL |774|0|0|
| Frontend/bridge unit |54|0|0|
| Browser: admin69/simulator50/website48/combined-runtime6 |173|0|0|
| Unique total |1001|0|0|

Full runner: `backend/test-output/m8-20261031T020858Z/summary.json`, PASS_OFFLINE,29/29steps, exit0. The m8 prefix is the existing runner naming convention, not an old result. Consolidated `m10-2-final-verification.json` records overall PROVIDER_PENDING separately from local OFFLINE_PASS. M7 SQLite/PostgreSQL21each and native24focused are repeated subsets, not additional unique cases. Final focused log: `backend/test-output/m10-2-final-focused.log`. Final native follow-up validation covers canonical UTC, encrypted selected-ID metadata, response-state conflict, terminal STOP, concurrent last budget slot and CLI-ready callback. Minor final hardening was checked by rerunning this affected subset after the full runner had begun.

All existing frontend typechecks, lint, builds, bundle audits, website catalog checks and three runtime/bridge/launcher rehearsals passed. Python AST/JSON validation was performed; no unconfigured Python lint/typechecker is claimed. No frontend source changed. The first focused rejection subtests initially placed test events before a newly armed fence; fixture construction was moved after arming. Historical replay protection was preserved, not relaxed.

CLI help and missing-permit preflight were actually exercised without --worker. Final missing-permit result is NATIVE_BLOCKED_OR_FAILED / NATIVE_PRIVATE_PERMIT_INVALID, nonzero, no traceback. Error output deliberately reports outbound unknown/null rather than claiming zero after an arbitrary future worker failure; operators must reconcile durable audit. For this preparation, actual outbound0 is independently established by no sender activation, the existing-store check and no native runtime database.

Source/private-value scan covers17changed source/example/fixture/document files, zero private-value matches. It is not a claim about all historical files. The historical polling SQLite was opened with mode=ro: lifetime attempts5, audit rows16 and lifecycle STOPPED/BUDGET_EXHAUSTED remain unchanged. No real API worker remains running, no native runtime SQLite was created, and the default native enablement is false. Main PostgreSQL/production migrations, real payments, Ruijie and WhatsApp send/pairing were not invoked; existing regressions use temporary schemas/profiles and fake transports. No commit, push or deployment.

| Component | Local status | LIVE dependency |
| --- | --- | --- |
| Official outbound schema/HTTP builder | PASS_OFFLINE | Account entitlement/vendor contract |
| Native information-only executor | PASS_OFFLINE | Fresh authorized pilot |
| Eight-attempt/twenty-minute store/worker | PASS_OFFLINE | Fresh private signed permit; legacy STOP/queue preflight |
| TEXT contract | VERIFIED_DOCUMENTED | Existing authenticated reader |
| Native LIST_REPLY/BUTTON_REPLY | Internal schemas/fixtures only | INBOUND_CONTRACT_PENDING |
| Webhook authentication and shared journal | PASS_FAKE; hook not mounted | Sender scope/canonical ID proof; separate webhook approval |
| Accepted/delivery/read | Distinct, receipt hook tested | Actual scoped provider receipt mapping/HP confirmation |
| Account interactive entitlement | UNVERIFIED | Vendor confirmation |
| Multi-host/24-hour operation | Not implemented or authorized | Outside this pilot |

Final decision: **NO-GO LIVE / M10_2_PROVIDER_PENDING**. Local work is complete for the prepared bounded scope; do not turn on LIVE or reuse M10.1 authorization. Obtain the vendor evidence, review/register the verified adapter and only then perform a fresh authorized preflight/pilot.
