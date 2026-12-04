# BICONNECT M31.2 — CHECKOUT HARDENING & CATALOG AUDIT REPORT

**Document Identifier:** `BICONNECT_M31_2_CHECKOUT_HARDENING.md`  
**Milestone:** `M31.2 — Safety Closure & Checkout Hardening (Priority 2)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Audit Date:** `2026-12-01` (`+07:00`)  
**Status:** **HARDENED & VERIFIED** (with commercial catalog pricing/profile reconciliation documented for operator decision before live sales)

---

## 1. ARCHITECTURAL AUDIT: LEGACY `PACKAGES` (8) VS `BOT_PACKAGES` (10)

### 1.1 Inventory & Surface Separation

BiConnect currently maintains two distinct authoritative catalog structures in `backend/app/domain/packages.py`:

1. **Legacy Web Catalog (`PACKAGES`, 8 entries):** Mirrored 1:1 into static `public-web/src/features/packages/catalog.json` (verified at build time by `public-web/scripts/check-catalog.mjs`, 8/8 match). Rendered by `public-web/src/features/packages/PackagesPage.tsx` -> `OrderDialog.tsx`. Includes 2 `mock_only=True` multi-device entries (`30HARI_140GB_2HP`, `30HARI_190GB_3HP` with `user_group_id=None`).
2. **Bot / Customer API Catalog (`BOT_PACKAGES`, 10 entries):** Returned by `GET /api/customer/packages` and used by WhatsApp interactive bot flows (`customer_router.py`). All 10 entries carry explicit Ruijie `user_group_id` mappings (no `mock_only=True` entries).
3. **Backend Checkout API (`backend/app/api/customer_checkout.py`):** `POST /api/customer/orders` resolves the client-submitted `package_code` against authoritative server dictionaries (`PACKAGE_BY_CODE` / `BOT_PACKAGE_BY_CODE`) and computes price, quota, duration, and max-device limits exclusively on the server.

### 1.2 Documented Package Conflicts (No Invented Mappings)

Per M31.2 engineering rules, no synthetic aliases or silent price overrides were invented. The exact discrepancies between Legacy `PACKAGES` (8) and `BOT_PACKAGES` (10) are documented below for operator reconciliation prior to commercial launch:

| Legacy SKU (`PACKAGES` / `catalog.json`) | Legacy Price / Quota / `ug` | `BOT_PACKAGES` SKU (`GET /api/customer/packages`) | Bot Price / Quota / `ug` | Conflict Type |
| :--- | :--- | :--- | :--- | :--- |
| `8JAM_2GB` | Rp6.000 / 2GB / `ug=430324` | `BOT_8JAM_2GB` | Rp5.000 / 2GB / `ug=741674` | Price (+Rp1.000) & different `ug` |
| `1HARI_5GB` | Rp11.000 / 5GB / `ug=436676` | `BOT_1HARI_5GB` | Rp10.000 / 5GB / `ug=741675` | Price (+Rp1.000) & different `ug` |
| `3HARI_12GB` | Rp22.000 / 12GB / `ug=484370` | `BOT_3HARI_15GB` | Rp20.000 / 15GB / `ug=741676` | Price, quota (12GB vs 15GB) & different `ug` |
| `7HARI_25GB` | Rp40.000 / 25GB / `ug=430317` | `BOT_7HARI_30GB` | Rp30.000 / 30GB / `ug=741679` | Price, quota (25GB vs 30GB) & different `ug` |
| *(conflict with `7HARI_25GB`)* | *(same `ug=430317`)* | `BOT_30HARI_100GB` | Rp100.000 / 100GB / `ug=430317` | **CRITICAL PROFILE COLLISION:** `ug=430317` assigned to both 7d/25GB and 30d/100GB |
| `14HARI_50GB` | Rp65.000 / 50GB / `ug=430316` | `BOT_14HARI_50GB` | Rp50.000 / 50GB / `ug=430316` | Shared `ug=430316`, **Rp15.000 price divergence** |
| `30HARI_80GB` | Rp100.000 / 80GB / `ug=430305` | `BOT_30HARI_80GB` | Rp80.000 / 80GB / `ug=430305` | Shared `ug=430305`, **Rp20.000 price divergence** |
| *(none in `catalog.json`)* | — | `BOT_30HARI_150GB_1HP` | Rp135.000 / 150GB / `ug=613337` | Bot-only SKU (absent on public web) |
| `30HARI_140GB_2HP` (`mock_only=True`) | Rp150.000 / 140GB / `ug=None` | `BOT_2AKUN_150GB` | Rp150.000 / 150GB / `ug=656991` | Legacy web is `mock_only` (blocked in prod); Bot SKU has 150GB & `ug=656991` |
| `30HARI_190GB_3HP` (`mock_only=True`) | Rp200.000 / 190GB / `ug=None` | `BOT_3AKUN_200GB` | Rp200.000 / 200GB / `ug=430320` | Legacy web is `mock_only` (blocked in prod); Bot SKU has 200GB & `ug=430320` |

> [!WARNING]
> **Commercial Blocker Before Live Activation:** Because `7HARI_25GB` (`PACKAGES`) and `BOT_30HARI_100GB` (`BOT_PACKAGES`) share Ruijie `user_group_id=430317`, and `14HARI_50GB`/`30HARI_80GB` charge higher prices on the web than their identically profiled `BOT_*` SKUs, the operator must reconcile Ruijie group assignments and unify public-web vs bot pricing before enabling live commerce (`STOP_SALE=false`).

---

## 2. CHECKOUT HARDENING IMPLEMENTED IN M31.2

| Surface | Vulnerability Addressed | M31.2 Remediation Implemented | Verification |
| :--- | :--- | :--- | :--- |
| **`backend/app/api/customer_checkout.py`** | Client requests might include extra fields attempting to override `price_idr`, `amount`, `quota_mb`, `duration_minutes`, or `max_devices`. | Added `model_config = ConfigDict(extra="forbid")` to `CustomerOrderCreateRequest` and `CustomerOrderLookupRequest`. Any forged field returns HTTP `422`. Server always calculates price/entitlements strictly from `PACKAGE_BY_CODE` / `BOT_PACKAGE_BY_CODE`. | `test_01_checkout_rejects_client_supplied_pricing_and_entitlement_fields` (PASS) |
| **`backend/app/api/customer_checkout.py`** | Legacy `mock_only` packages (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`) could be submitted to order creation in production. | Explicit check `if pkg.mock_only and settings.environment == "production": raise HTTPException(400, ...)` added to `create_customer_order()`. Also prefixes live non-dev orders `ORD-...` (`ORD-SBX-...` outside production). | `test_02_checkout_blocks_mock_only_packages_and_simulation_in_production` (PASS) |
| **`backend/app/api/customer_checkout.py`** | `/api/customer/orders/{order_id}/simulate-payment` could be abused outside sandbox/dev if `doku_mock_enabled` were misconfigured. | Restricted `/simulate-payment` to `settings.environment in {"development", "test"}` AND `settings.doku_mode == "sandbox"`. Always fails closed (`403`) when `environment == "production"`, even if `doku_mock_enabled=True`. | `test_02_checkout_blocks_mock_only_packages_and_simulation_in_production` (PASS) |
| **`public-web/src/features/packages/OrderDialog.tsx`** | Production builds could render a demo "Simulasi Pembayaran" button or fabricate fake `ORD-SBX-*` order / `Math.random()` `VC-*` voucher responses when backend checkout failed. | Gated `SANDBOX_SIMULATION_ENABLED = import.meta.env.VITE_ENABLE_SANDBOX_SIMULATION === 'true'` (false in standard production builds). Disabled checkout button & QRIS flow on `item.mock_only`. Removed all client-side `ORD-SBX-*` / `VC-*` fallback fabrication; network/backend failures now display explicit error messages and fail closed. Preserved UI layout & styling. | `website.spec.ts:163` (`production build removes demo simulation button and fails closed on checkout error`) — **54/54 Playwright E2E PASS** |
| **`public-web/src/features/pages/CheckVoucherPage.tsx`** | Ensure lookup path does not fabricate synthetic voucher status when backend fails or returns errors. | Audited & hardened error handling to fail closed without fake fallback state. | `public-web` unit (`4/4`), `tsc --noEmit`, `build` (`exit 0`), Playwright (`54/54`) |

