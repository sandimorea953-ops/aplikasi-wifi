# M15.1 ? final production GO/NO-GO

## 1. Decision and executive summary

**M15_1_LOCAL_VERIFIED ? PRODUCTION_DEPLOYMENT_AWAITING_APPROVAL**

Final local verification: 2026-11-11, Asia/Jakarta. Both previous blockers are closed: real Linux transaction testing and compatibility with the exact active Safe R2 database/worker source. Mandatory local gates have no remaining FAIL, ERROR or BLOCKED.

This is approval readiness for a SQLite-based release, not production deployment approval. No deployment, production symlink change, service restart, database/environment modification, provider activation, real WhatsApp send, or upload was performed. SSH was used only to read the active release link and allowlisted nonsecret code/config bytes/hashes. STOP_SALE=true, WhatsApp MOCK and Ruijie mock remain the required production baseline; this session did not read production environment files or change those values.

Machine-readable evidence: [M15_1_FINAL_VALIDATION.json](M15_1_FINAL_VALIDATION.json). Source provenance: [M15_1_SAFE_R2_PROVENANCE.json](M15_1_SAFE_R2_PROVENANCE.json).

## 2. Baseline release and exact Safe R2 provenance

Active target read over SSH: `/opt/biconnect/releases/v2026.11.11-m11-m14-safe-r2`. Previous baseline supplied by operator: `/opt/biconnect/releases/v2026.11.11-backend-security`.

Git HEAD `083137575a960b18345f394d194fcd929f563c67` is only the historical committed baseline; it is not used as a substitute for Safe R2. Earlier historical-reader results remain supplemental.

`recover_safe_r2_readonly.py` fetched exactly 17 allowlisted source/config files using strict host-key checking and noninteractive sudo read-only access. Ordinary account reads were permission-denied; sudo read-only succeeded. The script verified current before/after the read, rejected symlink/escaping paths, capped individual file sizes, and hashed received bytes locally. No recursive release copy, environment, `.private`, private key, SQLite, customer data, or log was fetched. Snapshot location is outside Git: `%TEMP%\biconnect-m151-safe-r2-verified`.

Retrieval UTC: `2026-11-11T14:51:04.689123+00:00`. Independent SSH SHA-256 checks matched these critical files:

| Safe R2 file | SHA-256 |
| --- | --- |
| backend/app/domain/customer_store.py | `475d013526cf945fc423f0809bc43e3c8650dab2148d3822881edf85798f14db` |
| backend/app/domain/order_snapshot.py | `9c96d49457c9fb0b9892cf5fa42bfdc3174872f198e537f48c0c020268ced622` |
| backend/requirements.txt | `0269830e9ec0dab7c18c6681367b76d23f918b9e8fabd60679b321a1d38548fb` |

The provenance JSON records all 17 hashes, including package/inventory/crypto/config, reminder/worker/fulfillment/channel-registry source, optional PG exporter, Nginx and systemd unit files. Every imported `app.*` module during old-code compatibility tests was required to resolve inside this verified snapshot, preventing mixed old/new imports.

## 3. Source fixes and deployment hardening

Existing deployment architecture was retained and extended only for demonstrated gaps:

- Shared flock for deploy and rollback; strict tag syntax; existing target/state rejection; no-clobber publication; current/previous switch through atomic rename.
- Canonical absolute deployment roots, deployer-owned control directories without group/world write, rejection of lock/directory/managed-parent symlink traversal. Existing host ownership must be prepared before approved deployment; the scripts fail closed otherwise.
- Staged bundle must contain no symlinks and must match MANIFEST.json, its tag, inventory and SHA-256. Mandatory main/worker/deployment artifacts must exist before activation.
- Requirements must match active release byte-for-byte. Shared venv receives no install/update: pip check plus exact distribution-version validation only. Unsupported include/range requirements are rejected.
- New release code is root:biconnect with group/world write removed. `.private` at root and backend points to preprovisioned shared private, checked as biconnect:biconnect mode 0700. Credential contents are never copied from the source bundle.
- Snapshot actual current/previous links, backend/worker units, Nginx available/enabled paths and logrotate, including prior absence. Configuration replacement uses unique temporary files and rename, avoiding destination-symlink writes. Restore uses unique files, not predictable `.restore` names.
- Stop old backend/worker before activation; start backend then worker. ERR/signal compensation restores the snapshot. Identical Nginx content/link causes no validation/reload. Changed Nginx must validate before reload.
- Healthcheck parses exact JSON status values, checks both services, and is bounded by a 60-second deployment/recovery timeout. An error cannot be reported as HEALTHY.
- Current invocation's abandoned staging directory is removed with a scoped non-following cleanup. Published failed releases and state remain for diagnosis and cannot be overwritten. Unrelated old staging/releases/backups are never pruned automatically.
- Failed manual rollback is marked ROLLBACK_FAILED and can retry the same tag even after current already points back to old code. Successful repeated rollback is a no-op. Stale unrelated rollback targets are rejected. Automatic recovery failure is explicit RECOVERY_FAILED.

