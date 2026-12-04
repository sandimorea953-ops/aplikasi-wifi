# BiConnect M44 — systemd Deployment Readiness

**Verdict: `M44_PARTIAL_WITH_BLOCKERS`**

M44 adds a reproducible, offline-installable adapter release and a systemd deployment package matching the VPS architecture recorded in the M43 audit. Local build, integrity, mock startup/shutdown, adapter, and safe-configuration checks passed. This is not a production deployment: the service is deliberately locked to `MOCK`, has not been installed or run under systemd on the VPS, and no WhatsApp session was read, copied, restored, or activated.

## Scope and safety

- Preserved the existing systemd backend and worker architecture; no Compose service was added.
- Did not connect to or modify the VPS for M44. M43's read-only audit found Ubuntu 24.04, systemd, Nginx/Cloudflare Tunnel, a healthy API at `127.0.0.1:8792`, and no Node.js runtime or adapter service.
- Did not inspect, copy, back up, restore, or delete WhatsApp authentication files. No live WhatsApp message, payment, or voucher action was performed.
- The packaged service requires production environment mode but hard-pins adapter mode to `MOCK`, disables experimental Baileys and automatic replies, binds to `127.0.0.1:8788`, and requires the root-managed emergency-stop marker.
- The installer does not enable or start services unless explicitly passed `--activate`. Even that option cannot change the shipped MOCK-only service into a live Baileys deployment.

## Implemented files

### Adapter build and runtime

- `whatsapp-direct-adapter/package.json`, `package-lock.json`, and `.npmrc`: pinned runtime/development dependencies, Node.js compatibility range, allowed install scripts, and locked npm behavior.
- `whatsapp-direct-adapter/tsconfig.build.json`: strict production TypeScript build to `dist/`.
- `whatsapp-direct-adapter/src/transport/baileys_transport.ts`: resolves Baileys from the adapter's own production dependency rather than a sibling workspace package.
- `whatsapp-direct-adapter/src/index.ts`: structured Pino logging and graceful shutdown handling.
- `whatsapp-direct-adapter/scripts/build-release.mjs` and `validate-runtime.mjs`: supported-runtime checks, release manifest and per-file hashes, offline production dependency installation, archive checks, and two isolated MOCK health/shutdown cycles.
- `whatsapp-direct-adapter/tests/systemd_deployment.test.ts`: deployment guard, unit-file, archive-safety, backup/restore, and safe-default assertions.

### VPS deployment package

- `deploy/systemd/biconnect-direct-adapter.service`
- `deploy/systemd/biconnect-direct-adapter-healthcheck.service`
- `deploy/systemd/biconnect-direct-adapter-healthcheck.timer`
- `deploy/systemd/biconnect-direct-adapter-backup.service`
- `deploy/scripts/assert_direct_adapter_safe_config.sh`
- `deploy/scripts/healthcheck_direct_adapter.sh`
- `deploy/scripts/backup_direct_adapter_session.sh`
- `deploy/scripts/restore_direct_adapter_session.sh`
- `deploy/scripts/install_direct_adapter_release.sh`
- `deploy/scripts/rollback_direct_adapter_release.sh`
- `deploy/vps.direct-adapter.env.example`
- `deploy/vps.direct-adapter-backup.env.example`
- `.gitignore`: excludes adapter build output and local release artifacts.

The service uses the dedicated `biconnect-wa` account, a protected state directory, `flock` single-instance protection, automatic restart/backoff, graceful-stop timeout, CPU/memory/task limits, journald output, and systemd hardening. The adapter has no public listener. The health timer logs to journald and requests a systemd restart after a failed loopback health check.

## Validation results

| Area | Result |
|---|---|
| Adapter regression | **PASS 54 / FAIL 0 / SKIP 0** |
| Production TypeScript strict build | **PASS** (`tsc --project tsconfig.build.json`) |
| M44 deployment test strict type-check | **PASS** |
| Full strict check of legacy test files | **BLOCKED by 16 existing diagnostics** in `m34_3_connection_recovery.test.ts` and `m34_4_scoped_pilot_exception.test.ts`; not modified as unrelated |
| Node compatibility and locked dependency resolution | **PASS** — Node.js `24.21.0`, supported by the declared range |
| Dependency audit | **PASS** — 0 vulnerabilities |
| Release build | **PASS** — offline production install, manifest/hash validation, no credentials/session/database paths, and two MOCK health/shutdown cycles |
| Release archive scan | **PASS** — 2,564 entries; 0 forbidden credential/session/database paths |
| Release integrity | **PASS** — SHA-256 `b2877cc08169e35385a0ab87fa835f130af3813988141cd0a54195c044b7aedc`; matches the `.sha256` sidecar |
| Deployment shell syntax | **PASS 6 / FAIL 0** using Linux Bash |
| Safe-config execution | **PASS** — synthetic MOCK config accepted; experimental/live Baileys config rejected |
| systemd unit structure | **PASS** — repository unit-syntax assertions for the four units |
| Official `systemd-analyze verify` | **SKIP** — unavailable in the local environment; not run on the production VPS |
| Backend regression and Python `compileall` | **PASS** — 1,201 passed / 0 failed / 226 skipped across 137 modules in the M44 isolated regression run; backend code was unchanged by M44 |
| Installer execution / actual systemd restart test | **SKIP** — would mutate the host/container service state; the VPS was not changed |
| Encrypted session backup/restore exercise | **SKIP** — no active session was accessed and no age key/identity was generated |
| VPS health, adapter service, or WhatsApp connectivity in M44 | **NOT VERIFIED** — M43 read-only inventory is prior evidence, not M44 runtime evidence |
| Live WhatsApp, production DOKU, or real voucher actions | **SKIP** — not authorized |

