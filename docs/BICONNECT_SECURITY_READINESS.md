# BiConnect — security readiness

28 October 2026. **Local MOCK controls are testable; production is NO_GO.** This is a scoped engineering assessment, not a penetration-test certification or a guarantee of no vulnerabilities.

## Controls and boundaries

| Boundary | Implemented control | Remaining limitation |
|---|---|---|
| Customer simulator | Loopback/development restriction, operator bearer capability plus per-conversation capability, existing expiry and dedup | Not an authentication mechanism for real WhatsApp account ownership |
| Voucher access | Backend ownership plus verified payment evidence; historical technical account bridge preserved | Real sender-to-owner verification remains separate and is not fabricated |
| Admin | Existing server-validated password hash/Basic authentication, rate limit, explicit origins, no secret/voucher-code projection | Shared local admin is not individual production RBAC; use existing identity foundation for authorized rollout |
| MAC request | Ownership verification, three/day per conversation, enum reasons, immutable decision, admin plus separate MOCK capability and explicit confirmation | Application append-only, not protection against DB owner; operational note policy forbids secrets/personal details |
| MAC execution | Existing stable recovery key, current ownership/snapshot check, no online/active/unknown automatic unbind, bounded attempts/cooldown | No real kick, unbind, gateway cleanup or reset API enabled |
| Accounting | Existing protected quota/time/package invariants; only binding/session revision fields mutate | MOCK evidence cannot establish vendor accounting semantics |
| Bridge HTTP | Fixed loopback, Host/Origin checks, no CORS grant, bearer UI key, body/time limits, no-store, CSP, safe text rendering | Local HTTP only; never tunnel this UI/admin to the Internet |
| Bridge backend TEST | Separate HMAC timestamp-signed fixed command set; no customer identity or order mutations | Read-only information replay within its short window is harmless; not a payment/provisioning endpoint |
| Bridge storage | AES-256-GCM per-value encryption, encrypted auth keys/messages/provider IDs, private key file, no event dumps, library logger silent | SQLite metadata/counts remain visible to authorized local owner; Windows ACLs must be preserved; no production key management claim |
| Dedup/recovery | Durable inbound ID+payload fingerprint; atomic reply enqueue; bounded backend retry; SENDING after restart becomes UNKNOWN | Never auto-replay an ambiguous real send; require evidence/operator review |
| Sender exclusion | Fixed shared host-local lease, owner checks, TTL, checks before send, lease failure closes socket | Single-host only; distributed/federated deployments remain blocked |
| Real test scope | Dedicated sender, one explicit opted-in recipient, operator reference, <=1h expiry, 10-reply durable budget, group/history/contact scraping ignored | Pairing/recipient ownership and policy eligibility are operator responsibilities; no such verification occurred in this execution |
| Mock fulfillment | Existing signed payment evidence revalidated, stable order ID, persistent outbox attempt budget/backoff, pre-scope orders excluded | Worker intentionally stops on persistence failure; no real adapter injection |
| Production providers | Ruijie socket/token/provisioning gates retained; no production payment mode enabled; Meta eligibility gate retained | Credentials, scopes, vendor semantics, staging and rollout authorization remain external |

No payment screenshot or customer `sudah bayar` text can make an order PAID. No admin manual-PAID button is introduced. No frontend secret is bundled. QR and pairing codes are only returned to an authenticated loopback operator on explicit request and must not be recorded in screenshots or reports.

## Failure findings and corrections

- Initial MAC admin browser UAT rejected incomplete provenance metadata. Added existing DatabaseRecord/DatabasePage contracts and timezone normalization; did not bypass validation.
- A historical Meta receipt fixture generated a fresh timestamp for a repeated READ notification. Strict dedup correctly rejected that conflicting fixture when time crossed a second. Reused the original timestamp in the fixture and added wrong-recipient rejection; production replay validation remains unchanged.
- Bridge deliberately treats provider-return ambiguity as UNKNOWN, not delivery success. Actual Baileys ACK/read/error updates are the only basis for later delivery state changes; confirmed read/delivery cannot regress from a late error.
- Review found a predictable MAC admin execution key could share a namespace with customer-selected recovery keys. Admin execution now uses a server-HMAC-derived key that is not exposed to clients. A spoofed public-UUID recovery receipt cannot substitute for the actual unbind; SQLite/PostgreSQL attack regression verifies the binding is truly removed by the approved action.
- TEST storage is bound to the approved sender/recipient pair and queued recipients are checked again at dispatch. Changing an allowlist cannot release old messages to an unapproved recipient. Initial real Meta/Baileys transports are mutually exclusive across the entire host, even if number mapping was misconfigured.
- Added sidebar destinations initially pushed the last menu outside the mobile viewport. Bounded scrollable navigation fixed the actual usability defect; all66 admin browser cases then passed.

## Dependency and credential checks

Fresh npm audit on admin-dashboard, whatsapp-bot, public-web and whatsapp-bot/bridge: **0 advisories** each. Bridge dependencies are pinned/locked; installation used `--ignore-scripts`. Installed library imports and authentication codec were exercised offline, without a socket. `pip check`: **No broken requirements found**. These tools have database/coverage limitations and do not certify the unofficial connector safe for a business account.

The source/bundle credential-scan result and final test evidence are recorded in [UAT report](BICONNECT_FINAL_UAT_REPORT.md):307 source files scanned,0 configured-secret matches; existing frontend bundle audits passed. Test-only canaries and explicit empty examples are not real credentials. Private stores, environment profiles, logs, backups, node_modules and build outputs are ignored; nothing was committed or uploaded.

## Production NO_GO conditions

Original requirements and legacy ZIP remain unavailable for a completeness claim. Baileys pairing/real message exchange has not been tested. No provider credentials, ownership/eligibility evidence or vendor approval is inferred. Least-privilege DB roles, audited secret rotation/retention, distributed sender coordination, HTTPS ingress, per-user admin access, incident recovery and explicit production authorization must be verified before rollout. Existing development owner/superuser access does not prove production least privilege.

Do not resolve these gaps by turning off signature validation, inventing API paths, auto-approving LIVE permits, importing exposed old sessions or changing legal identity. No additional production security architecture was activated by this work.
