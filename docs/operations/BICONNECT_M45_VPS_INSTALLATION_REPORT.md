# BiConnect M45 — Biznet VPS Safe Installation & MOCK Verification

**Audit date:** 2026-12-03 (Asia/Jakarta)  
**Verdict:** `M45_MOCK_INSTALLED_VERIFIED`

The operator explicitly approved installation and activation of the **MOCK-only** adapter. The package and Node.js runtime are installed on the existing Biznet VPS; the systemd adapter and health-check timer are enabled and active. This verifies the MOCK service only. It does **not** mean WhatsApp is connected, messages can be sent, backend order processing is integrated, or the service has been tested by rebooting the VPS.

## Scope and safety

- Read the M43 Biznet deployment and M44 systemd readiness reports. Preserved the existing systemd + Nginx + Cloudflare Tunnel architecture; no Docker was proposed for the VPS.
- Connected to `biconnectadmin@139.190.99.196` using strict host-key checking and the existing SSH agent. The initial discovery was read-only; subsequent write operations were limited to the approved MOCK installation described below.
- Installed the Node.js runtime and adapter package, created the dedicated service account and protected state/configuration paths, and enabled only the adapter MOCK service and its health-check timer.
- Did not restart or reload the existing backend, worker, Nginx, or Cloudflare Tunnel services; change their configuration; reboot the VPS; send WhatsApp messages; migrate or read WhatsApp session credentials; make payments; or issue vouchers.
- Generated adapter-local API/HMAC/encryption secrets on the VPS. Their values were not printed, transferred back, or added to the repository. The backend direct-adapter integration remains disabled.
- The expected session subdirectory was absent after MOCK startup. Created it empty with mode `0700`; no WhatsApp session was copied, migrated, or opened.
- The M45 Linux install, service process, recovery, backup, and restore tests ran in a disposable local container using synthetic test credentials and a synthetic session only.
- Did not print any production secret values. The protected backend environment file was inspected only for non-secret safety flags and whether direct-adapter credentials were present.

## M44 blockers resolved locally

1. **systemd validation:** `systemd-analyze verify` passed for the adapter service, health-check service/timer, backup service, and an isolated placeholder backend dependency.
2. **Encrypted backup and restore:** `age` backup and restore passed with synthetic `creds.json` and a synthetic nested key file. Verified ciphertext did not contain the fixture plaintext, SHA-256 integrity passed, restored content matched byte-for-byte, and ownership/modes were restored to `biconnect-wa:biconnect-wa` with directories `0700` and files `0600`. Backup correctly refused to run when the systemd stub reported the service active.
3. **Release installer and rollback:** installed two synthetic release tags in an isolated Linux container. The installer did not call `enable` or `start`; the rollback script restored the current symlink to the requested prior release.
4. **Packaging mismatches found and fixed:** normalized release paths so the installer finds the systemd units, helper scripts, and templates inside the package; corrected the backup environment template destination to match the unit's `EnvironmentFile`; and included the rollback helper at the documented path.
5. **Legacy TypeScript errors:** fixed the webhook test capture's implicit `any`, added the mock transport's optional authenticated identity used by the M34.4 gate test, and changed that test to use `getSentMessages()` instead of accessing private state. No production transport behavior changed.

The initial isolated Linux attempts exposed test-fixture assumptions (the adapter's safe-config check correctly rejected a known placeholder key, and the rollback test initially supplied the archive filename rather than the manifest's release tag). Those were corrected; the final full isolated run passed.

## Final build and test evidence

