# M8.4 — HTTPS webhook bootstrap

Date: 2026-10-30, Asia/Jakarta. **WEBHOOK_HTTPS_READY_FOR_DASHBOARD** based on the active managed session and independent checks below. This means public default-deny standby only, not real-event processing or WhatsApp delivery.

## Scope and private configuration audit

This workflow publishes only the existing default-deny standby, never real ingress, worker, payment, Ruijie or frontend servers. No approve-send flag, real message, pairing, Coexistence modification, DNS change, commit or deployment is performed.

Presence-only inspection of backend/.env: API key, queue key, recipient, phone-number ID and sender present; Fernet and628-number syntax valid; no duplicate API_CO_ID variable names; mode remains MOCK. Webhook secret, approval reference, consent reference and expiry absent. No private values printed or changed. Vendor authentication and actual sender ownership are operator-reported from the preceding GET phone-numbers check, not revalidated by sending messages here.

## Implementation and tests

- New `backend/scripts/run_api_co_id_https.py` manages only standby plus official cloudflared. The listener uses the existing launcher factory and serve function, with an additive optional stop event for graceful managed shutdown. Normal ingress/worker approval requirements remain untouched.
- Fixed target127.0.0.1:8791. Exclusive bind checks reject occupied ports by default. Optional bounded waiting never stops another owner. Reuse requires explicit flag and exact standby-body/route validation; a borrowed listener is never terminated by this workflow.
- cloudflared2026.10.6 was found at the operator-specified installed path. No installation or update. An empty per-run YAML config prevents loading existing named-tunnel routes; metrics bind127.0.0.1:0; autoupdate disabled. Backend environment variables are removed from the child environment. Raw cloudflared output is not written to reports: only actual URL and connection confirmation are extracted.
- Hidden supervisor is detached from the command invocation, with a maximum3600-second session, periodic local/public probes, expiry metadata and a per-run stop.request sentinel. Windows Job Object ensures the owned cloudflared exits if its supervisor dies. No permanent service or automatic startup is installed.
- TLS verification is enabled, redirects disabled. Public readiness requires the exact standby503 JSON body plus404 JSON on all tested sensitive routes, not merely a Cloudflare-generated status503.
- Added `backend/tests/test_api_co_id_https.py`: approval, route identity, URL extraction, occupied-port boundary, managed shutdown/restart and Windows owned-child cleanup. The earlier existing backend645-test run is historical; no core business component was changed here and scoped regressions are rerun for launcher/provider/boundaries.

Executed scoped results: **38 passed, zero failures/skips** via run_api_co_id.py --mock-rehearsal (19.368 seconds); **5 passed** via the existing bridge boundary suite. An initial bridge test invocation used the wrong working directory and failed to resolve app; it was corrected to backend and rerun successfully. These results are not added to the historical645 count. No operational migration or customer database access was required.

## Actual diagnostic tunnel

An existing operator-owned listener (PID5036) was verified through OS process metadata as project run_api_co_id.py --standby on8791 with a1800-second timer. It was not force-stopped. A short diagnostic tunnel reused this proven standby solely for testing, then its own supervisor and cloudflared were stopped. The operator listener was left intact.

Diagnostic public HTTPS was verified by a separate Python process: POST webhook503 with the exact local standby body; docs/admin/orders/health/openapi/payments/doku404. Certificate checks remained enabled and no marketing redirect was followed. The diagnostic hostname is retired and must not be registered.

The final supervisor waited, bounded to900seconds, for the operator's timer to release8791 normally. At18:19:58 WIB it started its own fresh3600-second listener and tunnel. This preserved the operator process and provides a full-lived final URL rather than handing over the short diagnostic URL.

## Operator launcher and session management