The snapshot transaction covers paths changed by the deployment script. It does not cover separate host-preparation operations, boot enablement, provider/environment edits or database restoration, none of which this deployment script performs.

## 4. Database migration inventory and schema guard

SQLite: Safe R2 defines 13 application tables, plus SQLite's internal sequence table (14 total baseline tables). M15.1 adds `inbound_wamid_dedup` and `worker_heartbeats`, plus the dedup created-time index. Existing outbox next_attempt_at/locked_at/idempotent_key, payment_url, hotspot_password, payment metadata and unbind audit fields remain additive/idempotently ensured. The outbox additions already exist in the exact Safe R2 source. No destructive forward migration or schema downgrade was added.

A demonstrated bug was fixed: existing default-path vaults previously returned early even in production. Explicit `BICONNECT_ENVIRONMENT=production` now permits complete schema initialization on that path. Nonproduction local-baseline protection is retained. Synthetic tests patch the default path into a temporary directory and prove both production migration and nonproduction preservation. Column-add races tolerate only a real concurrently added column; missing-column, permission/disk/schema errors propagate instead of being silently swallowed.

Schema initialization spans multiple DDL statements and is not crash-atomic as a whole. Re-running forward initialization is tested. No automatic database downgrade or backup restore is attempted during app rollback.

PostgreSQL: application Alembic revisions 0001?0014 and meta revision p0001 are unchanged. The separate customer-vault exporter has DDL for the new reliability tables, but the legacy transfer only copies six tables. It now opens its SQLite source read-only, inventories all customer-vault tables, and fails with BLOCKED_UNSUPPORTED_TABLES before connecting if populated unsupported tables would be omitted. This prevents false SUCCESS/data loss. It is not a complete PostgreSQL cutover implementation. PostgreSQL customer-vault cutover remains separately gated and is not part of this SQLite release.

## 5. Exact Safe R2 forward/rollback compatibility

Actual command:

```powershell
backend/.venv/Scripts/python.exe deploy/scripts/verify_safe_r2_sqlite.py C:/Users/CYBORG/AppData/Local/Temp/biconnect-m151-safe-r2-verified
```

Four isolated subprocess phases PASS:

1. **seed:** exact Safe R2 constructor creates synthetic schema; seed paid/fulfilled order, active voucher with bound MAC/quota, inventory, refund audit, unbind request and pending outbox.
2. **migrate:** current M15.1 initializer runs twice; all baseline row counts/column values are compared and preserved; add persistent session, WAMID, heartbeat, MOCK_SENT and future-backoff outbox data; integrity_check=ok.
3. **read:** exact Safe R2 source/models read the migrated SQLite using mode=ro/query_only=ON. Verify price/payment/history, voucher/order lookup and bound devices/quota, active vouchers, unbind/refund/inventory and eligible outbox filtering. Writes are deliberately rejected and total_changes stays zero.
4. **rollback-worker:** actual Safe R2 constructor and worker run on disposable postmigration data in MOCK; HTTP send is forbidden. Pending row becomes MOCK_SENT once; repeat processing does not duplicate it; future retry remains pending. Exact Safe R2 fulfillment returns ALREADY_FULFILLED. Legacy orders/vouchers/inventory/refund/unbind and new session/dedup/heartbeat rows remain byte-for-byte equivalent at the SQL-value level.

Result: `EXACT_SAFE_R2_COMPATIBILITY PASS=4 FAIL=0 ERROR=0 SKIP=0`. This verifies code/schema rollback with synthetic data and the recovered runtime subset; it does not claim live-provider behavior, production data validation, or a full production-host restart rehearsal.

## 6. Linux transaction verification

Environment: existing Ubuntu WSL2, kernel `6.18.58.1-microsoft-standard-WSL2`; fixture directories on Linux `/tmp`, not Windows-mounted symlink emulation. Git Bash is not used for transaction semantics. No Linux installation was performed.