| Validation | Result |
|---|---|
| Node runtime | **PASS** — official Node.js `24.21.0` Linux x64 installed at `/opt/biconnect/node-v24.21.0`; its published SHA-256 matched |
| Adapter tests | **PASS 54 / FAIL 0 / SKIP 0** |
| Strict production TypeScript build | **PASS** |
| Strict type-check of all 15 adapter test files | **PASS** |
| The 16 M34.3/M34.4 diagnostics identified by M44 | **PASS** — zero remaining in the strict check |
| Offline production dependency install | **PASS** |
| Dependency audit | **PASS** — 0 vulnerabilities |
| Package MOCK smoke | **PASS** — two start/health/authenticated-shutdown cycles |
| Linux Bash syntax | **PASS 6 / FAIL 0** |
| `systemd-analyze verify` | **PASS** — installed adapter, health-check, timer, and backup units verified on VPS Ubuntu 24.04 |
| Release checksum sidecar | **PASS** — transferred archive matched the sidecar; official Node.js archive matched `SHASUMS256.txt` |
| Release credential/session/database path scan | **PASS** — 0 forbidden entries |
| Installer activation default | **PASS** — no enable/start command during install |
| Linux MOCK process health | **PASS** — loopback health returned `ok`, mode `MOCK`, emergency stop active, production blocked |
| Graceful shutdown and process-crash/restart simulation | **PASS** — SIGTERM shutdown and subsequent manual restart after a simulated process kill |
| Health-check recovery/log simulation | **PASS** — simulated health failure requested restart and recorded recovery |
| Synthetic encrypted backup/restore and active-service refusal | **PASS** |
| Isolated install and version rollback | **PASS** |
| Actual systemd MOCK service and health timer | **PASS** — service active/enabled; timer active/enabled; health-check oneshot result `success`, exit status `0` |
| Actual VPS adapter health | **PASS** — HTTP 200 on `127.0.0.1:8788/health`; mode `MOCK`, transport `READY`, emergency stop active, production blocked, no authenticated phone, sender or recipient, and zero queued/sent/delivered/failed messages |
| Adapter network exposure | **PASS** — listener is `127.0.0.1:8788` only; no wildcard/public bind |
| Automatic restart after process failure | **PASS** — one controlled `SIGKILL` of the adapter main process; systemd restarted it, `NRestarts` increased to 1, and health returned |
| Startup on boot | **PASS, enablement only** — unit and health timer are enabled; no VPS reboot was performed |
| Existing service/API health after install | **PASS** — backend, worker, Nginx, and Cloudflare Tunnel active with 0 restarts; local and public API `/health` both returned HTTP 200 |
| Adapter resource usage after start | **PASS** — about 19.5 MiB and 11 tasks observed; configured limits are 768 MiB, 60% CPU, and 256 tasks |
| M45 backend regression suite | **NOT RERUN** — backend application code was unchanged; M44's recorded result remains 1,201 passed / 0 failed / 226 skipped |
| Actual VPS adapter/backend integration | **NOT RUN** — backend direct-adapter setting defaults to disabled and backend API/HMAC credentials are absent |
| Live WhatsApp, production payments, real voucher issuance | **NOT RUN** — not authorized |

### Release artifact

- Archive: `deploy/artifacts/biconnect-direct-adapter-0.1.0-node24-m45-final.tar.gz`
- SHA-256: `c62505357280246435c71ebb12963a856677732b80f923cce9f90e8784d9ae74`
- Adjacent `.sha256` sidecar matched during isolated installation.
- The archive contains production dependencies and deployment files but no private WhatsApp session, credential, or SQLite database.

## Read-only VPS preflight (before approved installation)

