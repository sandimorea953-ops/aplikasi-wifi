# BiConnect M15.1 — Production Readiness & Persistence Bootstrap Report

**Updated:** 2026-11-12 12:46 Asia/Jakarta

**Decision:** `M15_1_PRODUCTION_MOCK_DEPLOYED — POST_DEPLOY_VERIFIED`
**Deployment completed:** 2026-11-12 12:41:18 Asia/Jakarta. Production now runs the M15.1 release in MOCK mode. Provider-live activation and voucher sales remain disabled.

## Executive summary

The persistence bootstrap and M15.1 release deployment both completed under the operator-authorized maintenance window. Fresh SQLite backup and isolated restore verification passed; bootstrap preserved the pre-existing audit files byte-for-byte and linked Safe R2 paths to the shared private state; the hardened deployment script activated the immutable release and recorded `HEALTHY`. Backend, worker, Nginx, Cloudflared, health/readiness, SQLite integrity, worker heartbeat, and required safety flags passed post-deploy checks. No Nginx reload was needed because both config files and enabled symlink targets were identical.

This report supersedes the earlier “not run / production unchanged” planning text below. Production was changed only within the authorized scope. WhatsApp API.CO.ID remains MOCK, STOP_SALE remains true, Ruijie remains mock, and DOKU remains sandbox.

## Production execution results

- Baseline: current `v2026.11.11-m11-m14-safe-r2`; previous `v2026.11.11-backend-security`.
- Fresh SQLite backup: `/var/backups/biconnect/customer_vault_20261112_053221.sqlite.gz`; SHA-256 `2ea8f9a157aaee8366a4a97a700032ee077e885d9ae932d74a4bfd8274bbaa2e`. Official online backup script ran with `RETENTION_DAYS=99999` so older backups were not pruned. Checksum passed and official isolated restore verification passed; customer row counts were suppressed.
- Persistence bootstrap: state `/opt/biconnect/deployment-state/private-bootstrap-20261112T053718Z-72479`; private copy `/var/backups/biconnect/private-migration/20261112T053718Z-72479`. The status is `ACTIVE`. Control dirs are `root:biconnect 0751`; deployment-state is `root:root 0700`; shared is `root:biconnect 0750`; shared private is `biconnect:biconnect 0700`. The application user is not permitted to write the control directories.
- Private-state verification: source manifest matched both the protected original tree and `/opt/biconnect/shared/.private` (4 entries including the root); each of the three original audit files compared byte-for-byte equal after deployment. Safe R2 and M15.1 root/backend `.private` links resolve to that same shared target. No audit file contents were read or emitted.
- Release: `v2026.11.11-m15.1-20261111T151946Z-deca77e946`; archive SHA-256 `125601d05c9de4cf4bcdb19b480236e1dd1f3e4bf822971447b887b831b239a1`; manifest validated 159 payload files and their SHA-256 values on the VPS. Requirements are identical to Safe R2; installed runtime check passed for 9 distributions and `pip check` found no broken requirements.
- Activation: hardened `deploy_release.sh` returned exit code 0 and status `HEALTHY`; `current` points to M15.1 and `previous` points to Safe R2. No existing release was overwritten. Shared virtualenv was not modified.
- Services: backend, worker, Nginx, and Cloudflared are active and enabled. Worker systemd retains `User/Group=biconnect`, `ProtectSystem=strict`, `NoNewPrivileges=yes`, and writable paths limited to `/var/lib/biconnect`, `/var/log/biconnect`, and shared private. Healthcheck passed; `/health` and `/ready` returned healthy JSON.
- Database: `PRAGMA integrity_check=ok`; `inbound_wamid_dedup` and `worker_heartbeats` are present. Consecutive read-only heartbeat checks returned `outbox_worker|OK|MOCK|0|5` then `outbox_worker|OK|MOCK|0|1` (last field is age in seconds). No live send was initiated.
- Nginx: both packaged configs byte-identical to installed configs and enabled symlink targets already correct; deployment did not reload Nginx. `nginx -t` passed after deployment.
- Logrotate: timer active after bootstrap; service was idle at preflight. Its configuration continues to point at `current/.private`, which resolves to shared state.
- Safety flags after deployment: `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_API_CO_ID_MODE=MOCK`, `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_EMBEDDED_WORKER=false`.
- Error/retry review: 0 backend/worker error-priority journal entries and 0 `OUTBOX_RETRY_SCHEDULED` matches in the 10-minute post-deploy window. The initial deployment healthcheck saw transient empty-body JSON parse diagnostics while the backend was starting, then retried successfully; subsequent healthchecks passed without errors.
- Rollback readiness: state `HEALTHY`, rollback target exists at Safe R2, and the M15.1 release carries the tested rollback script. Rollback was not run because deployment and health checks passed. Shared private data must be retained during any code rollback.

