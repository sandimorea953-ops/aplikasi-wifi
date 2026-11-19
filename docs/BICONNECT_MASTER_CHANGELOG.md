# BiConnect — Master Changelog

All notable changes across all milestones and workstreams are documented here.

## [v2026.11.19-m15.5-20261119T040306Z-f8fb279e88] — 2026-11-19
### Status: BICONNECT_FINAL_PRODUCTION_MOCK_DEPLOYED — LIVE_ACTIVATION_PENDING
### Engineering Acceptance: BICONNECT_ENGINEERING_ACCEPTED

### M15.5 Gap Closure, Regression & Safe Production Deployment
- **CustomerSessionRouter Bug Fix:** Resolved order cancellation issue where completed/fulfilled orders were erroneously marked `CANCELLED` when customer sent "menu" or abandoned subsequent flows. Fixed `_cancel_current_order_in_store` to inspect authoritative SQLite status before cancelling; protected `PAID` and `FULFILLED` orders. Added permanent regression tests (`test_repurchase_flow.py`).
- **Permanent Complete Business E2E Acceptance Suite:** Added `backend/tests/test_complete_business_e2e_acceptance.py` executing the complete 13-stage journey (Greeting -> Menu -> Catalog -> Detail -> Order Creation -> Sandbox Payment -> Payment Confirmation -> Durable Voucher Issuance -> Mock Issuance -> Ownership Binding -> Outbox Delivery -> History -> Quota -> 1-Click Repurchase) with zero errors and duplicate callback idempotency.
- **Dual-Database Automated VPS Backup:** Updated `deploy/scripts/backup_sqlite.sh` to back up both `customer_vault.sqlite` and `api-co-id-pilot.sqlite` online using transactional snapshot API, gzip, SHA-256 manifest, and 14-day retention. Installed daily 02:00 UTC cron `/etc/cron.d/biconnect-backup`.
- **DOKU Sandbox Verification:** Executed real preflight and sandbox order creation (`ORD-SBX-4A7DC4C8`, Invoice `INV-ORD-SBX-4A7DC4C8`, Rp6.000 for 8JAM_2GB), verified valid checkout URL generation and HMAC-SHA256 signature calculation with 0 data leakage into production.
- **Ruijie Fail-Closed Audit:** Probed official token endpoint; verified fail-closed handling of vendor `Code 5: You do not have permission to perform this operation`. Local encrypted inventory (`real_voucher_inventory`) used safely without fabricating numbers.
- **Admin Dashboard Acceptance:** 35/35 unit tests PASS, 72 Playwright browser tests across Edge Desktop/Mobile/Tablet PASS, TypeScript clean, Vite production bundle clean in 2.92s.
- **Reconciled Test Counts:** 1,240 automated test cases PASS (901 backend, 232 Linux transactions, 35 frontend unit, 72 browser tests), 222 backend SKIP (unconfigured PostgreSQL URL). Zero failures, zero errors.
- **Performance Benchmarks:** Measured production latency (`/health` 2.46 ms, `/ready` 2.66 ms, `/packages` 2.59 ms, Admin SPA 0.81 ms, Webhook ACK 22.80 ms, DB Insert 3.22 ms, DB Select 1.77 ms, Worker Throughput 151.1 msg/sec).
- **Official Release Built & Deployed:** Built `v2026.11.19-m15.5-20261119T040306Z-f8fb279e88` (165 files, SHA-256 `c57f5486f26d475161cbd0d1d8e1c00f8afac7ce564234033fb678bf0969e696`), verified manifest with 0 mismatches, deployed atomically to VPS `/opt/biconnect/current`, verified post-deploy healthcheck, SQLite integrity, and worker heartbeat.

---

## [v2026.11.15-m15.4-20261115T111935Z-1c0e8090b3] — 2026-11-15
### Status: BICONNECT_PRODUCTION_MOCK_DEPLOYED — LIVE_ACTIVATION_PENDING

### Master Autonomous Completion
- **Release Artifact Built & Verified:** `v2026.11.15-m15.4-20261115T111935Z-1c0e8090b3.tar.gz` (SHA-256: `a7d8292b9805fddbddc85926fbda2adaebdf2446a82d03453657a9867cc1545a`).
- **Release Manifest:** 165 runtime files verified against `MANIFEST.json`. Zero private keys or JWT tokens.
- **Production VPS Deployment:** Deployed atomically via `deploy_release.sh` to `/opt/biconnect/releases/v2026.11.15-m15.4-20261115T111935Z-1c0e8090b3`.
- **Pre-Deploy VPS Backup:** `/var/backups/biconnect/customer_vault_20261115_112111.sqlite.gz` (SHA-256: `bfaf4f93c1260c6d5f309f4565cf65bcab6a6ffb8f6fc355e0f565f3baf51856`).
- **Service Verification on Live VPS:**
  - `biconnect-backend.service`: ACTIVE (`/health` HTTP 200, `/ready` HTTP 200).
  - `biconnect-worker.service`: ACTIVE (`worker_heartbeats`: status `OK`, wa_mode `MOCK`, consecutive errors `0`).
  - `nginx.service`: ACTIVE (Port 8794 API, Port 8793 Admin SPA).
  - `cloudflared.service`: ACTIVE (Encrypted tunnel to Cloudflare Edge).
  - SQLite Customer Vault: `PRAGMA integrity_check: ok`.
  - Emergency Stop: `/var/lib/biconnect/api-co-id-pilot.stop` verified active.