| Check | Observed result |
|---|---|
| SSH | **PASS** — strict host-key checked; target `139.190.99.196`, account `biconnectadmin` |
| OS / architecture | Ubuntu 24.04.4 LTS, `x86_64`; systemd 255 |
| CPU / load | 2 vCPU; load around `0.09, 0.06, 0.01` during the check |
| Memory | 3.8 GiB total; about 3.1 GiB available; no swap |
| Disk | 58 GiB total; 3.2 GiB used; 54 GiB available |
| Existing services | Backend, worker, Nginx, Cloudflare Tunnel **active**; backend and worker reported 0 systemd restarts |
| Existing API health | Local `127.0.0.1:8792/health`: HTTP 200; public API health: HTTP 200 |
| Runtime | Node.js **absent** |
| Adapter conflict | No adapter systemd unit, account/group, state directory, or `/opt/biconnect/direct-adapter` release |
| Port | No listener on `127.0.0.1:8788`; backend remains on `127.0.0.1:8792` |
| Existing directories | `/opt/biconnect` is a real directory (`root:biconnect`, mode `0751`); `/etc/biconnect` is `root:root 0700`; `/var/backups/biconnect` is `root:root 0700` and contains 0 files |
| Sudo | `sudo -n` works; account has `NOPASSWD: ALL`. This is capability evidence, **not deployment authorization**. |
| Existing safety config | Backend environment file reports `BICONNECT_STOP_SALE_ENABLED=true`, DOKU `sandbox`, and Ruijie `mock`. `LIVE_WRITES_DISABLED` and experimental Baileys are not explicit entries in that file; current application defaults are `true` and `false`, respectively. |
| Backend adapter integration | The environment file has no direct-adapter API key or HMAC secret. The adapter-enabled setting is absent and defaults to `false`. No backend integration will be enabled as part of the MOCK install. |

The preflight is a point-in-time read-only observation. It is not evidence that the new service is installed, that automatic systemd recovery works on the VPS, or that backend adapter authentication is configured.

## Approved installation execution

**Target:** existing Biznet VPS `139.190.99.196` (`biconnectadmin`), Ubuntu 24.04.4 x86_64.
**Architecture:** keep the existing systemd backend/worker and Nginx/Cloudflare Tunnel. Do not install Docker.
**Approved scope:** install official Node.js `24.21.0`, install the adapter's systemd files and dedicated unprivileged account, configure adapter-local secrets and the root-managed emergency-stop marker, and enable the adapter in **MOCK-only** mode with its health-check timer.

**Executed and verified:**

1. Confirmed the transferred release archive against its SHA-256 sidecar. Downloaded the official Node.js `24.21.0` Linux x64 archive and confirmed its SHA-256 against the versioned official `SHASUMS256.txt` before installing under `/opt/biconnect/node-v24.21.0`. Runtime reports `v24.21.0`.
2. Ran the release installer without `--activate`; it installed release `biconnect-direct-adapter-0.1.0-node24`, its service account, systemd units/helpers, protected config and state paths, and did not start or enable services.
3. Verified the installed adapter, health-check, timer, and backup units with the VPS's `systemd-analyze verify`.
4. Generated fresh adapter-local API, HMAC, and encryption secrets on the VPS without disclosing them. Normalized the environment file's line endings so the safe-configuration guard parses every explicit `false` correctly. Final guard passed with `MOCK`, production environment, loopback host, live outbound unauthorized, automatic replies disabled, and the emergency-stop marker active. Environment file mode is `0640 root:biconnect-wa`; stop marker is `0640 root:biconnect-wa`.
5. Created the empty session directory as `0700 biconnect-wa:biconnect-wa`; no session files were copied or accessed.
6. Enabled and started `biconnect-direct-adapter.service` and `biconnect-direct-adapter-healthcheck.timer`. The service is active and enabled; the timer is active and enabled. A manual health-check oneshot completed successfully.
7. Verified adapter `/health` on loopback, backend `/health` locally and publicly, the loopback-only listener, service restart recovery, and existing production service health. No production endpoint routing or backend configuration was changed.

This approved scope remained **MOCK-only**. The backend adapter integration remains disabled; no Nginx/Cloudflare rule changes, backend restart, reboot, WhatsApp pairing, session transfer, real outbound message, production payment, or real voucher was performed.

### Files, services, resources, and expected impact