Fresh production observations for this deployment were obtained through strict-host-key SSH. The archive and code were staged in a unique temporary directory; the bootstrap and helper were installed root-owned in a mode-0700 directory before executing as root. No secret, database, customer data, or audit-log contents were transferred locally.

## Pre-maintenance baseline and read-only production observations

Read-only observations immediately before the maintenance window:

- Host: `BiConnect`, Ubuntu 24.04. Active release: `/opt/biconnect/releases/v2026.11.11-m11-m14-safe-r2`; previous recorded release: `/opt/biconnect/releases/v2026.11.11-backend-security`.
- `/opt/biconnect` and `/opt/biconnect/releases` were owned by `biconnect:biconnect` with mode `0751`. `/opt/biconnect/deployment-state` and `/opt/biconnect/shared/.private` were absent.
- Backend and worker were active; `/health` and `/ready` returned healthy responses. `nginx` and `cloudflared` were previously observed active. SQLite integrity was previously verified `ok`.
- Safety values observed without displaying secrets: `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_API_CO_ID_MODE=MOCK`, `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_EMBEDDED_WORKER=false`.
- Existing service units allowed writes at `/opt/biconnect/current/.private`. The proposed shared path is `/opt/biconnect/shared/.private`; Safe R2 paths through `current/.private` resolve there after the symlink change. Local M15 units already allow the shared path directly.
- `BICONNECT_VAULT_DB_PATH` is `/var/lib/biconnect/customer_vault.sqlite`; this persistent database is separate and is not moved by this procedure.

These are read-only/historical observations, not a fresh deployment preflight. All production conditions must be checked again immediately before any authorized bootstrap.

## `.private` audit and persistence target

Safe R2 reads configuration from release-root and backend `.private` paths, including the Ruijie config fallback. Its WhatsApp channel registry uses the release-root `.private/whatsapp-transports.sqlite`. M15.1 also appends audit events under release-root `.private` (Meta and API.CO.ID audit files), and uses private runtime/configuration paths under both release-root and `backend/.private` (including Ruijie, DOKU sandbox, demo/bridge state, and channel registry). Both path shapes must resolve to the same shared directory so a release switch or rollback cannot split writers.

The customer vault's fallback path is under `.private`, but production explicitly points it to `/var/lib/biconnect/customer_vault.sqlite`. This bootstrap does not move or modify that database. Logrotate targets `/opt/biconnect/current/.private/*.jsonl`; it will continue to target the shared tree after `current` resolves through the release symlink.

Metadata-only inventory observed in the latest read-only VPS inspection (no log contents were read or printed): three regular files, no symlinks/special files, all owned by numeric UID:GID `999:988`:

| File | Mode | Bytes | SHA-256 |
|---|---:|---:|---|
| `meta_live_pilot_audit.jsonl` | 0664 | 2509 | `6f3a0de57e2ca7664c4cd20af34ff8a8ff57a856b9d8a6c1c9a413161d8d69a8` |
| `api_co_id_live_audit.jsonl` | 0644 | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `api_co_id_live_audit.jsonl.1` | 0644 | 3175 | `d472c95e316993071a5e8516e31e130e4d0e6cea83577845b8f36a9b6a2021c9` |

The rotated `.1` file is included explicitly in the inventory; it must be preserved. The observed open-descriptor count under the directory was zero at that inspection. This does not replace a fresh check at execution time.

