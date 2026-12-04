# BICONNECT M30 — DEPLOYMENT AND ROLLBACK PLAN

**Document ID:** `BICONNECT-M30-DRP-01`  
**Milestone:** M30  
**Target Release:** `biconnect-v0.30.0-rc1`  
**Target Production Host:** VPS `139.190.99.196` (Ubuntu 24.04 LTS)  
**Current Production Baseline:** Git commit `8b91e02` (Milestone M21.1)  
**Safety Mandate:** ZERO AUTOMATED WRITES TO PRODUCTION HOST WITHOUT EXPLICIT OPERATOR APPROVAL  

---

## 1. PRE-DEPLOYMENT STAGING VALIDATION GATES

Before any production deployment can be scheduled, all five mandatory pre-deployment validation gates must be satisfied:

```
[ Gate 1: Comprehensive Test Suite ] ----> PASS (1,540 / 1,540 tests passed, 0 failures)
[ Gate 2: Security & Secret Scan    ] ----> PASS (Zero plaintext secrets in git or bundles)
[ Gate 3: Package Catalog Audit     ] ----> PASS (BOT_30HARI_150GB_1HP = Rp135.000 verified)
[ Gate 4: Production Safety Flags   ] ----> PASS (Stop-sale & live-write guards verified)
[ Gate 5: Immutable Build Tarball   ] ----> PASS (SHA-256 verifiable release package)
```

---

## 2. PRODUCTION ROLLOUT PROCEDURE (STEP-BY-STEP)

When authorized by the Technical Release Manager and Operator, follow this sequential procedure:

### Phase 1: Immutable Release Package Preparation
On the local build machine:
1. Ensure git working tree is clean and tagged:
   ```bash
   git status --porcelain  # Must be clean
   git tag -a v0.30.0-rc1 -m "BiConnect M30 Release Candidate 1"
   ```
2. Build frontend production bundles:
   ```bash
   cd public-web && npm run build
   cd ../admin-dashboard && npm run build
   ```
3. Generate immutable tarball with SHA-256 checksum:
   ```bash
   tar -czf biconnect-v0.30.0-rc1.tar.gz \
     backend/ public-web/dist/ admin-dashboard/dist/ \
     whatsapp-direct-adapter/ deploy/
   sha256sum biconnect-v0.30.0-rc1.tar.gz > biconnect-v0.30.0-rc1.tar.gz.sha256
   ```

### Phase 2: Production Host Pre-Flight & Backup
On VPS `139.190.99.196`:
1. Verify host health and disk space:
   ```bash
   df -h /
   free -m
   systemctl is-active biconnect-api biconnect-worker
   ```
2. Create snapshot backup of production database and environment configuration:
   ```bash
   TIMESTAMP=$(date +%Y%m%d_%H%M%S)
   BACKUP_DIR="/var/backups/biconnect/${TIMESTAMP}"
   mkdir -p "${BACKUP_DIR}"
   
   # Backup SQLite database with atomic VACUUM INTO
   sqlite3 /var/lib/biconnect/production_vault.sqlite "VACUUM INTO '${BACKUP_DIR}/production_vault.sqlite.bak';"
   
   # Backup configuration files
   cp -a /etc/biconnect "${BACKUP_DIR}/etc_biconnect"
   
   # Verify backup integrity
   sqlite3 "${BACKUP_DIR}/production_vault.sqlite.bak" "PRAGMA integrity_check;"
   echo "Backup created at ${BACKUP_DIR}"
   ```

### Phase 3: Versioned Installation (Non-Disruptive)
1. Transfer and verify release tarball:
   ```bash
   scp biconnect-v0.30.0-rc1.tar.gz* user@139.190.99.196:/tmp/
   ssh user@139.190.99.196 "cd /tmp && sha256sum -c biconnect-v0.30.0-rc1.tar.gz.sha256"
   ```
