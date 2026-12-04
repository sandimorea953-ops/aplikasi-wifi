# BiConnect M47 - Production Cutover Plan

**Evidence timestamp:** 2026-12-03 12:25 Asia/Jakarta  
**Scope:** planning and read-only verification only  
**Verdict:** `M47_PARTIAL_WITH_BLOCKERS`

## Decision

The local adapter release candidate is built and its MOCK-only package checks pass. The existing Biznet VPS remains on the M45 `0.1.0` adapter release in MOCK mode. M46.1 backend code is not deployed: the active backend release is `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`, the deployed release does not contain `direct_adapter_webhook.py`, the backend adapter flag is absent/default-disabled, and backend adapter API/HMAC secrets are absent.

The only confirmed authenticated Baileys runtime during this inspection was the local Windows adapter: health returned `EXPERIMENTAL_BAILEYS`, connected, masked identity `628***4667`, emergency stop active, production blocked, and queue depth zero. The VPS adapter is a separate MOCK process and its session directory contains no files. The session was not read, moved, copied, restored, or activated.

This is not a zero-downtime or live-readiness finding. Adapter service replacement requires a process restart or stop/start on the same loopback port. A live Baileys transition also requires exclusive session ownership and the existing production runtime guard intentionally blocks it. No cutover, VPS mutation, pairing, message, payment, or voucher action is authorized by this report.

## Baseline and release candidate

The M43, M44, M45, M46, and M46.1 operational reports were read. At inspection, `git rev-parse HEAD` was `b1091f150a261cfbb805df72d301af8a1c8fb343` and the worktree had **406 changed/untracked paths**. M46.1 source changes remain local and uncommitted; the release archive is an immutable artifact of that working tree, not a clean commit release.

| Item | Evidence |
|---|---|
| Current VPS adapter release | `/opt/biconnect/direct-adapter/releases/biconnect-direct-adapter-0.1.0-node24` |
| VPS adapter build hashes | `dist/server.js`: `7da5999488c9ba4850005e16cc235bbe67dcc4b945e11c86eab70c9d0d61ed12`; `dist/store.js`: `276520483d22ba132610bfe205dd24628269bac614cf29fa495cf0f3ba0c28fe` |
| M45 local artifact | `biconnect-direct-adapter-0.1.0-node24-m45-final.tar.gz`, SHA-256 `c62505357280246435c71ebb12963a856677732b80f923cce9f90e8784d9ae74`; matches the M45 report |
| M47 candidate | [biconnect-direct-adapter-0.1.1-node24-m47-rc1.tar.gz](../../deploy/artifacts/biconnect-direct-adapter-0.1.1-node24-m47-rc1.tar.gz) |
| Candidate SHA-256 | `0d19452f1a8d780c2037aa676d5cf1c8874e0e089452aa4ac8adc5aa39194f83` |
| Candidate lock SHA-256 | `5194ed1bff51e8262881bd47099544db531b96d0185d331566e63e0cf6f293d0` |
| Candidate build hashes | `dist/server.js`: `36e0521f349b60c82a174bd44b8f44d7f4a8c6e9fe593048a0cface936811d38`; `dist/store.js`: `80d23f2cd7fee7d9933f47722c8d1300c2b898b3fdc853d184ffd7d5a7b10d38` |
| Candidate validation | Node `24.21.0`; runtime validation PASS; adapter tests **55 PASS / 0 FAIL / 0 SKIP**; strict production TypeScript build PASS; offline production dependency install PASS, 0 audit findings; two isolated MOCK start/health/authenticated-shutdown cycles PASS; 2,226 packaged files; 0 session, credential, or SQLite paths |

The first local candidate draft used manifest tag `0.1.0-node24`, which the installer would refuse because that release already exists on the VPS. That draft was removed; the final candidate is uniquely tagged `0.1.1-node24`. The installer changes the `current` symlink and reloads systemd even without `--activate`, so invoking it against the active service is not a no-impact operation: an automatic restart could load the new code. Do not install it during M47.

## Timestamped VPS read-only evidence

SSH used the existing key-based identity with batch mode and strict known-host checking. No credential values, private keys, environment secrets, customer rows, or session file contents were printed.