## Bootstrap implementation and recovery properties

Files added for this blocker:

- `deploy/scripts/bootstrap_m15_persistence.sh` — root-only, locked, idempotent bootstrap with pre-cutover compensation and explicit forward recovery.
- `deploy/scripts/private_tree_manifest.py` — private manifest writer/comparator. It records file names, types, mode, UID/GID, size, timestamps, xattr hashes, and file SHA-256 into a root-only manifest; it never prints file content. It rejects symlinks and special files.
- `deploy/scripts/test_m15_persistence_bootstrap.sh` — isolated Ubuntu WSL2 synthetic transaction suite.

Only the two control directories `/opt/biconnect` and `/opt/biconnect/releases` are changed to `root:biconnect 0751`; there is no recursive ownership change. `/opt/biconnect/deployment-state` is `root:root 0700`; `/opt/biconnect/shared` is `root:biconnect 0750`; the shared `.private` target is `biconnect:biconnect 0700`. Existing private tree contents must already belong to `biconnect:biconnect`; otherwise the script stops for explicit reconciliation instead of recursively changing ownership.

Before snapshot/copy, the script stops the `logrotate.timer` if active, waits for `logrotate.service` to be idle, refuses any remaining `logrotate` process, and acquires an exclusive lock on `/var/lib/logrotate/status`. It then stops backend and worker, verifies they stopped, and checks for open descriptors under the source `.private`. This prevents moving a file while an application or copytruncate rotation is writing it. A root-only timestamped backup and metadata/checksum manifest are created before cutover. The original tree is retained in the protected transaction state; neither copy is deleted by bootstrap.

Before link cutover, failure restores control-directory metadata, services, and timer state while preserving the original source tree and any duplicate backup. After cutover, recovery is intentionally forward-only: the script keeps both old snapshot and shared source of truth, restores the shared links, and restarts/healthchecks the old Safe R2 code. It never copies the stale snapshot back over newer audit data. `--recover STATE_DIR` completes this forward recovery. Application rollback after a future release switch must retain `/opt/biconnect/shared/.private`; it must not restore the old copied tree over it.

## Local test evidence

Final command, run on 2026-11-12 in Ubuntu WSL2 as root. The test uses a disposable `/tmp` fixture and fake systemd/lsof; the final two checks use temporary transient units in the local WSL systemd manager:

```powershell
wsl -d Ubuntu -u root -- bash -lc 'cd /mnt/c/Users/CYBORG/BiConnect && bash deploy/scripts/test_m15_persistence_bootstrap.sh'
```

Exit code: **0**. Final harness marker: `M15_PERSISTENCE_BOOTSTRAP PASS; FAIL=0`.

| Check | Result |
|---|---|
| logrotate status lock contention blocks cutover | PASS |
| Open private-file handle blocks cutover | PASS |
| Injected pre-link failure preserves source and restores metadata/services/timer | PASS |
| Copy, root-only backup, four-entry synthetic manifest/content verification | PASS |
| Control directory ownership/modes and effective app-user write denial | PASS |
| Shared-private app-user read/write access and idempotent `apply`/`--verify` | PASS |
| Synthetic append visible through root/backend private paths | PASS |
| Release symlink switch and application rollback preserve the same shared audit inode and rotated file | PASS |
| Injected post-link, service-start, and healthcheck failures recover forward without splitting data | PASS |
| Symlink in private tree rejected without following/replacing it | PASS |
| systemd direct shared-path `ReadWritePaths` write under `ProtectSystem=strict` | PASS |
| systemd legacy `current/.private` symlink path write under `ProtectSystem=strict` | PASS |

The test's injected `ERROR`/`CRITICAL` messages are expected assertions for failure handling. They are not harness failures; the process exited zero and all recovery assertions passed. The earlier attempted WSL invocation from the restricted sandbox was denied by Windows (`Wsl/E_ACCESSDENIED`); the exact final command was rerun with the approved local execution privilege and passed. No VPS path or service was involved.

