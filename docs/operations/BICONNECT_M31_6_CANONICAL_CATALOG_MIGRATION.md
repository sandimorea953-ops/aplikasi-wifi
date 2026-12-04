# BICONNECT M31.6 — CANONICAL CATALOG MIGRATION ARCHITECTURE & IMPLEMENTATION

**Document Identifier:** `BICONNECT_M31_6_CANONICAL_CATALOG_MIGRATION.md`  
**Milestone:** `M31.6 — Approved Commercial Catalog Migration & End-to-End Validation`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Approval Version:** `M31.6-OPERATIONAL-APPROVED-2026-12-02`

---

## 1. Canonical Lifecycle State Machine (`CANONICAL_CATALOG_REGISTRY`)

Implemented in [`backend/app/domain/packages.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py) (`CanonicalCatalogRecord` & `build_canonical_catalog_registry()`):

- **`lifecycle_status` (`PackageLifecycleStatus`):** `ACTIVE` | `PENDING_VERIFICATION` | `BLOCKED` | `DEPRECATED` | `MOCK_ONLY`
- **`ruijie_verification_status` (`RuijieVerificationStatus`):** `VERIFIED` | `RUIJIE_PROFILE_VERIFICATION_PENDING` | `CONFLICTED` | `UNMAPPED`
- **Separation of Concerns:** Product lifecycle (`ACTIVE` vs `DEPRECATED`/`MOCK_ONLY`) is decoupled from per-SKU vault inventory availability (`PAID_AWAITING_STOCK` guard when inventory is 0) and deployment safety flags (`BICONNECT_STOP_SALE_ENABLED`, `BICONNECT_LIVE_WRITES_DISABLED`).

---

## 2. Authoritative Single-Source Projection Graph

```
CANONICAL_CATALOG_REGISTRY (packages.py)
  ├─> project_website_catalog()       ──> public-web/src/features/packages/catalog.json + check-catalog.mjs (10 ACTIVE BOT SKUs)
  ├─> project_bot_catalog()           ──> GET /api/customer/packages (10 ACTIVE BOT SKUs)
  ├─> get_active_bot_packages()       ──> CustomerSessionRouter / native_information / conversation_intents (BOT mode)
  ├─> validate_package_for_commercial_checkout() ──> POST /api/customer/orders & POST /orders (BOT/prod)
  ├─> project_admin_catalog()         ──> GET /admin/packages?catalog=BOT|LEGACY|ALL & admin-dashboard UI switcher
  ├─> project_ruijie_mappings()       ──> OFFICIAL_REPLENISHMENT_POLICIES (ruijie_replenishment.py)
  └─> OrderSnapshot / VoucherFulfillmentService  ──> Immutable historical pricing & runtime tamper rejection
```

---

## 3. Summary of File Changes Applied in M31.6

| Subsystem | Modified / Added Files | Exact Behavioral Migration |
|---|---|---|
| **Domain Registry & Guards** | [`backend/app/domain/packages.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py), [`backend/app/core/config.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/config.py) | Added `PackageLifecycleStatus`, `RuijieVerificationStatus`, `CATALOG_APPROVAL_VERSION`, `LEGACY_MIGRATION_MAP`, `validate_package_for_commercial_checkout()`, `get_active_bot_packages()`, updated `project_website_catalog()` to 10 `ACTIVE` SKUs, added optional `Settings.catalog_mode`. |
| **Checkout & Fulfillment** | [`backend/app/api/customer_checkout.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/customer_checkout.py), [`backend/app/api/orders.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/orders.py), [`backend/app/services/voucher_fulfillment.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/services/voucher_fulfillment.py) | Enforced `validate_package_for_commercial_checkout` on all `/api/customer/orders` calls (staging + prod) and on `/orders` in `production` / `BOT` mode; added `duration_minutes` & `max_devices` cross-checks plus production/read-only eligibility guard before voucher allocation; preserved historical order status & lookup reads unchanged without repricing. |
| **WhatsApp Bot Alignment** | [`backend/app/services/customer_router.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/services/customer_router.py), [`backend/app/domain/conversation_intents.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/conversation_intents.py), [`backend/app/integrations/whatsapp/native_information.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/native_information.py) | Restricted `_match_pkg` strictly to active `self.packages` codes, added regex digit-boundary matching (`15gb` no longer mis-matches `5gb`; `150gb` disambiguates `1 HP` vs `2 HP`), rejected blocked/deprecated SKUs in BOT mode, updated `native_information` & `conversation_intents` BOT parity. |
| **Admin Dashboard & API** | [`backend/app/api/admin.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/admin.py), [`admin-dashboard/src/App.tsx`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/App.tsx), [`admin-dashboard/src/lib/contracts.ts`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/lib/contracts.ts) | Added read-only **Katalog Aktif (10 BOT)** vs **Arsip Legacy (8 Non-Aktif)** switcher in Admin Dashboard (`contracts.ts` query-safe parsing) and automatic `BOT` default in `production`. |
| **Public Website (10 Packages)** | [`catalog.json`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/catalog.json), [`PackageCard.tsx`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/PackageCard.tsx), [`PackagesPage.tsx`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/PackagesPage.tsx), [`OrderDialog.tsx`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/OrderDialog.tsx), [`HomePage.tsx`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/home/HomePage.tsx), [`InfoPages.tsx`](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/pages/InfoPages.tsx), [`pages.ts`](file:///C:/Users/CYBORG/BiConnect/public-web/src/content/pages.ts), [`check-catalog.mjs`](file:///C:/Users/CYBORG/BiConnect/public-web/scripts/check-catalog.mjs) | Migrated storefront to 10 verified `BOT_PACKAGES` (`Rp5,000`–`Rp200,000`), removed legacy `MOCK_ONLY` cards, fixed `PackageCard` middot separator & distinct accessible button `aria-label`s (`150 GB 1 HP` vs `2 HP`), preserved server-authoritative checkout amount & fail-closed rejection UX. |
| **Deployment Config Template** | [`deploy/vps.safe-staging.env.example`](file:///C:/Users/CYBORG/BiConnect/deploy/vps.safe-staging.env.example), [`deploy/scripts/build_m31_6_release.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/build_m31_6_release.py) | Added `BICONNECT_CATALOG_MODE=BOT` to safe-staging template while maintaining `STOP_SALE=true`, `DOKU=sandbox`, `RUIJIE=mock`, `API_CO_ID=MOCK`. |
