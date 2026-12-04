# BiConnect Operator Actions

**Purpose:** Explicit outstanding decisions and approvals after M35-M40 local/mock validation  
**Evidence date:** 2026-12-02

## Required operator actions

| Action | Required evidence/decision | Current state |
|---|---|---|
| Confirm deployment architecture | Choose authoritative Compose or systemd target, host, release owner, and approved change window | Open; no deployment performed |
| Provision Baileys service | Approve persistent restricted auth-volume path, runtime identity, health/readiness route, single-socket ownership, and backup policy | Not configured in production stack |
| Native Business Catalog | Confirm official account eligibility and perform authorized catalog import/verification in the official app/Meta workflow | `OPERATOR_ACTION_REQUIRED` |
| Interactive handset pilot | New pilot ID, exact consenting recipient, allowed message types, outbound reply cap, start/end time, operator, rollback/stop procedure | Not authorized; M34.4 budget exhausted |
| DOKU sandbox acceptance | Supply approved sandbox merchant configuration through secret management and authorize a controlled sandbox request | Only synthetic HTTP response tested; no external call |
| Production payment activation | Separate written approval, production credentials via secret manager, reconciliation and refund controls | Not authorized |
| Real Ruijie issuance | Separate written approval, account/package mapping, inventory/device-limit verification, and rollback/compensation plan | Not authorized; mock only |
| Backup and recovery certification | Host-specific database/config/session backup, isolated restore evidence, retention owner, and recovery time measurement | Not tested |
| Production release | All M40 gates, no critical unresolved defects, verified monitoring/backups/rollback, and explicit release approval | Not ready |

## Verified local evidence

- Backend regression: 1,201 PASS / 0 FAIL / 226 SKIP; 1,427 discovered across 137 modules. Skips are reported separately.
- Focused M33/M34/M35/DOKU tests: 16 PASS / 0 FAIL / 0 SKIP.
- Node adapter suite: 49 PASS / 0 FAIL / 0 SKIP.
- Scoped strict TypeScript validation: PASS.
- Mock checkout/callback/fulfillment used isolated temporary storage and synthetic data. Docker networking was disabled.
- Local interactive mode defaults to text-only; recipient-client rendering remains unverified.

## Security and deployment state

No credentials, pilot budgets, or linked-device identity were changed. No live messages, production payments, real voucher writes, catalog publication, deployment, backup restore, or rollback was performed. The last local health observation reported the emergency stop active; this is not a production health or uptime claim.