Additional observed read-only VPS facts: active units previously showed the legacy `ReadWritePaths=/opt/biconnect/current/.private`; no deployment lock was present at inspection; logrotate 3.21.0 used daily `copytruncate`, and its timer was active while its service was inactive. These observations require revalidation before the bootstrap.

## Production bootstrap and deployment execution

The operator authorized the maintenance window in this session. The bootstrap was run using the root-owned script below; its uploaded copy was SHA-256 checked and kept under /root mode 0700, with the helper mode 0600. The release archive was transferred to the unique staging directory, checksum-checked, and its full manifest/member inventory/payload hashes were validated before extraction.

Local SHA-256 values at report time:

| File | SHA-256 |
|---|---|
| `deploy/scripts/bootstrap_m15_persistence.sh` | `3eef93f0cb27cb65fe94d4d7b11bd478353af6d31b1a275abb07782fda8a96e6e` |
| `deploy/scripts/private_tree_manifest.py` | `c290ddcc560880e3dd1a9e3b8040451558126591d9d1ee54215a69f592dae6a3` |
| `deploy/scripts/test_m15_persistence_bootstrap.sh` | `bcf8fb34d40391c4260e7a422399eb983290b63ffff0031d761deb6d1efd9027` |

The test hash is displayed here with a readability space only; actual SHA-256 is `BCF8FB34D40391C4260E7A422399EB983290B63FFFF0031D761DEB6D1EFD9027`.

Transfer command used with the existing SSH configuration and strict host-key checking; no authentication method or credential was changed:

```powershell
$tag = 'v2026.11.11-m15.1-20261111T151946Z-deca77e946'
$folder = Join-Path 'C:\Users\CYBORG\BiConnect\backend\test-output\releases' $tag
$bootstrap = 'C:\Users\CYBORG\BiConnect\deploy\scripts\bootstrap_m15_persistence.sh'
$manifest = 'C:\Users\CYBORG\BiConnect\deploy\scripts\private_tree_manifest.py'
Get-FileHash -Algorithm SHA256 $bootstrap
Get-FileHash -Algorithm SHA256 $manifest
Get-FileHash -Algorithm SHA256 (Join-Path $folder "$tag.tar.gz")
scp -o BatchMode=yes -o StrictHostKeyChecking=yes $bootstrap $manifest (Join-Path $folder "$tag.tar.gz") (Join-Path $folder "$tag.tar.gz.sha256") biconnectadmin@139.190.99.196:/tmp/biconnect-m15-bootstrap-20261112T0533Z/
```

Preflight gates evaluated immediately before the authorized run (all passed):

1. Host key/identity and current/previous release match the expected Safe R2 baseline; no unexplained drift or concurrent deployment/rollback exists.
2. Backend, worker, Nginx, and cloudflared are healthy; `/health` and `/ready` are healthy; disk/inodes have room for the full private backup and copy.
3. Safety flags remain STOP_SALE=true, API.CO.ID=MOCK, Ruijie=mock, DOKU sandbox/disabled, embedded worker=false. No secret values may be printed.
4. Current `.private` is the expected real directory, no symlinks/special files exist, all entries have expected biconnect ownership, and the full inventory/hash matches the reviewed baseline or has been reconciled explicitly.
5. `lsof`, `flock`, `logrotate`, `systemctl`, `python3`, and the canonical logrotate status file exist; the timer/service can be paused and restored. No active file descriptors remain after services stop.
6. Existing backup destinations do not collide; private backup target has sufficient space and can be root-only. The app can read/write shared files after cutover, while it cannot write control directories.
7. The currently installed units and script assumptions have been reviewed against production. This bootstrap does not change the production unit files; it tests legacy `current/.private` writability locally.

Commands executed after the preflight and fresh backup gates:

```bash
sudo install -d -o root -g root -m 0700 /root/biconnect-m15-persistence-bootstrap-20261112T0533Z
sudo install -o root -g root -m 0700 /tmp/biconnect-m15-bootstrap-20261112T0533Z/bootstrap_m15_persistence.sh /root/biconnect-m15-persistence-bootstrap-20261112T0533Z/bootstrap_m15_persistence.sh
sudo install -o root -g root -m 0600 /tmp/biconnect-m15-bootstrap-20261112T0533Z/private_tree_manifest.py /root/biconnect-m15-persistence-bootstrap-20261112T0533Z/private_tree_manifest.py
sudo bash /root/biconnect-m15-persistence-bootstrap-20261112T0533Z/bootstrap_m15_persistence.sh apply
```