The release artifact is `deploy/artifacts/biconnect-direct-adapter-0.1.0-node24-m44-final.tar.gz`. Its adjacent `.sha256` sidecar is included in the hash verification. The artifact contains no private session data or credentials. Do not use the older `*-m44.tar.gz` artifact from the interrupted build.

## Service and security configuration

- Expected Node.js executable: `/opt/biconnect/node-v24.21.0/bin/node` (`v24.21.0`); it must be installed and verified separately.
- Adapter release root: `/opt/biconnect/direct-adapter`; versioned release directories are switched through the `current` symlink.
- State and session path: `/var/lib/biconnect-direct-adapter`, owned by `biconnect-wa:biconnect-wa`, mode `0700`. The instance lock is `0600`.
- Adapter endpoint: `127.0.0.1:8788`; backend webhook: `http://127.0.0.1:8792/webhooks/direct-adapter/inbound`.
- Required emergency stop: `/etc/biconnect/direct-adapter.stop`, owned by `root:biconnect-wa`, mode `0640`. The service refuses to start without it.
- Environment secrets must be provisioned outside the release archive. The preflight rejects placeholder/default secrets and a non-loopback webhook destination.
- The adapter's own application-level production guard remains in force. No guard was weakened to make the package build.
- Health-check failures and recovery attempts are journaled; no external notification destination or alert delivery was configured or verified.

## Session backup and recovery

The backup and restore scripts require root, a stopped adapter service, the shared nonblocking instance lock, strict owner/mode checks, and encrypted `age` archives with a SHA-256 sidecar. Restore verifies the checksum and archive paths/types, refuses to overwrite a populated session directory, extracts into a private staging directory on the same filesystem, and applies restrictive ownership and permissions.

These are reviewed and shell-syntax-tested procedures, not an exercised recovery path. No `age` identity or public recipient was created; no backup was produced; no automatic backup timer is installed. Because a backup requires the service to be stopped, schedule any eventual backup only through an approved maintenance window and disable the health-check timer during that window so it cannot restart the adapter.

## Approved installation and cutover sequence

These are instructions for a later, separately approved change; none were executed:

1. Reconfirm the VPS target and obtain explicit approval to add the Node runtime, adapter files, account/state directories, systemd units, environment files, and health timer. SSH access alone is not authorization.
2. Verify the existing backend/API health and service state read-only. Confirm the adapter service/session is not in use on this or another machine. Do not read private environment values or copy the active local session.
3. Provision Node.js `v24.21.0` from an approved source, verify its published checksum/signature, and install it at `/opt/biconnect/node-v24.21.0`. Confirm the exact binary version before proceeding.
4. Transfer the final archive and `.sha256` sidecar through the approved secure channel. Verify the sidecar on the VPS before running the installer.
5. Review the release archive and the existing `/etc/systemd/system` files. If an adapter unit already exists and differs, stop rather than overwrite it.
6. Run the installer without `--activate` first. It installs versioned files, creates the unprivileged account and protected state/stop-marker defaults, updates `current`, installs units, and reloads systemd; it does not start the adapter.
7. Securely provision `/etc/biconnect/direct-adapter.env` as `root:biconnect-wa 0640`; keep all mode, live-send, inbound-auto-reply, and emergency-stop values in their safe states. The current service remains MOCK-only. Do not place a WhatsApp session in the state directory.
8. Run `systemd-analyze verify` on all installed unit files, confirm `/health` is reachable only from loopback, and verify backend public health is unchanged. Review journald output and resource limits.
9. Only after a separate approval, use the installer's `--activate` option to enable/start the MOCK adapter and health timer. Verify adapter health, emergency stop, production-blocked status, backend health, restart behavior, and single-instance locking. This does not authorize or enable live WhatsApp.
10. Live Baileys activation, session transfer, real messaging, production payments, and real voucher issuance require separate explicit approvals and a separately reviewed cutover plan. The current package does not provide approval to perform any of those actions.

## Rollback

Before any approved cutover, record the exact current adapter release symlink and systemd state. To roll back to an already installed release, stop the adapter if active, then run:

```bash
sudo /usr/local/libexec/biconnect-direct-adapter-release-rollback biconnect-direct-adapter-<version>-node24
```

The rollback switches the adapter release symlink back and restarts it only if it was active before rollback. It does not remove the persistent state/session directory. Verify the loopback health endpoint and existing backend API health afterward. If the adapter is not healthy, leave it stopped and restore the previous release/configuration under the approved incident procedure; do not delete the session or emergency-stop marker.

## Remaining blockers

1. No approved Node.js runtime installation or adapter installation has occurred on the VPS.
2. Official systemd unit validation, restart/recovery, health-timer behavior, and impact on the running host remain unverified.
3. Backup key provisioning, encrypted backup, restore, and rollback have not been exercised.
4. No session ownership/cutover proof exists; the local authenticated session remains untouched.
5. External alert delivery is not configured.
6. The deployed service is intentionally MOCK-only. There is no authorization or evidence for live Baileys, real WhatsApp messaging, production DOKU, or real voucher issuance.

For these reasons the correct verdict is **`M44_PARTIAL_WITH_BLOCKERS`**, not `M44_READY_FOR_APPROVED_VPS_INSTALLATION`.
