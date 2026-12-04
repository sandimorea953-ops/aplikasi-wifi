# BiConnect M42 — Final 24/7 Readiness

## Verdict

**`M42_PARTIAL_WITH_BLOCKERS`**

Local regression and production Compose syntax checks passed. This is not a production deployment approval: no VPS access or deployment authorization was available, the current host topology could not be established, and the production stack has no Baileys adapter service. No deployment, live messaging, production payment, or real voucher issuance was performed.

## Scope and preservation

- Read the M41 readiness report before continuing this audit.
- Inspected the local production Compose definition, systemd release/deployment scripts, adapter package/runtime assumptions, and current local health endpoints.
- No application, deployment, environment, database, or credential files were changed. This report is the only M42-specific file added.
- Existing modified and untracked worktree files were left untouched.
- No environment-file values or authentication credentials were read, copied, migrated, or changed.
- No VPS commands, service restarts, live WhatsApp messages, external DOKU requests, production writes, or real Ruijie fulfillment were performed.

## Architecture findings

The repository contains two different deployment patterns, and the active production topology cannot be inferred safely from local files:

1. `deploy/docker-compose.prod.yaml` defines PostgreSQL, the FastAPI backend, and Caddy. It does **not** define a Baileys adapter. The backend listens on container port 8000 and Caddy routes to it.
2. The systemd release scripts manage the backend and worker under `/opt/biconnect`; the backend service uses loopback port 8792. The release deploy script stops and installs only the backend and worker units.

The local release/deployment path is not yet a reproducible adapter deployment:

- There is no `deploy/systemd/biconnect-direct-adapter.service`.
- There is no adapter `Dockerfile` or `package-lock.json`.
- The release staging script excludes `node_modules`, `.private`, and environment files. The adapter declares Baileys, Pino, and QR-code dependencies, and its reviewed transport resolves Baileys through the bridge package. A clean release therefore has no demonstrated, locked adapter runtime dependency installation.
- The systemd and Compose paths have different ports and network assumptions. In particular, loopback URLs inside separate containers do not refer to the backend container. Picking or combining these deployment paths without inspecting the actual VPS could create a second service, break callbacks, or expose the wrong network boundary.
- The adapter contains explicit production/live-use safeguards. This audit did not weaken or bypass them.

The local `Caddyfile` provides TLS proxy configuration. It does not establish which proxy, firewall, Cloudflare account/settings, certificates, or services are active on the VPS.

## Local runtime evidence

At the time of this check, the local adapter health endpoint reported:

- Adapter mode: `EXPERIMENTAL_BAILEYS`
- Transport: connected; authenticated identity displayed only as `628***4667`
- Backend synchronization: successful
- Queue depth: zero
- Emergency stop: active
- Production operation: blocked

The local backend liveness endpoint returned `ok`. These are **local workstation/test-runtime** observations only. They are not evidence of VPS connectivity, boot startup, service supervision, or 24/7 operation. No messages were sent during these checks. The user-required environment values were not re-read from secret-bearing files; they must be verified by the operator on the target host before any authorized pilot.

## Feature and operational status

| Area | Evidence/status |
|---|---|
| Interactive payloads, reply parsing, fallback, and mock conversation | Covered by adapter and backend tests; native rendering on a recipient's WhatsApp client remains unverified. |
| Ten-package catalog and package/order behavior | Backend regression passed, including catalog and mock E2E coverage. |
| Payment | Callback/security and DOKU sandbox-mode mock tests passed. No external DOKU sandbox acceptance was attempted or established. Production payment remains out of scope. |
| Ruijie | Mock fulfillment, idempotency, and voucher-flow tests passed. No real voucher was issued. |
| WhatsApp Business native catalog | Not published or verified. Account-specific official operator actions remain required. |
| Baileys authentication/session | Existing local session was not changed. No secure VPS session backup/restore or credential migration was attempted. |
| VPS health, deployment, and startup-on-boot | Not verified; no VPS access. |
| Restart, network-loss recovery, and single-instance enforcement on host | Not verified. Unit/container recovery tests cannot substitute for isolated host testing. |
| Monitoring, alerting, backups, restore, and rollback on VPS | Not verified. Repository rollback/release scripts exist, but their host configuration and successful execution are unknown. |

