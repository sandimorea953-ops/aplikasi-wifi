# BiConnect M48 Database Readiness

**Evidence captured:** 2026-12-03  
**Decision:** retain the current SQLite database for the MOCK release path; no production migration

## Observed production state

- The active customer store is SQLite at `/var/lib/biconnect/customer_vault.sqlite`.
- Read-only `PRAGMA quick_check` returned `ok`.
- The `direct_adapter_inbound_events` table is absent in the active production database.
- The deployed backend remains `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`; its direct-adapter webhook source is absent.
- No production database schema or data was changed.

Because the active store is SQLite and there are no inbound-event rows in production, an SQLite-to-PostgreSQL transfer is not required for this M48 candidate. This decision does not certify PostgreSQL as the production database or certify any migration path.

## Local M46.1 event persistence

The local M46.1 implementation persists inbound event identity, sender, payload hash, processing state/claim, timestamps, retention, and exact cached response in SQLite. Its PostgreSQL DDL is covered by local schema-parity tests, but it is not deployed on the VPS.

The focused inbound test file passed **5/5**:

- Completed response replay after app/store restart returns the exact cached response.
- Reusing an event ID with a changed payload is rejected.
- Thread-level duplicate claims return one `CLAIMED` and one `IN_PROGRESS`.
- Separate spawned processes sharing an isolated SQLite file return one `CLAIMED` and one `IN_PROGRESS`.
- Ambiguous stale processing fails closed and expired rows are pruned.

The full backend suite passed **1,214 tests**, including the synthetic DOKU sandbox and mock-fulfillment regressions. All test databases were isolated from production.

## Migration assessment

No M48 production migration was run or rehearsed against production data. The existing SQLite-to-PostgreSQL exporter deliberately blocks non-empty unsupported tables, including the inbound-event table. A future database switch must not rely on schema parity alone.

Before any approved database switch:

1. Implement a separately reviewed transfer for every persisted inbound event field and exact cached response.
2. Rehearse on an isolated source/target pair with synthetic rows, duplicate IDs, changed hashes, expired rows, AMBIGUOUS state, and response replay.
3. Verify source/target row counts and canonical row hashes before committing.
4. Prove transaction rollback leaves no partial target state.
5. Restart both sides and prove duplicate replay remains exact.
6. Obtain separate approval before touching production data.

## Readiness

| Gate | Result |
|---|---|
| Current production SQLite health | PASS — read-only integrity check `ok` |
| Current inbound-event table | PASS — absent; no rows to transfer |
| Local M46.1 SQLite schema/replay coverage | PASS |
| Cross-process SQLite atomic claim | PASS — isolated spawned-process regression |
| SQLite-to-PostgreSQL full data migration | NOT IMPLEMENTED / NOT REQUIRED FOR THIS M48 PATH |
| Production schema migration | NOT RUN |
| Production database writes | NONE |

Retaining SQLite is the narrowest safe choice for the current MOCK path. Production database migration remains a separate release and approval gate.