```powershell
wsl -d Ubuntu -- bash /mnt/c/Users/CYBORG/BiConnect/deploy/scripts/test_release_transaction.sh
```

Final output: **PASS=231 FAIL=0 SKIP=0**. Real Linux filesystem/symlink/rename/cleanup and flock; fake service manager, Nginx, interpreter, rsync and app-user ownership checks. Permission-negative tests use real directory mode checks; no real services start.

Coverage: successful deployment; duplicate/invalid tag; missing env/artifact/dependency; lock contention; insecure control directory/lock/parent symlink; rsync/manifest/compile/permission failure; activation rename/install/daemon-reload failure; backend and worker start failure; changed/unchanged Nginx, nginx syntax/reload failure; health failure and real timeout; rollback failure/retry/repetition; existing previous release preservation; complete configuration/link restoration; external sentinel unchanged; no leaked staging/config/link temporary files; safety env preserved; old release files unchanged.

Only explicitly created fixture directories are mutated. No `/opt/biconnect` or `/etc` host configuration is used by the harness. Earlier 84/166/183/219 assertion results are superseded by 231, not added to it.

## 7. WhatsApp, full backend regression and quality gates

Final results, without double-counting:

| Suite | PASS | FAIL | ERROR | SKIP |
| --- | ---: | ---: | ---: | ---: |
| Full backend, 1063 evaluated | 843 | 0 | 0 | 220 |
| Relevant backend, subset of full, 126 evaluated | 116 | 0 | 0 | 10 |
| Focused deployment/M15.1/M11?M14/historical-reader subset | 24 | 0 | 0 | 0 |
| Exact Safe R2 synthetic phases (separate script) | 4 | 0 | 0 | 0 |
| Linux transaction assertions (separate harness) | 231 | 0 | 0 | 0 |
| Offline systemd unit verification | 2 | 0 | 0 | 0 |

Full run: 185.371s. Relevant run: 11.537s. Actual commands:

```powershell
backend/.venv/Scripts/python.exe deploy/scripts/run_m15_local_tests.py --full
backend/.venv/Scripts/python.exe deploy/scripts/run_m15_local_tests.py --regression
backend/.venv/Scripts/python.exe deploy/scripts/verify_runtime_dependencies.py backend/requirements.txt
backend/.venv/Scripts/python.exe -m pip check
wsl -d Ubuntu -- bash /mnt/c/Users/CYBORG/BiConnect/deploy/scripts/verify_systemd_local.sh
npm --prefix admin-dashboard run build
npm --prefix admin-dashboard run check:bundle
```

Evidence logs retained locally, excluded from archive/Git: `backend/test-output/m15_1_full_release.log` and `m15_1_relevant_final.log`. PostgreSQL tests SKIP because test URL is unset, matching this SQLite-only scope. No live PostgreSQL connection was enabled. Historical 831 PASS / 220 SKIP is not represented as a newly executed run.

M15.1/M11?M14 tests cover durable WAMID dedup, FSM restart recovery, allowlist/authentication, transient retry/backoff/idempotency, heartbeat, disconnect/provider health, MOCK no-send and legacy workflows. Full suite now also runs unlimited-mode and interactive fallback regressions. No new WhatsApp feature was rebuilt.

Fixture-only errors found during full verification were corrected: temporary master/schema-parity vaults, synthetic DOKU audit root/credentials, source-declaration rather than real-secret Ruijie configuration assertions, and temporary transport registry. Initial failures are retained in earlier local logs; only final results above are release-gate results. The network guard permits loopback needed by Windows asyncio/test listeners, and denies external socket connections in-process. Existing provider HTTP mocks remain active. The default isolated ingress factory no longer loads workspace dotenv credentials at module import, fixing launcher regression without authorizing sends.

Final artifact extraction also passed import/health/readiness smoke, all packaged Bash syntax, and Python compile on Linux. Frontend build/typecheck and public bundle secret-pattern scan passed. Initial esbuild sandbox access denial was resolved by rerunning the local build with filesystem permission; no dependency installation or production operation occurred. Starlette/httpx deprecation remains a non-failing warning.

## 8. Dependency, systemd and security readiness

All **9 exact runtime distribution pins PASS** locally; `pip check`: no broken requirements. Final archive requirements SHA-256 equals Safe R2 requirements after deliberate LF normalization. Both packaged Nginx files also match the exact Safe R2 hashes. No production venv was modified or queried for installed versions; deployment preflight will validate its actual installed pins without installing anything.

