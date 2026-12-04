# BICONNECT — CONSOLIDATED TEST, E2E, DRY-RUN & BENCHMARK EVIDENCE

**Audit Timing:** All verification runs listed below were executed cleanly **after** the final application code edit (`backend/app/api/orders.py` signature compatibility fix & production hardening).

---

## 1. Backend Full Regression Suite (`scratch/run_all_audited_tests.py`)

Command executed (`BypassSandbox: true` required on Windows for `FastAPI TestClient` loopback socketpair allocation):
```powershell
backend\.venv\Scripts\python.exe scratch/run_all_audited_tests.py
```

| Metric | Verified Result | Notes |
| :--- | :---: | :--- |
| **Test Modules Discovered** | `85` | `85 / 85` modules reported `[PASS]` |
| **EVALUATED** | `1025` | Total unittest cases discovered |
| **EXECUTED** | `805` | SQLite & isolated unit/integration tests actually run |
| **PASSED** | `805` | `100%` pass rate across executed cases |
| **FAILED** | `0` | Zero assertion failures |
| **ERRORED** | `0` | Zero exceptions/loader errors |
| **SKIPPED** | `220` | Verified 100% PostgreSQL dialect tests skipped locally (`211` `PostgreSQL test URL not configured`, `6` `Isolated PostgreSQL not configured`, `2` `PostgreSQL not configured`, `1` `PostgreSQL test database not configured`) |
| **Exit Code** | `0` | Clean termination |

Focused pre-suite check on restored modules (`test_bot`, `test_customer_purchase`, `test_customer_purchase_legacy`, `test_orders`, `test_production_hardening_e2e`) likewise ran cleanly (`Ran 101 tests in 20.065s — OK (skipped=46)`, exit code `0`).

---

## 2. Deterministic End-to-End Acceptance Suite (`backend/scripts/run_e2e_acceptance_scenarios.py`)

Executed with `exit code 0` — **12 / 12 Scenarios PASSED**:
- `SCENARIO_A`: PASS — Mock sandbox purchase & outbox fulfillment
- `SCENARIO_B`: PASS — Payment success on 0 stock sets `PAID_AWAITING_STOCK` without fabricating vouchers
- `SCENARIO_C`: PASS — Duplicate DOKU webhook idempotent return without double issue
- `SCENARIO_D`: PASS — Concurrent reservation mutex grants 1 winner, rejects 1 cleanly
- `SCENARIO_E`: PASS — Used/duplicate vouchers rejected at import validator and store layers
- `SCENARIO_F`: PASS — Customer data isolated by phone number
- `SCENARIO_G`: PASS — Non-admin caller rejected; whitelisted admin authorized
- `SCENARIO_H`: PASS — Ruijie auth failure fail-closed (`FAILED_VENDOR_CODE_5`, `VENDOR_CODE_5_CAUSE_UNVERIFIED`)
- `SCENARIO_I`: PASS — Refund state machine enforces verified settlement evidence & idempotency
- `SCENARIO_J`: PASS — Durable outbox persistence survives restart
- `SCENARIO_K`: PASS — Multi-device packages tagged `PROFILE_NOT_AVAILABLE` (`0` live sellable stock)
- `SCENARIO_L`: PASS — All 8 canonical packages match price, duration, quota, and device specs

---

## 3. Ubuntu 24.04 Single-VPS Deployment Dry-Run (`deploy/scripts/dry_run_ubuntu_vps.py`)

