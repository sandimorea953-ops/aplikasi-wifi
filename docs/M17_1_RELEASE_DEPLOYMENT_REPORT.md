# BICONNECT M17.1 — RELEASE DEPLOYMENT REPORT

**Release Tag:** `v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec`  
**Deployment Timestamp:** 2026-11-22T02:07:30Z  
**Deployment Mechanism:** Atomic symlink replacement via `deploy_release.sh`  
**Host Target:** VPS `139.190.99.196`  
**Deployment State:** `HEALTHY`  
**Release Status:** `DEPLOYED_SAFE_MOCK`  

---

## 1. Release Artifact Specification

| Metric / Property | Value |
|---|---|
| **Release Tag** | `v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` |
| **Tarball SHA-256** | `3f3b2a8aa35e952bcca90006c67758b2b9def25c023b7750536e9a9ab94231f8` |
| **Source Directory** | `/opt/biconnect/releases/v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` |
| **Current Release Symlink** | `/opt/biconnect/current` -> `.../v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` |
| **Previous Release Symlink** | `/opt/biconnect/previous` -> `.../v2026.11.21-m16.9-20261121T083859Z-99b86e0e48` |
| **Total Files in Manifest** | 166 |
| **Text Line Normalization** | Unix LF |
| **Runtime Smoke Test** | `ARCHIVE_IMPORT_HEALTH_READINESS_SMOKE: PASS` |

---

## 2. Pre-Deployment WAL-Safe Backup & Drill

Prior to deploying the release artifact, an online transactional SQLite snapshot was executed on the VPS:
- **Backup Script:** `/opt/biconnect/current/deploy/scripts/backup_sqlite.sh`
- **Created Backup File:** `/var/backups/biconnect/customer_vault_20261122_020659.sqlite.gz`
- **SHA-256 Checksum:** `f1805134ee6038b73a324e9222ea7bf143eff372bbafc39813351d8ac22ae8cb`
- **File Permissions:** `0600 root:root`
- **Restore Verification Drill:**
  - Script: `/opt/biconnect/current/deploy/scripts/verify_restore_sqlite.sh`
  - Result: `VERIFIED RESTORE: integrity=ok, tables=16, orders=0, vouchers=0`
  - Output: `RESTORE VERIFICATION PASSED (Live vault was not modified).`

---

## 3. Atomic Deployment Execution Log

The deployment executed via `/opt/biconnect/current/deploy/scripts/deploy_release.sh`:
```
[1/4] Checking dependencies:
  No broken requirements found.
  Exact runtime dependency verification PASS: 9 distributions
[2/4] Verifying staging manifest:
  Release manifest verification PASS: 166 files
[3/4] Staging & Atomic Link Switch:
  Compiled Python bytecode: PASS
  Applied ownership root:biconnect and mode 0751
  Symlinked /opt/biconnect/shared/.private
  Switched symlink: /opt/biconnect/current -> /opt/biconnect/releases/v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec
[4/4] Restarting services & healthcheck:
  Stopped: biconnect-worker biconnect-backend
  Updated systemd unit files & reloaded daemon
  Started: biconnect-backend biconnect-worker
  Healthcheck:
    [1/4] Service states: ACTIVE (biconnect-backend, biconnect-worker)
    [2/4] /health probe: HTTP 200 OK
    [3/4] /ready probe: HTTP 200 READY (checks: vault_sqlite=ok, production_config=ok, ai_controller_mode=DRY_RUN)
    [4/4] Root disk & memory headroom: Disk usage=6%, Free RAM=3255 MB
  HEALTHCHECK PASSED.
  Release v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec healthy; rollback with rollback.sh v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec
```

---

## 4. Post-Deployment Runtime Manifest Verification

A comprehensive file-by-file audit of `/opt/biconnect/current` against `MANIFEST.json` was conducted:
```
Checked manifest files: 166/166
Missing files: 0
Mismatched checksums: 0
Extra non-pyc files: 0
>>> ZERO RUNTIME DRIFT CONFIRMED! EXACT 100% MATCH WITH OFFICIAL M17.1 MANIFEST! <<<
```

---

## 5. Post-Deployment Production Database Verification

Direct read-only inspection of `/var/lib/biconnect/customer_vault.sqlite`:
- `PRAGMA integrity_check`: `ok`
- Total vouchers: exactly 40
- Status: 40 `AVAILABLE`, 0 `RESERVED`, 0 `ASSIGNED`
- Package distribution: exactly 4 vouchers across each of the 10 BOT packages
- Audit ledger rows: 40 (`OP-ADMIN-M17-AUTHORIZED`)
- Customer orders: 0
- Customer vouchers: 0
- Safety policy: `STOP_SALE=true` active

---

## 6. Service Health & Readiness Status

| Check Target | URL / Command | Expected | Observed | Status |
|---|---|---|---|---|
| Backend Daemon | `systemctl is-active biconnect-backend` | `active` | `active` | **PASS** |
| Worker Daemon | `systemctl is-active biconnect-worker` | `active` | `active` | **PASS** |
| Liveness Probe | `http://127.0.0.1:8792/health` | `{"status": "ok"}` | `{"status": "ok"}` | **PASS** |
| Readiness Probe | `http://127.0.0.1:8792/ready` | `{"status": "ready", ...}` | `{"status": "ready", "checks": {"vault_sqlite": "ok", "production_config": "ok", "ai_controller_mode": "DRY_RUN"}}` | **PASS** |
| Admin Real Inventory | `GET /admin/real-inventory` | Totals: 40 available, 10 packages | Totals: 40 available, 10 packages | **PASS** |