Offline `systemd-analyze verify` PASS for both units using a disposable root, fake executable paths/targets and no service starts. Local systemd is 259; directives used are compatible with the intended Ubuntu unit syntax, but this is not evidence of a live Ubuntu 24.04 service start. Units retain User/Group biconnect, NoNewPrivileges, PrivateTmp, ProtectSystem/ProtectHome, resource limits and UMask=0077. ReadWritePaths includes persistent shared private and var/lib/log directories. Backend defaults embedded reminder worker off through its unit; EnvironmentFile must not override this to true when standalone worker is used. Worker still has Requires/After backend and signal-aware daemon shutdown.

Shell tags/filenames are quoted and validated. Bundle paths and symlink types are validated; config symlink sentinel tests pass. Releases/control dirs are not writable by service users after host preparation. Shared private mode/owner are checked at deployment, while credential content is intentionally not inspected. Final archive contains no dotenv/private/database/backup/log/cache/key artifacts. Signature/JWT/PEM pattern checks are additional safeguards, not a substitute for the explicit file allowlist. No untracked unrelated files are swept into the bundle: all 45 untracked included files have a runtime-import or explicit deployment-support reason in the manifest.

## 9. Final release artifact

Release tag:

`v2026.11.11-m15.1-20261111T151946Z-deca77e946`

Local directory:

`backend/test-output/releases/v2026.11.11-m15.1-20261111T151946Z-deca77e946/`

Files: release `.tar.gz`, matching `.tar.gz.sha256`, and `MANIFEST.json`. This directory is Git-ignored. The archive has **159 payload files plus its manifest**, only regular files with safe relative paths; no symlink/hardlink members. Runtime static import closure, schema support, worker, deployment/rollback/health/backup/verification scripts, units, Nginx/logrotate and freshly rebuilt admin dist are included. Source text is normalized to LF. Source changes are frozen/compared during build.

Archive SHA-256:

`125601d05c9de4cf4bcdb19b480236e1dd1f3e4bf822971447b887b831b239a1`

Manifest SHA-256:

`af4e805321c5430b1f1bbdd49262d3a4e880978155150ec625e1bcdc10b168d1`

`build_m15_release.py` verified every archived byte against the manifest and executed an extracted import/health/readiness smoke. An independent Linux extraction verified archive checksum, path/member safety, manifest/tag/inventory/hashes, Bash syntax and Python compile. Intermediate local candidate archives are superseded; do not deploy them. `/tmp/biconnect_m15_1_clean.tar.gz` on VPS is obsolete and was not used.

## 10. Deployment procedure ? approval required, NOT EXECUTED

Approval must cover a maintenance window, fresh verified backup, host preparation and activation. Do not infer approval from LOCAL_VERIFIED.

Preconditions:

1. Fresh online SQLite backup, checksum and isolated restore integrity test; baseline services active/enabled; enough disk/memory; no other rollout in progress. Existing verified backup is historical evidence, not a replacement for a fresh predeployment backup.
2. Control directories `/opt/biconnect`, `releases`, `deployment-state` canonical, owned by the privileged deployer, without group/world write. Earlier bootstrap used app ownership; inspect and explicitly prepare ownership in the approved maintenance plan. Do not silently relax the new preflight.
3. Persistent `/var/lib/biconnect` SQLite path, shared private biconnect:biconnect mode 0700 and contents prepared without moving/deleting old release credentials. Root/backend private conventions must resolve consistently. No operational DB in a disposable release directory.
4. Keep STOP_SALE=true, WhatsApp MOCK, Ruijie mock, DOKU production disabled. Ensure embedded worker is false for these units. Environment changes/credential provisioning require explicit approval and are not part of this script.
5. Review/retain this manifest, checksum, provenance and current/previous targets independently. Do not call the old rollback implementation for a new snapshot transaction.

PowerShell transfer example, **do not run before approval**:

```powershell
$tag = 'v2026.11.11-m15.1-20261111T151946Z-deca77e946'
$folder = Join-Path 'C:\Users\CYBORG\BiConnect\backend\test-output\releases' $tag
Get-FileHash -Algorithm SHA256 (Join-Path $folder "$tag.tar.gz")
$identity = Join-Path $env:USERPROFILE '.ssh\biconnect_ed25519'
scp -o StrictHostKeyChecking=yes -i $identity (Join-Path $folder "$tag.tar.gz") (Join-Path $folder "$tag.tar.gz.sha256") biconnectadmin@139.190.99.196:/tmp/
```

