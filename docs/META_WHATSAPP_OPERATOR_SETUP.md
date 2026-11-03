# Meta WhatsApp - single operator setup guide

**Current status: BLOCKED.** Owner reported Sandi Morea. Real account registration/eligibility, sender IDs/keys/version, recipient opt-in, dedicated database and HTTPS callback are not configured/verified. Do not paste any secret, recipient number, OTP or identity document into chat. This guide is preparation, not evidence that setup occurred.

## 1. Verify the actual account and eligibility first

Open the existing app at https://developers.facebook.com/apps/ using the authorized owner account. Do not create another app or change legal identity to bypass policy. Confirm the business portfolio/legal operator represented by the app. If owned/operated by a prohibited institution or unclear, stop onboarding and obtain official Meta clarification. Location/network access and an individual owner statement are not sufficient account proof. Record sanitized approval/evidence references locally.

Official policy: https://whatsappbusiness.com/policy/ (government/political use and opt-in/service window). No registration, business verification, template submission or account change was performed by Codex.

## 2. Obtain actual assets through Meta UI

Menu labels vary by app experience; use the existing app and official WhatsApp setup/configuration pages:

| Asset | Where / action | Success evidence |
| --- | --- | --- |
| App ID / App Secret | App Settings -> Basic; reveal secret only locally | Correct existing app; authorized owner/admin; secret in private store |
| WABA ID | WhatsApp -> API Setup, or WhatsApp Manager account details | Correct test WABA associated with this app/business |
| Phone Number ID | WhatsApp -> API Setup -> From/test number | Meta-provided test sender; not a silently substituted business number |
| Access Token | API Setup temporary test token, or approved system-user token procedure | App/asset permissions and expiry verified; never in source/CLI arguments/chat |
| Permissions | Meta token/app tools under owner control | whatsapp_business_messaging; management permission for subscription/asset setup as needed, no blanket extra permission |
| Graph API version | Actual app/API setup and supported official docs | Record exact supported version; code has no default version |
| One test recipient | API Setup -> recipient management; add operator-controlled number | Verification completed directly in Meta; consent and control recorded; no OTP in chat |
| Verify Token | Operator generates a distinct high-entropy local token | Same local value entered into Meta webhook verification form; not AccessToken/AppSecret |

Do not register/migrate the business phone during the initial test-number pilot. Temporary tokens can expire; the application does not acquire or refresh tokens automatically.

## 3. Private configuration - no real values in this guide

Create `backend/.env.meta-pilot.local` with owner-only ACL, excluded by existing `.env.*` rules. Use approved secret store/local editor. The existing `.env.example` lists names, with PILOT disabled by default. Do not copy simulator credentials or point at `biconnect_dev`.

| Variable | Required setting |
| --- | --- |
| BICONNECT_ENVIRONMENT | development for authorized real test; test is fake-only |
| BICONNECT_META_PROVIDER_MODE | PILOT only after prerequisites are verified; otherwise MOCK |
| BICONNECT_META_PILOT_ENABLED | explicit true only for bounded approved test |
| BICONNECT_META_APP_ID / META_WABA_ID / META_PHONE_NUMBER_ID | Each name has BICONNECT_ prefix; actual numeric IDs |
| BICONNECT_META_APP_SECRET / META_ACCESS_TOKEN / META_VERIFY_TOKEN | BICONNECT_ prefix for each; distinct private values |
| BICONNECT_META_GRAPH_API_VERSION | Exact verified version, no syntheticv99.0/v0.0 |
| BICONNECT_META_TEST_RECIPIENT_ALLOWLIST | JSON list containing exactly one approved international digits-only number |
| BICONNECT_META_SENDER_KIND | META_TEST_NUMBER only after asset evidence |
| BICONNECT_META_ELIGIBILITY_STATUS | VERIFIED_INDEPENDENT only after truthful verification; otherwise UNVERIFIED/INELIGIBLE |
| BICONNECT_META_ELIGIBILITY_REFERENCE | Private evidence reference, not secret or identity document contents |
| BICONNECT_META_PILOT_APPROVAL_REFERENCE / META_PILOT_CONSENT_REFERENCE | BICONNECT_ prefix for each; actual operator approval/consent references |
| BICONNECT_META_PILOT_EXPIRES_AT | ISO8601 with timezone, at most1hour ahead; no automatic renewal |
| BICONNECT_META_PILOT_MAX_REPLIES |5by default, max10POST attempts including rejected/rate-limited attempts |
| BICONNECT_META_PILOT_DATABASE_URL | Separate loopback PostgreSQL development/test DB, isolated from fixture/operational tables |
| BICONNECT_META_PILOT_ENCRYPTION_KEY / META_PILOT_IDENTITY_KEY | BICONNECT_ prefix for each; valid Fernet key and distinct >=32-character HMAC key, protected custody |
| BICONNECT_META_PILOT_TIMEOUT_SECONDS |5by default; finite, max15 |

