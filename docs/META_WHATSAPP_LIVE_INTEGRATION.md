# Official Meta WhatsApp integration - restricted pilot

28 Oktober2026. **Safe local engineering implemented; actual Meta pilot BLOCKED by prerequisites.** No real Graph request, token acquisition, tunnel, template submission or WhatsApp send was performed.

## Audit and architecture

Existing `CloudApiOfflineAdapter` remains exact-MockTransport-only. Fake webhook, order/payment/voucher conversation engine and H-1 scheduler remain unchanged in purpose. Old `/bot/meta/webhook` records disabled fixture events, not a real sender; it now rejects PILOT mode so real events cannot enter fixture tables.

The canonical pilot URL path is also `/bot/meta/webhook`, on a **separate webhook-only ASGI ingress**, normally loopback8020. It contains only GET verification and POST ingestion, no docs/OpenAPI/admin/orders/debug/database routes. Do not expose the main backend8000. These are separate applications/security boundaries, not competing routes inside one app.

Flow: signed Meta event -> validate raw-body HMAC/WABA/PhoneNumberID/one recipient -> encrypted durable inbox commit -> HTTP200 -> explicit worker -> pure shared `bot.package_description`/catalogue information -> durable outbox reservation -> official Graph POST -> accepted reference -> independently signed delivery/read event. No in-request message generation or outbound I/O. DB failures return503; sender retries the same provider ID. There is no in-memory BackgroundTasks queue to lose on restart.

Shared business data/logic: existing PACKAGES and `package_description`; default mock catalogue text is preserved. Pilot calls read-only `pilot_information`, never `bot.message`, fixture conversations/customers, checkout or fulfillment. Package selection/confirmation in real chat does not create orders. All8prices retained;140/190GB explicitly described as simulation-only. Purchase/usage/renewal/history requests explain that automated commerce/real voucher data are not connected. Help uses the previously supplied business number/location without asserting affiliation. This intentionally limited informational subset is not full customer production commerce.

## Contract evidence

Official [Meta Postman Cloud API collection](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api) search/documentation evidence confirms bearer-authenticated version/PhoneNumberID messages endpoint and WABA/messages/status envelope fields. Reused existing verified text/interactive shapes; no undocumented endpoint. Direct developers.facebook.com pages returned inaccessible/429, and a direct Postman open sometimes returned a sign-in shell. No active API version or sender entitlement was inferred; configure the version verified in the actual Meta application. Unit-testv99.0 is synthetic and is not a supported-version recommendation.