| Observation at 2026-12-03 12:25 +07 | Result |
|---|---|
| Host/runtime | `BiConnect`, Ubuntu 24.04, kernel `6.8.0-111-generic`, 2 vCPU, Node `v24.21.0` |
| Resources | Load `0.01, 0.02, 0.00`; 3.8 GiB RAM, 3.1 GiB available; 58 GiB disk, 54 GiB available; uptime 22 days |
| Backend/worker/proxy/tunnel | `biconnect-backend`, `biconnect-worker`, Nginx, and `cloudflared` active and enabled; backend and worker each report 0 systemd restarts |
| Adapter | `biconnect-direct-adapter.service` active/enabled, one process, `NRestarts=1`; systemd `flock` single-instance lock present in ExecStart |
| Health | VPS backend and adapter loopback health returned `ok`; adapter reports `MOCK`, emergency stop active, production blocked, no authenticated phone, sender or recipient, queue depth zero |
| Public API | `https://api.biconnect.click/health`: HTTP 200, TLS verification result 0 |
| Ports/firewall | Adapter only on `127.0.0.1:8788`; backend on `127.0.0.1:8792`; UFW active with OpenSSH allow rules; Nginx and Cloudflare Tunnel active |
| Safe flags | Adapter environment confirms production + `MOCK`, loopback, auto-reply false, experimental Baileys false, live outbound false; stop marker exists as `root:biconnect-wa 0640`. Backend environment has STOP_SALE true, DOKU sandbox, Ruijie mock |
| Backend adapter integration | `BICONNECT_DIRECT_ADAPTER_ENABLED` and backend API/HMAC credentials absent from the running backend environment; backend integration therefore remains disabled/default-false. Adapter-local API/HMAC secrets are configured but their values were not read |
| Active backend release | `/opt/biconnect/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`; deployed direct-adapter webhook source file absent |
| Database | Active customer store `/var/lib/biconnect/customer_vault.sqlite`, SQLite; `PRAGMA quick_check=ok`; no `alembic_version` table and no `direct_adapter_inbound_events` table |
| Session state on VPS | Session directory is `biconnect-wa:biconnect-wa 0700`, contains 0 regular files, and has no `creds.json`; no session was opened |
| Backups | `/var/backups/biconnect` is `root:root 0700`; 123 files exist but were not enumerated/read. No `baileys-session-*.tar.gz.age` archive or sidecar exists; `age` is unavailable; backup unit is static, with no enabled backup timer |
| Health monitoring | Health-check timer is active and recent health-check journal entries completed successfully. No external alert delivery was verified |
| Rollback assets | Existing `0.1.0-node24` release and rollback helper are present; no VPS rollback was executed |

The SQLite file is mode `0644`, but its parent directory `/var/lib/biconnect` is `biconnect:biconnect 0750`, which limits path traversal to root and the service group. Confirm group membership/least privilege in a separately approved security review; no file permissions were changed.

The VPS inventory is point-in-time evidence. No other machines or accounts that might hold the WhatsApp identity were enumerated. The local adapter health endpoint confirmed an existing connected session at inspection time; this is not authorization to use or move it.

## Database migration safety

M46.1 added `direct_adapter_inbound_events` locally and added matching PostgreSQL DDL. The M46.1 schema-parity and inbound replay tests passed in the full backend run (**1,213 passed / 0 failed / 284 skipped**). The backend exporter only copies six legacy tables and deliberately returns `BLOCKED_UNSUPPORTED_TABLES` for non-empty tables outside that set; it does not migrate inbound event records.

The active VPS customer store has no inbound-event table, so **there are no records in that table to migrate today**. That is not evidence that the M46.1 schema is deployed: the active backend release is older and lacks the webhook source. The current store is SQLite, not PostgreSQL; no PostgreSQL service or Alembic version table was observed.

An isolated, network-disabled PostgreSQL 17 schema-only rehearsal used two synthetic event rows. It verified the declared table constraints, same-ID duplicate idempotency, changed-hash conflict detection, transaction rollback with no partial row/status update, record-count equality (2 source fixtures / 2 target rows), and persistence of the cached response and AMBIGUOUS state across a container restart. The container was removed afterward. **This did not exercise a SQLite-to-PostgreSQL transfer** and does not close the exporter gap.

Before any database switch, implement and rehearse a separately reviewed transfer that preserves the full event record (ID, sender, payload hash, state, claim, timestamps/expiry, exact cached response and error), verifies source/target counts and hashes, handles destination conflicts, runs atomically, supports rollback, and proves post-restart replay. Do not migrate production data in M47.

## Security and release gates

- Adapter/backend contract uses a service token and HMAC-SHA256 with timestamp and nonce checks; the adapter listener and backend webhook are intended to be loopback-only. Candidate tests validate signature tampering, replay, and loopback systemd configuration.
- M46.1 inbound processing claims IDs atomically, replays the exact completed response, rejects payload conflicts, marks uncertain stale work AMBIGUOUS, and retains rows for 30 days. This is local code/test evidence, not deployed VPS behavior.
- Adapter outbound delivery is keyed/idempotent in its local store; `flock` protects a single adapter process on this VPS. In-memory rate-limit and backend nonce state are not cross-host coordination and need a single-process/one-owner assumption.
- STOP_SALE is explicitly true; DOKU is sandbox; Ruijie is mock; adapter experimental Baileys and live outbound authorization are false; emergency stop is active.
- `BICONNECT_LIVE_WRITES_DISABLED` was not explicit in the running process environment. The local M46.1 code defaults it to true, but the effective value in the deployed older backend was not independently proven. Require explicit `true` before any future change.
- The production unit hard-pins MOCK and disables experimental Baileys. Do not weaken or bypass that guard. Baileys `7.0.0-rc14` remains an unofficial prerelease integration; no live-client compatibility or production delivery is certified.
- External paging/alert delivery, encrypted session backup/restore, and actual VPS rollback are not verified.

