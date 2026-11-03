# BiConnect — Backup & Disaster Recovery Runbook (v1.0.0-RC1)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Document Version:** 1.0.0-RC1  
**Target:** SRE, Database Administrators & Infrastructure Leads  
**Date:** 2026-11-02  

---

## 1. Objectives & Recovery Targets

| Metric | Target | Rationale |
|---|---|---|
| **Recovery Point Objective (RPO)** | **< 1 Hour** | Hot compressed database dumps + WAL archiving ensure maximum transaction loss is bounded under 60 minutes. |
| **Recovery Time Objective (RTO)** | **< 15 Minutes** | Automated container restore script restores PostgreSQL database and passes healthcheck in under 15 minutes. |
| **Integrity Assurance** | **100% Verified** | Every backup is paired with a cryptographic SHA256 digest file, validated before restoration. |
| **Data Retention** | **14 Days Rolling** | Automated script prunes backups older than 14 days to preserve local NVMe storage capacity. |

---

## 2. Backup Architecture & Automation

```
+-------------------------------------------------------------+
| PostgreSQL 17 Database Container (biconnect-postgres)       |
+------------------------------+------------------------------+
                               |
                               | pg_dump -F c -Z 6 (Hot Dump)
                               v
+-------------------------------------------------------------+
| Automated Backup Engine (deploy/scripts/backup.ps1 / .sh)   |
|  * Compresses SQL dump with gzip (Level 6)                  |
|  * Computes SHA256 cryptographic digest                     |
|  * Writes checksum to <filename>.sha256                     |
|  * Prunes dumps exceeding 14-day retention limit            |
+------------------------------+------------------------------+
                               |
                               v
+-------------------------------------------------------------+
| Persistent Backup Repository (deploy/backups/)              |
|  * biconnect_dump_biconnect_prod_20261102_020000.sql.gz     |
|  * biconnect_dump_biconnect_prod_20261102_020000.sql.gz.sha256
+-------------------------------------------------------------+
```

---

## 3. Step-by-Step Operational Runbook

### 3.1 Executing an On-Demand Backup

#### Windows (PowerShell):
```powershell
& deploy\scripts\backup.ps1 -RetentionDays 14
```

#### Linux (Bash):
```bash
bash deploy/scripts/backup.sh
```

**Output Verification:**
```
=== BiConnect Database Backup Initiated ===
Dumping database 'biconnect_prod'...
Backup created: deploy/backups/biconnect_dump_biconnect_prod_20261102_020000.sql.gz
Checksum: 7f8a9b... biconnect_dump_biconnect_prod_20261102_020000.sql.gz
=== Backup Completed Successfully ===
```

---

### 3.2 Executing a Disaster Recovery Restore

#### Windows (PowerShell):
```powershell
& deploy\scripts\restore.ps1 -BackupFile deploy\backups\biconnect_dump_biconnect_prod_20261102_020000.sql.gz
```

#### Linux (Bash):
```bash
bash deploy/scripts/restore.sh deploy/backups/biconnect_dump_biconnect_prod_20261102_020000.sql.gz
```

**Restoration Gate Checks:**
1. **SHA256 Integrity Verification:** Compares the actual file hash against the companion `.sha256` file. If hashes differ, execution halts immediately.
2. **Active Session Termination:** Automatically terminates lingering backend client connections to prevent database lock contention.
3. **Clean Schema Recreation:** Drops existing database safely and recreates it with clean ownership.
4. **pg_restore Execution:** Replays catalog, tables, indexes, constraints, and sequences.
5. **Post-Restore Table Audit:** Queries `information_schema.tables` to confirm all 14 tables and schema objects are intact.

---

## 4. Disaster Recovery Simulation Drill

Conduct quarterly DR simulations in an isolated staging environment:
1. Spin up an empty PostgreSQL container on staging server.
2. Transfer latest backup and `.sha256` file.
3. Run restore script.
4. Run application verification test:
   ```bash
   python backend/scripts/biconnect_verify.py
   ```
5. Confirm Alembic migration revision is `0014 (head)`.
6. Confirm all 8 packages and previous orders are fully readable.

