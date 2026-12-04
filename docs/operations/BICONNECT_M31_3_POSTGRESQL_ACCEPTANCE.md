# BICONNECT M31.3 — POSTGRESQL ISOLATED ACCEPTANCE REPORT

**Document Identifier:** `BICONNECT_M31_3_POSTGRESQL_ACCEPTANCE.md`  
**Milestone:** `M31.3 — Catalog Reconciliation, PostgreSQL Acceptance & Reproducible Staging Release (Phase 4)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Assessment Date:** `2026-12-01` (`+07:00`)  
**PostgreSQL Verification Verdict:** **`POSTGRESQL_NOT_EXECUTED`**  
**PostgreSQL-Backed Deployment Configurations:** **`BLOCKED`** *(until isolated PostgreSQL acceptance runs pass)*  
**SQLite WAL Mode Safe-Staging Configuration:** **`CONDITIONALLY_VERIFIED`** *(SQLite tests do NOT prove PostgreSQL compatibility)*

---

## 1. ENVIRONMENT AVAILABILITY ASSESSMENT

Read-only inspection of this workstation (`Windows`, both inside and outside the terminal sandbox) confirmed no PostgreSQL server or container engine is available to provision an ephemeral test database:

| Prerequisite | Check Executed | Observed Result | Classification |
| :--- | :--- | :--- | :---: |
| **Docker Engine** | `docker ps` (`BypassSandbox: true`) | `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.` | **`NOT_EXECUTED`** / Unavailable |
| **`psql` CLI** | `Get-Command psql -ErrorAction SilentlyContinue` | Not installed (no output) | Unavailable |
| **Windows PostgreSQL Service** | `Get-Service *postgres* -ErrorAction SilentlyContinue` | No matching local service | Unavailable |
| **TCP Loopback Port `5432`** | `Test-NetConnection 127.0.0.1 -Port 5432` | `TcpTestSucceeded: False` | Closed / No listener |
| **Existing Isolated PG Test Harness** | Inspection of `backend/tests/test_*.py` and `backend/scripts/run_postgres_tests.py` | Infrastructure exists and gates 223 companion tests on `BICONNECT_TEST_POSTGRES_URL` (`postgresql+psycopg://...`) restricted to localhost/loopback non-production DBs. | **`VERIFIED`** *(harness ready)* |

Production VPS and production databases were **never** accessed or referenced.

---

## 2. UNTESTED POSTGRESQL BEHAVIORS (`POSTGRESQL_NOT_EXECUTED` — 223 COMPANION TESTS)

Because no isolated PostgreSQL runtime was available, the following PostgreSQL-specific runtime behaviors remain **`POSTGRESQL_NOT_EXECUTED`** (skipped via `@unittest.skipUnless(os.getenv('BICONNECT_TEST_POSTGRES_URL'), ...)` in the 124-module backend run):

1. Alembic migrations (`0001`–`0014`) on PostgreSQL DDL & types (`verify_bot_migration.py`, `verify_voucher_inventory.py`, `verify_recovery_migration.py`).
2. PostgreSQL schema integrity & constraint enforcement across `PostgreSQLOrderTests`, `PostgreSQLPaymentTests`, `PostgreSQLDokuTests`, `PostgreSQLAdminTests`, `PostgreSQLBotTests`, `PostgreSQLFulfillmentWorkerTests`, `PostgreSQLInventoryReliabilityTests`, `PostgreSQLM7Tests`, `PostgreSQLM8Tests`, `PostgreSQLM10InteractiveTests`, `PostgreSQLCompletionRuntimeTests`.
3. `SERIALIZABLE` / row-level `SELECT ... FOR UPDATE` transaction isolation, concurrent idempotency collision handling (`IntegrityError` + `rollback()`), unique constraints (`orders (scope, idempotency_key)`), payment settlement, voucher fulfillment allocation, and outbox worker recovery on PostgreSQL.

> [!WARNING]
> **Explicit Boundary:** SQLite WAL test passes (`1,379/1,379` SQLite/non-PG tests in M31.3) verify application logic and SQLite WAL behavior only. They are **not** evidence of PostgreSQL compatibility. Any staging or production configuration using `postgresql+psycopg://` remains **`BLOCKED`** until executed cleanly against an isolated PostgreSQL instance.

---

## 3. REPRODUCIBLE OPERATOR POSTGRESQL ACCEPTANCE PROCEDURE

When running on a workstation or CI runner with Docker or local PostgreSQL installed:

```powershell
# 1. Start an isolated, ephemeral local PostgreSQL 16 container (disposable, loopback only)
docker run --rm -d `
  --name biconnect-m31-3-pg `
  -e POSTGRES_USER=biconnect_test `
  -e POSTGRES_PASSWORD=biconnect_test_ephemeral_pw `
  -e POSTGRES_DB=biconnect_test `
  -p 127.0.0.1:5432:5432 `
  postgres:16-alpine

# 2. Point isolated test env strictly to loopback test DB (never production)
$env:BICONNECT_ENVIRONMENT = "development"
$env:BICONNECT_TEST_POSTGRES_URL = "postgresql+psycopg://biconnect_test:biconnect_test_ephemeral_pw@127.0.0.1:5432/biconnect_test"
$env:BICONNECT_DATABASE_URL = $env:BICONNECT_TEST_POSTGRES_URL

# 3. Execute PostgreSQL acceptance & migration scripts
& "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" backend/scripts/run_postgres_tests.py
& "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" backend/scripts/run_all_backend_tests.py

# 4. Tear down ephemeral database
docker rm -f biconnect-m31-3-pg
```