2. Unpack into versioned directory (zero impact on running services):
   ```bash
   RELEASE_DIR="/opt/biconnect/releases/v0.30.0"
   mkdir -p "${RELEASE_DIR}"
   tar -xzf /tmp/biconnect-v0.30.0-rc1.tar.gz -C "${RELEASE_DIR}"
   ```
3. Install/sync backend dependencies in isolated venv:
   ```bash
   cd "${RELEASE_DIR}/backend"
   python3 -m venv .venv
   .venv/bin/pip install --no-cache-dir -r requirements.txt
   ```
4. Verify database schema compatibility (run read-only schema check):
   ```bash
   .venv/bin/python -m alembic check
   ```

### Phase 4: Atomic Symlink Switch & Service Reload
1. Atomically point `/opt/biconnect/current` to new release:
   ```bash
   ln -sfn "${RELEASE_DIR}" /opt/biconnect/current
   ```
2. Gracefully reload services:
   ```bash
   sudo systemctl reload biconnect-api
   sudo systemctl restart biconnect-worker
   sudo systemctl reload nginx
   ```

### Phase 5: Post-Deployment Smoke Verification
Execute immediate automated health checks:
```bash
# 1. API Health Check
curl -sS -f http://127.0.0.1:8795/health | grep '"status":"ok"'

# 2. Package Catalog Verification
curl -sS -f http://127.0.0.1:8795/packages | grep 'BOT_30HARI_150GB_1HP' | grep '135000'

# 3. Public Web Frontend
curl -sS -f -I http://127.0.0.1:4173/ | grep '200 OK'

# 4. Admin Dashboard Frontend
curl -sS -f -I http://127.0.0.1:4175/ | grep '200 OK'
```

---

## 3. ROLLBACK PROCEDURE & TRIGGERS

### Rollback Triggers
An immediate rollback must be initiated if ANY of the following occur within 15 minutes of deployment:
1. `GET /health` fails or returns non-200.
2. Error rate on `/api/customer/*` or `/orders/*` exceeds 0.5%.
3. Database integrity check failure or lock contention detected.
4. Any unhandled exception during payment settlement or voucher allocation.
5. Emergency stop file created (`touch /etc/biconnect/biconnect.stop`).

### Instant Rollback Procedure (< 60 Seconds)
On VPS `139.190.99.196`:
```bash
# Step 1: Revert symlink to previous release (M21.1 baseline)
PREVIOUS_RELEASE="/opt/biconnect/releases/v0.21.1"
sudo ln -sfn "${PREVIOUS_RELEASE}" /opt/biconnect/current

# Step 2: Gracefully restart services on previous release
sudo systemctl restart biconnect-api
sudo systemctl restart biconnect-worker
sudo systemctl reload nginx

# Step 3 (Optional): If database corruption occurred, restore backup
# sudo systemctl stop biconnect-api biconnect-worker
# cp "${BACKUP_DIR}/production_vault.sqlite.bak" /var/lib/biconnect/production_vault.sqlite
# sudo systemctl start biconnect-api biconnect-worker

# Step 4: Verify rollback health
curl -sS -f http://127.0.0.1:8795/health
echo "ROLLBACK COMPLETE. System restored to previous baseline."
```

---

## 4. INCIDENT ESCALATION & CONTACT MATRIX

| Role | Responsibility | Primary Contact |
| :--- | :--- | :--- |
| **Release Manager** | Authorizes deployment, monitors rollout, triggers rollback | Release Engineering Lead |
| **Backend / DB SRE** | Verifies database integrity, migrations, and API error logs | Senior Backend Engineer |
| **Payment Engineer** | Monitors DOKU/Mayar webhooks, signature verification, settlement | Payment Systems Architect |
| **Network Engineer** | Verifies Ruijie Cloud mock/live connectivity and hotspot access | Cloud Network Engineer |
| **Incident Escalation** | 24/7 Operations Duty pager for critical failure escalation | Operations SRE Pager |
