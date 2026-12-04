# BiConnect M48 Execution Report

**Evidence captured:** 2026-12-03 05:59 UTC (12:59 WIB)  
**Scope:** local implementation, isolated Linux validation, and read-only VPS verification  
**Verdict:** `M48_PARTIAL_WITH_BLOCKERS`

## Executive decision

The M48 adapter release candidate is reproducible from the current working tree, its four packaged systemd units validate, synthetic encrypted session backup/restore and isolated installer/rollback rehearsals pass, and the fresh VPS baseline remains healthy and MOCK-only.

M48 is not ready for deployment approval. The candidate is not built from a clean committed source revision; the active VPS still runs adapter `0.1.0-node24` and backend `M21.1`; the active backend has no M46.1 direct-adapter webhook; `BICONNECT_LIVE_WRITES_DISABLED` is absent from the deployed backend environment file; and no VPS session directory or encrypted session backup exists. The two-process E2E validates menu/catalog and replay guards, while the full purchase-to-voucher journey is covered by backend tests rather than one combined live-process rehearsal. A FastAPI SIGTERM probe logged complete shutdown but returned shell status 143, so that process-exit assertion is not counted as a pass.

No VPS configuration, service, database, release, or session was changed. No WhatsApp pairing/message, real payment, or real voucher operation occurred.

## Implemented and verified

- Added a SQLite atomic-claim regression using two independent processes in [test_m46_1_inbound_dedup.py](../../backend/tests/test_m46_1_inbound_dedup.py). The focused file passed **5/5**; Pylance reported **0 diagnostics**.
- Built adapter release `biconnect-direct-adapter-0.1.1-node24` twice from identical inputs; the resulting archive bytes and SHA-256 matched.
- Verified the release checksum and manifest. The manifest covers 2,226 files; the archive has 2,563 file/directory paths and **0** session, credential, or SQLite paths.
- Ran `systemd-analyze verify` on all **4/4** units packaged in the candidate.
- Rehearsed the age-encrypted backup and restore scripts using synthetic-only data. Eight backup/restore success and fail-closed checks passed.
- Installed the release candidate and rolled it back to a synthetic previous release inside a disposable Linux container. Persistent state and the emergency-stop marker remained present; no service was activated.
- Ran the combined FastAPI + Node MOCK E2E for menu/catalog delivery, duplicate suppression, payload conflict rejection, and emergency-stop enforcement.
- Ran fresh read-only SSH checks. Backend, worker, adapter, health timer, Nginx, and Cloudflare Tunnel were active/enabled; backend, adapter, and public health returned HTTP 200; adapter remained MOCK and production-blocked.

## Test results

| Area | Result |
|---|---|
| Full backend regression | **PASS** — 1,214 passed, 0 failed, 284 skipped; 96 subtests passed; 2 warnings; 364.50 s |
| M46.1 inbound replay/dedup targeted tests | **PASS** — 5 passed, including atomic claims across separate processes |
| Adapter Node regression | **PASS** — 55 passed, 0 failed, 0 skipped |
| Adapter strict TypeScript build and test-source type check | **PASS** |
| Production dependency install with network disabled | **PASS** |
| npm audit | **PASS** — 0 findings |
| Reproducible candidate build | **PASS** — 2 builds, byte-identical archive and checksum |
| Candidate integrity/content scan | **PASS** — SHA-256 matches sidecar; manifest verified; no credential/session/database paths |
| Packaged systemd unit verification | **PASS** — 4 units, 0 failures |
| Synthetic encrypted backup/restore matrix | **PASS** — 8 checks |
| Isolated installer/rollback rehearsal | **PASS** — install without activation and rollback; persistent state preserved |
| Two-process MOCK E2E | **PASS** — menu, catalog, duplicate, conflict, and emergency-stop checks |
| Standalone adapter SIGTERM probe | **PASS** — health in MOCK; signal handler completed; exit code 0 |
| FastAPI SIGTERM probe | **INCONCLUSIVE/FAIL ASSERTION** — health was HTTP 200 and shutdown-complete logs appeared, but the parent observed exit status 143 |
| Read-only VPS health baseline | **PASS** — local backend/adapter and public health HTTP 200; no configuration changes |
| Repository-wide `git diff --check` | **FAIL (pre-existing)** — two trailing-whitespace lines in `backend/app/domain/customer_store.py` (lines 821 and 841); not introduced or changed by M48 |

The 284 skips and the two warnings are preserved as emitted by the complete backend run; they are not counted as passes. See the [E2E test report](./BICONNECT_M48_E2E_TEST_REPORT.md) for the separation between process-level and backend-only checkout coverage.

## Production and safety findings

- Active adapter release: `biconnect-direct-adapter-0.1.0-node24`; candidate `0.1.1-node24` is not installed.
- Active backend release: `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`; M46.1 webhook source is absent.
- VPS adapter health: `MOCK`, emergency stop active, `production_blocked=true`, queue depth 0, sender/recipient unset.
- Backend configuration file explicitly contains STOP_SALE enabled, DOKU sandbox, and Ruijie mock. `BICONNECT_LIVE_WRITES_DISABLED` is absent; the effective value on the older deployed backend is therefore **not proven**.
- Backend adapter integration flag is absent. The M46.1 webhook is not deployed.
- Active customer database is SQLite and `PRAGMA quick_check` returned `ok`; the inbound-event table is absent.
- Adapter session path is configured, but its directory is absent. `age` is unavailable and the encrypted-session-archive count is zero. No session contents were opened.
- The emergency-stop marker is present. No changes were made to STOP_SALE, payment/fulfillment modes, adapter mode, or the marker.

## Blockers and next gates

1. Review and freeze the exact source changes, create a clean reviewed commit, and rebuild the candidate from that commit.
2. Resolve and verify explicit `BICONNECT_LIVE_WRITES_DISABLED=true` for the deployed backend before any change.
3. Prepare and independently verify the paired M46.1 backend release and its database schema; keep backend adapter integration disabled until separately approved.
4. Complete a single combined-process MOCK journey through order creation, sandbox payment callback, mock fulfillment, and voucher response, including outbound idempotency and restart recovery.
5. Resolve the FastAPI shutdown exit-status assertion in a target-equivalent service harness.
6. Establish session ownership and separately approve any future session operation. No session migration is ready or authorized.
7. Obtain explicit, scoped approval before installing or activating any release on the VPS.

**Final verdict:** `M48_PARTIAL_WITH_BLOCKERS`. M48 evidence supports an isolated MOCK candidate only; it is not evidence of VPS installation, live WhatsApp readiness, or production cutover.