Keep `BICONNECT_META_WEBHOOK_TEST_ENABLED=false` for this configuration. It enables fixture handling, not the real ingress. No DOKU/Midtrans/Ruijie/provider flags need enabling for this pilot. Do not enable real H-1 or copy live customer IDs into simulator sessions.

## 4. Prepare a genuinely separate local pilot database

Operator approves/provisions separate database/role, backup/key custody and retention. Do not rename/reuse a production or existing customer database. Apply pilot migrations explicitly using a migration-owner configuration, not startup; keep runtime permissions limited to the pilot tables and version SELECT.

From backend, using the approved private pilot configuration (migration-owner file for this one explicit action):

```powershell
.venv\Scripts\python.exe scripts\run_meta_pilot.py --env-file .env.meta-pilot.local --migrate
.venv\Scripts\python.exe scripts\run_meta_pilot.py --env-file .env.meta-pilot.local --check
```

`--migrate` explicitly invokes `meta_alembic.ini` after rejecting operational/unknown tables or other user schemas. It never runs from startup or uses main `alembic.ini`. Select the runtime-role file for subsequent check/ingress/worker if separate; no password-bearing URL in CLI arguments/history. Main head0014 is unchanged. Check must report pilot revisionp0001, no operational/fixture tables. It performs no Graph call and is not credential/eligibility validation by Meta. Back up any prior pilot data/keys before a future upgrade; no automatic downgrade/drop.

## 5. Start only the webhook ingress, then controlled HTTPS

```powershell
.venv\Scripts\python.exe scripts\run_meta_pilot.py --env-file .env.meta-pilot.local --ingress
```

Default loopback port8020; no migration or send. Installed ngrok3.39.11 was inspected offline; no login/tunnel started. After eligibility/config/DB readiness and operator approval of the tunnel account/data handling:

```powershell
ngrok http http://127.0.0.1:8020 --inspect=false --log=false
```

Use the existing authenticated ngrok account via its approved secret configuration. Never pass an auth token as a literal CLI argument. No paid resource/domain required or purchased here. Local inspection is disabled; separately review provider-side traffic retention/TLS before exposing personal data.

Copy the **actual HTTPS forwarding origin shown by your tunnel** and append `/bot/meta/webhook`. This is the exact callback URL to enter; no hostname is invented in the project. Current actual callback URL: **UNCONFIGURED**. Do not tunnel8000/5174/5176/PostgreSQL, or register `/bot/meta/fake-webhook`. Only the dedicated ingress should be reachable. TLS must have a valid public certificate, no HTTP downgrade/self-signed certificate. All non-webhook paths return404 and unsupported methods405.

## 6. Verify and subscribe in the existing Meta app

WhatsApp -> Configuration/Webhooks -> Edit: enter actual callback URL and locally stored VerifyToken. Meta GET must receive exact challenge only for subscribe+matching token. Subscribe to the **messages** field, which carries messages and delivery statuses. Ensure the app is subscribed to the correct WABA (official collection documents `/WABA-ID/subscribed_apps`; prefer authorized dashboard setup, no automatic API mutation here).

