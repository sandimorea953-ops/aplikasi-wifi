# WhatsApp API.CO.ID — local integration

> Current M8.3 checkpoint (2026-10-30): [bounded pilot wiring, launcher, actual evidence and operator gates](API_CO_ID_LIVE_PILOT_READINESS.md). The offline-only limitations below describe the earlier baseline. PILOT wiring now exists, but no public ingress or real send has been activated; production LIVE is still denied. Existing historical test counts remain unchanged below.

2026-10-30: OFFLINE_ADAPTER_READY; LIVE BLOCKED. No public webhook URL has been issued, no API credential loaded, and no real message sent.

## Actual validation results

- New provider tests: 16 passed, zero failures, zero skips (final focused run).
- Full backend discovery snapshot: 568 tests, 361 passed, 207 skipped, zero failures; 600.444 seconds. The snapshot began before four additional provider tests were added; all sixteen provider cases were subsequently verified in the focused run. This is not a claim that all PostgreSQL integration tests ran: optional PostgreSQL suites require BICONNECT_TEST_POSTGRES_URL and were not activated by this run.
- Regression log: backend/test-output/api-co-id-regression.log (ignored).
- New/updated content scan: zero findings for private-key/GitHub-token/long Meta-token patterns. This is a bounded pattern scan, not a guarantee for all historical files.
- Configuration presence-only check: all five API.CO.ID private/sender/recipient fields absent, mode MOCK. No values printed.
- Warnings observed: existing Starlette/httpx deprecation and Pydantic enum serialization warning; no failed assertions.
- No migration, operational data edit, real send, tunnel, DNS, deployment, commit or push performed.

## Audit and architecture

Existing MOCK, Meta Cloud fake/pilot, BAILEYS bridge, voucher_purchase, payment and delivery paths are unchanged. The existing side-effect-free `bot.pilot_information` handles Halo, Paket/Katalog and Bantuan. This provider intentionally uses that informational subset; it does not connect a real sender to mock checkout or infer voucher ownership from a telephone number. Payment and Ruijie remain untouched/MOCK. The existing full voucher-purchase simulator remains the place for simulated checkout.

The separate `app.integrations.whatsapp.api_co_id` application exposes only POST `/webhooks/api-co-id`, without Swagger, admin, health, database or order endpoints. It is not mounted in the main application. Default ingress returns 503. Test dependency injection supplies a local encrypted durable SQLite queue and MockTransport. Both ingress and send reject LIVE. No sockets, public tunnel, or activation switch are installed by this milestone.

Local inbox/outbox uses a separate SQLite file, never the operational PostgreSQL database. Explicit transactions and primary-key message digest deduplicate across processes. Message IDs and fingerprints use HMAC; recipient/text are Fernet-encrypted. An atomic QUEUED → SENDING claim commits before outbound work. Successful fake sends become MOCK_SENT. Errors become UNKNOWN; crash-left SENDING and UNKNOWN require reconciliation and are never automatically resent. This is at-most-once automatic attempt, not a claim of exactly-once provider delivery. Keep queue key and signing key stable across restart; rotation needs a reviewed migration. Local SQLite is not offered as a multi-host production queue.

## Verified vendor contract

- Base URL and Bearer API key: https://docs.api.co.id/chat-api/getting-started/
- Text POST `/api/v1/public/messages/send`: `phone_number`, `channel=whatsapp`, `message_type=text`, `content`, explicit `whatsapp_phone_number_id`. Success uses `success` and `data.message_id`: https://docs.api.co.id/chat-api/messages/
- Webhooks: https://docs.api.co.id/chat-api/webhooks/ — `message.received`, top-level `event`/`timestamp`, `data.message_id/customer_phone/channel/direction/message_type/content`. Signature is hex HMAC-SHA256 of the unmodified request body with endpoint secret in `X-Webhook-Signature`. No Meta signature prefix is used.

Some vendor language examples reference `event_type` although the payload example uses `event`. The implementation follows the documented payload example strictly; obtain a signed dashboard delivery sample before enabling LIVE, and confirm actual schema and business-number scope in that sample. Do not relax validation blindly.