One foreground command from the workspace (do not start a second copy while the final session is active):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_https.py --approve-public-standby --wait-for-port-seconds 900 --run-seconds 3600
```

This approval flag is justified by the explicit M8.4 authorization for public standby only. It grants no processing/sending approval. The launcher validates local standby, starts the tunnel, extracts the actual trycloudflare URL, verifies public HTTPS and prints the ready status/expiry. Ctrl+C stops its owned components. A hidden session can also be stopped by creating stop.request in the exact run directory recorded in its status.json; never kill unrelated PIDs or delete queue/keys.

Status is refreshed in backend/.private/api-co-id-https-<run-id>/status.json. Each run uses a new directory and does not overwrite unknown data. Check status plus current process/HTTP evidence; an old READY log line is not proof of current availability. Quick URLs change after restart and have no uptime guarantee. The session is intentionally temporary and ends at its recorded expiry; no process-survival guarantee is made beyond the last actual check.

## API.CO.ID dashboard handoff and remaining vendor unknowns

Dashboard: https://crm.api.co.id/en/developers/webhooks

| Field | Value |
| --- | --- |
| Name | BiConnect-FastAPI-Webhook |
| Endpoint | Use only the final actual active URL recorded below, never a guessed hostname |
| Event | Message Received / message.received |
| Channel | WhatsApp |

The official Chat API contract specifies X-Webhook-Signature as hex HMAC-SHA256 over exact raw request bytes. Endpoint secret is generated at creation and shown once in Developers → Webhooks. Capture it directly into ignored backend/.env as BICONNECT_API_CO_ID_WEBHOOK_SECRET in VS Code/private storage; never chat, reports, frontend, CLI arguments or Git. Preserve all existing variables and Fernet key. Signing secret and Bearer API key are different values.

Official documentation describes Test Webhook, responses within five seconds, retries, and automatic endpoint disablement after ten consecutive failed deliveries. It does NOT establish a special URL-verification challenge, acceptance of a503 endpoint at creation, automatic test-on-create behavior, exact retry schedule, or the exact dashboard test-event payload. These remain UNVERIFIED; do not fabricate GET challenges or unsigned200 acknowledgments. If registration rejects standby503, record the exact nonsensitive dashboard requirement and obtain a documented contract before changing behavior.

Safe bootstrap: register while processing is disabled, obtain the provider secret, save it privately, then separately authorize and verify signature in controlled ingress before any approved pilot. Stop repeated Test Webhook calls while standby returns503; check whether the vendor has auto-disabled the endpoint. No real ingress/worker is activated in M8.4 even after secret entry. A later explicitly approved transition must preserve sender/recipient scope and update the temporary URL if needed.

## Rollback

Use Ctrl+C on the foreground supervisor or create its own run-directory stop.request. Owned listener stops gracefully, cloudflared exits and the ephemeral public URL ceases routing. A borrowed operator listener is deliberately untouched. Disable the dashboard endpoint if registered, retain secret/queue/audit, and do not change website, DNS, Coexistence or other processes. Do not delete a database/volume or regenerate keys.

## Official references

- https://docs.api.co.id/chat-api/getting-started/
- https://docs.api.co.id/chat-api/webhooks/
- https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

## Final active-session evidence

**WEBHOOK URL UNTUK DASHBOARD API.CO.ID:**

```text
https://accountability-argument-numerical-calculations.trycloudflare.com/webhooks/api-co-id
```

| Evidence | Actual result |
| --- | --- |
| Final session start | 2026-10-30 18:19:58 WIB / 11:19:58 UTC |
| Scheduled expiry | 2026-10-30 19:19:58 WIB / 12:19:58 UTC; temporary, no uptime guarantee |
| Independent public check | 2026-10-30 18:20:55 WIB / 11:20:55 UTC, separate Python process |
| Listener | 127.0.0.1:8791 only; owner PID34732 |
| Supervisor | PID34732, hidden independent process, still active at check |
| cloudflared | PID26656, registered connection, still active at check |
| POST webhook, local and HTTPS | 503 and exact BiConnect standby JSON detail |
| GET docs/admin/orders/health/openapi/payments/doku | 404 with expected application JSON, local and HTTPS |
| TLS certificate / redirects | TLS verification enabled; successful verified handshake; redirects not followed and no redirect response accepted |
| Queue/worker/send | No queue or worker installed in this app; no WhatsApp message sent |

Per-run state and independent evidence:

`backend/.private/api-co-id-https-04da410671f74ce29243088a143c6cc0/status.json`

`backend/.private/api-co-id-https-04da410671f74ce29243088a143c6cc0/independent-check.json`

To request clean shutdown of this exact workflow without affecting other processes:

```powershell
New-Item -ItemType File -Path .\backend\.private\api-co-id-https-04da410671f74ce29243088a143c6cc0\stop.request
```

The dashboard page was opened in the operator's browser. No form was submitted and no webhook registration or secret capture is claimed. The active URL was checked after detached startup rather than inferred from old logs; both processes are deliberately left running for the handoff.

**PEKERJAAN LOKAL SELESAI. SILAKAN BUKA DASHBOARD WEBHOOKS API.CO.ID.**
