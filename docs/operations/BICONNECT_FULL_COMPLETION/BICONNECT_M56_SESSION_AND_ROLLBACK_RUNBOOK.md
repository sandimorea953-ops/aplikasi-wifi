# BiConnect M56 — Session Preservation and Rollback Runbook

**Status:** Planning only; no session access or cutover was performed.

## Mandatory gates and ownership

1. Obtain explicit Gate A approval for a MOCK deployment and separate Gate D approval for session ownership/cutover. One approval does not imply the other.
2. Before any authorized session work, identify exactly one active owner/process through approved read-only evidence; do not inspect credential contents.
3. Stop at the approval gate if the current owner, encrypted backup, checksum, restore key custody, or rollback target cannot be proven.
4. Require the current service to be stopped before creating an encrypted backup; verify archive checksum and encrypted restore using a synthetic session before any real-session procedure.
5. During an approved handoff, prevent concurrent owners, preserve the original source untouched, validate reconnect without sending a message, and retain an immediate rollback decision point.
6. If restore/authentication fails, fail closed: do not re-pair, delete credentials, or start a second owner. Restore the prior service only after the operator confirms the prior owner is safe to resume.
7. Keep emergency stop active until separately approved pilot execution; payment and voucher writes remain disabled.

## Current evidence and blockers

M48 reported that the configured session directory was absent, `age` was unavailable, and no encrypted session backup was found. These facts were not re-probed during M57. No authentication data was read, copied, moved, deleted, or restored. Local package smoke tests use synthetic state only.

Rollback scripts are included in the release package and have prior isolated rehearsal evidence; no VPS rollback was executed. Revalidate exact release paths, backup key custody, ownership, and operator commands before Gate A or Gate D.
