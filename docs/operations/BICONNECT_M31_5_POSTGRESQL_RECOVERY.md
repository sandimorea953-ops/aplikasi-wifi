# BICONNECT M31.5 — POSTGRESQL ENVIRONMENT RECOVERY & ISOLATED TEST RUNBOOK

**Document Identifier:** `BICONNECT_M31_5_POSTGRESQL_RECOVERY.md`  
**Milestone:** `M31.5 — Business Sign-Off Preparation, PostgreSQL Recovery & Release Provenance (Phase 2)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Verification Date:** `2026-12-01` (`+07:00`)  
**PostgreSQL Test Status:** **`POSTGRESQL_NOT_EXECUTED`** (`223` companion tests skipped; `Blocked by external dependencies / operator privilege approval`)

---

## 1. Root-Cause Findings (Read-Only Host Audit)

Every feasible avenue on `C:\Users\CYBORG\BiConnect` was inspected without changing admin privileges, Windows services, WSL packages, firewall rules, or installing software:

| Check Target | Exact Diagnostic Run | Observed Output | Implication |
|---|---|---|---|
| **User Security Context** | `whoami /groups`; `net localgroup docker-users` | Current shell runs at `Mandatory Label\Medium Mandatory Level`; `BUILTIN\Administrators` is `Group used for deny only` (standard UAC split-token); user `CYBORG` **is already a member of `MSI\docker-users`**. | User is authorized for Docker Desktop API access once the service/daemon runs, but cannot start a `LocalSystem` SCM service without Administrator UAC. |
| **Docker Desktop Binary & Service** | `Test-Path "C:\Program Files\Docker\Docker\Docker Desktop.exe"`; `sc.exe qc com.docker.service`; `sc.exe query com.docker.service`; `Get-Process "*docker*"` | `Docker Desktop.exe` = `True`; `com.docker.service` `START_TYPE = 3 DEMAND_START` (`BINARY_PATH_NAME = "C:\Program Files\Docker\Docker\com.docker.service"`); `STATE = 1 STOPPED`; `0` Docker processes running; `%APPDATA%\Docker\settings-store.json` present (`11/3/2026`). | Docker Desktop is installed and previously configured, simply stopped cleanly since November. |
| **WSL2 Distros & Ubuntu PG State** | `wsl -l -v`; `wsl -d Ubuntu -- bash -c "id; ls -la /usr/lib/postgresql; which psql pg_ctl postgres; ls -la /var/cache/apt/archives/*postgre*; cat /etc/os-release"` | `Ubuntu` (`WSL2`, Ubuntu `26.04.1 LTS`, user `cyborg` with `sudo`), `docker-desktop` (`WSL2`), both `Stopped`; **`NO_PG_DIR`**, **`NO_WSL_BINS`**, **`NO_APT_CACHE`**. | Installing `postgresql` inside Ubuntu requires `sudo` + online `apt-get` install (disallowed without operator approval). |
| **Native Windows PG & Drivers** | `Test-Path "C:\Program Files\PostgreSQL"`; `Get-ChildItem C:\Users\CYBORG -Filter "*postgre*"`; `import psycopg` | Native PostgreSQL absent (`False`), port `127.0.0.1:5432` closed, no user-space portable PG binary installed; `psycopg 3.3.6` is already installed in `backend/.venv`. | Only the PostgreSQL server daemon is missing; Python `psycopg 3.3.6` + Alembic test runners are ready. |
| **Historical PG Evidence** | `backend/m7-final-postgres.log`, `backend/scripts/run_postgres_tests.py` | Earlier `2026-10-28` logs prove the repo's PG suite previously passed locally; [run_postgres_tests.py](file:///C:/Users/CYBORG/BiConnect/backend/scripts/run_postgres_tests.py) requires non-production `BICONNECT_TEST_POSTGRES_URL` with `postgresql+psycopg` driver. | Historical logs do **not** validate M31.2–M31.5 changes; fresh PG execution is mandatory after recovery. |

---

## 2. Recovery Options Evaluated in Order (Safe, Isolated, Non-Production)

Per policy, autonomous privilege escalation or software installation was **stopped** here, and exact minimal operator commands are prepared below:

### Option 1 (Recommended Fastest) — Start Existing Docker Desktop Engine + Disposable Container
- **Why First:** Zero new software installation (`Docker Desktop.exe` and `MSI\docker-users` membership already exist), completely ephemeral (`--rm` + loopback `127.0.0.1:5432` only).
- **Operator Prerequisite (Requires UAC / Desktop Action):** Launch **Docker Desktop** from the Windows Start Menu (or approve UAC / run `Start-Service com.docker.service` in an elevated Administrator PowerShell) and wait until `docker info` succeeds.

```powershell
# Run in normal PowerShell after starting Docker Desktop (wait ~15s until engine is ready):
docker run --rm -d --name biconnect-pg-m315 `
  -e POSTGRES_USER=biconnect_test -e POSTGRES_PASSWORD=ephemeral_m315_pw -e POSTGRES_DB=biconnect_test `
  -p 127.0.0.1:5432:5432 postgres:16-alpine

