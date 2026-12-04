# BICONNECT M31.5 — BUSINESS APPROVAL PACKET (CATALOG & GO-LIVE DECISIONS)

**Document Identifier:** `BICONNECT_M31_5_BUSINESS_APPROVAL_PACKET.md`  
**Milestone:** `M31.5 — Business Sign-Off Preparation, PostgreSQL Recovery & Release Provenance`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Approval Status:** **Pending operator business approval** *(No pricing changed, no SKU retired without sign-off, `public-web` catalog kept unchanged at 8 legacy display cards, production `STOP_SALE=true` remains ON.)*

---

## Executive Summary for Non-Developers (Plain Language)

Right now, BiConnect has **two separate price/package lists** in the software:
1. **An older Website list (8 packages)** that appears on the public website (`catalog.json`), where prices are higher (e.g., `Rp100,000` for 80 GB) and one weekly package (`7HARI_25GB` at `Rp40,000`) accidentally points to the exact same Ruijie Cloud voucher bucket (`430317`) as the Bot's monthly **100 GB (`Rp100,000`)** package.
2. **The newer WhatsApp Bot & Admin list (10 `BOT_*` packages)** verified live against BiConnect's Ruijie Cloud hardware controller in M19.4 (`2026-11-22`), where all 10 packages have exact 32-digit Ruijie Cloud profile IDs and lower promotional prices (e.g., `Rp80,000` for 80 GB).

**What the engineering team already protected:** In `production` mode, checkout automatically **blocks** any ambiguous or unmapped legacy package so a customer can never buy a mispriced or wrong-quota voucher. However, before opening staging/website checkout to real users, **you (the business owner / operator) must approve 4 commercial choices (Decisions A–D)**. Engineering has **not** changed your prices or retired any product automatically.

---

## Authoritative Inventory & Safety Context