Record the state path printed by the script. Verify using that exact path:

```bash
sudo bash /root/biconnect-m15-persistence-bootstrap-20261112T0533Z/bootstrap_m15_persistence.sh --verify /opt/biconnect/deployment-state/private-bootstrap-20261112T053718Z-72479
```

The release was then extracted to /tmp/biconnect-m15-bootstrap-20261112T0533Z/release-source, verified, and deployed using:

```bash
sudo bash /tmp/biconnect-m15-bootstrap-20261112T0533Z/release-source/deploy/scripts/deploy_release.sh v2026.11.11-m15.1-20261111T151946Z-deca77e946 /tmp/biconnect-m15-bootstrap-20261112T0533Z/release-source
```

The command returned “Release … healthy”. Post-bootstrap and post-deploy checks recorded in this report have passed.

### Recovery

- A failure before `.private` link cutover is compensated by the script: the original directory stays in place; control metadata, services, and timer are restored. Inspect the printed state and verify all of those facts before retrying.
- A failure after cutover is forward-only. Keep shared private and the root-only snapshot intact, inspect current links/status, then run the explicit recovery command only after confirming the host state:

```bash
sudo bash /tmp/bootstrap_m15_persistence.sh --recover /opt/biconnect/deployment-state/private-bootstrap-<timestamp>-<pid>
```

- Do not copy `original-private` or `source-private` back over `/opt/biconnect/shared/.private` after application writes resume. Keep that snapshot as evidence/recovery material. If recovery cannot restore healthy services or timer, stop and use the approved incident procedure; do not improvise file replacement.
- Future application rollback switches code to Safe R2 but retains the shared `.private`; it is not a private-data rollback.

## Authorization scope and actions performed

The operator explicitly authorized and this session performed: changing ownership/mode of the two control directories only; creating root-only deployment-state and private-backup directories plus the shared directory; pausing/restoring the logrotate timer; stopping/restarting backend and worker; retaining the active .private tree in protected state and linking it to shared; and deploying the verified M15.1 release. The environment, database location, provider modes, Nginx configuration, Cloudflare, and previous releases were not changed or removed. No real WhatsApp send, payment, or Ruijie operation was triggered.

## Result classification and remaining limitations

- **PASS:** preflight; fresh SQLite backup/checksum/isolated restore; bootstrap and private snapshot verification; artifact SHA-256 and all 159 manifest payloads; runtime dependency checks; atomic deployment; health/readiness; service and worker heartbeat; database integrity/schema; private audit preservation; safety flags; logrotate restoration; Nginx syntax; rollback target readiness.
- **FAIL:** none in the completed deployment or final verification.
- **ERROR:** transient empty-body JSON parse diagnostics during initial startup retries in the deployment healthcheck; retries succeeded and the healthcheck completed PASS. Subsequent healthchecks passed cleanly.
- **SKIP:** no production post-deploy gate skipped. PostgreSQL remains outside this SQLite release and was not enabled. The prior full regression baseline was not rerun in the maintenance window; it is recorded in M15_1_PRODUCTION_GO_NO_GO.md.
- **BLOCKED:** none for the safe MOCK release deployment. Live provider operation and voucher sales remain intentionally out of scope.
- Existing M15.1 full regression results in `M15_1_PRODUCTION_GO_NO_GO.md` were not rerun; this task intentionally reran only the relevant persistence harness.
- The local simulation was complemented by the real bootstrap's stop-writer/logrotate-lock checks and post-cutover verification; the final release decision is based on the recorded production outputs above.

**Final status:** `M15_1_PRODUCTION_MOCK_DEPLOYED — POST_DEPLOY_VERIFIED`. This status does not claim WhatsApp LIVE, live payment, or automatic voucher sales readiness.
