# BiConnect M48 Approval Request

**Current state:** no production approval requested or implied  
**Current verdict:** `M48_PARTIAL_WITH_BLOCKERS`

M48 performed local isolated validation and read-only VPS checks only. The mandatory gates in the [GO/NO-GO checklist](./BICONNECT_M48_GO_NO_GO_CHECKLIST.md) are not all closed. Do not treat SSH access, a passing isolated rehearsal, this report, or approval of one gate as approval for any other gate.

## Separate future approval gates

### A — Source freeze and release provenance

Before any deployment approval, select the intended files from the dirty tree, review them, create a clean reviewed commit, rebuild from that commit, and verify the resulting manifest and checksum. This gate authorizes local source/release preparation only; it authorizes no VPS activity.

### B — Install the adapter in MOCK mode on the VPS

Requires a separate explicit operator approval naming:

- The existing VPS target and approved maintenance window.
- Exact candidate archive SHA-256 and release tag.
- Paths and systemd units to create or change.
- Current `0.1.0-node24` rollback target.
- Expected adapter downtime and health-check impact.
- Operator, change ticket, stop conditions, and rollback authority.

Approval must explicitly say that only a MOCK package installation is authorized. It does not authorize service activation, backend integration, live Baileys, session movement, or customer-facing messages.

### C — Deploy the paired M46.1 backend and enable MOCK integration

Requires separate review and approval of the backend release, schema, credentials provisioning, loopback contract, `BICONNECT_DIRECT_ADAPTER_ENABLED` setting, duplicate/replay behavior, and test evidence. Require explicit `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, DOKU sandbox, Ruijie mock, emergency stop, and live-outbound authorization false. This gate is independent from B.

### D — Session backup, ownership handoff, or restore

Requires a separately approved named operator and session owner; complete inventory of all possible owners; verified age identity custody; encrypted backup integrity; a stopped old owner; an empty and verified destination; a no-concurrent-owner cutover; and a tested rollback. No session file may be copied, moved, deleted, restored, or paired before that approval.

### E — Any live WhatsApp pilot

Requires a separate product/security decision, an explicitly consented test recipient, an approved official/acceptable channel decision, fixed message count and time window, exact allowed content, observability and abort criteria, and a verified emergency stop. The current Baileys runtime guard must not be bypassed. No live pilot is authorized by M48.

### F — Production payments or voucher writes

Requires separate payment-provider and Ruijie/business approvals, production credentials, financial controls, reconciliation/rollback procedures, and explicit release authorization. No real payment, voucher issuance, or production write is authorized by M48.

## Current blockers to close first

1. Dirty source tree and no clean-commit provenance.
2. Active backend remains M21.1 and lacks the M46.1 direct-adapter webhook.
3. `BICONNECT_LIVE_WRITES_DISABLED` is absent from the deployed backend environment file.
4. No session directory or encrypted session backup exists on the VPS; `age` is not installed there.
5. One combined-process checkout-to-voucher E2E has not been run.
6. FastAPI SIGTERM process exit status 143 remains unresolved.

**Request:** none at this time. M48 does not ask the operator to authorize a VPS change. Revisit Gate B only after the blockers are closed and a fresh preflight is presented.
