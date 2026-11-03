# BICONNECT M10 — FINAL NATIVE WHATSAPP IMPLEMENTATION

## Status and boundaries

2026-10-31 UTC local follow-up to M10.3. Local implementation is prepared;
external stages remain PENDING_OPERATOR / EXTERNAL_BLOCKED. No old pilot
authorization is reused. This document does not certify production readiness.

| Component | Actual status |
| --- | --- |
| Backend / PostgreSQL | Local regression results recorded below; development DB read-only preflight PASS, revision0014 |
| HTTPS / Cloudflare | NOT_PUBLISHED; installed cloudflared, no authenticated named-tunnel certificate; domain ownership not established |
| Webhook | Loopback-only8792; default OFF, unsigned standby POST503, other routes404 |
| HMAC | Raw bytes SHA256 / X-Webhook-Signature; offline verified, genuine secret missing |
| Native List / Reply Buttons | Fake transport verified; no real phone verification in this milestone |
| Interactive inbound | Precise API.CO.ID wrapper/business scope/context mapping CAPTURE_PENDING |
| Sender / Worker | MOCK/OFF; no real responder started |
| Audit | Encrypted durable inbox and append-only logical audit; isolated SQLite transaction tests |
| API.CO.ID | GET phone-numbers200, sender record/number match, Connected; GET webhooks200, one existing endpoint, zero enabled |
| Ruijie / Midtrans | Unchanged; no LIVE operations |

## Changes

- `backend/app/integrations/whatsapp/api_co_id_native_webhook.py`: separate
  invalid-signature and authenticated rate buckets. Invalid traffic cannot spend
  the authenticated provider quota. Authenticated ignored events require durable
  audit before ACK. Capture raw-body redaction after24h preserves event IDs and
  audit, using EXPIRED_CAPTURE. Shape reporting refuses expired ciphertext.
- `backend/scripts/run_api_co_id_native_webhook.py`: owned stop-file monitor for
  standby/capture as well as worker; bounded shutdown and capture maintenance.
- `backend/scripts/native_webhook_ops.py`: safe operator commands, GET-only
  preflight, strict route probes, permit-required capture/pilot, scoped stop.
- `backend/scripts/run_native_webhook_https.py`: explicitly approved, signed,
  TTL-bound ephemeral Quick Tunnel supervisor. Reuses only a verified isolated
 8792listener; owns/stops only its cloudflared child, including Windows Job guard.
  OS-only child environment excludes provider credentials. No provider mutation
  or sender activation. A new private signed approval must match server approval
  reference, fixed origin and capture-only purpose; no permit issuer is added.
- `BiConnect-Webhook.ps1`: root operator entry point.
- `backend/tests/test_native_webhook.py`, `test_native_operator_tools.py`:
  rate-flood isolation, capture expiry, approved-origin checks, tampered/expired
  approval rejection and no subprocess construction without explicit approval.

No migrations, root `.env` writes, key changes, provider/Cloudflare configuration
changes, public website changes, payment changes, commit or push.

Capture is at most10 encrypted samples per permit. Raw capture retention is24h:
logical redaction runs on capture startup or explicit maintenance; decrypted
shape access also expires. This is not physical disk erasure and cannot promise
scheduled cleanup while Windows is off. Historical audit is preserved.

## Official contract and gaps

