# BICONNECT M31.6 — APPROVED COMMERCIAL BUSINESS DECISIONS REGISTER

**Document Identifier:** `BICONNECT_M31_6_APPROVED_BUSINESS_DECISIONS.md`  
**Milestone:** `M31.6 — Approved Commercial Catalog Migration & End-to-End Validation`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Approval Version:** `M31.6-OPERATIONAL-APPROVED-2026-12-02`  
**Execution Scope:** **Authorized Local Repository & Isolated Staging/Sandbox Only** *(VPS unchanged; production deployment & `STOP_SALE=false` remain prohibited).*

---

## 1. Summary of Operator-Approved Decisions (A–D)

| Decision ID | Scope | Operator Authorization | Exact Implementation & Preservation Boundaries |
|---|---|---|---|
| **Decision A** | Canonical BOT Pricing (`80 GB / 30d = Rp80,000`; `50 GB / 14d = Rp50,000`) | **APPROVED** | Conflicting customer-facing legacy SKUs `30HARI_80GB` (`Rp100,000`) & `14HARI_50GB` (`Rp65,000`) transitioned to `DEPRECATED` for new purchases (`validate_package_for_commercial_checkout` returns HTTP `400`). Canonical `BOT_30HARI_80GB` (`Rp80,000`, `ug=430305`) & `BOT_14HARI_50GB` (`Rp50,000`, `ug=430316`) active on website, bot, checkout, and admin projections. Unrelated product prices and live Ruijie Cloud profiles untouched. Historical records preserved. |
| **Decision B** | Weekly Legacy Replacement (`7HARI_25GB` -> `BOT_7HARI_30GB`) | **APPROVED** | Retired legacy `7HARI_25GB` (`25 GB / 7d / Rp40,000`, `DEPRECATED`, historical read-only preserved). Replaced new-sale weekly offer with M19.4 verified `BOT_7HARI_30GB` (`30 GB / 7d / Rp30,000`, `ug=741679`, `authProfileId=45472609227312587331892947510437`). Group `430317` collision documented & blocked against `7HARI_25GB`, reserving `430317` strictly for `BOT_30HARI_100GB` (`100 GB / 30d / Rp100,000`). `BOT_7HARI_30GB` never maps to `430317`. |
| **Decision C** | Deprecation of Legacy SKUs (`8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB`) | **APPROVED WITH PRESERVATION** | Validated M19.4 replacements: `BOT_8JAM_2GB` (`2 GB / 8h / Rp5,000`, `ug=741674`), `BOT_1HARI_5GB` (`5 GB / 24h / Rp10,000`, `ug=741675`), and **`BOT_3HARI_15GB` (`15 GB / 3d / Rp20,000`, `ug=741676` — distinct 15 GB product, NOT 12 GB)**. Retired SKUs `8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB` marked `DEPRECATED` (`purchasable_in_production=False`, `purchasable_in_sandbox=False`), with legacy Ruijie references `430324`, `436676`, `484370` preserved read-only (`RUIJIE_PROFILE_VERIFICATION_PENDING`) and zero destructive deletion of orders, vouchers, stock, or audit trails. |
| **Decision D** | Ten Canonical BOT Products on Public Website (`public-web`) | **APPROVED** | `public-web/src/features/packages/catalog.json` migrated via `project_website_catalog()` to the 10 verified `BOT_PACKAGES` (`Rp5,000`–`Rp200,000`, `2–200 GB`, `1–3` devices). `MOCK_ONLY` legacy cards `30HARI_140GB_2HP` and `30HARI_190GB_3HP` removed from storefront new-sale projection while preserving historical database records & identity distinctness (`140GB/2HP` & `190GB/3HP` not confused with `BOT_2AKUN_150GB` & `BOT_3AKUN_200GB`). |

---

## 2. Authoritative Separation: Commercial Approval vs. Live Readiness

- **Approved Locally & Implemented in Repo:** Canonical package prices, quota/validity specs, lifecycle classifications (`ACTIVE` / `DEPRECATED` / `MOCK_ONLY` / `BLOCKED`), 10-card `public-web` migration, fail-closed checkout validation, WhatsApp bot 10-SKU alignment, and Admin catalog switcher.
- **Explicitly Deferred (Not Authorized by Decisions A–D):**
  - Enabling public sales (`BICONNECT_STOP_SALE_ENABLED` remains `true`)
  - Enabling live payments (`BICONNECT_DOKU_MODE` remains `sandbox`)
  - Enabling live Ruijie writes (`BICONNECT_RUIJIE_MODE` remains `mock`, `BICONNECT_LIVE_WRITES_DISABLED=true`)
  - Enabling WhatsApp live transport (`BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`, `BICONNECT_DIRECT_ADAPTER_MODE=MOCK`)
  - Production VPS deployment or PostgreSQL production cutover (`POSTGRESQL_NOT_EXECUTED`).
