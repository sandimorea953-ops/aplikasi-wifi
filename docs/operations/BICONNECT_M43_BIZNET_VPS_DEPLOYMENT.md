# BiConnect M43 — Biznet VPS Integration & 24/7 Deployment

**Audit date:** 2026-12-03 (Asia/Jakarta)

## Verdict

**`M43_PARTIAL_WITH_BLOCKERS`**

Read-only SSH discovery and inventory succeeded for the target found in local history and deployment documentation. The VPS is running the existing systemd/Nginx/Cloudflare Tunnel deployment, not Docker Compose. The API HTTPS health endpoint returned 200; adapter deployment, persistent session migration, backups, and monitoring remain unverified or absent.

No production service/configuration change, WhatsApp session migration, live message, production payment, or real voucher issuance was performed. `M43_READY_FOR_APPROVED_CUTOVER` is not justified: the adapter has no reproducible runtime package, there is no verified session backup/restore procedure, and host backup/alerting readiness is insufficient.

## Safety and change scope

- Read the M42 final readiness report and preserved all existing modified/untracked work.
- No application, deployment, environment, database, or credential files were edited for M43. This report is the only M43-specific file added.
- Did not print or inspect private key material, password/token values, environment-variable values, or WhatsApp authentication files.
- Connected to the discovered target using the existing SSH-agent identity, strict known-host checking, and public-key-only authentication. Ran read-only inventory/health commands; did not use `sudo`.
- Did not start/stop containers, install services, migrate the session, or make production changes.
- Did not alter any local or remote WhatsApp session. The local adapter health check was read-only.
- One initial remote command had a shell quoting error that attempted to run `nginx` as the unprivileged SSH user; it failed on log-file permissions. Follow-up checks confirmed `nginx.service` remained active. No privileged command, configuration write, or service-state change was made.

## SSH discovery and VPS inventory

### SSH target evidence

| Field | Finding |
|---|---|
| Hostname/IP | `139.190.99.196` |
| SSH username | `biconnectadmin` — repeated in PowerShell history and accepted by the successful key-only connection |
| Port | `22` — no custom port was found; connection succeeded on the SSH default |
| Sources | Three entries for this host in `~/.ssh/known_hosts`; 42 relevant SSH/SCP/rsync/deployment history lines (most parsed connections used this host and `biconnectadmin`); `docs/operations/BICONNECT_OPERATIONS_SOP.md` references the host with the `deploy` account; deployment examples identify the VPS as Biznet but do not contain the IP |
| Confidence | **High for host reachability and SSH identity**: strict host-key verification and public-key authentication succeeded; remote `hostname` returned `BiConnect`. Biznet account ownership is consistent with the local deployment documentation but was not independently verified in the provider dashboard. |

An older history entry contains the reversed address `196.99.190.139`; it was not used. Historical docs also mention `deploy` and `root`; neither was tried. No credentials were printed. SSH config was absent, there were no Git remotes, and VS Code Remote SSH was not installed/configured.

| Check | Result |
|---|---|
| OpenSSH client | Present |
| `~/.ssh/config` | Not present |
| SSH agent | One identity listed; fingerprint/key material not displayed |
| SSH connectivity | **PASS** — key-only, strict host-key checked, read-only session |
| Server | Hostname `BiConnect`; Ubuntu 24.04; kernel `6.8.0-111-generic`; 2 vCPU; 3.8 GiB RAM |
| Disk | Root volume 58 GiB total, 3.2 GiB used, 54 GiB available |
| Runtime | Docker and Docker Compose unavailable; Docker service unit not found |
| Backend and worker | `biconnect-backend.service` and `biconnect-worker.service` active and enabled |
| Reverse proxy/tunnel | Nginx and `cloudflared` active and enabled |
| Database | Local PostgreSQL service not found; no local database listener observed. Remote database configuration was not inspected because it is in the protected environment file. |
| Firewall | `ufw status` requires root; no privilege escalation was attempted. Firewall policy remains unverified. |
| Existing endpoints | Local backend health returned HTTP 200; public `https://api.biconnect.click/health` returned HTTP 200 with TLS verification result 0; `https://admin.biconnect.click/` returned HTTP 302 (consistent with an authentication redirect). |

## Verified VPS deployment architecture

The verified VPS uses systemd, not the repository's production Compose stack. The current backend release symlink resolves to `/opt/biconnect/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`. The backend runs as `biconnect`, one Uvicorn worker on `127.0.0.1:8792`; the separate durable notification/reminder worker also runs as `biconnect`. Both are enabled with `Restart=always` and a five-second delay; each reported zero systemd restarts since November 27, 2026. Resource limits are 512 MiB/1.2 CPU for the backend and 256 MiB/0.4 CPU for the worker.

Nginx routes `api.biconnect.click` and `admin.biconnect.click` to local services; the API proxy targets `127.0.0.1:8792`. No public `80`/`443` listener was visible in the socket inventory; `cloudflared` is active and the public API HTTPS check succeeded. Local PostgreSQL and Docker services were not found. The active database backend cannot be conclusively identified without inspecting the protected environment values, which was deliberately avoided.

The VPS had no `biconnect-direct-adapter.service`, no running Node process, and no Docker runtime. `/var/backups/biconnect` exists with mode `0700` but contained zero files; no BiConnect backup timer or matching monitoring service was found. `/var/lib/biconnect` was empty at the time checked. UFW rules could not be checked without root.

