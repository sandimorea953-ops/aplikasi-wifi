# M8.3 — API.CO.ID WhatsApp pilot readiness

> M8.4 continuation: see [HTTPS bootstrap and current session evidence](API_CO_ID_HTTPS_READY.md). Public-standby authorization was explicitly provided in M8.4; no real-send approval is implied. Historical readiness observations below are retained.

> Standby startup correction: **STANDBY_PASS**, see [actual launcher/HTTP evidence](API_CO_ID_STANDBY_FIX.md). Standby now needs neither env-file nor approval flags and never loads private configuration. Prior standby commands below remain accepted for compatibility. Requirements for real ingress/worker and public-tunnel approval remain unchanged.

Date: 2026-10-30 (Asia/Jakarta). **PILOT_PREPARED** for local code/procedure only. Public HTTPS and real-message execution: **BLOCKED**. No claim of HTTPS_INGRESS_READY or REAL_MESSAGE_PASS.

## Audit and root causes

The initial adapter had a verified send/signature contract but hard-rejected all real transports and had no runnable worker. That gap is now addressed by a separate bounded PILOT implementation and launcher; MOCK remains the default and production LIVE remains rejected. Existing Meta/MOCK/Baileys, payment, voucher purchase and operational database integrations are preserved.

Presence-only inspection found API key, signing secret, queue encryption key, sender ID and test recipient unset. New approval/consent/expiry settings are also unset. Therefore no vendor credential validation, actual signature verification, sender identity validation or real delivery has occurred. Syntax/configuration checks must not be confused with vendor authentication.

PostgreSQL development was reachable with a read-only SELECT1. Its configured URL was checked for loopback, non-production environment and development/test database naming without printing credentials. All integration fixtures use isolated test schemas; no operational migration or data edit is performed by the pilot implementation.

cloudflared was not found on PATH or among project files. No installation, tunnel, DNS, public deployment, pairing, account registration, Coexistence update, commit or push was performed. No actual HTTPS webhook URL exists.

## Implementation

- `backend/app/integrations/whatsapp/api_co_id.py`: existing official contract and queue; added persistent state-transition audit, expired-queue suppression, key/sender binding validation and restricted PILOT ingress wiring. Old nonempty unbound queues require review; no invented historical events or automatic re-encryption.
- `backend/app/integrations/whatsapp/api_co_id_pilot.py`: explicit local approval, development-only real transport, test-only fake transport, one recipient, expiry at most one hour, consent/reference requirements, fixed vendor host/path, existing sender exclusion, budget10 attempts total and five-second cooldown persisted across restart. SENDING/UNKNOWN blocks further worker sends pending reconciliation. STOP blocks future worker sends persistently; no automatic opt-in/reset.
- `backend/app/integrations/whatsapp/channel_registry.py`: additive provider label argument, preserving the old default and shared exclusive-host lease. This coordinates participating API_CO_ID and Meta senders only; it is not a guarantee across independent Baileys processes or multiple hosts. The operator must ensure no other transport is active for the business sender. No existing bridge process is stopped automatically.
- `backend/scripts/run_api_co_id.py`: presence-only check, mock rehearsal, default-deny standby, bounded loopback ingress, separate worker and masked read-only report. No tunnel startup or public publication functionality.
- `backend/app/core/config.py`, `backend/.env.example`: additive private settings, default MOCK unchanged.
- `backend/tests/test_api_co_id_pilot.py`: runtime approval, fake dispatch, audit, cooldown/budget, STOP, restart/key protection, stale rows and actual loopback HTTP/shutdown tests. Existing provider tests retained.

Runtime calls only existing `bot.pilot_information`: Halo, Katalog and Bantuan. There is no live commerce, account lookup or entitlement inference from a WhatsApp number. Payments/vouchers remain on the existing local MOCK flow, never triggered by this pilot.

The durable queue stores encrypted recipient/text; IDs/fingerprints are hashed. Audit stores sequence, message hash, status and UTC timestamp only. Insertion/status audit triggers commit atomically with the queue change. It is a local operational audit, not tamper-proof against a database owner. No body, key, phone number or credential is printed by launcher/report. Protect both SQLite files and env files with operator-only Windows ACLs and encrypted backups.