- **Source Files Reviewed:** [packages.py](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py), [catalog.json](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/catalog.json), [M19_4_AUTHENTIC_PROFILE_MAPPING.md](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md), [BICONNECT_M31_4_CATALOG_DECISION_MATRIX.md](file:///C:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M31_4_CATALOG_DECISION_MATRIX.md)
- **Local Test/Staging Vaults:** `0` vouchers in `.private/customer_vault.sqlite` and `.private/staging_vault.sqlite`. `.private/pilot_isolated_vault.sqlite` holds `3 AVAILABLE / 1 RESERVED` per each of the `10 BOT_PACKAGES` (`0` for the 8 legacy SKUs).

---

## Known Ruijie Profile Conflicts Summary

| Ruijie `user_group_id` | Legacy Web SKU & Price | Canonical BOT SKU & M19.4 Cloud Profile | Conflict Nature | Current Fail-Closed Technical Protection |
| :-: | :--- | :--- | :--- | :--- |
| **`430305`** | `30HARI_80GB` (`80 GB / 30d`, `Rp100,000`) | `BOT_30HARI_80GB` (`81,920 MB / 43,200 m / 1 dev`, Cloud price `80.0` -> `Rp80,000`, `authProfileId=40303967522470421851970081290112`) | **Price mismatch (`Rp100k` vs `Rp80k`)** on shared Ruijie group | `30HARI_80GB` blocked in production checkout; `BOT_30HARI_80GB` allowed |
| **`430316`** | `14HARI_50GB` (`50 GB / 14d`, `Rp65,000`) | `BOT_14HARI_50GB` (`51,200 MB / 20,160 m / 1 dev`, Cloud price `50.0` -> `Rp50,000`, `authProfileId=07247026058832460718608003352989`) | **Price mismatch (`Rp65k` vs `Rp50k`)** on shared Ruijie group | `14HARI_50GB` blocked in production checkout; `BOT_14HARI_50GB` allowed |
| **`430317`** | `7HARI_25GB` (`25 GB / 7d`, `Rp40,000`) | `BOT_30HARI_100GB` (`102,400 MB / 43,200 m / 1 dev`, Cloud price `100.0` -> `Rp100,000`, `authProfileId=35474051005060156522593662159232`) | **CRITICAL Quota, Validity & Price collision (`25GB/7d/Rp40k` vs `100GB/30d/Rp100k`)** | `7HARI_25GB` blocked in production checkout; `BOT_30HARI_100GB` allowed |
| **`430324`** | `8JAM_2GB` (`2 GB / 8h`, `Rp6,000`) | *(Superseded by `BOT_8JAM_2GB`, `ug=741674`, `Rp5,000`)* | Absent from M19.4 live cloud group `8141116` audit; `authProfileId=None` | `8JAM_2GB` blocked (`REQUIRES_BUSINESS_APPROVAL`) |
| **`436676`** | `1HARI_5GB` (`5 GB / 24h`, `Rp11,000`) | *(Superseded by `BOT_1HARI_5GB`, `ug=741675`, `Rp10,000`)* | Absent from M19.4 live cloud group `8141116` audit; `authProfileId=None` | `1HARI_5GB` blocked (`REQUIRES_BUSINESS_APPROVAL`) |
| **`484370`** | `3HARI_12GB` (`12 GB / 3d`, `Rp22,000`) | *(Superseded by `BOT_3HARI_15GB`, `ug=741676`, `15 GB / Rp20,000`)* | Absent from M19.4 live cloud group `8141116` audit; quota `12GB` vs `15GB`; `authProfileId=None` | `3HARI_12GB` blocked (`REQUIRES_BUSINESS_APPROVAL`) |
| **`None`** *(Mock)* | `30HARI_140GB_2HP` (`140 GB / 30d / 2 dev`, `Rp150,000`) | *(Canonical multi-device peer: `BOT_2AKUN_150GB`, `ug=656991`, `150 GB / 2 dev / Rp150,000`)* | **`MOCK_ONLY`** — no Ruijie Cloud profile | Blocked in sandbox & production (`MOCK_ONLY`) |
| **`None`** *(Mock)* | `30HARI_190GB_3HP` (`190 GB / 30d / 3 dev`, `Rp200,000`) | *(Canonical multi-device peer: `BOT_3AKUN_200GB`, `ug=430320`, `200 GB / 3 dev / Rp200,000`)* | **`MOCK_ONLY`** — no Ruijie Cloud profile | Blocked in sandbox & production (`MOCK_ONLY`) |

---

## Decision-by-Decision Operator Sign-Off Sheet

### Decision A — Shared-Group Price Reconciliation (`430305` & `430316`) and Channel Tariff Alignment

1. **Decision Requested:** Decide which price list is the official retail price for Website vs. WhatsApp Bot, and resolve the two Ruijie Cloud groups (`430305`, `430316`) shared by differently priced legacy and BOT SKUs.
2. **Affected SKUs:**
   - Conflicted pairs: `30HARI_80GB` vs `BOT_30HARI_80GB` (`ug=430305`); `14HARI_50GB` vs `BOT_14HARI_50GB` (`ug=430316`)
   - Overlapping pre-M19.4 peers (covered alongside Decision C): `8JAM_2GB` vs `BOT_8JAM_2GB`; `1HARI_5GB` vs `BOT_1HARI_5GB`; `3HARI_12GB` vs `BOT_3HARI_15GB`
3. **Current Website Prices (`catalog.json`):** `30HARI_80GB` = `Rp100,000`; `14HARI_50GB` = `Rp65,000` *(plus `8JAM_2GB` `Rp6,000`, `1HARI_5GB` `Rp11,000`, `3HARI_12GB` `Rp22,000`)*.
4. **Current BOT Prices (`BOT_PACKAGES`):** `BOT_30HARI_80GB` = `Rp80,000`; `BOT_14HARI_50GB` = `Rp50,000` *(plus `BOT_8JAM_2GB` `Rp5,000`, `BOT_1HARI_5GB` `Rp10,000`, `BOT_3HARI_15GB` `Rp20,000`)*.
5. **Quota, Validity & Device Count:**
   - `30HARI_80GB` / `BOT_30HARI_80GB`: `81,920 MB` (`80 GB`), `43,200 minutes` (`30 days`), `1 device`, `5 Mbps`
   - `14HARI_50GB` / `BOT_14HARI_50GB`: `51,200 MB` (`50 GB`), `20,160 minutes` (`14 days`), `1 device`, `5 Mbps`
6. **Current Ruijie Group & Recorded Profile (M19.4 Cloud):**
   - `430305`: `BOT_30HARI_80GB` (`authProfileId=40303967522470421851970081290112`, provider price `80.0`)
   - `430316`: `BOT_14HARI_50GB` (`authProfileId=07247026058832460718608003352989`, provider price `50.0`)
7. **Authoritative Evidence:** Live Ruijie Cloud Open API audit on Network Group `8141116` recorded in [M19_4_AUTHENTIC_PROFILE_MAPPING.md](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md) vs. Nov 9 legacy web definitions in `packages.py` / `catalog.json`.
8. **Risk of Each Option:**
   - *Option A1 — Adopt M19.4 BOT pricing as the unified retail standard & mark conflicting legacy web SKUs `DEPRECATED` (read-only historical lookup only):* Changes currently displayed website prices downward (`Rp100k -> Rp80k`, `Rp65k -> Rp50k`), requiring website & contract-test updates (`public-web` / `test_packages_contract.py`), so cannot be done without business sign-off. Eliminates Ruijie price collisions.
   - *Option A2 — Keep higher Website prices on separate Web-only plans:* Requires creating new separate Ruijie Cloud `userGroupId`s and provisioning separate stock batches for `Rp100k`/`Rp65k`, otherwise buyers paying `Rp100k` on Web receive an `Rp80k`-tagged Ruijie group and trigger customer-fairness/stock-audit issues.
   - *Option A3 — Status Quo (No Decision):* Both legacy web SKUs stay blocked in production (`HTTP 400`), preventing Web checkout on those products.
9. **Recommended Safest Option (Not Auto-Approved):** **Option A1** (adopt verified `BOT_PACKAGES` prices `Rp80,000` / `Rp50,000` cleanly across channels, retire conflicting legacy retail SKUs to historical read-only).
10. **Exact User Authorization Needed:**
    > *"Decision A Authorization: Confirm whether BiConnect should (A1) adopt M19.4 `BOT_PACKAGES` tariffs (`Rp5k / Rp10k / Rp20k / Rp30k / Rp50k / Rp80k / Rp100k / Rp135k / Rp150k / Rp200k`) across both Web and Bot and deprecate legacy `30HARI_80GB` & `14HARI_50GB` for new sales, OR (A2) keep distinct Web prices backed by newly created Ruijie groups."*

---

### Decision B — Critical Weekly vs. Monthly Collision on `user_group_id = 430317`

1. **Decision Requested:** Resolve the dangerous `user_group_id=430317` collision where two completely different products (`25 GB / 7 days` vs. `100 GB / 30 days`) point to the same Ruijie group ID.
2. **Affected SKUs:** `7HARI_25GB` (legacy Web) vs. `BOT_30HARI_100GB` (canonical BOT), with `BOT_7HARI_30GB` (`ug=741679`) available as the clean weekly BOT product.
3. **Current Website Price:** `7HARI_25GB` = `Rp40,000` (`BOT_30HARI_100GB` is not on the website).
4. **Current BOT Price:** `BOT_30HARI_100GB` = `Rp100,000`; `BOT_7HARI_30GB` = `Rp30,000`.
5. **Quota, Validity & Device Count:**
   - `7HARI_25GB`: `25,600 MB` (`25 GB`), `10,080 minutes` (`7 days`), `1 device`
   - `BOT_30HARI_100GB`: `102,400 MB` (`100 GB`), `43,200 minutes` (`30 days`), `1 device`
   - `BOT_7HARI_30GB`: `30,720 MB` (`30 GB`), `10,080 minutes` (`7 days`), `1 device`
6. **Current Ruijie Group & Recorded Profile (M19.4 Cloud):**
   - `430317`: Live Ruijie Cloud `BOT_30HARI_100GB` (`102,400 MB / 43,200 m`, provider price `100.0`, `authProfileId=35474051005060156522593662159232`)
   - `741679`: Live Ruijie Cloud `BOT_7HARI_30GB` (`30,720 MB / 10,080 m`, provider price `30.0`, `authProfileId=45472609227312587331892947510437`)
7. **Authoritative Evidence:** Live M19.4 Cloud query (`GET /intl/usergroup/list/8141116`), where `430317` is strictly `BOT_30HARI_100GB`, invalidating the historical link from `7HARI_25GB` to `430317`.
8. **Risk of Each Option:**
   - *Option B1 — Deprecate `7HARI_25GB` (`DEPRECATED`) & offer `BOT_7HARI_30GB` (`ug=741679`, `Rp30,000`) for weekly buyers and `BOT_30HARI_100GB` (`ug=430317`, `Rp100,000`) for monthly buyers:* Eliminates `Rp60,000` per-voucher revenue leakage and fulfillment mismatch errors; retains `7HARI_25GB` only for historical read compatibility.
   - *Option B2 — Keep `7HARI_25GB` active:* Requires creating a brand-new Ruijie Cloud `userGroupId` for `25 GB / 7 days`; selling it on `430317` would deliver `100 GB / 30 days` for `Rp40,000` (severe financial loss).
9. **Recommended Safest Option (Not Auto-Approved):** **Option B1** (mark `7HARI_25GB` `DEPRECATED` and use `BOT_7HARI_30GB` + `BOT_30HARI_100GB`).
10. **Exact User Authorization Needed:**
    > *"Decision B Authorization: Approve retiring `7HARI_25GB` (`DEPRECATED` for new purchases, keeping historical reads intact) so `430317` belongs exclusively to `BOT_30HARI_100GB` (`Rp100,000`), and weekly shoppers use `BOT_7HARI_30GB` (`ug=741679`, `Rp30,000`)."*

---

### Decision C — Unverified Pre-M19.4 Legacy Ruijie Groups (`430324`, `436676`, `484370`)

1. **Decision Requested:** Confirm whether the three legacy pre-M19.4 Ruijie group IDs (`430324`, `436676`, `484370`) are obsolete and retired in favor of M19.4's verified groups (`741674`, `741675`, `741676`).
2. **Affected SKUs:** `8JAM_2GB` (`ug=430324`), `1HARI_5GB` (`ug=436676`), `3HARI_12GB` (`ug=484370`) vs. canonical peers `BOT_8JAM_2GB` (`ug=741674`), `BOT_1HARI_5GB` (`ug=741675`), `BOT_3HARI_15GB` (`ug=741676`).
3. **Current Website Prices:** `8JAM_2GB` = `Rp6,000`; `1HARI_5GB` = `Rp11,000`; `3HARI_12GB` = `Rp22,000`.
4. **Current BOT Prices:** `BOT_8JAM_2GB` = `Rp5,000`; `BOT_1HARI_5GB` = `Rp10,000`; `BOT_3HARI_15GB` = `Rp20,000`.
5. **Quota, Validity & Device Count:**
   - `8JAM_2GB` vs `BOT_8JAM_2GB`: `2,048 MB` (`2 GB`), `480 min` (`8h`), `1 dev` (same specs)
   - `1HARI_5GB` vs `BOT_1HARI_5GB`: `5,120 MB` (`5 GB`), `1,440 min` (`24h`), `1 dev` (same specs)
   - `3HARI_12GB` vs `BOT_3HARI_15GB`: **`12,288 MB` (`12 GB`)** vs **`15,360 MB` (`15 GB`)**, `4,320 min` (`3d`), `1 dev`
6. **Current Ruijie Group & Recorded Profile (M19.4 Cloud):**
   - `430324`, `436676`, `484370` **did not appear** in M19.4's live `usergroup/list/8141116` response (`authProfileId=None` in `packages.py`).
   - Instead, M19.4 returned `741674` (`BOT_8JAM_2GB`, `authProfileId=32950535561131570729195171460393`), `741675` (`BOT_1HARI_5GB`, `authProfileId=96141211864576049075804115818652`), and `741676` (`BOT_3HARI_15GB`, `authProfileId=08192626599380983348880610812841`).
7. **Authoritative Evidence:** [M19_4_AUTHENTIC_PROFILE_MAPPING.md](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md); live Ruijie API re-checks remain blocked by Ruijie `VENDOR_CODE_5` auth status.
8. **Risk of Each Option:**
   - *Option C1 — Retire `8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB` (`DEPRECATED`) in favor of `BOT_8JAM_2GB`, `BOT_1HARI_5GB`, `BOT_3HARI_15GB`:* Zero risk of allocating against missing/deleted Ruijie groups.
   - *Option C2 — Keep `430324`/`436676`/`484370` active:* Checkout or voucher import fails unless live Ruijie Cloud `8141116` still contains those groups and 32-digit `authProfileId`s are retrieved.
9. **Recommended Safest Option (Not Auto-Approved):** **Option C1** (confirm retirement of unverified legacy groups `430324`, `436676`, `484370`).
10. **Exact User Authorization Needed:**
    > *"Decision C Authorization: Confirm whether legacy groups `430324`, `436676`, and `484370` are retired on Ruijie Cloud so `8JAM_2GB`, `1HARI_5GB`, and `3HARI_12GB` can be marked `DEPRECATED` (preserving historical read-only receipts)."*

---

### Decision D — `MOCK_ONLY` Legacy Multi-Device Cards & Public Website Migration Scope

1. **Decision Requested:** Decide what to do with the two unmapped `MOCK_ONLY` multi-device cards (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`) currently rendered in the legacy 8-card catalog, and whether `public-web` should transition to displaying the 10 verified `BOT_PACKAGES` SKUs. *(Per policy, BiConnect has NOT assumed `MOCK_ONLY` SKUs should be retired and has NOT published 10 BOT packages to `public-web` automatically.)*
2. **Affected SKUs:**
   - Legacy `MOCK_ONLY`: `30HARI_140GB_2HP`, `30HARI_190GB_3HP`
   - Live Ruijie-mapped `BOT_PACKAGES` currently absent from `public-web/catalog.json`: `BOT_30HARI_150GB_1HP` (`ug=613337`, `Rp135,000`), `BOT_2AKUN_150GB` (`ug=656991`, `Rp150,000`), `BOT_3AKUN_200GB` (`ug=430320`, `Rp200,000`) — plus the 7 other `BOT_PACKAGES`.
3. **Current Website Prices (`catalog.json`):** `30HARI_140GB_2HP` = `Rp150,000`; `30HARI_190GB_3HP` = `Rp200,000` (`mock_only: true`).
4. **Current BOT Prices (`BOT_PACKAGES`):** `BOT_30HARI_150GB_1HP` = `Rp135,000` *(M27 correction)*; `BOT_2AKUN_150GB` = `Rp150,000`; `BOT_3AKUN_200GB` = `Rp200,000`.
5. **Quota, Validity & Device Count:**
   - `30HARI_140GB_2HP`: `143,360 MB` (`140 GB`), `43,200 m` (`30d`), `2 devices` (`shared_quota=True`)
   - `30HARI_190GB_3HP`: `194,560 MB` (`190 GB`), `43,200 m` (`30d`), `3 devices` (`shared_quota=True`)
   - `BOT_30HARI_150GB_1HP`: `153,600 MB` (`150 GB`), `43,200 m` (`30d`), `1 device`
   - `BOT_2AKUN_150GB`: `153,600 MB` (`150 GB`), `43,200 m` (`30d`), `2 devices` (`shared_quota=True`)
   - `BOT_3AKUN_200GB`: `204,800 MB` (`200 GB`), `43,200 m` (`30d`), `3 devices` (`shared_quota=True`)
6. **Current Ruijie Group & Recorded Profile (M19.4 Cloud):**
   - `30HARI_140GB_2HP` & `30HARI_190GB_3HP`: `user_group_id=None`, `auth_profile_id=None` (explicitly marked `mock_only=True`)
   - `BOT_30HARI_150GB_1HP`: `613337`, `authProfileId=60513786496415563070459272184092`, `135.0`
   - `BOT_2AKUN_150GB`: `656991`, `authProfileId=99959192905946466810623180274796`, `150.0`
   - `BOT_3AKUN_200GB`: `430320`, `authProfileId=93226783096281228828121093287546`, `200.0`
7. **Authoritative Evidence:** [packages.py](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py) lines 78–97 & 178–213, [catalog.json](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/catalog.json) lines 68–89, [M19_4_AUTHENTIC_PROFILE_MAPPING.md](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md).
8. **Risk of Each Option:**
   - *Option D1 — Retire `30HARI_140GB_2HP` & `30HARI_190GB_3HP` (`DEPRECATED`) once approved AND migrate `public-web` from the 8 legacy cards to the 10 live Ruijie-verified `BOT_PACKAGES` (with updated `catalog.json`, `PackagesPage.tsx`, `OrderDialog.tsx`, and contract tests):* Gives website & WhatsApp customers one unified, sellable, Ruijie-backed 10-package storefront without unfulfillable mock cards.
   - *Option D2 — Keep `30HARI_140GB_2HP` & `30HARI_190GB_3HP` as website preview-only placeholders (`MOCK_ONLY`) or wait to create Ruijie profiles for `140GB`/`190GB`:* Preserves current 8-card marketing layout, but multi-device web visitors cannot complete real checkout until either replaced by `BOT_2AKUN_150GB` / `BOT_3AKUN_200GB` or backed by new Ruijie Cloud groups.
9. **Recommended Safest Option (Not Auto-Approved):** Keep `30HARI_140GB_2HP` and `30HARI_190GB_3HP` **blocked in checkout (`MOCK_ONLY`)** today; ask operator to choose **Option D1** (approve replacing them with `BOT_2AKUN_150GB` & `BOT_3AKUN_200GB` and migrating `public-web` to the 10 `BOT_PACKAGES` only when Decisions A–D are approved together).
10. **Exact User Authorization Needed:**
    > *"Decision D Authorization: Confirm whether to (D1) retire `30HARI_140GB_2HP` and `30HARI_190GB_3HP` (`DEPRECATED` after sign-off) and publish the 10 Ruijie-verified `BOT_PACKAGES` onto `public-web` (`catalog.json`), OR (D2) retain `30HARI_140GB_2HP` / `30HARI_190GB_3HP` strictly as non-purchasable simulation cards while keeping `public-web` on its current layout."*