## Future cutover sequence (not executed)

The sequence below is a proposal only. Each production mutation needs a fresh, explicit approval naming the target, file/service changes, operator, time window, and rollback.

1. **Freeze the release:** review the 406-path dirty worktree, select the exact M46.1 backend/adapter changes, commit them to a clean release branch, rebuild from that commit, and confirm the candidate manifest/checksum. The current archive is not a substitute for source review or a clean commit.
2. **Prepare the paired backend release:** deploy no backend adapter integration until the M46.1 webhook exists in the exact backend release, DB schema parity is verified, and non-placeholder backend API/HMAC credentials are provisioned securely. Keep `direct_adapter_enabled=false`.
3. **Choose the database plan:** retain the current SQLite customer store for the initial MOCK rehearsal, or implement and prove the missing full event-table migration before a PostgreSQL cutover. No automatic DB switch is included.
4. **Reconfirm ownership and backups:** enumerate every machine/process/account that can use the WhatsApp identity. Keep the existing local owner isolated; do not copy credentials. Provision and test an `age` identity and encrypted backup/restore with synthetic data; then, only after separate approval, plan the single-owner handoff. No valid VPS session backup currently exists.
5. **Obtain installation approval:** present the exact `0.1.1` archive and sidecar, current `0.1.0` rollback target, service/account/unit/config/state changes, backend impact, disk/resource plan, maintenance window, and approved rollback. Keep the emergency-stop marker present.
6. **MOCK package upgrade, if approved:** pause the health timer; stop the adapter to prevent an unexpected restart loading a changed symlink; verify the archive checksum and manifest; install into the unique versioned release; validate units/config; leave backend integration disabled; start only the MOCK service after its own approval; confirm one process, loopback-only bind, emergency stop active, production blocked, and public/backend health unchanged. This causes adapter health downtime; zero downtime is not established.
7. **Backend MOCK integration, if separately approved:** configure credentials and feature flag only after contract tests against an isolated backend/database pass. Start with synthetic inbound only; retain STOP_SALE, LIVE_WRITES_DISABLED, DOKU sandbox, Ruijie mock, and emergency stop. Confirm duplicate replay after restart and no customer-facing traffic.
8. **Live channel decision:** stop. The current production guard prohibits live Baileys. Any future live messaging must use an approved channel and a separately reviewed security/operations decision; no instruction here bypasses the guard or authorizes session transfer or messages.

## Controlled pilot design (future, approval required)

- Candidate recipient: `6285899221961`, from historical test evidence only; it is **not currently authorized**. Obtain fresh operator and recipient consent before any live test.
- Proposed limit: one recipient, one 10-minute window, at most **4 outbound messages total**.
- Allowed content: plain-text greeting/menu, catalog text, and one text navigation/fallback reply. No checkout, payment link, order creation, voucher, customer data, broadcast, group message, or campaign.
- Interactive payload rendering would require a separately approved test and direct observation on the recipient's client; serialization alone is not proof.
- Log masked recipient, event/idempotency IDs, timestamps, mode, response status, and delivery receipt. Do not log secrets or full customer payloads.
- Abort immediately on any identity mismatch, non-MOCK mode before approval, emergency-stop failure, duplicate/conflict, unexpected queue/send, health regression, or recipient complaint. Keep emergency stop active; the current production guard prevents the pilot until an approved channel and implementation exist.

## Remaining blockers

1. M46.1 backend/adapter changes are not deployed; production backend release is M21.1 and lacks the direct-adapter webhook.
2. Candidate source is from a dirty working tree and has no committed build provenance.
3. SQLite-to-PostgreSQL transfer of non-empty inbound event rows is unsupported.
4. Active WhatsApp session ownership is not globally proven; local process remains connected, VPS session directory is empty, and no encrypted VPS session backup exists.
5. Current runtime guard blocks production Baileys; no live activation or pilot is ready.
6. Explicit `LIVE_WRITES_DISABLED=true`, external alerting, encrypted backup/restore, and actual VPS rollback remain unverified.

See [BICONNECT_M47_ROLLBACK_RUNBOOK.md](./BICONNECT_M47_ROLLBACK_RUNBOOK.md) and [BICONNECT_M47_GO_NO_GO_CHECKLIST.md](./BICONNECT_M47_GO_NO_GO_CHECKLIST.md) for controlled recovery and acceptance gates.