Claim commits before HTTP send; no network while holding a database transaction. PROVIDER_ACCEPTED means the provider returned success, not that the phone received/read the message. Ambiguous outcomes, process crash and audit-finalization failure leave rows held; do not manually resend without provider/phone reconciliation. No exactly-once delivery guarantee is asserted.

## Official contracts and unknowns

[Getting started](https://docs.api.co.id/chat-api/getting-started/) verifies Bearer authentication and base `https://chat.api.co.id/api/v1/public`.
[Messages](https://docs.api.co.id/chat-api/messages/) verifies POST `/messages/send`, text/channel/phone fields and explicit `whatsapp_phone_number_id`.
[Webhooks](https://docs.api.co.id/chat-api/webhooks/) verifies raw-body HMAC-SHA256 hexadecimal signature in `X-Webhook-Signature`. It directs operators to Developers → Webhooks; endpoint secret is displayed once on creation. It documents Test Webhook, fast200 responses within five seconds, retries and automatic disablement after ten consecutive failures.

Exact retry timing, test-event schema, business-number identity in inbound payload and whether retry timestamps change remain UNVERIFIED. Some examples use `event_type` but documented payload uses `event`; current parser strictly accepts the latter. Do not invent support for other shapes. Capture a real signed delivery safely and inspect field names/types without exposing values. Unknown/malformed events currently return400, bad signatures403, unavailable persistence/config503. Only valid events persisted successfully (or exact persisted duplicates) receive200. Five-minute signed-payload replay window is intentionally conservative and must be reconciled with actual vendor retry behavior before wider use.

## Actual tests

- Tested command from workspace: `.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --mock-rehearsal` — **24 passed**, zero failed/skipped. Fake transport only for vendor traffic; loopback HTTP uses real local sockets.
- Actual launcher: `--env-file .\backend\.env --standby --approve-ingress --port8791 --run-seconds6` (use separated arguments as below). Webhook503; admin/docs/orders/health404; normal process exit0; no listener remains. No public exposure.
- Presence check using existing backend/.env returned exit1 as expected for missing private fields; values were not printed. Queue key was not generated/replaced.
- Full backend regression including enabled isolated PostgreSQL suites: **645 passed, zero failures, zero skipped**, 1430.828 seconds, runner exit0. Executed `backend/scripts/run_postgres_tests.py` using the existing development URL privately. Evidence: ignored `backend/test-output/m83-postgres-regression.log`. This includes ordinary unit/SQLite cases as well as PostgreSQL cases; it is not a claim that every one of645 cases uses PostgreSQL. Older baseline counts in API_CO_ID_INTEGRATION.md remain historical.
- Existing bridge boundary suite separately rerun: **5 passed**. These overlap full regression and must not be added to its count.
- Final provider rehearsal after the last compatible preflight/response hardening: **24 passed**, no skips/failures. The full regression snapshot and focused rerun are separate executions, not summed totals.
- Credential pattern scan of the new/updated integration, launcher, test and readiness files: zero findings for private-key, long Meta-token and GitHub-token patterns. This bounded scan is not a certification of every historical file.

## Private operator configuration

Edit ignored `backend/.env` locally in VS Code, or a separate operator-managed ignored env file passed through `--env-file`. Do not paste values into chat or CLI arguments. Preserve any existing encryption key and queue file.

| Variable | Source/action |
| --- | --- |
| BICONNECT_ENVIRONMENT | development; production is rejected |
| BICONNECT_API_CO_ID_MODE | default MOCK; change to PILOT only during approved setup; LIVE remains rejected |
| BICONNECT_API_CO_ID_API_KEY | privately copy the existing BiConnect-FastAPI-Integration key |
| BICONNECT_API_CO_ID_WEBHOOK_SECRET | privately capture the endpoint-specific once-shown dashboard secret |
| BICONNECT_API_CO_ID_QUEUE_KEY | Fernet key generated locally once, retained unchanged; not a vendor credential |
| BICONNECT_API_CO_ID_TEST_RECIPIENT | one real consenting test recipient in 628… format |
| BICONNECT_API_CO_ID_PHONE_NUMBER_ID | actual verified API.CO.ID sender identifier |
| BICONNECT_API_CO_ID_SENDER_E164 | actual business sender number, 628… format, used for host-local transport exclusion |
| BICONNECT_API_CO_ID_APPROVAL_REFERENCE | reference to operator pilot approval, no secrets |
| BICONNECT_API_CO_ID_CONSENT_REFERENCE | reference to recipient consent, no personal document contents |
| BICONNECT_API_CO_ID_EXPIRES_AT | explicit timezone-aware ISO8601 future timestamp, no more than one hour away |

Keep Ruijie MOCK and production disabled. No account/API tokens are generated or validated automatically. To generate a first encryption key without printing it, save it directly into a NEW private file under an ignored directory using a local script with exclusive-create semantics; do not overwrite existing files or keys. Restrict file ACLs before entering vendor secrets. A missing/changed key is a blocker, never a reason to delete the queue.

Presence-only command (no API calls):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --env-file .\backend\.env --check
```

## Listener, tunnel and dashboard sequence

1. The following **tested local-only standby** command denies all webhook processing and stops automatically. It does not open a tunnel:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --env-file .\backend\.env --standby --approve-ingress --port 8791 --run-seconds 6
```

For approved setup use a longer bounded duration, for example900 seconds. Confirm no other process owns8791; never stop unknown processes to free it.

2. Obtain operator approval to install/use cloudflared if unavailable and separate approval to expose ONLY this loopback listener. Only then run the documented [Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) command in another terminal:

```powershell
cloudflared tunnel --url http://127.0.0.1:8791
```

This command has NOT been executed here. The URL must come from actual cloudflared output; append `/webhooks/api-co-id`. Do not invent it. Quick URLs change on restart, have no uptime guarantee and require no domain/DNS change. Do not use email/interactive Access authentication for a server-to-server webhook. Never forward8012, admin, database, simulator or bridge. The application exposes no other functional routes; GET admin/docs/orders/health remain404.

3. In api.co.id Developers → Webhooks create the endpoint with that actual HTTPS URL; select only Message Received (`message.received`) and WhatsApp. Capture the endpoint secret once into the private env file. Keep processing in standby until configuration is complete. If the UI activates delivery immediately, configure promptly and watch failure count; do not repeatedly test a503 endpoint. Re-enable a vendor-disabled endpoint only after fixing its cause.

4. Stop standby, complete private PILOT config and short expiry, run the presence check, then start ingress (new terminal):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --env-file .\backend\.env --ingress --approve-ingress --port 8791
```

This configured positive PILOT invocation has been validated via fake transport/tests; it has NOT been run with actual vendor configuration. Ingress approval does not permit sends. Use dashboard Test Webhook only after secret installation. A signed test event is accepted only if it matches the documented message.received/text/allowlisted-recipient schema; other test shapes remain rejected pending evidence, not falsely acknowledged. Keep worker stopped while checking signature/schema.

5. Only after explicit approval for one session, start worker with both approvals:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --env-file .\backend\.env --worker --approve-ingress --approve-send --watch
```

This command is prepared, NOT executed with live credentials. Approval references and expiry must match the actual approved scope; flags are local operator decisions, not client input or fabricated consent. Ten lifetime automatic attempts per local pilot queue, five-second cooldown, one recipient, no templates/broadcasts/commerce. Do not run another provider on this sender simultaneously.

6. Test recipient sends Halo; verify one actual reply in the phone. Then inspect masked report and queue audit. Only after Halo REAL_MESSAGE_PASS, test Katalog/Bantuan. Do not count dashboard Test Webhook or an API success response as phone receipt.

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --env-file .\backend\.env --report
```

Record UTC time, masked inbound/outbound references, audit transitions, provider acceptance and operator-confirmed phone receipt, without secret/message-body logs. Signed real payload/schema and actual phone delivery remain unverified today.

## Rollback and operator decisions

Stop worker first, then disable the vendor endpoint, stop cloudflared and local ingress; retain encrypted queue/audit/keys for reconciliation. Quick URL ceases functioning when its process stops. Preserve Coexistence, connected sender, website, DNS and all operational data. Never delete queue to bypass budget/STOP/ambiguous rows.

Pending: private configuration; verified sender ID; one recipient consent; short session approval/expiry; cloudflared availability; explicit public-tunnel approval; actual URL and dashboard endpoint/secret; signed event/schema verification; explicit real-message session approval; actual phone receipt. None is assumed granted by successful local tests.
