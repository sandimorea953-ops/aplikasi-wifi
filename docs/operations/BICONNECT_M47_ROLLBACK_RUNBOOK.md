# BiConnect M47 - Rollback Runbook

**Status:** prepared for a future, explicitly approved change; not executed  
**Current VPS release:** `biconnect-direct-adapter-0.1.0-node24`  
**Candidate:** `biconnect-direct-adapter-0.1.1-node24`  
**Safety invariant:** preserve the emergency-stop marker, persistent adapter state, customer database, and all WhatsApp authentication files.

## Scope and limitations

The existing VPS has the `0.1.0-node24` release and rollback helper, so a version rollback target exists. The helper has only been exercised in the M45 isolated Linux rehearsal, not as a VPS rollback. M47 did not stop/restart any production service or change any symlink/configuration.

There is no VPS Baileys session to restore: the adapter session directory has zero files. The connected session observed during M47 is on a local adapter; do not copy, overwrite, or remove it. No session-encrypted backup exists on the VPS and `age` is not installed. Database restore is not part of this runbook because no production schema/data migration was performed.

## Abort triggers

Stop the change and preserve the current release if any of the following occurs:

- Archive checksum, embedded manifest, package-lock hash, or release tag mismatch.
- Any existing systemd unit or configuration differs unexpectedly.
- Adapter mode is not `MOCK`, emergency stop is absent/inactive, or production is not blocked.
- More than one adapter process or a non-loopback listener is observed.
- Backend/worker/Nginx/Cloudflare health regresses or public API health is not HTTP 200.
- Backend integration becomes enabled before its paired M46.1 release, credentials, and isolated contract verification are approved.
- DB integrity check fails, event table counts diverge, replay response differs, or any migration row is unsupported.
- A session identity is unexpected, session restoration fails, or the ownership of a session cannot be established.

## Preconditions before any approved installation

1. Record the approved change ticket, target VPS, operator, start/end time, and exact rollback authority.
2. Reconfirm current `current` symlink, unit files, service/timer state, loopback listener, adapter/backend health, emergency stop, runtime flags, and public API health.
3. Verify that only the approved release and sidecar are transferred. Current M47 candidate checksum:

   `0d19452f1a8d780c2037aa676d5cf1c8874e0e089452aa4ac8adc5aa39194f83`

4. Keep backend adapter integration disabled and all payment/voucher modes in sandbox/mock. Require explicit `BICONNECT_LIVE_WRITES_DISABLED=true`.
5. Confirm the old `0.1.0-node24` release directory and rollback helper exist. If either is missing or changed, do not proceed.
6. For any future session operation, separately prove single ownership and backup/restore using encrypted synthetic fixtures first. No live session operation is authorized by this runbook.

## Roll back adapter code to the existing release

Run only after fresh explicit approval. The following commands are **not executed in M47**. First stop the health-check timer to prevent it racing the rollback; the rollback helper will stop the adapter, switch the symlink, and restart it only if it was active before the helper ran.

```bash
sudo systemctl stop biconnect-direct-adapter-healthcheck.timer
sudo /usr/local/libexec/biconnect-direct-adapter-release-rollback \
  biconnect-direct-adapter-0.1.0-node24
```

The helper verifies that the target is a real release directory under `/opt/biconnect/direct-adapter/releases`, records the current release as `previous`, changes `current`, and preserves persistent state/session paths. It fails if the target is missing or already current.

If the helper reports an error, do not improvise symlink commands. Leave the service stopped and keep the emergency-stop marker in place. Escalate to the named release owner.

## Post-rollback verification (approved change window)

1. Confirm `readlink -f /opt/biconnect/direct-adapter/current` resolves to the `0.1.0-node24` directory.
2. If the helper restarted the service, require exactly one adapter process, `127.0.0.1:8788` only, HTTP 200 `/health`, mode `MOCK`, emergency stop active, and `production_blocked=true`.
3. Verify backend `/health`, worker, Nginx, Cloudflare Tunnel, and public API health. Expected public result: HTTP 200 with valid TLS.
4. Check systemd unit result and bounded, non-sensitive health-check journal entries. Do not collect customer message bodies or environment secret values.
5. Keep `BICONNECT_DIRECT_ADAPTER_ENABLED=false`, `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, DOKU sandbox, Ruijie mock, and Baileys live authorization false.
6. Re-enable the health-check timer only under the approved change ticket and after validating its configuration.

## Failure and session recovery

- If the prior release does not become healthy, stop the adapter and keep the emergency stop active. Do not repeatedly restart or switch versions automatically.
- Do not delete the candidate, old release, adapter database, state directory, stop marker, or backup files during incident response.
- Do not restore an empty synthetic/session directory over a populated one. Do not pair, re-authenticate, copy credentials, or start a second Baileys process.
- The local authenticated owner observed during M47 remains outside this VPS rollback. Before any future session handoff, the operator must establish which machine is authoritative, stop the old owner, verify a separately approved encrypted backup, and explicitly approve the handoff. If restore validation fails, leave the VPS adapter in MOCK/stopped state and retain the original owner without concurrent access.
- If a future database migration has been approved, use its separately tested transaction/backup/restore runbook. This adapter rollback does not roll back database schema or data.

## Rollback readiness

| Capability | Status |
|---|---|
| Existing `0.1.0-node24` release and helper on VPS | Verified present read-only |
| M45 isolated installer and rollback rehearsal | PASS per M45 report |
| Actual VPS rollback exercise | Not run |
| Encrypted Baileys session backup/restore | Not ready; no `age`, no session archive, and no VPS session files |
| Production DB migration rollback | Not applicable to M47; migration not performed |
| Backend integration rollback | Not exercised; integration remains disabled |

No rollback step should be executed based solely on SSH access or this document. Production changes require explicit operator approval.