# Wait until healthy, then run isolated PostgreSQL test suite (NEVER sets production mode):
$env:BICONNECT_ENVIRONMENT = "test"
$env:BICONNECT_TEST_POSTGRES_URL = "postgresql+psycopg://biconnect_test:ephemeral_m315_pw@127.0.0.1:5432/biconnect_test"
$env:BICONNECT_DATABASE_URL = $env:BICONNECT_TEST_POSTGRES_URL

& "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" backend/scripts/run_postgres_tests.py
& "C:\Program Files\Blender Foundation\Blender 4.5\4.5\python\bin\python.exe" backend/scripts/run_all_backend_tests.py

# Clean teardown:
docker rm -f biconnect-pg-m315
```

### Option 2 — Isolated PostgreSQL Inside Existing WSL Ubuntu `26.04.1 LTS`
- **Permission/Approval Needed:** Requires operator approval & password inside WSL Ubuntu to install `postgresql` (`sudo apt-get`). Binds loopback only (`127.0.0.1:5432`).

```bash
wsl -d Ubuntu -- bash -lc '
  sudo apt-get update && sudo apt-get install -y postgresql postgresql-contrib &&
  sudo service postgresql start &&
  sudo -u postgres psql -c "CREATE USER biconnect_test WITH PASSWORD '\''ephemeral_m315_pw'\'';" &&
  sudo -u postgres psql -c "CREATE DATABASE biconnect_test OWNER biconnect_test;"
'
```
Then run the exact `run_postgres_tests.py` + `run_all_backend_tests.py` commands from Option 1, and clean up `biconnect_test` DB afterwards.

### Option 3 — Portable User-Space Windows PostgreSQL ZIP (Zero Admin UAC / Zero Windows Service)
- **Permission/Approval Needed:** Requires operator approval to download the official EnterpriseDB/PostgreSQL Windows `.zip` binaries to user-space (no Windows installer, no UAC, no SCM service registration, initialized inside `scratch/pgdata` on loopback `127.0.0.1:5432`):

```powershell
# Example after extracting official PostgreSQL binaries ZIP to C:\Users\CYBORG\pg16-portable:
C:\Users\CYBORG\pg16-portable\pgsql\bin\initdb.exe -D C:\Users\CYBORG\BiConnect\scratch\pgdata -U biconnect_test -A trust -E UTF8
C:\Users\CYBORG\pg16-portable\pgsql\bin\pg_ctl.exe -D C:\Users\CYBORG\BiConnect\scratch\pgdata -l C:\Users\CYBORG\BiConnect\scratch\pg.log -o "-h 127.0.0.1 -p 5432" start
C:\Users\CYBORG\pg16-portable\pgsql\bin\createdb.exe -h 127.0.0.1 -p 5432 -U biconnect_test biconnect_test
# Run run_postgres_tests.py with trust/password URL -> stop with pg_ctl stop and delete scratch/pgdata
```

### Option 4 — Approved Existing Shared Dev Infrastructure
- **Status:** Unavailable (`psql` missing, port `5432` closed, no approved local/remote dev PostgreSQL endpoint exists in workspace config; production VPS PostgreSQL is strictly prohibited).

---

## 3. Exact Gap Statement Preserved for M31.5

Until Option 1, 2, or 3 is approved and executed:
- **`POSTGRESQL_STATUS = POSTGRESQL_NOT_EXECUTED`**
- **`223` PostgreSQL companion tests remain `SKIP`** across Alembic DDL migrations (`0001`–`0014`), PostgreSQL concurrency/row locking (`SELECT ... FOR UPDATE`), `IntegrityError` rollback semantics, and outbox locking.
- **SQLite WAL passes (`1,382 PASS` + new `test_m31_5_catalog_acceptance.py`) never replace PostgreSQL acceptance.**
