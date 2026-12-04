# BiConnect Production Runbook

**State:** Preparation only; not an authorization to deploy  
**Evidence date:** 2026-12-02

## Safety invariants

1. Keep STOP_SALE and the configured emergency stop active until an operator approves a narrowly scoped change.
2. Keep live writes disabled, DOKU in sandbox mode, Ruijie in mock mode, and Baileys live outbound unauthorized during validation.
3. Never reuse the exhausted M34.4 pilot budget or infer approval for messages, payments, vouchers, or deployment from development approval.
4. Do not print or copy secrets, customer records, or Baileys credentials into logs, tickets, or release artifacts.
5. Do not run these procedures until the operator confirms the active deployment topology and change window.

## Pre-deployment checklist

- Confirm whether the authoritative target is `deploy/docker-compose.prod.yaml` or the versioned systemd release scripts. The current Compose stack has PostgreSQL/backend/gateway but no Baileys adapter; the inspected systemd units also lack a direct-adapter service.
- Review [M39 Deployment](./BICONNECT_M39_24_7_DEPLOYMENT.md) and [Operator Actions](./BICONNECT_OPERATOR_ACTIONS.md).
- Obtain separate approvals for native catalog operations, live WhatsApp pilot, production payments, real voucher issuance, and production deployment.
- Verify immutable release manifest/checksum, dependency lock, service health/readiness, database migration plan, secret source, and emergency-stop procedure.
- Create database, configuration, and encrypted adapter-session backups through the approved host-specific tooling. Verify integrity and test restore in isolation before scheduling deployment. No backup/restore is currently certified by this report.
- Record current release identifier, image digests, database schema version, emergency-stop state, and rollback owner without recording credentials.

## Deployment gate

Do not proceed until the missing Baileys service, persistent credential volume, single-socket ownership, health/readiness checks, monitoring, and tested backup/restore are integrated and reviewed. Then follow the selected architecture's reviewed change procedure. Do not combine Compose and systemd release procedures or copy commands from historical milestone documents without verifying the current host.

## Rollback

1. Stop customer-facing activity using the configured emergency stop; do not delete the stop file or reset historical budgets.
2. Identify the exact deployment mechanism and release tag/image digest from the approved change record.
3. If, and only if, the host uses the versioned release layout implemented by `deploy/scripts/rollback.sh`, inspect its deployment-state snapshot and invoke that script for the same deployed tag under operator control. It restores links/configuration and explicitly leaves the database untouched.
4. For a Compose deployment, use only the operator-approved previous image digest and Compose change record. This repository does not yet document or certify a complete Compose rollback for the Baileys adapter.
5. Restore database/configuration only from a verified backup and only under the approved recovery procedure; never overwrite active Baileys credentials with an unvalidated copy.
6. Confirm backend/database health, adapter ownership/session health, queue state, payment/voucher safety modes, and emergency stop before considering service recovery.
7. Record timestamps, release identifiers, recovery actions, test evidence, and unresolved errors. Keep the emergency stop active pending explicit reauthorization.

## Test evidence and status

| Validation | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| Full backend regression | 1,201 | 0 | 226 |
| Deployment shell syntax and safety checks | Included in backend suite | 0 | 0 |
| Backup/restore on target host | 0 | 0 | 1 |
| Production rollback exercise | 0 | 0 | 1 |

No production host was accessed and no deployment/rollback command was executed. Production readiness remains unverified.
