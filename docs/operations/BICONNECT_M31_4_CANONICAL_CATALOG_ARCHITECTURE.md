# BICONNECT M31.4 — CANONICAL CATALOG SOURCE-OF-TRUTH ARCHITECTURE

**Document Identifier:** `BICONNECT_M31_4_CANONICAL_CATALOG_ARCHITECTURE.md`  
**Milestone:** `M31.4 — Catalog Source of Truth, PostgreSQL Acceptance & Release Finalization (Phase 2)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Status:** **Implemented and verified** *(architecture & projections verified via `test_m31_4_sandbox_e2e_acceptance.py` & `check-catalog.mjs`; web retail repricing remains **Pending operator business approval**)*

---

## 1. ARCHITECTURAL DESIGN (SINGLE AUTHORITATIVE REGISTRY + CHANNEL PROJECTIONS)

In M31.4, [backend/app/domain/packages.py](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py) is established as the single Python source of truth via `CANONICAL_CATALOG_REGISTRY: dict[str, CanonicalCatalogRecord]`. Downstream subsystems read deterministic projections rather than duplicating Ruijie IDs, prices, or eligibility rules:

1. **Authoritative Product Registry (`CANONICAL_CATALOG_REGISTRY`):**
   - Binds each `InternetPackage` (`PACKAGES` 8 + `BOT_PACKAGES` 10) to explicit `channel` (`LEGACY_WEB` | `BOT_PRIMARY`), `classification` (`APPROVED_AND_MAPPED`, `CONFLICTED`, `MOCK_ONLY`, `REQUIRES_BUSINESS_APPROVAL`, etc.), `approval_source`, `purchasable_in_production` (derived strictly from `validate_package_for_production_checkout()`), `purchasable_in_sandbox`, and `conflict_reason`.
   - Dynamically detects shared Ruijie profile collisions via `find_user_group_conflicts()` (`{430305, 430316, 430317}`).
2. **Website Projection (`project_website_catalog()`):**
   - Used by [public-web/scripts/check-catalog.mjs](file:///C:/Users/CYBORG/BiConnect/public-web/scripts/check-catalog.mjs) at build time to validate `public-web/src/features/packages/catalog.json` (`8/8` parity verified, excluding internal Ruijie profile IDs).
   - Preserves the current 8-package website visual design until business Decision A–D approves migrating `catalog.json` to `BOT_PACKAGES`.
3. **WhatsApp Bot & Customer Checkout API Projection (`project_bot_catalog(category)`):**
   - Used directly by `GET /api/customer/packages` in [customer_checkout.py](file:///C:/Users/CYBORG/BiConnect/backend/app/api/customer_checkout.py) (`10` approved BOT SKUs) and `CustomerSessionRouter(packages=BOT_PACKAGES)` in [customer_router.py](file:///C:/Users/CYBORG/BiConnect/backend/app/services/customer_router.py).
4. **Admin Projection (`project_admin_catalog(catalog)`):**
   - Used directly by `GET /admin/packages` in [admin.py](file:///C:/Users/CYBORG/BiConnect/backend/app/api/admin.py) without duplicating list-filtering branches.
   - Admin order filtering UI ([admin-dashboard/src/App.tsx](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/App.tsx)) includes canonical `BOT_2AKUN_150GB` and `BOT_3AKUN_200GB` alongside legacy filter options.
5. **Ruijie Mapping & Automated Replenishment Synchronization (`project_ruijie_mappings()` + `ruijie_replenishment.py`):**
   - Eliminated duplicated `user_group_id`, `auth_profile_id`, and `display_name` literals in [ruijie_replenishment.py](file:///C:/Users/CYBORG/BiConnect/backend/app/services/ruijie_replenishment.py): `OFFICIAL_REPLENISHMENT_POLICIES` now derives those attributes dynamically from `BOT_PACKAGE_BY_CODE[code]`.
6. **Fail-Closed Payment Snapshot & Voucher Fulfillment Gates:**
   - **Order Creation (`POST /api/customer/orders` & `POST /orders`):** Rejects extra client price/quota/duration/device fields (`HTTP 422`), enforces `stop_sale_enabled` (`HTTP 503`), blocks `BLOCKED_PACKAGES` (`HTTP 400`), and in `production` enforces `validate_package_for_production_checkout(pkg)` (blocking all 8 conflicted/unverified/`mock_only` legacy SKUs).
   - **Payment Verification & Fulfillment (`doku_webhook.py` & `voucher_fulfillment.py`):** Enforces exact `OrderSnapshot` amount match (`HTTP 409` + terminal `FULFILLMENT_MISMATCH` quarantine on under/overpayment) and strict catalog cross-check before allocating vouchers.

---

## 2. VERIFICATION OF NO-DUPLICATION & ELIGIBILITY INVARIANTS

- Verified by `TestM314SandboxE2EAcceptance.test_01_single_source_of_truth_projections_and_replenishment_sync` and `test_03_mock_only_and_unavailable_packages_fail_closed` (**47/47 PASS** across M31.4, M31.3, catalog master, package contract, BOT readiness, and Ruijie replenishment suites).
- Remaining hardcoded UI summary component (`admin-dashboard/src/components/FinancialAnalysis.tsx` `AUTHORITATIVE_BOT_CATALOG`) is strictly an interactive unit-economics simulator calculator (non-transactional, non-checkout) and does not affect order pricing or voucher issuance; unifying it to fetch `/admin/packages?catalog=BOT` can be performed post-approval if desired.