The technically consistent integration path is to preserve systemd and prepare a single adapter systemd service, not to introduce Docker to a host without Docker. The VPS also has no Node.js or npm runtime. The adapter package still has no `Dockerfile` or lockfile, and its reviewed runtime resolves Baileys from the repository bridge dependency. A reproducible systemd runtime, persistent session path, and single-instance lock have not been implemented or tested. Existing production safeguards prohibit enabling live Baileys under production configuration; they were not weakened. No Compose service was added because that would require changing the verified host architecture and installing Docker.

## Local health and session evidence

At this check, the local adapter health endpoint reported:

- Mode: `EXPERIMENTAL_BAILEYS`
- Transport: connected; identity shown only as `628***4667`
- Backend synchronization: successful
- Emergency stop: active
- Production operation: blocked
- Queue depth: zero

This is local runtime evidence only. On the VPS at audit time, no Node process or adapter service was observed; this does not prove that no other host uses the same WhatsApp identity. No encrypted backup or migration was attempted. The local session was not logged out, removed, or copied.

## Validation results

| Check | Result |
|---|---|
| Repository production Compose parse/config validation | **PASS**; synthetic validation-only database password; services not started |
| Repository Compose services | `postgres`, `backend`, `gateway`; no adapter service. This does not describe the verified VPS. |
| Adapter Docker build | **NOT RUN** — Docker is unavailable on the VPS, no adapter Dockerfile or lockfile exists, and the active VPS architecture is systemd |
| SSH/VPS discovery | **PASS** — read-only SSH inventory completed |
| VPS health | **PASS** — backend local health HTTP 200; public API HTTP 200/TLS verification 0; admin root HTTP 302 |
| Backend regression (fresh M43 run) | **PASS 1,201 / FAIL 0 / SKIP 226**, 1,427 discovered across 137 modules; 0 errors and 0 import errors |
| Node adapter suite (fresh M43 run) | **PASS 49 / FAIL 0 / SKIP 0** |
| Scoped strict TypeScript (fresh M43 run) | **PASS** |
| Python `compileall` for backend app/tests/scripts (fresh M43 run) | **PASS** |
| Live WhatsApp, production DOKU, or real Ruijie actions | **SKIP** — not authorized |

The backend tests ran in a network-disabled Docker test container with the isolated-test-workspace guard. The adapter tests use mocks. These tests are not evidence of external DOKU sandbox acceptance, native button rendering, or real voucher delivery. The Compose validation parsed configuration only and did not start services.

## Integration and safety status

- Ten-package catalog, interactive reply handling, mock inbound/outbound, order creation, sandbox-mode DOKU callbacks, mock Ruijie fulfillment, idempotency, and recovery are covered by the passing local regression suites.
- No external DOKU sandbox transaction, real voucher issuance, WhatsApp client button-rendering check, or native catalog publication was performed.
- The local adapter health check reports the emergency stop active and production operations blocked. The VPS environment file was not read, so its `STOP_SALE`, `LIVE_WRITES_DISABLED`, DOKU, and Ruijie values were not independently verified.

## Session migration readiness

**Not ready and not initiated.** No adapter service or Node process was found on this VPS during the audit, but no inventory of other machines/accounts was performed. No VPS session volume was identified, and the expected release shared-private directory was absent. No encrypted session backup/restore test or cutover/rollback exercise has been performed.

Before any session migration:

1. Reconfirm this VPS has no adapter process/service immediately before cutover, and identify any other host/account that could use the same WhatsApp identity.
2. Verify there is exactly one authorized process at cutover and that no other instance can access the session.
3. Design and test encryption, access control, integrity validation, backup, restore, and rollback in an isolated environment.
4. Define a single-instance lock and a cutover that prevents simultaneous connections.
5. Present the exact target, session handling steps, downtime, and rollback, then obtain fresh explicit operator approval.

Do not delete, log out, copy, or replace the local session before these gates pass.

## Preliminary cutover gate

Target discovery is complete; production cutover is not approved. The current host has neither Node/npm nor Docker, so the proposed adapter systemd service would also require an approved runtime-provisioning step. A later proposal must identify:

- VPS `139.190.99.196` and the existing systemd deployment.
- The exact Node.js runtime version/source, adapter dependency package, systemd service, configuration file path, and secure persistent session path to add; no backend, worker, Nginx, or Cloudflare service should be replaced.
- A single-instance lock and a tested way to ensure no second process uses the WhatsApp session.
- Expected WhatsApp unavailability during session handoff. No duration is estimated because the backup/restore and cutover procedure has not been tested.
- Encrypted backups of the affected configuration and persistent data; the current local backup directory is empty and no restore path was demonstrated.
- Rollback steps restoring the prior service/image/configuration without deleting database or WhatsApp session data.
- Health checks for backend, adapter, emergency stop, session identity, and existing public endpoints; monitoring/alerting is not currently demonstrated.

**Approval required before any production VPS mutation, session copy/cutover, real WhatsApp message, production payment enablement, or real Ruijie voucher issuance.** SSH access alone is not deployment authorization.

## Remaining blockers and next action

- Implement and test a reproducible adapter runtime following the verified systemd architecture; do not install Docker on the VPS without a separate approved architecture change.
- Create and validate a secure persistent session directory, explicit single-instance protection, health checks, and graceful shutdown/restart behavior without moving the active local session.
- Establish and test encrypted backups/restore and a rollback path; there are currently no files in `/var/backups/biconnect` and no BiConnect backup timer.
- Verify firewall policy and the active database connection through an approved method that does not expose protected environment values.
- Test isolated integration, automatic recovery, alerting, secure backups/restore, and rollback before presenting the production cutover plan.
- Obtain explicit fresh approval at the cutover gate. No production action is authorized by this report.
