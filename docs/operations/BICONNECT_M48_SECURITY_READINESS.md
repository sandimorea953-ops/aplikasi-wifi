# BiConnect M48 Security Readiness

**Evidence captured:** 2026-12-03 05:59 UTC  
**Scope:** release controls, systemd, synthetic session backup/restore, and read-only VPS posture

## VPS posture (read-only)

Fresh SSH checks used strict host-key verification and did not display credential values.

| Control or service | Observed |
|---|---|
| Ubuntu / resources | Ubuntu 24.04; 2 vCPU; 3.8 GiB RAM; 58 GiB root filesystem with 54 GiB available |
| Backend / worker | Active and enabled; both report zero systemd restarts |
| Adapter / health timer | Active and enabled; adapter reports one historical restart |
| Nginx / Cloudflare Tunnel | Active and enabled |
| Adapter/backend binding | `127.0.0.1:8788` and `127.0.0.1:8792` |
| Backend and adapter health | HTTP 200 |
| Public API health | HTTP 200; TLS verification result 0 |
| Adapter mode | `MOCK`; emergency stop active; production blocked; queue depth 0 |
| Sender / recipient | Not configured |
| Backend STOP_SALE | Explicit `BICONNECT_STOP_SALE_ENABLED=true` in deployed environment file |
| DOKU / Ruijie | `sandbox` / `mock` in deployed backend environment file |
| `BICONNECT_LIVE_WRITES_DISABLED` | **Absent** from deployed backend environment file; effective value is not proven |
| Backend adapter integration | Enable flag absent; active backend release lacks the M46.1 webhook |
| Emergency-stop marker | Present |
| Active customer database | SQLite; read-only integrity check `ok` |

The explicit absence of `BICONNECT_LIVE_WRITES_DISABLED` is a NO-GO blocker. The value was not inferred from newer local defaults, and no setting was changed.

## Packaged service controls

`systemd-analyze verify` passed for all four M48 package units:

1. `biconnect-direct-adapter.service`
2. `biconnect-direct-adapter-healthcheck.service`
3. `biconnect-direct-adapter-healthcheck.timer`
4. `biconnect-direct-adapter-backup.service`

The separate systemd verification command also passed the existing backend and worker units (2/2). Verification used an isolated Ubuntu 24.04 container and did not start or enable any service.

The candidate unit pins MOCK mode, disables experimental Baileys and automatic inbound reply, binds to loopback, uses a dedicated `biconnect-wa` account, uses `flock` for single-instance protection, requires the emergency-stop marker, and sets resource limits and systemd hardening options. These unit settings are candidate-package facts, not VPS-installed facts.

## Encrypted synthetic backup/restore rehearsal

The exact backup and restore scripts were exercised in a disposable Ubuntu container with an ephemeral age identity and a synthetic-only session fixture. No real Baileys credentials or local/VPS session files were read or copied.

| Check | Result |
|---|---|
| Refuse backup while service is active | PASS |
| Encrypt synthetic archive and verify SHA-256 | PASS |
| Refuse restore while service is active | PASS |
| Reject corrupted ciphertext without creating destination | PASS |
| Restore to absent destination; verify hashes and `0700`/`0600` ownership/modes | PASS |
| Reject wrong age identity without replacing destination | PASS |
| Reject invalid checksum without changing destination | PASS |
| Reject occupied destination without overwriting it | PASS |

Result: **8/8 PASS**, fixture-only. The backup script requires the service stopped and the session lock free; the restore script requires an empty destination and a valid checksum/identity.

The VPS itself has no configured session directory at the service path, no `age` binary, and zero encrypted session backup archives. Therefore, a real session backup, restore, ownership handoff, or rollback has **not** been demonstrated.

## Isolated install and rollback

The actual M48 archive was checksum-verified and passed its embedded manifest checks in a disposable Node 24.21.0 container. The installer ran without `--activate`; `systemctl` was stubbed and no service was started. Rollback switched the isolated `current` link to a synthetic previous release and preserved a synthetic persistent-state marker and emergency-stop marker.

Result: install rehearsal **PASS**, rollback rehearsal **PASS**. This does not constitute a VPS install, systemd activation, health check on the installed service, or production rollback.

## Runtime and secret-handling observations

- Artifact scan found no `.private`, session, `creds.json`, or SQLite paths.
- Candidate health/log checks used synthetic identities; no secrets were emitted.
- A repository content-signature scan reported no high-confidence credential marker. The two private-key-like matches were a scanner test string and a test that generates RSA keys in a temporary directory.
- External paging/alert delivery was not tested.
- The FastAPI signal probe returned health 200 and complete shutdown logs, but its process exit status was 143. This is not counted as a successful exit-status check.

## Security decision

Local isolation safeguards are validated for the candidate. Production is **not ready for cutover** because the backend's explicit live-write guard is absent, the paired webhook release is not deployed, session ownership/backup is unresolved, and the source is dirty. Keep all current production controls unchanged; do not activate or bypass the Baileys guard.