Official references:
[messages](https://docs.api.co.id/chat-api/messages/),
[webhooks](https://docs.api.co.id/chat-api/webhooks/),
[Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

Outbound remains POST `https://chat.api.co.id/api/v1/public/messages/send` with
private Bearer configuration. Webhook HMAC verifies raw bytes, not serialized JSON.
Documented webhook management permits listing/detail and enabling. Creation,
secret retrieval, disabling and provider test must use authenticated CRM GUI
unless the vendor supplies an official API contract. No internal endpoint is
invented. The genuine secret is shown once; save privately, never paste in chat.

Support confirmation of native entitlement is distinct from actual wrapper proof.
The installed runtime envelope remains blocked until a genuine authenticated
capture establishes raw-message location, cardinality, business scope and the
accepted-outbound receipt to Meta context.id association. Test fixtures are
explicitly synthetic. Do not enable runtime by changing capability booleans.

## Operational guide

From the workspace root, PowerShell:

```powershell
.\BiConnect-Webhook.ps1 -Action Preflight -ProviderReadOnly
.\BiConnect-Webhook.ps1 -Action Test
.\BiConnect-Webhook.ps1 -Action FullRegression
.\BiConnect-Webhook.ps1 -Action Standby -RunSeconds 600
```

Standby needs no signing secret or LIVE approval. It does not send, open a
tunnel, start queues or expose the main API/admin. Port8792 only binds loopback.

After the combined operator checkpoint, use fresh private paths supplied for
that one session. These are command templates, not issued authorizations:

```powershell
.\BiConnect-Webhook.ps1 -Action Capture -EnvFile <private-profile> -PermitPath <fresh-private-permit> -SessionDir <receiver-session> -ApproveIngress -RunSeconds 1200
.\BiConnect-Webhook.ps1 -Action HttpsStart -EnvFile <private-profile> -ApprovalPath <fresh-public-approval> -SessionDir <new-tunnel-session> -ApprovePublicSession
.\BiConnect-Webhook.ps1 -Action HttpsCheck -EnvFile <private-profile> -ApprovalPath <fresh-public-approval> -SessionDir <tunnel-session>
.\BiConnect-Webhook.ps1 -Action VerifyProvider -EnvFile <private-profile> -ApprovalPath <fresh-public-approval> -SessionDir <tunnel-session>
.\BiConnect-Webhook.ps1 -Action Shape -EnvFile <private-profile>
.\BiConnect-Webhook.ps1 -Action ExpireCaptures -EnvFile <private-profile>
.\BiConnect-Webhook.ps1 -Action PilotIngress -EnvFile <private-profile> -PermitPath <fresh-private-permit> -SessionDir <receiver-session> -ApproveIngress
.\BiConnect-Webhook.ps1 -Action Pilot -EnvFile <private-profile> -PermitPath <fresh-private-permit> -SessionDir <worker-session> -ApproveSend
```

Pilot commands remain contract-blocked until actual capture is reviewed. A
private profile retains MOCK payments/Ruijie and uses the existing encryption
key; no replacement key or fictional secret. Quick Tunnel URL is temporary,
changes on restart, is not a permanent managed hostname and has no uptime SLA.
No biconnect.id ownership, zone access or DNS change is assumed.

Rollback: disable only the newly created webhook through CRM first, then:

```powershell
.\BiConnect-Webhook.ps1 -Action EmergencyStop -SessionDir <worker-session>
.\BiConnect-Webhook.ps1 -Action Stop -SessionDir <receiver-session>
.\BiConnect-Webhook.ps1 -Action Rollback -SessionDir <tunnel-session>
```

Each command writes only that private session's stop marker; no arbitrary
process kill, STOP reset, audit deletion, DB reset or webhook API mutation.
Use the same SessionDir as the process. The tunnel supervisor does not stop a
borrowed receiver; stop that receiver separately. Expiry cannot reauthorize a
new session automatically. Ambiguous sends are never automatically retried.

## Combined approval checkpoint

Before external activation, operator must approve the temporary public resource,
new CRM message.received/whatsapp endpoint, private secret setup, bounded capture
and24h retention; confirm sender628***4667/tester628***4660 ownership/consent;
approve at most20minutes/8information-only replies, new inbound only, and rollback.
No old approval, DNS/website change, purchase, payment, provisioning, broadcast,
other recipient or24h operation is included. Login/MFA and secret entry may
require operator GUI; never send a secret through chat.

## Live verification

Pilot authorized: NO (fresh checkpoint pending). Started/ended: NOT_STARTED.
Inbound/outbound:0/0. Budget used:0/8 (no permit issued). Native List/Button:
NOT_VERIFIED_LIVE. Provider GET success is not delivery evidence. Operator phone
confirmation: none for this milestone. Real worker: not started.

## Validation evidence

- Final PowerShell native suite55/55 PASS, including the negative launcher test.
- Operator suite5/5 PASS including rejection before subprocess construction.
- Actual standby TCP test: POST503; /docs,/admin,/orders,/health,/openapi.json,
  /payments,/doku,/ all404; timeout exit0 and port closed. Artifact:
  `backend/test-output/m10-final-runtime.json`.
- PS preflight read-only completed; expired-capture maintenance did not create
  an absent runtime database. Stop command verified in an isolated session dir.
- Complete backend/PostgreSQL run804/804 PASS,0failed/0skipped,676.177s.
  One additional negative launcher test was added after discovery and is covered
  by the final55-test subset:805unique backend tests verified across these runs.
  Do not add55again.
- Complete runner29/29 PASS_OFFLINE, exit0. Artifact:
  `backend/test-output/m8-20261031T040211Z/summary.json`.
- Frontend/bridge unit54PASS (admin29, simulator7, website4, bridge14).
  Browser173PASS (admin69, simulator50, website48, full-runtime6).
  Typecheck/lint/build/bundle checks PASS; catalog check PASS. M7 repeated21-test
  subsets are already counted in backend and are not added again.
- Unique total1032PASS across full run plus the final extra launcher test:
 805backend +54Node unit +173browser;0failed/0skipped. Complete runner's own
  snapshot totals1031 because the extra launcher test was added after discovery.
- Python AST syntax PASS on six changed Python files; private `.env` sensitive
  value comparison against eight changed source/doc/PS files: zero matches.
  Evidence `backend/test-output/m10-final-secret-audit.json`. No unconfigured
  Python linter/typechecker or whole-history security scan is claimed.
- Root PowerShell Standby command also exited0 after2seconds. No listener8792
  or API.CO.ID responder/cloudflared process was left active after local checks.

## Final verdict and next actions

Local work does not imply HTTPS/provider/native verification. Minimum remaining
steps are the combined approval, genuine private signing secret and business
Meta ID, authenticated capture, precise adapter review, and an authorized native
click test with phone confirmation. Keep external activation blocked until then.
