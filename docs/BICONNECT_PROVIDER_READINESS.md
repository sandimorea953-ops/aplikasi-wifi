# BiConnect — provider readiness

28 October 2026. Scope and status are intentionally separate from local test success.

| Provider | Available implementation | Current verified evidence | Status / next prerequisite |
|---|---|---|---|
| WhatsApp MOCK | Existing backend conversation engine; encrypted Node bridge simulator; full voucher-only purchase | Offline unit, PostgreSQL, browser and actual runtime UAT | PASS within MOCK scope |
| Baileys bridge | Pinned `baileys@7.0.0-rc14`; explicit QR/pairing-code hooks, encrypted auth state, bounded reconnect, persistent queue and ACK tracking | Import/crypto codec, fake socket and local HTTP/PG tests; **no real socket/pairing** | Prepared for operator test, real exchange BLOCKED until dedicated number/recipient consent/profile/pairing |
| Meta Cloud | Existing separate official test-number pilot, signature verification, durable encrypted inbox/outbox, quota and opt-out; shared sender exclusion added | Fake HTTP regression only | BLOCKED: verified account eligibility, actual sender number/IDs/version/keys, opt-in, evidence, isolated DB and approved ingress |
| Qiscus | No guessed endpoint, credential or feature | No official account/contract/access evidence available | NOT_SUPPORTED / BLOCKED_EXTERNAL |
| DOKU mock | Signed simulation intent/notification, verified SUCCESS before voucher | Existing and new purchase/replay/failure regression | PASS MOCK; not QRIS or real money |
| DOKU Checkout Sandbox | Existing isolated documented client/signing foundation | Official-shaped/mock contract tests | BLOCKED until actual product entitlement and Sandbox credentials/authorization |
| DOKU Direct QRIS SNAP | Separate product/capabilities; not treated as Checkout entitlement | Existing preparation only | BLOCKED until explicit SNAP contract/access/credentials |
| Midtrans | Existing Sandbox QRIS adapter, webhook verification and status handling preserved | Existing mock/unit/PG regression | Offline implementation retained; no new real Sandbox/production transaction verified |
| Ruijie MOCK | Existing inventory fallback, voucher generation/delivery, session recovery and telemetry | Package/concurrency/ledger/accounting regression | PASS MOCK; cannot access real Wi-Fi |
| Ruijie read-only | Existing tenant/network/inventory/client plans, authorization gate and audit foundation | Offline/fake-transport tests only | LIVE BLOCKED by vendor/operator authorization and unresolved external contract prerequisites |
| Ruijie mutation | Disabled production provisioner; no reset/kick/unbind invented | Denial tests | NO_GO / MANUAL_ACTION_REQUIRED until official capability and explicit authorization |

## Verified library evidence and compatibility limits

QR/connection events, credential updates, message-upsert/update events and pairing-code API were reviewed against the [maintainer example](https://github.com/WhiskeySockets/Baileys/blob/master/Example/example.ts). The encrypted store follows the authentication state/key-store interface rather than copying plaintext session files; the [maintainer auth-state implementation](https://github.com/WhiskeySockets/Baileys/blob/master/src/Utils/use-multi-file-auth-state.ts) describes that interface. The installed pinned package was typechecked and its crypto/auth serialization tested offline. These observations do not prove real QR pairing, real pairing-code compatibility or future protocol support.

Baileys is unofficial and the chosen version is a release candidate. Number restrictions/account loss are possible. Initial TEST accepts only explicit text from the single configured recipient; numbered text is the supported fallback. No unverified interactive-button, group, media, file/invoice, bulk or contact-scraping capability is exposed. In TEST, real voucher/account data and commerce are deliberately inaccessible until a separately verified ownership/provider integration exists.

## Production activation sequence

Retrieve missing original requirements if completeness against them is required. Preserve current keys/data/backups. Obtain actual vendor entitlements and approved API semantics, eligible account ownership and privacy/consent decisions. Complete controlled Sandbox/test-number verification with explicit permission and masked evidence. Validate staging privileges, authentication, monitoring, recovery and distributed coordination. Only then request a separate production rollout approval. Passing MOCK UAT never changes these gates automatically.

The immediate optional external action is to prepare the actual dedicated WhatsApp test profile locally and explicitly pair through the authenticated bridge UI; do not paste credentials, QR or pairing codes into chat.