- Installed: Node.js under `/opt/biconnect/node-v24.21.0`; adapter release under `/opt/biconnect/direct-adapter`; dedicated `biconnect-wa` account/group and `/var/lib/biconnect-direct-adapter`; systemd units/helpers; adapter environment and stop-marker paths under `/etc/biconnect`.
- Enabled/active: `biconnect-direct-adapter.service` and `biconnect-direct-adapter-healthcheck.timer`. Backend, worker, Nginx, and Cloudflare Tunnel were not changed, restarted, enabled, or disabled; each remained active with 0 restarts at final verification.
- Limits: adapter unit caps memory at 768 MiB, CPU at 60%, tasks at 256, and binds only to `127.0.0.1:8788`. Observed adapter usage was about 19.5 MiB and 11 tasks. VPS restart-on-failure was verified once; startup-on-boot enablement is verified, but no reboot was performed.
- Production API impact: no endpoint routing changes and no backend restart occurred. Local and public API health returned HTTP 200 after activation.
- No real session or secret migration is included. Adapter API/HMAC secrets remain independent; backend direct-adapter integration is disabled and unconfigured.

## Rollback

For an approved later **version upgrade**, use the tested helper to switch to a previously installed release:

```bash
sudo /usr/local/libexec/biconnect-direct-adapter-release-rollback \
  biconnect-direct-adapter-<previous-version>-node24
```

For the first installation, there is no previous adapter release to switch to. The safe immediate rollback is to stop and disable only the new adapter units while leaving all adapter state and the emergency-stop marker intact:

```bash
sudo systemctl disable --now biconnect-direct-adapter-healthcheck.timer
sudo systemctl disable --now biconnect-direct-adapter.service
sudo systemctl stop biconnect-direct-adapter.service
sudo systemctl daemon-reload
```

Then verify that the backend, worker, Nginx, Cloudflare Tunnel, local API health, and public API health remain unchanged. Do not delete `/var/lib/biconnect-direct-adapter`, any session data, backups, or `/etc/biconnect/direct-adapter.stop`. Removal of the initial adapter release, config, account, or helper files requires a separately reviewed cleanup plan; it is not part of this approval.

## Live Baileys and session readiness

**Not ready and not authorized.** The current production adapter unit is deliberately hard-pinned to `MOCK`; the application guard blocks experimental Baileys in production. No change to those safeguards is proposed or permitted here.

Any later official/live channel decision needs its own operator approval and a documented cutover:

1. Confirm every possible host/process using the WhatsApp identity; establish exactly one session owner and stop the old owner before any transfer.
2. Keep the root-managed emergency stop active; prepare and test an encrypted backup using a separately provisioned `age` identity, verify its checksum, and prove restore/rollback without contacting WhatsApp.
3. Obtain separate approval for any session handoff. Transfer only through an approved secure channel while both adapters are stopped; never run two Baileys processes against the same session.
4. Do not start Baileys while the production guard rejects it. Do not weaken, override, or bypass the guard. Prefer the official WhatsApp Business Platform/Cloud API for live operation; Baileys is an unofficial integration with account-policy, availability, and session-security risks.
5. Real messages, production payments, and real voucher fulfillment each require separate approvals and their own verification.

## Remaining verification and operator gates

- Backend/adapter authentication and inbound/outbound integration remain **not configured or tested on the VPS**. The backend adapter integration defaults to disabled and the protected backend environment has no direct-adapter API/HMAC entries. Enabling it requires a separately reviewed and approved backend change.
- Startup-on-boot is enabled by systemd unit state, but no VPS reboot was performed; boot recovery is therefore not runtime-tested.
- Health-check timer and local restart recovery passed. Alert delivery beyond systemd/journald is not configured or verified.
- The M45 backend regression suite was not rerun because backend application code was unchanged; retain M44's recorded result of 1,201 passed / 0 failed / 226 skipped as historical evidence only.
- No live WhatsApp/Baileys session, pairing, message, production payment, or real voucher action was performed. The official WhatsApp Business Platform remains the preferred live integration path.

## Final status

The approved MOCK-only package is installed and running on the existing VPS. Its loopback health endpoint, emergency-stop state, production block, automatic process recovery, health timer, and unaffected existing service/API health were verified. The verdict is **`M45_MOCK_INSTALLED_VERIFIED`**. This is not a live WhatsApp bot or a fully integrated checkout deployment; the remaining gates above require separate work and approval.