Signature is verified before parsing. Signed timestamp must be within five minutes, message ID reuse with conflicting content returns409, and exact duplicates are acknowledged without new work. Confirm vendor redelivery timestamp/retention rules before live rollout: legitimate old retries can currently be rejected. Only one exact configured recipient is accepted. Unsupported/nontext/outbound/non-WhatsApp events are rejected. Body has64KiB/five-second limits. Persistence failure returns503 without acknowledgment. Raw payloads, headers, keys and phone numbers are not logged. Timeout/ambiguous send never automatically retries; vendor send-idempotency/reconciliation contract remains unverified.

## Local verification

From workspace PowerShell:

```powershell
Push-Location backend; try { .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_api_co_id.py -v } finally { Pop-Location }
```

Tests create synthetic credentials, a non-contacted fixture identity, encrypted temporary queue, fake transport, and exercise the HTTP ingress through TestClient. They require no local key or vendor account. They test Halo/catalog/help, signature, replay, conflicts, parallel duplicates, restart, encryption, ambiguous sends, socket denial, response redaction and persistence failure. They do not verify delivery to a phone.

## Private configuration

Use the new BICONNECT_API_CO_ID_* entries in backend/.env.example as names only. Store actual values in ignored backend/.env or a server-side secret manager, never chat, command-line arguments, browser code or commits. API key and webhook signing secret are different secrets. The dashboard displays the endpoint secret once; capture it directly into private storage. Use a locally generated Fernet key for QUEUE_KEY, stored separately from the queue with user-only Windows permissions and an encrypted backup. TEST_RECIPIENT must be one operator-controlled or expressly consenting number. PHONE_NUMBER_ID must be the actual connected business sender ID, not an invented number. Keep MODE=MOCK; these values do not authorize LIVE.

## Pending dashboard settings and public ingress

Public HTTPS webhook URL: **BLOCKED / NOT_PUBLISHED**. Do not enter a made-up URL in the vendor dashboard.
After a separately reviewed pilot activation, endpoint shape is `https://<approved-isolated-host>/webhooks/api-co-id`. Subscribe only to `message.received`, channel WhatsApp where dashboard filtering supports it. Store the dashboard-generated secret privately. No Meta GET challenge is assumed by this provider contract.

For an approved future local pilot, run only this restricted ingress on a separate loopback port (suggested8791) and publish a path-restricted HTTPS tunnel to it. Tunnel every other path to404; never tunnel the main FastAPI8012, simulator, dashboard, PostgreSQL or bridge. Domain/tunnel creation is not performed or approved here. Existing biconnect.click DNS and website must remain untouched. The current factory deliberately remains unavailable to public traffic until explicit runtime pilot authorization, real send transport and queue-worker wiring are reviewed. Do not publish the injected mock ingress as a real webhook.

## Real-message acceptance procedure — not executed

1. Confirm single consenting recipient, sender/account IDs, signed payload schema, replay/redelivery behavior, sender exclusion with Meta/bridge, rate/budget limits, Coexistence behavior and rollback owner. Do not pair/unlink/re-register the business phone.
2. Approve bounded pilot authorization and implement the live runtime sender gate, persisted opt-out, bounded quota/cooldown, expiry, cross-provider exclusion and real durable worker wiring. Current stage deliberately has none of these live capabilities.
3. Approve restricted HTTPS ingress publication, configure vendor endpoint and secret, verify signature-negative request and privacy controls, then enable only that one recipient.
4. Recipient sends Halo from their own WhatsApp. Observe signed receipt → durable enqueue → chatbot → official send response → actual phone receipt. Test Katalog and Bantuan. Do not send unsolicited tests or payments/vouchers.
5. Record actual evidence without message bodies/secrets; stop ingress/worker and disable the vendor endpoint on rollback. Preserve queue for reconciliation. Do not change Coexistence, existing site or payment providers.

No claim of live success is permitted until step4 is actually observed.
