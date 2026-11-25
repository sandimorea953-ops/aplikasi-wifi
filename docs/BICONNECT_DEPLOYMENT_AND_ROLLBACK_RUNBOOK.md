# BiConnect — Deployment & Rollback Runbook (M27 Standard)

**Target System:** Biznet Gio NEO Lite VPS (`139.190.99.196`)  
**Deployment Tooling:** `deploy/scripts/deploy_release.sh`, `deploy/scripts/rollback.sh`  
**Current Active Production:** `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`  
**Target Release Candidate:** `v2026.11.25-m27-20261125T022215Z-09cb94fc6d`  
**Authority:** Senior SRE / DevOps Engineer  

---

## 1. Overview & Architectural Principles

BiConnect uses an **immutable, atomic symlink deployment architecture**:
- Releases are unpacked into dedicated directories under `/opt/biconnect/releases/<release-tag>/`.
- The live environment points to `/opt/biconnect/current` via an atomic symlink switch.
- The previous release is tracked via `/opt/biconnect/previous` for instant, 0-downtime rollback.
- Persistent databases and secrets live in `/opt/biconnect/shared/` and `/var/lib/biconnect/` and are never overwritten by application code deployments.
- Deployments require zero database drops or schema recreations; migrations run idempotently via Alembic.

---

## 2. Pre-Deployment Verification Checklist

Before initiating production deployment, the operator MUST verify:

1. **Authorization:** Explicit operator authorization for production rollout is on record.
2. **Release Archive Integrity:**
   ```bash
   sha256sum -c v2026.11.25-m27-20261125T022215Z-09cb94fc6d.tar.gz.sha256
   # Must return: OK
   ```
3. **Safety Invariants Active:**
   ```bash
   grep "BICONNECT_STOP_SALE_ENABLED=true" /opt/biconnect/shared/.env
   grep "BICONNECT_API_CO_ID_MODE=MOCK" /opt/biconnect/shared/.env
   test -f /var/lib/biconnect/api-co-id-pilot.stop && echo "STOP_FILE_PRESENT"
   ```
4. **Online Database Backup Taken:**
   Execute pre-deployment backup:
   ```bash
   sudo /opt/biconnect/current/deploy/scripts/backup_sqlite.sh /var/backups/biconnect/pre_m27_deploy
   ```

---

## 3. Deployment Procedure

### Step 1: Upload Release Candidate Archive to VPS
```powershell
scp backend/test-output/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d/* biconnectadmin@139.190.99.196:/tmp/
```

### Step 2: Extract & Verify Manifest in Releases Directory
```bash
sudo mkdir -p /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d
sudo tar -xzf /tmp/v2026.11.25-m27-20261125T022215Z-09cb94fc6d.tar.gz -C /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d
sudo chown -R root:biconnect /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d
sudo chmod -R 750 /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d

# Verify manifest integrity
sudo /opt/biconnect/venv/bin/python /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d/deploy/scripts/verify_release_manifest.py \
  /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d \
  v2026.11.25-m27-20261125T022215Z-09cb94fc6d
```

### Step 3: Run Database Migrations (Dry-Run / Up-to-Date Check)
```bash
cd /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d/backend
sudo -u biconnect /opt/biconnect/venv/bin/alembic -c alembic.ini current
# Should report 0014 (head)
```

### Step 4: Atomic Symlink Switch
```bash
sudo ln -sfn /opt/biconnect/current /opt/biconnect/previous
sudo ln -sfn /opt/biconnect/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d /opt/biconnect/current
```

### Step 5: Service Reload & Restart
```bash
sudo systemctl daemon-reload
sudo systemctl restart biconnect-backend
sudo systemctl restart biconnect-worker
sudo systemctl reload nginx
```

### Step 6: Post-Deployment Verification
```bash
# Check service health
curl -f http://127.0.0.1:8792/health
# Expected: {"status":"ok","timestamp":"...","version":"0.3.0"}

curl -f http://127.0.0.1:8792/ready
# Expected: {"status":"ready","database":"connected","environment":"production"}

# Verify systemd service status
systemctl is-active biconnect-backend
systemctl is-active biconnect-worker
```

---

## 4. Rollback Procedure (< 30 Seconds Execution)

In the event of an unpredicted runtime failure, performance degradation, or anomaly:

### Step 1: Execute Atomic Rollback Script
```bash
sudo /opt/biconnect/current/deploy/scripts/rollback.sh
```
*Or execute manual atomic switch:*
```bash
sudo ln -sfn $(readlink /opt/biconnect/previous) /opt/biconnect/current
sudo systemctl restart biconnect-backend
sudo systemctl restart biconnect-worker
sudo systemctl reload nginx
```

### Step 2: Confirm Rollback Success
```bash
# Verify symlink points to previous release (v2026.11.23-m21.1)
ls -l /opt/biconnect/current

# Check health
curl -f http://127.0.0.1:8792/health
```

### Step 3: Verify Safety Containment
```bash
sudo test -f /var/lib/biconnect/api-co-id-pilot.stop && echo "EMERGENCY_STOP: OK"
```

---

## 5. Post-Deployment Verification Checklist

- [ ] `/health` returns HTTP 200 `{"status":"ok"}`.
- [ ] `/ready` returns HTTP 200 `{"status":"ready"}`.
- [ ] Voucher inventory remains strictly 39 available, 1 quarantined.
- [ ] Nginx access and error logs show clean HTTP 200s for legitimate loopback traffic.
- [ ] No unhandled exceptions in `journalctl -u biconnect-backend -n 50`.
- [ ] No unhandled exceptions in `journalctl -u biconnect-worker -n 50`.
- [ ] Mayar webhook route responds appropriately to authorized token checks.
- [ ] Temporary files in `/tmp` cleaned up.