### Comprehensive Testing Completed
- **Master Backend Suite:** 1,123 tests ran! 901 PASS, 0 FAIL, 0 ERROR, 222 SKIP.
- **Linux Deployment Transactions:** 232 PASS, 0 FAIL, 0 SKIP.
- **Frontend Admin Dashboard:** 35 PASS, TypeScript 0 errors, Vite production build clean in 8.66s, 0 bundle secrets.
- **Disaster Recovery Drill:** Online SQLite snapshot restored in temporary sandbox on VPS; 16 tables verified with `PRAGMA integrity_check: ok`.

### Master Documentation Suite Completed (Section 26)
- Authored canonical `docs/BICONNECT_ARCHITECTURE.md`.
- Authored canonical `docs/BICONNECT_DATABASE_SCHEMA.md`.
- Authored canonical `docs/BICONNECT_API_REFERENCE.md`.
- Authored canonical `docs/BICONNECT_CUSTOMER_USER_GUIDE.md`.
- Authored canonical `docs/BICONNECT_ADMIN_USER_GUIDE.md`.
- Authored canonical `docs/BICONNECT_RUIJIE_INTEGRATION.md`.
- Authored canonical `docs/BICONNECT_SMART_FUP.md`.
- Authored canonical `docs/BICONNECT_PAYMENT_INTEGRATION.md`.
- Updated comprehensive `docs/BICONNECT_TEST_REPORT.md`.
- Authored canonical `docs/BICONNECT_PRODUCTION_ACTIVATION_PLAYBOOK.md`.
- Authored canonical `docs/FINAL_BICONNECT_HANDOVER.md`.
- Updated `docs/BICONNECT_MASTER_PROGRESS.json`.

---

## [v2026.11.15-m15.3-20261115T045718Z-44d7aa77af] — 2026-11-15

### Workstream 2 — Full Ruijie Cloud Integration (COMPLETE)
- **Implemented:** Canonical 11-state domain model in `app/domain/voucher_lifecycle.py`: `AVAILABLE`, `RESERVED`, `ISSUING`, `ISSUED`, `ACTIVE`, `FUP_ACTIVE`, `EXHAUSTED`, `EXPIRED`, `REVOKED`, `FAILED`, `UNKNOWN`.
- **Implemented:** Legal state transition graph (`VALID_TRANSITIONS`) and transition validation (`validate_transition()`).
- **Implemented:** Provider telemetry normalization into canonical lifecycle state (`map_provider_status_to_lifecycle()`).
- **Verified:** Idempotent voucher fulfillment, 6-character secure hotspot password generation (`[a-z0-9]`), depleted stock guard (`PAID_AWAITING_STOCK`), and masked MAC device inspection.
- **Tested:** 85 Ruijie & inventory unit tests passing cleanly.

### Workstream 3 — Smart FUP Integration (COMPLETE)
- **Implemented:** Normalized FUP status engine in `app/services/smart_fup.py`: `NORMAL`, `FUP_ACTIVE`, `QUOTA_EXHAUSTED`, `EXPIRED`, `UNKNOWN`.
- **Enforced:** Non-fabrication guarantee: finite additional/bonus quota is never labeled as 'Unlimited'.
- **Implemented:** Automated reminder eligibility evaluator (`evaluate_reminder_events()`) for `QUOTA_LOW_WARNING`, `EXPIRY_APPROACHING_WARNING`, `FUP_ACTIVATED`, `QUOTA_EXHAUSTED`, and `VOUCHER_EXPIRED`.
- **Tested:** 12 unit tests passing in `test_voucher_lifecycle_and_smart_fup.py`.

### Workstream 1 — M15.3 Release Reconciliation & VPS Deployment (COMPLETE)
- **Verified:** Resolved PowerShell inline quote parsing error during `verify_release_manifest.py` execution; manifest verified across all 163 release files.
- **Verified:** All 9 runtime dependencies matched exact pinned requirements.
- **Verified:** Secret scan confirmed zero private keys or JWT tokens in the release archive.
- **Deployed:** Online SQLite backup executed on VPS (`customer_vault_*.sqlite.gz` and `biconnect.env.pre-m15.3-deploy.bak`).
- **Deployed:** Artifact `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af` deployed cleanly via `deploy_release.sh`.
- **Verified:** Active release `/opt/biconnect/current` -> `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af`. Previous release link `/opt/biconnect/previous` -> `v2026.11.14-m15.2-20261114T120335Z-13851b8d53`.
- **Verified:** All services healthy (`biconnect-backend`, `biconnect-worker`, `cloudflared`, `nginx` active; `/health` 200, `/ready` 200).
- **Verified:** Worker heartbeat active in `MOCK` mode with 0 errors.
- **Verified:** Safety boundaries preserved (`STOP_SALE=true`, `API_CO_ID_MODE=MOCK`, `RUIJIE_MODE=mock`, `DOKU_MODE=sandbox`, emergency stop active).

### Workstream 14 — External Blocker Management
- **Identified:** Meta WhatsApp Business Account locked (`Error 131031: Akun WhatsApp Business Anda dikunci karena melanggar kebijakan`).
- **Action:** Documented in `docs/BICONNECT_BLOCKER_REGISTER.md`. Production placed in safe `MOCK` mode with emergency stop active.
