# M10.3 — API.CO.ID official webhook and native interactive integration

**M10_3_CAPTURE_PENDING**. Local receiver/parser/queue/worker preparation is implemented; all29local validation steps passed. No LIVE worker, tunnel, provider configuration, actual send or permit issuance is performed. Earlier M10/M10.2 results remain historical evidence.

## Evidence and endpoint decision

The M10.3 instruction supplied by the operator reports provider Technical Support confirmation: the connected account supports List and Reply Buttons without another license; native replies arrive in message.received, raw retains Meta structures, list_reply/button_reply are the selection types, context.id references the previous message, and native selections are not available through polling. This is recorded as **OPERATOR_REPORTED_PROVIDER_SUPPORT**, not an independently captured LIVE payload or phone test. Entitlement is no longer described simply as absent evidence; the precise envelope remains unverified.

Public [Chat API Messages](https://docs.api.co.id/chat-api/messages/) documents `https://chat.api.co.id/api/v1/public/messages/send`, Bearer, `message_type: interactive` and `whatsapp_phone_number_id`. Existing integration and earlier real text pilot use this product. It is retained. Support's `/api/v1/messages/send` is not assumed interchangeable: its full base URL, auth and product compatibility remain unproven and no POST was sent to either endpoint. There is no alternate-endpoint retry after an uncertain send.

[API.CO.ID Webhooks](https://docs.api.co.id/chat-api/webhooks/) documents raw-body HMAC-SHA256, hex X-Webhook-Signature, and a generic event/data text envelope. Messages documentation mentions data.raw.context.id, while the supplied support statement says payload.raw. Neither establishes whether raw is one message, a value/messages object, or a full entry/changes webhook. CRM Developers → Dokumentasi Webhook requires operator-accessible documentation; the public CRM page provided no readable authenticated schema. No attempt was made to bypass authentication or inspect browser credentials.

The [Meta-hosted SDK webhook types](https://github.com/WhatsApp/WhatsApp-Nodejs-SDK/blob/main/src/types/webhooks.ts) corroborate message id/from/timestamp/text/context and list/button inner objects. They do not prove API.CO.ID wrapping, receipt ID aliases or business metadata placement. Direct Meta docs could not be fetched by the available browser tool. No third-party envelope is substituted.

## Implemented receiver and isolation

Dedicated FastAPI app: **POST /webhooks/api-co-id/native**, default127.0.0.1:8792. It is not mounted on the main backend, public website or admin app. Docs/OpenAPI/admin/orders/health are absent404. Standby has no config/secret/queue requirement and returns503. No public HTTPS URL is active or verified now.

OFF/CAPTURE/PILOT are separate server modes; default OFF. A configured receiver requires the existing private queue key, vendor webhook secret, allowlist and a fresh valid scoped NativePermit. CAPTURE/PILOT require explicit local launcher approval as well. Neither an environment flag nor incoming request can grant permission. No runtime permit was created. M10.1 permission is not reused.

Receiver processing:

1. Validate server mode/permit and a bounded persistent global rate bucket (30requests/minute).
2. Read at most64KiB with a5second timeout.
3. Constant-time verify HMAC over the exact raw bytes before JSON/event processing; wrong/missing signatures403.
4. Validate the documented generic event/channel/direction/customer envelope. Other customers/channels and sent/delivered/read/failed receipts are ignored without creating customer commands.
5. CAPTURE: encrypt/quarantine the signed raw payload for the single allowed customer, maximum10samples per permit. Business sender scope is explicitly unverified; nothing is processed or sent. Unknown generic envelopes422 rather than guessing a customer path.
6. PILOT: only a server-installed evidence-backed envelope adapter may normalize and prove business sender scope. Currently unavailable; production PILOT fails closed. A fixture adapter can run only with environment=test.
7. Commit queue record and audit atomically, then return200. No bot or HTTP send runs inside the request. Persistence/audit errors503; a retry can safely use the same event.

Headers include no-store/nosniff; there is no permissive CORS, admin control or raw-payload download endpoint. Rate limiting precedes authentication but does not parse/store event content. It uses one bounded shared bucket, not an attacker-controlled IP registry. Capture is authenticated quarantine, not a claim the business sender or selection contract has been verified.

## Inner Meta parser and ID mapping

`parse_meta_message()` accepts a **single message object** plus separately verified business Meta phone ID and expected customer. It supports text.body, interactive.list_reply.id and interactive.button_reply.id. It validates types, lengths, aware UTC epoch timestamps, customer from and business scope. Business Meta ID is distinct from the Chat API record ID used for outgoing requests; the new private Meta-ID example is blank.

Normalized inbound ID is always the inner message.id. It is not the outer CRM event/message ID and never context.id. Context is stored separately as the previous outbound reference. Titles are not routing identifiers. List/button values must match an ID issued for the current session and reply type; expired, invalid, forged and cross-customer inputs fail closed.

`WebhookInbox.bind_context()` requires a separately authenticated scoped association between a known accepted outgoing provider receipt and its WhatsApp message ID. It verifies that the stored outgoing wire actually contains the context. It never assumes an API internal message_id equals a wamid. A list/button referring to an unbound/foreign context is denied. The real receipt/context mapping is an additional item to verify with a genuine sample; fake tests register explicit synthetic associations.

## Durable queue, retry and deduplication

Separate private SQLite file (not operational PostgreSQL): webhook_meta, webhook_inbox, webhook_audit, webhook_limits, webhook_context. No Alembic or production migration. Raw capture, normalized event and IDs are encrypted with the existing Fernet key. Sender/customer/key binding and dedup identifiers use HMAC. Audit stores time/permit/action/hash without body or credentials; normal SQL update/delete of audit is blocked by triggers. This is logical append-only, not owner/superuser tamper-proof storage.

PILOT dedup uses the canonical inner incoming message ID and normalized fingerprint (not notification timestamp), so retries do not create another queue item. Conflicting reuse409. CAPTURE cannot trust a native message ID yet and deduplicates byte-identical signed bodies by HMAC; changed wrapper timestamps may produce another quarantined sample, bounded by quota. Capture records are never automatically promoted or processed.

Queue statuses READY/CLAIMED/DONE/DENIED are separate from QUARANTINED. DONE means handled, not DELIVERED/READ. Consumer uses M10.2 NativeStore's atomic reservation/budget/claim before HTTP, outside DB transactions. A crash or timeout after consumption leaves SENDING/UNKNOWN held; retry/restart cannot send again. Database failure before acknowledgement rolls back the inbox/audit. Normal provider acceptance still does not prove delivery or phone receipt.

Text and interactive events share the information-only conversation engine. Delapan paket and legacy Paket→2→14HARI_50GB remain. Voucher purchase, quota/expiry/status/history, repurchase and help entries provide explicitly informational refusals/guidance during this pilot, not account data or transactions. Device/MAC guidance distinguishes Kick Offline from Unbind and provides an Ajukan Lepas informational step without ticket/write/reset. Actual existing customer services remain available only through their existing authenticated DEMO paths.

## Cross-transport ownership

No native selections are read from polling. NativeReader explicitly rejects non-TEXT polling with NATIVE_WEBHOOK_REQUIRED. Shared canonical NativeStore IDs deduplicate a text event if both ingestion paths have a proven identical ID. Real CRM CUID↔wamid equivalence is not assumed.

All responding API.CO.ID CLI launchers now share the existing host-local `api-co-id-polling.worker.lock`, including the legacy LocalQueue worker; its send limits are unchanged. Webhook receiver can acknowledge without being a sender. Only the authorized queue consumer holds the responder lock, plus existing sender lease per send. Stop old responders before pilot; optional polling diagnostics must be GET-only. This exclusion prevents simultaneous webhook/polling replies even while cross-product aliases are unverified. Direct helper functions are internal, not public send endpoints. Multi-host deployment remains out of scope.

## Modes and safe local commands

New examples only, actual backend/.env unchanged:

```dotenv
BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE=OFF
BICONNECT_API_CO_ID_META_PHONE_NUMBER_ID=
```

Existing API_CO_ID_WEBHOOK_SECRET, QUEUE_KEY, API_KEY and NativePermit protections are reused. Use the provider-generated endpoint signing secret; do not invent one, substitute the API key, paste secrets into chat or put them in frontend/Git. Store privately with an editor/secret manager rather than command-line history. Never replace the existing Fernet key.

Safe standby from project root:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_native_webhook.py --standby --port 8792 --run-seconds 600
```

Expected: POST http://127.0.0.1:8792/webhooks/api-co-id/native returns503. Other admin/customer routes404. This is not a public webhook or an activated capture session.

Safe offline tests:

```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_native_webhook.py -v
```

## Future HTTPS/capture/pilot procedure — fresh approvals required

Do not run the following operational stages without a new owner authorization. Separate approvals must cover public exposure, provider webhook creation/activation, capture retention and any outbound pilot. Planned mode is M10_3_WEBHOOK_INTERACTIVE_PILOT: one consenting tester, maximum20minutes/8outbound, navigation only, fresh fence and permit, no historical replay, payment, voucher issuance or Ruijie write.

1. Obtain/export sanitized CRM Developers webhook documentation showing full raw path/cardinality, business sender metadata, incoming ID and outgoing context/receipt association. Keep fields/timestamp semantics intact while removing personal values and secrets. Review/register the adapter; do not recursively search possible raw locations or toggle evidence booleans.
2. GET-only confirm account/Chat API record ID/Meta business ID/allowlist and legacy STOP/queues. Stop every real responder, confirm no ambiguous sends, prepare stop file and a **new** private permit with fresh actual approval/consent references. Do not revive M10.1/M8.9 permission.
3. Prepare the isolated listener and fresh endpoint secret privately. Configure CAPTURE with an explicit approved `--capture --approve-ingress --permit <private-file>` session. It cannot send. If the vendor only issues the signing secret during webhook registration, follow its verified setup flow; never accept unsigned messages temporarily. A Disabled/draft registration is usable only if the provider actually supports it.
4. After explicit public-exposure approval, use the installed cloudflared Quick Tunnel to the isolated localhost8792 listener. Example command shape: `cloudflared tunnel --url http://127.0.0.1:8792`. **Not executed here.** The [official Quick Tunnel guide](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) states the temporary hostname lasts while that process runs; it changes on restart and has no uptime guarantee. Keep the same process during the bounded session; stop it explicitly at the end. Do not use browser/email authentication in front of a non-interactive provider callback.
5. The only callback URL is `https://<owned-current-session-host>/webhooks/api-co-id/native`. Test TLS and route isolation against that owned active URL. Never forward main backend8012, simulator or dashboard. The old HTTPS supervisor is specifically for old standby/path and must not be assumed to launch this capture flow unchanged. No biconnect.click/Pages/DNS changes are needed.
6. With separate provider-change approval, enter callback URL, channel WhatsApp and **only message.received**, using vendor-supported signing-secret setup. Keep receipts out of the customer-command flow. Do not assume undocumented dashboard fields/defaults. Record the existing webhook state for rollback, without keys in the report.
7. Authorize one inbound-only capture from the tester. Inspect only the encrypted local sample or `--report-shape` output. Report mode reads SQLite with mode=ro and returns allowlisted field paths, never values. CAPTURE has zero outbound and cannot demonstrate native buttons by itself. If the generic envelope differs and is rejected, obtain vendor documentation instead of relaxing validation.
8. Review the genuine sanitized envelope and outgoing receipt↔context evidence; add fixtures and tests. Only after those pass can a **separately authorized** responder pilot use `--pilot-ingress --approve-ingress` and a distinct `--worker --approve-send` launcher under the same fresh private scope. Current installed PendingWebhookEnvelope and outbound contract gate intentionally block these modes before a real client/send is created.
9. When truly RUNNING, ask the tester to send a new Halo, then exercise list/package50GB/buttons/back/menu. Record accepted/delivered/read separately and obtain HP confirmation. Count rejections and ambiguous attempts conservatively within8; no automatic retry/fallback that risks duplicates.
10. Stop on20minutes, budget8, STOP or invalid authorization. Request consumer stop through the private stop file/Ctrl+C; stop ingress and the owned cloudflared process; disable only the newly approved provider webhook or restore its recorded state. Preserve inbox, audit, checkpoint, STOP and key. Verify no responder/tunnel remains and public URL no longer reaches the receiver. No automatic next session.

## Validation and outstanding evidence

Focused implementation currently:24webhook tests plus24M10.2 native tests pass with fake provider HTTP. Tests cover raw signature/missing/modified body, fast durable ACK, list/button/text, raw ID versus context/CRM ID, stale/forged IDs, cross-customer/business denial, duplicate/retry, capture quota, rate limit, history/session expiry, recovery, eight-package flows, budget8 stop/backlog, no resend after timeout and database/audit rollback. Fixtures under tests/fixtures/native_webhook are Meta-inner/support-informed synthetic data, **not captured API.CO.ID envelopes**. A test-only wrapper deliberately uses fixture_raw_message/fixture_business_scope rather than pretending data.raw is verified.

Actual TCP standby smoke passed: POST503; docs/admin/orders/health/openapi404; process exited0 after bounded lifetime and port closed. Evidence `backend/test-output/m10-3-runtime-smoke.json` and `m10-3-standby.log`. An initial separate probe timed out and is not counted PASS; the owned subprocess test with startup polling passed. The report helper's initial unclosed SQLite handle was fixed and regression tests rerun.

Full regression completed with798backend,54Node unit and173browser passes, zero failures/skips; detailed evidence follows. Outstanding blockers: full CRM/raw envelope/cardinality and business-scope proof; genuine outgoing receipt/context association; private signing-secret/Meta-ID setup; new operational approvals; active owned HTTPS endpoint; actual provider and phone validation. None is represented as LIVE_VERIFIED.

## File changes

New: backend/app/integrations/whatsapp/api_co_id_native_webhook.py; backend/scripts/run_api_co_id_native_webhook.py; backend/tests/test_native_webhook.py; three labeled Meta inner JSON fixtures; this guide.

Updated: backend/app/core/config.py and backend/.env.example (OFF/blank examples); native_information.py (informational services/MAC path); api_co_id_native_pilot.py (no native polling); scripts/run_api_co_id.py (shared responder lock, unchanged send limits); docs/M10_2_NATIVE_INTERACTIVE_RECOVERY.md (additive follow-up). No frontend/main FastAPI router, transaction schema, package price, payment or Ruijie integration changes.


## Final evidence ? M10.3

| Category | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Backend/SQLite/PostgreSQL |798|0|0|
| Frontend/bridge unit |54|0|0|
| Browser admin69 + simulator50 + website48 + combined runtime6 |173|0|0|
| Unique total |1025|0|0|

Full29-step runner PASS_OFFLINE, exit0: `backend/test-output/m8-20261031T025621Z/summary.json`. Prefix m8 is the existing runner naming convention, not a reused historical result. Consolidated `backend/test-output/m10-3-final-verification.json`. Final focused48 (webhook24/native24) is a repeated subset already included in798; it is not added again. Final focused rerun covers the final missing-Meta-ID503 guard and crash-after-acceptance/before-queue-DONE recovery assertion. Log `m10-3-final-focused.log`:48passed,0failure/error/skipped. Minor final guards/assertions were verified by rerunning this affected subset after the complete runner had begun.

Typecheck/lint/build/bundle audit all frontends, public catalog checks, bridge and three runtime rehearsals passed. No frontend source changed. Python AST and JSON syntax were checked; no unconfigured Python lint/typechecker is claimed. Existing Starlette/httpx deprecation warning remains. No tests were removed or weakened.

GET-only preflight at **2026-10-31T02:59:36.285075Z**: phone-numbers200, configured sender/tester and approved provider identity match, Connected; webhooks200/Disabled;12historical inbound texts validated with complete pagination. Sender modeMOCK, pollingOFF, native webhookOFF, native_enabled false. BICONNECT_API_CO_ID_WEBHOOK_SECRET and BICONNECT_API_CO_ID_META_PHONE_NUMBER_ID are not yet configured. No value was printed, no secret invented, no endpoint registered or permit issued. Evidence `backend/.private/m10-3-readonly-preflight.json`.

cloudflared is installed. No cloudflared process was active; historical HTTPS supervisor records were STOPPED/expired. Their URLs were not probed or assumed still owned. Current public callback URL: **NOT_PUBLISHED_OR_VERIFIED**. The localhost standby smoke is not HTTPS/provider verification. Its bounded process exited normally and port8792closed; no real responder was left running.

Source/private-value comparison on13changed source/example/fixture/document files found zero matches; AST/JSON passed. This is not a claim about every historical file. Snapshot `backend/test-output/m10-3-security-audit.json`. Legacy polling store was inspected with SQLite mode=ro: lifetime attempts5, audit rows16 and STOPPED/BUDGET_EXHAUSTED unchanged. Actual native runtime/inbox databases were not created; test databases were temporary. Main database/migrations, keys, checkpoint, payments, Ruijie, gateway, website, DNS and production data were not modified. No commit/push/deployment.

Decision: local implementation/regression PASS, overall **M10_3_CAPTURE_PENDING / NO-GO LIVE**. The next concrete deliverable is a sanitized complete CRM webhook example or a separately authorized inbound-only encrypted capture, followed by sender/ID/context mapping review. Only a fresh operational authorization may activate public exposure, provider registration or an outbound pilot. No phone receipt/native LIVE result is claimed.
