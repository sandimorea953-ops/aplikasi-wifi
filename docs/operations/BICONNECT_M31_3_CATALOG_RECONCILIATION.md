# BICONNECT M31.3 — AUTHORITATIVE PRODUCT CATALOG RECONCILIATION REPORT

**Document Identifier:** `BICONNECT_M31_3_CATALOG_RECONCILIATION.md`  
**Milestone:** `M31.3 — Catalog Reconciliation, PostgreSQL Acceptance & Reproducible Staging Release (Phases 2 & 3)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Audit Date:** `2026-12-01` (`+07:00`)  
**Catalog Reconciliation Verdict:** **`REQUIRES_BUSINESS_APPROVAL`** (with fail-closed code guardrails **`VERIFIED`** in production checkout)

---

## 1. STATUS CLASSIFICATION SUMMARY

| Scope | Classification | Summary |
| :--- | :---: | :--- |
| **Ten `BOT_PACKAGES` (`backend/app/domain/packages.py` + M19.4 Ruijie Audit)** | **`CONDITIONALLY_VERIFIED`** | Internally consistent across `packages.py`, `ruijie_replenishment.py`, and M19.4 live cloud observation (`2026-11-22T07:50:37Z`); 3 of 10 share `user_group_id` values (`430305`, `430316`, `430317`) with legacy web SKUs until legacy SKUs are retired or updated. |
| **Eight Legacy `PACKAGES` & `public-web/src/features/packages/catalog.json`** | **`BLOCKED`** *(in production checkout)* / **`REQUIRES_BUSINESS_APPROVAL`** | Zero commercial prices were silently modified. All 8 legacy SKUs fail closed (`HTTP 400`) on production checkout endpoints (`/api/customer/orders` and `/orders`) until business approval resolves Ruijie group collisions, unverified profiles (`430324`, `436676`, `484370`), `mock_only` groups, and retail price discrepancies. |
| **Blocked Conflicted Identifiers (`BOT_24JAM_6GB`, `24JAM_6GB`, etc.)** | **`VERIFIED`** *(Blocked)* | Blocked across all environments (`get_package_by_code` -> `None`, checkout -> `HTTP 400`). |
| **Checkout Contract Alignment & UI Safety** | **`VERIFIED`** | Server-authoritative price/quota/duration/device limits (`ConfigDict(extra="forbid")`), `OrderDialog.tsx` displays server-returned `total_amount` and removes `'VC-SUCCESS'` fallback, no simulation buttons in production build. |

---

## 2. ROOT-CAUSE INVESTIGATION OF `user_group_id=430317`, `430316`, AND `430305`

Cross-referencing [packages.py](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py), [RUIJIE_STOCK_MAPPING_REPORT.md](file:///C:/Users/CYBORG/BiConnect/docs/RUIJIE_STOCK_MAPPING_REPORT.md) (`2026-11-09`), and live Ruijie Cloud API audit [M19_4_AUTHENTIC_PROFILE_MAPPING.md](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md) (`2026-11-22T07:50:37Z`, `GET /service/api/intl/usergroup/list/8141116`) reveals the exact origin of the duplicate mappings:

1. **Duplicate `user_group_id=430317` (`7HARI_25GB` vs `BOT_30HARI_100GB`) — CRITICAL PROFILE & ENTITLEMENT COLLISION:**
   - **Legacy (`PACKAGES`):** `7HARI_25GB` (Nov 9 pre-BOT mapping) maps `430317` to **25 GB (`25,600 MB`) / 7 days (`10,080 min`) / Rp40.000**, with `auth_profile_id=None`.
   - **Active (`BOT_PACKAGES`):** `BOT_30HARI_100GB` (Nov 22 M19.4 live cloud audit) maps `430317` to Ruijie user group named **`BOT_30HARI_100GB`** with **100 GB (`102,400 MB`) / 30 days (`43,200 min`) / Rp100.000 (`100.0`)** and `authProfileId="35474051005060156522593662159232"`.
   - **Risk if unblocked:** Fulfilling a web `7HARI_25GB` order (Rp40.000) from Ruijie group `430317` could grant 100 GB / 30 days (Rp100.000 value) or fail fulfillment mismatch validation.
2. **Duplicate `user_group_id=430316` (`14HARI_50GB` vs `BOT_14HARI_50GB`) — PRICE DIVERGENCE:**
   - Both map `430316` with **50 GB (`51,200 MB`) / 14 days (`20,160 min`) / 1 device**, yet legacy web `14HARI_50GB` charges **Rp65.000** (`auth_profile_id=None`) whereas M19.4 live Ruijie Cloud `BOT_14HARI_50GB` specifies **`50.0` (Rp50.000)** and `authProfileId="07247026058832460718608003352989"`.
3. **Duplicate `user_group_id=430305` (`30HARI_80GB` vs `BOT_30HARI_80GB`) — PRICE DIVERGENCE:**
   - Both map `430305` with **80 GB (`81,920 MB`) / 30 days (`43,200 min`) / 1 device**, yet legacy web `30HARI_80GB` charges **Rp100.000** (`auth_profile_id=None`) whereas M19.4 live Ruijie Cloud `BOT_30HARI_80GB` specifies **`80.0` (Rp80.000)** and `authProfileId="40303967522470421851970081290112"`.
4. **Unverified Legacy Groups (`430324`, `436676`, `484370`) & `mock_only` Multi-Device SKUs (`None`):**
   - `8JAM_2GB` (`ug=430324`, Rp6.000), `1HARI_5GB` (`ug=436676`, Rp11.000), and `3HARI_12GB` (`ug=484370`, Rp22.000) did **not** appear in the M19.4 10-group live Ruijie Cloud list, lack `auth_profile_id`, and differ in price/quota from `BOT_8JAM_2GB` (`ug=741674`, Rp5.000), `BOT_1HARI_5GB` (`ug=741675`, Rp10.000), and `BOT_3HARI_15GB` (`ug=741676`, Rp20.000). Live Ruijie read access is currently blocked (`VENDOR_CODE_5`).
   - `30HARI_140GB_2HP` and `30HARI_190GB_3HP` remain permanently `mock_only=True` with `user_group_id=None`.

---

## 3. FULL AUTHORITATIVE RECONCILIATION MATRIX (ALL 18 DEFINED + 4 BLOCKED IDENTIFIERS)

### 3.1 Legacy Public-Web Catalog (`PACKAGES`, 8 entries — Mirrored in `public-web/src/features/packages/catalog.json`)

| Source Package ID | Customer-Facing Name | Quota | Validity | Devices | Approved Web Price | Ruijie Profile Mapping (`ug` / `auth_profile_id`) | Source of Authority | Conflict Status | Proposed Resolution |
| :--- | :--- | :--- | :--- | :-: | :--- | :--- | :--- | :--- | :--- |
| `30HARI_80GB` | `80 GB / 30 hari` | 81,920 MB (80 GB) | 43,200 m (30d) | 1 | Rp100.000 | `ug=430305` / `None` | `packages.py`, `catalog.json`, Nov 9 stock report | **`BLOCKED`** / **`REQUIRES_BUSINESS_APPROVAL`** — shares `ug=430305` with `BOT_30HARI_80GB` (Rp80.000) | Decide whether web retires legacy SKUs for `BOT_30HARI_80GB` (Rp80k) or keeps Rp100k under a distinct Ruijie profile. Currently fail-closed in prod checkout. |
| `14HARI_50GB` | `50 GB / 14 hari` | 51,200 MB (50 GB) | 20,160 m (14d) | 1 | Rp65.000 | `ug=430316` / `None` | `packages.py`, `catalog.json`, Nov 9 stock report | **`BLOCKED`** / **`REQUIRES_BUSINESS_APPROVAL`** — shares `ug=430316` with `BOT_14HARI_50GB` (Rp50.000) | Decide unified tariff (Rp50k vs Rp65k) & Ruijie group separation. Currently fail-closed in prod checkout. |
| `7HARI_25GB` | `25 GB / 7 hari` | 25,600 MB (25 GB) | 10,080 m (7d) | 1 | Rp40.000 | `ug=430317` / `None` | `packages.py`, `catalog.json`, Nov 9 stock report | **`BLOCKED`** / **`REQUIRES_BUSINESS_APPROVAL`** — **CRITICAL COLLISION** on `ug=430317` (`BOT_30HARI_100GB` is 100 GB/30d/Rp100k in Ruijie Cloud) | Retire `7HARI_25GB` in favor of `BOT_7HARI_30GB` (`ug=741679`, Rp30k) OR provision new Ruijie `ug` for 25 GB. Fail-closed in prod checkout. |
| `3HARI_12GB` | `12 GB / 3 hari` | 12,288 MB (12 GB) | 4,320 m (3d) | 1 | Rp22.000 | `ug=484370` / `None` | `packages.py`, `catalog.json`, Nov 9 stock report | **`BLOCKED`** / **`REQUIRES_BUSINESS_APPROVAL`** — absent in M19.4 audit; diverges from `BOT_3HARI_15GB` (15 GB, Rp20k) | Verify if `484370` still exists via live Ruijie read or replace web card with approved `BOT_3HARI_15GB`. Fail-closed in prod checkout. |
| `1HARI_5GB` | `5 GB / 1 hari` | 5,120 MB (5 GB) | 1,440 m (24h) | 1 | Rp11.000 | `ug=436676` / `None` | `packages.py`, `catalog.json`, Nov 9 stock report | **`BLOCKED`** / **`REQUIRES_BUSINESS_APPROVAL`** — absent in M19.4 audit; price diverges from `BOT_1HARI_5GB` (Rp10k) | Verify `436676` vs `741675` & align retail tariff (Rp11k vs Rp10k). Fail-closed in prod checkout. |
| `8JAM_2GB` | `2 GB / 8 jam` | 2,048 MB (2 GB) | 480 m (8h) | 1 | Rp6.000 | `ug=430324` / `None` | `packages.py`, `catalog.json`, Nov 9 stock report | **`BLOCKED`** / **`REQUIRES_BUSINESS_APPROVAL`** — absent in M19.4 audit; price diverges from `BOT_8JAM_2GB` (Rp5k) | Verify `430324` vs `741674` & align retail tariff (Rp6k vs Rp5k). Fail-closed in prod checkout. |
| `30HARI_140GB_2HP` | `140 GB · 2 HP · 30 Hari` | 143,360 MB (140 GB) | 43,200 m (30d) | 2 | Rp150.000 | `None` / `None` (`mock_only=True`, `shared_quota=True`) | `packages.py`, `catalog.json` | **`BLOCKED`** (`mock_only=True`) — no Ruijie profile; superseded in BOT by `BOT_2AKUN_150GB` | Retain blocked (`mock_only=True`) on web; operator to approve migrating web SKU to `BOT_2AKUN_150GB`. |
| `30HARI_190GB_3HP` | `190 GB · 3 HP · 30 Hari` | 194,560 MB (190 GB) | 43,200 m (30d) | 3 | Rp200.000 | `None` / `None` (`mock_only=True`, `shared_quota=True`) | `packages.py`, `catalog.json` | **`BLOCKED`** (`mock_only=True`) — no Ruijie profile; superseded in BOT by `BOT_3AKUN_200GB` | Retain blocked (`mock_only=True`) on web; operator to approve migrating web SKU to `BOT_3AKUN_200GB`. |

### 3.2 Active BOT / Customer API Catalog (`BOT_PACKAGES`, 10 entries — `GET /api/customer/packages`, Bot, Replenishment)

| Source Package ID | Customer-Facing Name | Quota | Validity | Devices | Approved Price | Ruijie Profile Mapping (`ug` / `auth_profile_id`) | Source of Authority | Conflict Status | Proposed Resolution |
| :--- | :--- | :--- | :--- | :-: | :--- | :--- | :--- | :--- | :--- |
| `BOT_8JAM_2GB` | `2 GB · 8 Jam` | 2,048 MB (2 GB) | 480 m (8h) | 1 | Rp5.000 | `741674` / `32950535561131570729195171460393` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`VERIFIED`** *(within BOT catalog)* | Ready for BOT & direct API checkout (only when `STOP_SALE=false` & stock > 0). |
| `BOT_1HARI_5GB` | `5 GB · 24 Jam` | 5,120 MB (5 GB) | 1,440 m (24h) | 1 | Rp10.000 | `741675` / `96141211864576049075804115818652` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`VERIFIED`** *(within BOT catalog)* | Canonical 24h/5GB SKU. Aliased cleanly from `BOT_24JAM` / `24JAM`. |
| `BOT_3HARI_15GB` | `15 GB · 3 Hari` | 15,360 MB (15 GB) | 4,320 m (3d) | 1 | Rp20.000 | `741676` / `08192626599380983348880610812841` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`VERIFIED`** *(within BOT catalog)* | Authoritative 3-day SKU; differs from legacy web `3HARI_12GB` (12 GB, Rp22k). |
| `BOT_7HARI_30GB` | `30 GB · 7 Hari` | 30,720 MB (30 GB) | 10,080 m (7d) | 1 | Rp30.000 | `741679` / `45472609227312587331892947510437` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`VERIFIED`** *(within BOT catalog)* | Authoritative 7-day SKU; legacy web `7HARI_25GB` (25 GB, Rp40k) uses `430317` erroneously. |
| `BOT_14HARI_50GB` | `50 GB · 14 Hari` | 51,200 MB (50 GB) | 20,160 m (14d) | 1 | Rp50.000 | `430316` / `07247026058832460718608003352989` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`CONDITIONALLY_VERIFIED`** — M19.4 matches Rp50k; collides on `ug=430316` with legacy web `14HARI_50GB` (Rp65k) | Allowed in BOT/prod API via M19.4 proof; retire `14HARI_50GB` or confirm web price migration (`REQUIRES_BUSINESS_APPROVAL`). |
| `BOT_30HARI_80GB` | `80 GB · 30 Hari` | 81,920 MB (80 GB) | 43,200 m (30d) | 1 | Rp80.000 | `430305` / `40303967522470421851970081290112` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`CONDITIONALLY_VERIFIED`** — M19.4 matches Rp80k; collides on `ug=430305` with legacy web `30HARI_80GB` (Rp100k) | Allowed in BOT/prod API via M19.4 proof; retire `30HARI_80GB` or confirm web price migration (`REQUIRES_BUSINESS_APPROVAL`). |
| `BOT_30HARI_100GB` | `100 GB · 30 Hari` | 102,400 MB (100 GB) | 43,200 m (30d) | 1 | Rp100.000 | `430317` / `35474051005060156522593662159232` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`CONDITIONALLY_VERIFIED`** — M19.4 matches 100GB/30d/Rp100k; legacy web `7HARI_25GB` also points to `430317` | Allowed via M19.4 proof while legacy `7HARI_25GB` is fail-closed blocked in production checkout. |
| `BOT_30HARI_150GB_1HP` | `150 GB · 1 HP · 30 Hari` | 153,600 MB (150 GB) | 43,200 m (30d) | 1 | Rp135.000 *(M27)* | `613337` / `60513786496415563070459272184092` | `packages.py`, M19.4 Cloud, M27 tariff fix | **`VERIFIED`** | Absent from legacy `catalog.json`; awaits web publication decision. |
| `BOT_2AKUN_150GB` | `150 GB · 2 HP · 30 Hari` | 153,600 MB (150 GB) | 43,200 m (30d) | 2 *(shared)* | Rp150.000 | `656991` / `99959192905946466810623180274796` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`VERIFIED`** | Real multi-device SKU (`noOfDevice=2`); replaces mock-only `30HARI_140GB_2HP` on BOT channel. |
| `BOT_3AKUN_200GB` | `200 GB · 3 HP · 30 Hari` | 204,800 MB (200 GB) | 43,200 m (30d) | 3 *(shared)* | Rp200.000 | `430320` / `93226783096281228828121093287546` | `packages.py`, M19.4 Cloud, `ruijie_replenishment.py` | **`VERIFIED`** | Real multi-device SKU (`noOfDevice=3`); replaces mock-only `30HARI_190GB_3HP` on BOT channel. |

### 3.3 Blocked Conflicted Identifiers & Aliases

- **`BLOCKED_PACKAGES` (`BOT_24JAM_6GB`, `24JAM_6GB`, `PKG_BOT_24JAM_6GB`, `PKG_24JAM_6GB`):** Permanently **`BLOCKED`** due to 6 GB claim vs 5 GB canonical profile (`BOT_1HARI_5GB`).
- **Admin Dashboard Order Filter (`admin-dashboard/src/App.tsx`):** Updated in M31.3 to include canonical `BOT_2AKUN_150GB` and `BOT_3AKUN_200GB` alongside `BOT_30HARI_150GB_2HP` / `BOT_30HARI_200GB_3HP` aliases so admin order queries cover canonical DB records. (`GET /admin/packages` defaults to `PACKAGES` unless `catalog=BOT` or `BICONNECT_CATALOG_MODE=BOT` is set, and `/admin/inventory` switches automatically to `BOT_PACKAGES` when `BOT_*` stock exists.)

---

## 4. CHECKOUT CONTRACT ALIGNMENT CHANGES (PHASE 3)

Implemented and verified across backend & frontend:
1. **`validate_package_for_production_checkout()` in [packages.py](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py) + `find_user_group_conflicts()`:** Detects `user_group_id` collisions (`{430305, 430316, 430317}`) and blocks `mock_only`, unmapped, conflicting, or `auth_profile_id`-missing SKUs in `production` (`HTTP 400`).
2. **`POST /api/customer/orders` ([customer_checkout.py](file:///C:/Users/CYBORG/BiConnect/backend/app/api/customer_checkout.py)) & `POST /orders` ([orders.py](file:///C:/Users/CYBORG/BiConnect/backend/app/api/orders.py)):** Both production checkout routes enforce `validate_package_for_production_checkout()`, reject client-submitted price/quota/duration/device fields (`HTTP 422`), respect `stop_sale_enabled` (`HTTP 503`), and never assign/deliver vouchers for `UNPAID` orders.
3. **`public-web` UI Contract ([OrderDialog.tsx](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/OrderDialog.tsx)):**
   - Preserves visual design and legacy 8-card `catalog.json` surface (per rule not to force 10 BOT packages onto public web without business decision).
   - Displays server-returned `total_amount ?? amount` on QRIS payment summary rather than relying solely on static client price.
   - Removes `'VC-SUCCESS'` client fallback completely; requires `visual_state === 'COMPLETED' && Boolean(orderStatus.voucher?.voucher_code)`.
   - Keeps `SANDBOX_SIMULATION_ENABLED` disabled in standard production builds and surfaces backend HTTP errors cleanly.
4. **Automated Tests Added:** [test_m31_3_catalog_reconciliation.py](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_m31_3_catalog_reconciliation.py) (`5/5 PASS`) and `website.spec.ts` (`checkout uses server-controlled amount and never renders VC-SUCCESS fallback without voucher code`, **`57/57 PASS`**).