---

## 3. TEST VERIFICATION EVIDENCE (POST-EDIT)

- **Backend Checkout Hardening (`pytest backend/tests/test_m31_2_checkout_and_secrets_hardening.py -v`):** Tests `test_01_*` and `test_02_*` **PASSED** (part of 16/16 pass run with exit code `0`).
- **Public-Web Build, Catalog & Unit (`2026-12-01T16:04:31+07:00` -> `16:04:44+07:00`, exit codes `0,0,0,0`):**
  - `npx tsc --noEmit`: PASS (exit `0`)
  - `node --test unit/*.test.ts`: **4 passed, 0 failed, 0 skipped** (exit `0`)
  - `node scripts/check-catalog.mjs`: `All eight public packages match the backend catalog. No environment files loaded.` (exit `0`)
  - `npm run build`: Built client & SSR (`8 pages + 404`) cleanly (exit `0`)
- **Public-Web Playwright E2E (`npx playwright test`, `2026-12-01T16:05:56+07:00` -> `16:06:19+07:00`, exit `0`):**
  - **54 passed, 0 failed, 0 skipped** across `desktop`, `mobile`, `tablet` (including `production build removes demo simulation button and fails closed on checkout error`).
- **Admin-Dashboard Unit, Typecheck, Build & Playwright E2E:**
  - `npx tsc --noEmit`, `node --test unit/*.test.ts`, `npm run build` (`2026-12-01T16:04:45+07:00` -> `16:04:57+07:00`, exits `0,0,0`): **38 passed, 0 failed, 0 skipped**.
  - `npx playwright test tests/admin.spec.ts` (`2026-12-01T15:59:14+07:00` -> `16:00:17+07:00`, exit `0`): **72 passed, 0 failed, 0 skipped**.
