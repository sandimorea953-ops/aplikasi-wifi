# BICONNECT M31.3 — FINAL STAGING DECISION REPORT

**Document Identifier:** `BICONNECT_M31_3_FINAL_STAGING_DECISION.md`  
**Milestone:** `M31.3 — Catalog Reconciliation, PostgreSQL Acceptance & Reproducible Staging Release (Phase 7)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Release Candidate Evaluated:** `v0.31.3-rc1` (`SHA-256: baa975a0fe714306ea5b294e3fdbfc791fe27b98be000098ce84e189dcb2caf2`)  
**Evaluation Date:** `2026-12-01` (`+07:00`)  
**FINAL ENGINEERING VERDICT:** **`M31_3_STAGING_CONDITIONAL`**

---

## 1. DECISION MATRIX BY DOMAIN

| Domain | Status | Evidence Summary |
| :--- | :---: | :--- |
| **WhatsApp Authorization & Trial Budget Repair** | **`VERIFIED`** | Keyed strictly to `config.trialId`, atomic `BEGIN IMMEDIATE` transaction, cross-`trial_id` seal, bounded timeout -> `UNKNOWN` + HTTP `504`, `6285121114667` banned as sender, `TRIAL-M30-4-001` & `TRIAL-M30-4-002` preserved read-only (`MockTransport`: **29/29 PASS**, `exit 0`). |
| **Checkout Contract, Secrets & E2E Security** | **`VERIFIED`** | Server-controlled pricing/quota/duration/devices (`extra="forbid"` -> `422`), payment mandatory before fulfillment, fail-closed non-dev secrets, clean secret scan, **1,379/1,379** executed backend tests (`exit 0`), **57/57** `public-web` Playwright (`exit 0`), **72/72** `admin-dashboard` Playwright (`exit 0`). |
| **Authoritative Catalog & Ruijie Mapping Safety** | **`REQUIRES_BUSINESS_APPROVAL`** *(prod gates **`VERIFIED`**)* | Legacy `PACKAGES` (8) vs `BOT_PACKAGES` (10) price/quota collisions (including `user_group_id=430317`, `430316`, `430305`) preserved without inventing prices; all conflicted/unverified legacy SKUs fail closed (`400`) on production checkout endpoints (`5/5 PASS`). |
| **Database Parity (SQLite WAL vs PostgreSQL)** | **`CONDITIONALLY_VERIFIED`** *(SQLite)* / **`POSTGRESQL_NOT_EXECUTED`** *(PG **`BLOCKED`**)* | SQLite WAL validated across **1,379** tests; PostgreSQL **not executed** (`223` tests skipped — no Docker/local Postgres/`psql` on host). PostgreSQL configurations are **`BLOCKED`**. |
| **Release Candidate Build & Exclusion Audit** | **`CONDITIONALLY_VERIFIED`** | `v0.31.3-rc1` built (`217/217` verified files, `0` leaks, prior `rc1`s untouched); Git working tree remains dirty pending operator commit authorization. |

---

## 2. SEPARATION OF SOFTWARE DEFECTS VS EXTERNAL / BUSINESS DEPENDENCIES

### Software Defects
- **Open Critical/High Software Defects in Safe-Staging SQLite Scope:** **0** *(fixed M31.1–M31.3 findings: trial budget idempotency bypass, client checkout price/fallback issues, non-dev fallback secrets, `orders.py` positional arg mismatch on internal calls, and production checkout exposure of conflicted legacy `user_group_id=430317`/`430316`/`430305` SKUs).*

### External, Infrastructure & Business Dependencies (Non-Software Blockers)
1. **Business Approval Needed (`REQUIRES_BUSINESS_APPROVAL`):** Reconcile legacy `public-web/catalog.json` (8 SKUs) vs `BOT_PACKAGES` (10 SKUs) commercial pricing (`30HARI_80GB`, `14HARI_50GB`, `8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB`), retire/remap `7HARI_25GB` (`user_group_id=430317` collision with `BOT_30HARI_100GB`), and approve multi-device web publishing (`BOT_2AKUN_150GB`, `BOT_3AKUN_200GB`).
2. **Infrastructure Environment (`POSTGRESQL_NOT_EXECUTED`):** Provision Docker Engine or local PostgreSQL and execute the `223` skipped `PostgreSQL*` test cases (`run_postgres_tests.py`) before approving any PostgreSQL deployment.
3. **Git Governance (`PENDING_OPERATOR_COMMIT_APPROVAL`):** Commit reviewed M31.1–M31.3 source snapshot to remove `workspace_dirty: true`.
4. **External Provider Commercial Gates (Unchanged Safe-Mode Locks):** Ruijie Open API vendor permission (`VENDOR_CODE_5`, ticket `CS261024-0020`), DOKU production activation (`DOKU=sandbox` currently), and Meta/WhatsApp production channel approval (`BAILEYS=MOCK`, `.private/api-co-id-pilot.stop` active).

---

## 3. EXACT SCOPE OF CONDITIONAL STAGING APPROVAL

- **APPROVED FOR:** Isolated **safe-staging (`BICONNECT_ENVIRONMENT=staging`) backed by SQLite WAL** with `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `DOKU=sandbox`, `RUIJIE=mock`, `BAILEYS=MOCK`, non-default staging secrets in `/etc/biconnect/biconnect.env`, using `v0.31.3-rc1`.
- **BLOCKED / NOT PERMITTED FOR:**
  1. Any PostgreSQL-backed staging or production environment (until `POSTGRESQL_NOT_EXECUTED` is cleared via isolated PG run).
  2. Live commercial sales (`STOP_SALE=false`), real QRIS payments, real Ruijie voucher creation/writes, or live WhatsApp dispatch (`Baileys` remains permanently locked in `MOCK` mode).
  3. Clean VCS release promotion without first committing the reviewed Git snapshot.