Ubuntu activation example, **do not run before approval/preconditions**:

```bash
set -euo pipefail
tag=v2026.11.11-m15.1-20261111T151946Z-deca77e946
cd /tmp
printf '%s  %s\n' 125601d05c9de4cf4bcdb19b480236e1dd1f3e4bf822971447b887b831b239a1 "$tag.tar.gz" | sha256sum -c -
bundle=$(mktemp -d "/tmp/$tag.bundle.XXXXXX")
tar -xzf "$tag.tar.gz" -C "$bundle" --no-same-owner
python3 "$bundle/deploy/scripts/verify_release_manifest.py" "$bundle" "$tag"
sudo /opt/biconnect/venv/bin/python "$bundle/deploy/scripts/verify_runtime_dependencies.py" "$bundle/backend/requirements.txt"
# Only after fresh backup, host preparation and explicit deployment approval:
sudo bash "$bundle/deploy/scripts/deploy_release.sh" "$tag" "$bundle"
```

Acceptance after approved deployment: HEALTHY status, expected current/previous links, /health and /ready, backend/worker active, fresh heartbeat, no provider sends, STOP_SALE/MOCK unchanged, old release preserved, shared venv unchanged and no Nginx reload for identical configs. Review logs without exporting PII/secrets.

## 11. Rollback procedure ? approval required, NOT EXECUTED

Use the new reviewed script, retained in the extracted bundle or new release:

```bash
sudo bash /opt/biconnect/releases/v2026.11.11-m15.1-20261111T151946Z-deca77e946/deploy/scripts/rollback.sh v2026.11.11-m15.1-20261111T151946Z-deca77e946
```

It restores the exact predeploy snapshot and healthchecks old code; no schema downgrade, outbox mass reset, database restore, provider switch or enablement change. If rollback fails, fix the host failure under approval and retry the same tag; ROLLBACK_FAILED and RECOVERY_FAILED retain evidence. Successful repeat is a no-op; unrelated stale targets are rejected.

For SIGKILL/reboot/storage failure, inspect snapshot/status/current manually before another rollout. The original healthy snapshot is retained; do not overwrite it or restore an old database over newer business transactions without reconciliation.

## 12. Remaining risks and release gate

No mandatory local blocker remains. PostgreSQL cutover/live providers and real-host activation remain outside this approval. Transaction compensation is not a power-loss-atomic filesystem/systemd transaction. Stop/start introduces bounded downtime; host-specific permissions, service readiness/heartbeat and storage still require the approved production preflight/acceptance. No test proves a real provider send because none was authorized.

Production release gate: separate explicit approval, unchanged safety flags, fresh backup/restore, control/shared-private preparation, package checksum/manifest and installed-pin preflight. If any precondition fails, stop before activation; do not alter the script to bypass it.

## 13. Files changed in final completion session and diff review

- Runtime: `backend/app/domain/customer_store.py`, `backend/app/integrations/whatsapp/api_co_id.py`, `backend/scripts/migrate_customer_vault_to_postgres.py`.
- Deployment: `deploy/scripts/deploy_release.sh`, `release_common.sh`, `rollback.sh`, `test_release_transaction.sh`, `run_m15_local_tests.py`; backend systemd unit. Existing worker unit/healthcheck improvements were reviewed and packaged, not rebuilt.
- New tooling: `recover_safe_r2_readonly.py`, `verify_safe_r2_sqlite.py`, `verify_systemd_local.sh`, `verify_runtime_dependencies.py`, `verify_release_manifest.py`, `build_m15_release.py` under deploy/scripts.
- Tests: `test_m15_1_deployment_safety.py`, `test_master_e2e_acceptance.py`, `test_migration_schema_parity.py`, `test_doku_preflight.py`, `test_ruijie_oauth_hardening.py` under backend/tests.
- Reports: this document, `M15_1_SAFE_R2_PROVENANCE.json`, `M15_1_FINAL_VALIDATION.json`. Admin dist was rebuilt locally without frontend source edits. Ignored test logs and release archives remain local.

Scoped tracked diff/whitespace review passed; existing unrelated user changes and their older whitespace findings were preserved. Untracked session scripts/tests were inspected directly. No commit, reset, user-file deletion or production mutation was performed.