Executed with `exit code 0` — **14 / 14 CHECKS PASSED**:
1. All 8 Linux `.sh` scripts use pure LF line endings
2. Native `bash -n` syntax validation passes on all 8 `.sh` scripts
3. `biconnect-backend.service` enforces `127.0.0.1:8792`, `--proxy-headers`, `ProtectSystem=strict`, `MemoryMax=512M`
4. `biconnect-worker.service` & `biconnect-local-agent.service` units validated
5. `deploy/vps.env.example` contains all mandatory hardened variables
6. `Settings.validate_production_readiness()` returns `[]` on hardened config
7. `backend/requirements.txt` strictly pins 9 packages (`==`) & `pip check` reports `No broken requirements found.`
8. Isolated production-style SQLite DB initializes in WAL mode (`journal_mode=wal`, `tables=14`)
9. FastAPI liveness & readiness endpoints return `/health -> {"status": "ok"}` & `/ready -> {"status": "ready", "checks": {"vault_sqlite": "ok", "production_config": "ok", "ai_controller_mode": "DRY_RUN"}}`
10. Backup & isolated restore check passes SHA-256 and `PRAGMA integrity_check == ok`
11. Outbox & Reminder worker startup tick executes cleanly (`outbox_scanned=0, reminders_scanned=0`)
12. `cloudflared` (`api.biconnect.id->8792`, `admin.biconnect.id->8793`) & Nginx admin proxy align
13. Frontend static bundles (`admin-dashboard/dist/index.html`, `public-web/dist/index.html`) present
14. `rollback.sh` syntax & logic verified for atomic `previous` symlink reversion

---

## 4. Representative Workload Performance Benchmark (`backend/scripts/benchmark_workload.py`)

Executed against isolated WAL SQLite database targeting Biznet Gio NEO Lite (`2 vCPU / 4 GB RAM`), exit code `0`:
- **Wall Time:** `4.93s` (`cpu_seconds=13.22s`)
- **Memory Usage (RSS):** `103.9 MB` baseline -> `109.8 MB` peak/post-load (`+5.9 MB` delta)
- **WhatsApp Native Webhooks (80 requests):** `0` errors, `201.0 rps`, `p50=33.6 ms`, `p95=76.08 ms`
- **DOKU Callbacks + Atomic Stock Allocations (40 requests):** `0` errors, `42.7 rps`, `p50=30.5 ms`, `p95=717.69 ms`, `sqlite_lock_errors=0`
- **Admin Dashboard Auth Reads (40 requests, PBKDF2 600k):** `0` errors, `13.1 rps`, `p50=294.8 ms`, `p95=352.56 ms`
- **AI Telemetry HMAC Ingest (40 requests):** `0` errors, `307.3 rps`, `p50=13.05 ms`, `p95=16.27 ms`
- **Outbox Drain & Restart Recovery:** `40/40` outbox notifications drained in `227.28 ms`; `40/40` issued vouchers verified on fresh store instance.

---

## 5. Frontend Builds & Unit Verification

| App | Unit Tests | Typecheck / Catalog | Lint | Production Build | Bundle Secret Scan |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`admin-dashboard`** | `node --experimental-strip-types --test`: **31 / 31 PASS** | `tsc --noEmit`: PASS | `eslint`: 0 errors | `vite build`: **PASS** (`4.97s`) | `check:bundle`: 4 artifacts clean |
| **`public-web`** | `node --experimental-strip-types --test`: **4 / 4 PASS** | `tsc --noEmit` + `check:catalog` (8/8 match): PASS | `eslint`: 0 errors | `vite build` + SSR (`7 pages + 404`): **PASS** | `check:bundle`: 15 artifacts clean |
| **`whatsapp-bot`** | `node --experimental-strip-types --test`: **7 / 7 PASS** | `tsc --noEmit`: PASS | `eslint`: 0 errors | `vite build`: **PASS** (`3.24s`) | `check:bundle`: 4 artifacts clean |

---

## 6. Primary Customer Vault Baseline Immutability Proof

Verified read-only on `C:\Users\CYBORG\BiConnect\.private\customer_vault.sqlite` after test and benchmark execution:
- **Size:** `106,496` bytes
- **SHA-256:** `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`
- **PRAGMA integrity_check:** `ok`
- **Tables (`9`):** `customer_orders`, `customer_vouchers`, `device_unbind_requests`, `notification_preferences`, `reminders_sent_ledger`, `voucher_attempt_logs`, `sqlite_sequence`, `voucher_concurrency_locks`, `customer_sessions`