## Validation results

All commands below were local or isolated. Backend tests ran in a network-disabled Docker container using the project's isolated test workspace.

| Check | Result |
|---|---:|
| Backend regression | **PASS 1,201 / FAIL 0 / SKIP 226**; 1,427 discovered across 137 modules; 0 errors and 0 import errors |
| Python `compileall` for backend app, tests, and scripts | **PASS** |
| Node direct-adapter suite | **PASS 49 / FAIL 0 / SKIP 0** |
| Scoped strict TypeScript check | **PASS** |
| Production Compose parse/config validation | **PASS** using a synthetic validation-only password; services were not started |
| Compose services present | `postgres`, `backend`, `gateway`; no Baileys service |
| VPS deployment/restart/recovery checks | **SKIP** — no host access or authorization |
| Live WhatsApp, real DOKU, or real Ruijie tests | **SKIP** — prohibited without new approval |

The backend suite includes mock checkout, callback, fulfillment, WhatsApp interactive, and recovery/idempotency coverage. A passing mock does not prove connectivity or acceptance by DOKU, WhatsApp clients, Ruijie, or the VPS.

## Required operator actions

1. **Establish the real host topology.** An operator with approved access should provide redacted, read-only evidence for the running services/containers, active deployment path, listening ports, reverse proxy, firewall, disk and volume mounts, environment-variable *names/status only*, and service logs. Do not send secrets or Baileys credential files through chat.
2. **Select one deployment model** after the host audit. Do not install a second backend, worker, or adapter alongside an existing production service.
3. **Resolve adapter packaging before deployment.** Produce a reproducible dependency lock/runtime artifact, define its service and health semantics, connect it to the backend using the chosen network model, and prove that only one adapter can mount/use the session. Preserve the existing experimental/production restrictions and emergency stop.
4. **Test in an isolated staging environment first.** Exercise startup, graceful stop, crash restart, network loss/reconnect, health reporting, database backup/restore, session backup/restore, and rollback. Session backup/restore requires a separately approved secure procedure; do not copy credentials ad hoc.
5. **Verify the required safety configuration on the target host** without disclosing values: `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `DOKU_MODE=sandbox`, `RUIJIE_MODE=mock`, and `BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false`.
6. **Obtain fresh written operator approval** before changing the VPS or initiating any real WhatsApp pilot. Prior pilot authorization is not reusable. Keep production payments and real voucher issuance disabled.
7. **Verify externally dependent features separately.** Native buttons require recipient-client evidence; native catalog publication requires the official account workflow and operator confirmation; DOKU sandbox acceptance requires a sandbox transaction and verified callback in the authorized sandbox.

## Rollback guidance

No rollback was needed because no production change was made.

For a future approved deployment, first identify the active deployment model and record its current healthy release/image, service definitions, persistent-volume names, and database backup. Use that model's existing rollback procedure to restore the previous release/image and service definitions. Stop only the newly introduced adapter instance if rollback requires it. **Do not delete or reinitialize persistent database or Baileys-session volumes, unlink the WhatsApp account, or copy/replace credentials as part of rollback.** Verify backend and adapter health, emergency-stop state, and absence of duplicate adapter processes after rollback.

## Remaining blockers

- No approved VPS access or deployment approval.
- Active VPS topology, services, ports, network policy, TLS/proxy, Cloudflare configuration, and environment state are unknown.
- No production adapter service/runtime artifact is integrated into either deployment path.
- No isolated host restart/reconnect, backup/restore, alerting, or rollback evidence.
- Native WhatsApp button rendering and native catalog activation are unverified.
- External DOKU sandbox acceptance is unverified.

Until these blockers are resolved and verified, BiConnect is **not ready for controlled production deployment**.
