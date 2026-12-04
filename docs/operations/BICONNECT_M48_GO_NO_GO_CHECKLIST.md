# BiConnect M48 GO / NO-GO Checklist

**Evidence captured:** 2026-12-03  
**Verdict:** `M48_PARTIAL_WITH_BLOCKERS`

## Evidence gates

| Gate | Result | Evidence |
|---|---|---|
| Full backend regression | PASS | 1,214 passed, 0 failed, 284 skipped; 96 subtests; 2 warnings |
| M46.1 replay and atomic claim | PASS | 5 targeted tests; includes independent-process SQLite contention |
| Adapter regression and TypeScript | PASS | 55 Node tests; strict build/test-source type check pass |
| Release reproducibility | PASS | Two identical builds; SHA-256 and sidecar agree |
| Artifact hygiene | PASS | Manifest verified; zero session/credential/SQLite paths |
| Packaged systemd validation | PASS | `systemd-analyze verify` passed 4/4 adapter units |
| Encrypted backup/restore | PASS (synthetic only) | Eight fail-closed/success checks passed with age |
| Installer and rollback | PASS (isolated only) | Candidate install without activation; rollback preserved fixture state |
| Two-process MOCK inbound/outbound | PASS (partial journey) | Halo/menu, catalog, replay, conflict, and emergency-stop checks |
| Backend purchase/payment/fulfillment regression | PASS (backend-level) | Full sandbox suite, but not a single combined two-process lifecycle |
| FastAPI shutdown exit status | **NO-GO** | Shutdown-complete log appeared; supervising shell returned 143 |
| Fresh VPS SSH and health | PASS (read-only) | All required services active; backend, adapter, public API HTTP 200 |
| M46.1 backend deployed | **NO-GO** | Active backend is M21.1 and webhook source is absent |
| `BICONNECT_LIVE_WRITES_DISABLED=true` explicitly configured | **NO-GO** | Key absent from the deployed backend environment file |
| Clean source provenance | **NO-GO** | 409 default status entries / 893 expanded paths; no clean commit |
| VPS session backup/ownership | **NO-GO** | Session directory absent; `age` absent; no encrypted archive |
| Production migration | NOT RUN | Active SQLite integrity is good; event table absent; no migration needed for current plan |
| VPS deployment/activation | PROHIBITED | No approval or production changes in M48 |

## Mandatory prerequisites before requesting a MOCK-only installation

- [ ] Review the dirty worktree and select only intended M48 changes.
- [ ] Commit the reviewed source and rebuild from the clean commit; independently verify the manifest and archive checksum.
- [ ] Resolve FastAPI service shutdown behavior in a target-equivalent harness and record the actual process/service result.
- [ ] Rehearse one combined-process, synthetic customer journey through order creation, DOKU sandbox callback, Ruijie mock fulfillment, outbound adapter delivery, and voucher response.
- [ ] Verify explicit effective values for STOP_SALE, LIVE_WRITES_DISABLED, DOKU sandbox, Ruijie mock, adapter disabled/ MOCK, emergency stop, and live authorization immediately before any approved change.
- [ ] Confirm the paired backend release and schema compatibility. Keep backend adapter integration disabled until separately approved.
- [ ] Confirm the current target release, exact files/units, installation impact, rollback target, and maintenance window through fresh read-only checks.
- [ ] Obtain explicit operator approval naming the target VPS and approving the exact MOCK installation action.

## Absolute NO-GO conditions

Do not install, activate, or enable backend integration if:

- The source/artifact hash differs from the approved clean release.
- `BICONNECT_LIVE_WRITES_DISABLED=true` cannot be explicitly established.
- STOP_SALE, DOKU sandbox, Ruijie mock, emergency stop, adapter MOCK, or live authorization safeguards differ from the approved safe posture.
- The M46.1 backend code/schema is not paired with the adapter contract.
- Any production session ownership ambiguity or concurrent process is found.
- Health, service state, resource availability, or rollback target differs from the approved preflight.

## Final decision

**NO-GO for VPS installation, backend integration enablement, session migration, live WhatsApp, production payments, or voucher writes.**

M48 validates a local MOCK candidate and isolated procedures. It does not show that the candidate is installed, that the production backend is compatible, or that production cutover has succeeded.
