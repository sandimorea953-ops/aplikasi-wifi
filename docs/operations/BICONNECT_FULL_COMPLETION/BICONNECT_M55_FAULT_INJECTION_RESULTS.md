# BiConnect M55 — Fault and Recovery Evidence

**Evidence date:** 2026-12-03  
**Status:** Unit/regression coverage executed; cross-process soak fault injection not executed.

## Executed evidence

- Adapter regression suite: **57 passed, 0 failed, 0 skipped**.
- Coverage includes inbound duplicate/conflict behavior, failed-backend retry behavior, transport timeout/unknown handling, budget locking, restart-persistent pilot windows, emergency-stop precedence, and mock outbound idempotency.
- Backend full-regression results are recorded in [the M57 handover](./BICONNECT_M57_FINAL_HANDOVER.md).

These are deterministic tests, not a long-running process crash/restart experiment. The soak harness verifies health during a run and duplicate/conflicting inbound behavior but does not kill or restart services.

## Not executed

- Backend or adapter process crash during an active inbound event.
- Restart recovery against a running two-service disposable stack.
- Fault injection for database disk-full, lock contention, or worker starvation.
- Alert-delivery verification.

No fault was injected into production or the VPS. Do not claim crash-recovery or alerting readiness from the unit suite alone.