Require successful verification/subscription evidence in the actual app. A valid GET challenge does not prove POST delivery, sender eligibility or token permissions. Inspect sanitized local statuses only; access logs are disabled so verification query tokens are not logged by this app. Do not enable debug request-body/header logging at proxy/host.

## 7. Start worker and perform ONE bounded opt-in pilot

```powershell
.venv\Scripts\python.exe scripts\run_meta_pilot.py --env-file .env.meta-pilot.local --worker --watch
```

This is the only step that can send, once enabled and every gate passes. Recipient initiates **Halo** from the registered, operator-controlled WhatsApp number to Meta's test sender. Expected chain: signed inbound persisted -> worker reply -> Graph acceptance -> signed delivered/read event -> recipient actually sees reply. Optionally Paket/Bantuan/interactive buttons within the same approved attempt budget. No mock payment URL/code/paid status or real provisioning is sent. Do not message other contacts or activate bulk campaigns.

Use the exact same private configuration for all ingress/worker processes. Keep identity/encryption keys, scope IDs, consent/approval references and expiry stable throughout that pilot; do not rotate them to reset dedup/budgets. Stop and reconcile before any authorized configuration/key rotation or new pilot. Ingress bounds body64KiB/5seconds, local concurrency20 and DB statement/lock timeouts; provider pacing is shared in PostgreSQL, not a per-process counter.

After callbacks arrive, a worker tick reconciles them. Read-only outcomes (also works after authorization expiry/disable):

```powershell
.venv\Scripts\python.exe scripts\run_meta_pilot.py --env-file .env.meta-pilot.local --report
```

Internal UUID/status/attempts/failure/accepted/delivery timestamp are safe; no raw recipient/text/token. Environment=test reports OFFLINE_FIXTURE, never real evidence. SENT/provider_accepted alone is insufficient. Record the internal job reference, signed delivered/read receipt and a privately held recipient confirmation/screenshot with phone numbers redacted. Only then mark META_TEST_MESSAGE_PASS. Never auto-retry UNKNOWN/SENDING or regenerate replies to force success; reconcile through authorized Meta/operator evidence.429waits cooldown; authorization errors require operator investigation/token correction, not blind retries.

## 8. Stop/revert and future business sender

Stop worker first withCtrl+C in its original terminal; then stop tunnel and ingress. Set PILOT_ENABLED=false and PROVIDER_MODE=MOCK in private configuration. File changes alone do not revoke already-running processes; no hot reload. Expiry <=1hour and persisted STOP independently limit sends. STOP is durable; MULAI does not silently re-opt-in. Keep original references/keys for report/reconciliation; do not delete archives or reset ambiguous jobs.

Main simulator/H-1 remains MOCK and its own configuration/database. To test offline, use existing isolated backend suite; production credentials are unnecessary.

Business sender later requires eligible actual business registration, reviewed phone ownership/registration/billing/templates/recipient consent, independent payment and real voucher fulfillment proof, and a separately authorized controlled rollout. Current code intentionally supports only META_TEST_NUMBER/development, not a production/business-sender switch. Do not bypass this boundary by labelling a business sender as a test sender. No unrestricted production activation is authorized by this guide.


## Master continuation: sender coordination prerequisite

The restricted real pilot additionally requires the actual verified test sender E.164 in BICONNECT_META_TEST_SENDER_E164 (digits only, no +; never the primary BiConnect business number). It is not a substitute for existing eligibility/evidence/credential gates. Real Meta sends and Baileys TEST share an exclusive host-local transport lease, so even an incorrect phone-ID/number mapping cannot enable both on this host simultaneously. Meta reservations expire after120seconds after a crash; Baileys refreshes a30second lease. This is preparation only; no real Graph request, pairing or sender-number validation was performed. Multi-host production remains blocked.
