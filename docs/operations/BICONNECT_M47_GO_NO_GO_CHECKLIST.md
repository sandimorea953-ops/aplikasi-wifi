# BiConnect M47 - Go/No-Go Checklist

**Evidence timestamp:** 2026-12-03 12:25 Asia/Jakarta  
**Final verdict:** `M47_PARTIAL_WITH_BLOCKERS`

## M47 planning gate

| Gate | Result | Evidence |
|---|---|---|
| Read M43-M46.1 operational reports | PASS | Reports reviewed before writing this checklist |
| Read-only SSH to existing VPS | PASS | Key-based, strict host-key checked; no credentials displayed |
| Existing backend/worker/proxy/tunnel health | PASS | Active/enabled; local and public API health HTTP 200 |
| Existing adapter safety posture | PASS | Active MOCK, loopback-only `127.0.0.1:8788`, emergency stop active, production blocked, queue zero |
| Current release identity | PASS | VPS on `0.1.0-node24`; remote JavaScript hashes recorded in cutover plan |
| M46.1 code deployed | **NO-GO** | Backend release is M21.1; direct-adapter webhook source absent; backend API/HMAC credentials and backend enable flag absent. Adapter-local credentials are configured separately |
| Unique candidate release tag | PASS | M47 RC `0.1.1-node24`; installer would reject colliding `0.1.0` |
| Candidate checksum/build | PASS | SHA-256 `0d19452f1a8d780c2037aa676d5cf1c8874e0e089452aa4ac8adc5aa39194f83`; 55/55 Node tests, TypeScript build, offline dependency install, two MOCK smoke cycles |
| Source provenance | **NO-GO** | 406-path dirty worktree; candidate is not built from a reviewed clean commit |
| Active customer-store schema | PARTIAL | SQLite integrity `ok`; no event table/rows and no Alembic version table |
| Event-table data migration | **NO-GO** | Current exporter intentionally blocks unsupported non-empty rows; synthetic rehearsal was schema-only, not an actual SQLite-to-PostgreSQL transfer |
| VPS session ownership | **NO-GO** | Local Windows adapter health is connected to masked `628***4667`; VPS session directory is empty; other hosts/accounts not inventoried |
| Encrypted session backup/restore | **NO-GO** | No age binary or session-specific encrypted archive; no recovery proof |
| External alerting | **NO-GO** | Health timer/journal observed; external alert delivery not configured or verified |
| Zero-downtime claim | **NO-GO** | No production cutover test; same-port, single-instance replacement requires restart/stop-start |
| VPS production deployment or live activation | **PROHIBITED in M47** | No approval; no VPS mutations or live actions performed |

## Future GO criteria (all required)

- [ ] Operator approves the exact VPS target, artifact hash, affected paths/units, service impact, operator, maintenance window, and rollback.
- [ ] M46.1 backend and adapter are reviewed, committed, and built from a clean reproducible source revision; final manifest and SHA-256 are independently checked.
- [ ] Paired backend release actually contains the authenticated direct-adapter webhook; backend feature remains disabled until its isolated contract checks pass.
- [ ] Backend and adapter credentials are provisioned via an approved secret channel, values are never logged, rotation/revocation is documented, and runtime flags are confirmed without exposing values.
- [ ] Database choice is explicit. If migrating, a verified full event-table migration passes source/target count and hash checks, same-ID replay/conflict tests, transaction rollback, and post-restart recovery; production data remains untouched until its separate approval.
- [ ] Session inventory covers all possible hosts/processes; one owner is named; encrypted backup and restore are exercised using synthetic data; session handoff has a separate explicit approval.
- [ ] The emergency-stop marker is present and effective; `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, DOKU sandbox, Ruijie mock, and live outbound authorization false are verified immediately before/after any MOCK-only deployment.
- [ ] systemd unit validation, loopback binding, one-process lock, health checks, bounded resources, and rollback are verified in the target-compatible isolated environment.
- [ ] Backend, worker, Nginx, Cloudflare Tunnel, local/public API health, adapter health, and monitoring are measured before/after; success thresholds below are met.
- [ ] Live Baileys remains blocked unless a separate security/product decision authorizes an approved live channel. No runtime guard bypass is allowed.

## Measurable acceptance criteria for a separately approved MOCK upgrade

1. Candidate archive and embedded manifest match the approved SHA-256; no credentials, session files, or SQLite DB are packaged.
2. `systemd-analyze verify` exits 0 for all installed adapter units; config guard accepts only production + MOCK + loopback + live authorization false + stop marker present.
3. Exactly one adapter process holds the lock; only `127.0.0.1:8788` listens; `/health` is HTTP 200 with `mode=MOCK`, `emergency_stop_active=true`, and `production_blocked=true`.
4. Backend adapter integration stays disabled unless its paired release and synthetic contract validation have separate approval. No real customer message enters the path.
5. Backend and public health remain HTTP 200; backend/worker do not restart unexpectedly; systemd records no unexplained adapter restart.
6. A synthetic identical inbound event returns the same cached reply after adapter/backend restart; changed payload under the same ID is rejected; no extra order/voucher/outbound side effect is created.
7. Rollback to the approved previous release restores a healthy MOCK service without deleting state, session data, backups, or the emergency-stop marker.

## Future controlled pilot design (not authorized)

- One newly approved test recipient only; historical `6285899221961` is a candidate, not an active approval.
- One 10-minute window; maximum 4 outbound messages total.
- Greeting/menu, catalog text, and text fallback/navigation only; no checkout, payment, order, voucher, broadcast, or campaign.
- Interactive client rendering needs direct recipient-client evidence and separate approval.
- Capture masked recipient, event/idempotency ID, timestamps, and delivery status. Abort on identity mismatch, duplicate, error, health regression, unexpected send, or emergency-stop failure.
- The current production Baileys guard remains in force. This checklist does not authorize or explain how to bypass it.

## Final decision

**NO-GO for production cutover, VPS deployment of the candidate, database migration, session migration, live Baileys, or real messaging.**

**Planning result:** `M47_PARTIAL_WITH_BLOCKERS`. The M47 candidate and read-only baseline are useful for a separately approved MOCK change, but current backend parity, database-transfer support, session ownership/backup, clean provenance, and live-channel authorization are unresolved.

See [BICONNECT_M47_PRODUCTION_CUTOVER_PLAN.md](./BICONNECT_M47_PRODUCTION_CUTOVER_PLAN.md) and [BICONNECT_M47_ROLLBACK_RUNBOOK.md](./BICONNECT_M47_ROLLBACK_RUNBOOK.md).