[WhatsApp Messaging Policy](https://whatsappbusiness.com/policy/) was reviewed, including government/political use, opt-in/out and24-hour service window. Policy restricts law-enforcement/military entities. User states owner **Sandi Morea**; this is USER_REPORTED, not proof of independent legal operation, eligible registered Meta account or vendor approval. Never alter ownership/affiliation to evade restrictions. Institution-owned or unclear registration remains BLOCKED pending official clarification. Ruijie/network permissions are separate from Meta eligibility.

## Configuration and fail-closed gate

Default `BICONNECT_META_PROVIDER_MODE=MOCK`, `BICONNECT_META_PILOT_ENABLED=false`. PILOT requires all of:

- Environment development/test, a **Meta-provided test sender**, numeric App/WABA/PhoneNumberIDs, explicitly verified Graph API version.
- One digits-only international recipient, operator-controlled/consented; no business number assumed to be a consenting recipient.
- Eligibility status VERIFIED_INDEPENDENT with evidence reference, operator approval and consent references. These are operator attestations, not automatic vendor verification.
- Explicit enable, timezone-aware expiry at most1hour ahead, max1..10attempts(default5). No auto-renewed authorization.
- Five distinct valid server secrets: AppSecret, VerifyToken, AccessToken, pilot Fernet key, pilot identity HMAC key; no placeholder/default token. Pilot identity/encryption keys cannot reuse simulator keys.
- Separate loopback development/test PostgreSQL database, not configured main database. Runtime readiness rejects operational/fixture tables in non-test environments.

MOCK fake transport is allowed only with environment=test and a test namespace; test configuration cannot construct a LIVE socket. Development real transport is fixed to `https://graph.facebook.com/{configured-version}/{configured-phone-id}/messages`, bearer header only, no redirect/proxy environment/automatic POST retry. No Graph token validation/refresh call exists. Real templates/H-1/business sender/production environment are blocked by this pilot adapter.

All variable names/setup are in [operator guide](META_WHATSAPP_OPERATOR_SETUP.md). Environment edits are not hot-reloaded: stop worker first to revoke, stop ingress/tunnel, then change mode/keys and restart only after renewed authorization. TTL and persisted STOP remain enforced during a running process.

## Isolated storage and migrations

`pilot_store.PilotBase` uses four new tables: contacts, events, outbox, budget, prefixed `meta_pilot_`. Dedicated Alembic context `meta_alembic.ini`/`p0001`, version table `meta_pilot_alembic_version`. Main Alembic remains0014, so existing readiness and M4-M8 schemas are compatible. **No main or production migration executed.** Tests migrate/restore only owned schemas. Actual pilot database has not been created/configured.

Recipients/text/provider IDs are encrypted; identity/provider/event IDs indexed using server HMAC. No contact names/media/raw webhook body persist. Unique event ID/fingerprint rejects conflicts; unique outbox event prevents duplicate replies. Budget is locked/consumed atomically before POST; shared5-second pacing and429cooldown persist across workers/restarts. Runtime should use a reviewed least-privilege pilot DB role; migration owner/backups/retention are operator responsibilities on the approved target.

Worker does not hold a DB transaction during network I/O. It commits SENDING before POST; timeout/network/5xx/malformed success become UNKNOWN. A crash or ambiguous DB commit can leave SENDING; neither status is auto-replayed. Exactly-once delivery is not promised by Meta. Investigate these states rather than resetting/regenerating messages.401/403are terminal and pause the current budget; other non4294xx are terminal.429uses Retry-After and bounded attempts/quota. Arbitrary upstream error text is suppressed.

Signed status callbacks verify account/phone/recipient again; status ranking prevents sent/failed regressing delivered/read. Unknown provider references wait in the inbox; a fast receipt may precede accepted-ID persistence. Unknown references are not guessed onto a job. Provider acceptance alone is not recipient delivery evidence.

STOP is persisted immediately during ingestion, cancels unsent jobs and prevents subsequent automatic replies; MULAI does not auto-reconsent. A request already reserved/in flight before opt-out cannot be recalled; later claims recheck the persisted opt-out. Reply window is bounded by the signed inbound timestamp+24hours and the shorter pilot permit expiry. No unsolicited template initiation.

## Files and verification

New backend: `integrations/whatsapp/pilot.py`, `pilot_store.py`, `services/meta_pilot.py`, `api/meta_pilot.py`, `scripts/run_meta_pilot.py`, `meta_alembic.ini`, `meta_alembic/env.py`, `meta_alembic/versions/p0001_pilot.py`, `tests/test_meta_pilot.py`.
Modified: `core/config.py`, `api/bot.py`(fixture-mode gate only), `services/bot.py`(shared pure catalogue), `.env.example`. No payment/Ruijie/frontend source changed.

Final focused35tests passed offline with isolated SQLite/PostgreSQL: default denial/zero socket construction, signature/sender/WABA/phone scope, interactive/text/unknown types, dedup/conflict, out-of-order receipts, opt-out, persistent budget/cooldown/concurrency, timeout/auth/network/ambiguous commit, rollback, isolated migration and no financial/provisioning side effects. Strict transport isolation, local CLI migration/check/report and fake loopback HTTP/delivery smoke verified. Complete existing regression23/23stepsPASS:594backend,39frontend unit,155ordinary browser +4runtime browser, all frontend checksPASS. Evidence/limits in [test report](META_WHATSAPP_LIVE_TEST_REPORT.md); no historical559count substituted and no actual delivery claimed.
