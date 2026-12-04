# BICONNECT M31.4 — PRODUCT CATALOG DECISION MATRIX & BUSINESS APPROVAL PACKAGE

**Document Identifier:** `BICONNECT_M31_4_CATALOG_DECISION_MATRIX.md`  
**Milestone:** `M31.4 — Catalog Source of Truth, PostgreSQL Acceptance & Release Finalization (Phases 1 & 3)`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Evaluation Date:** `2026-12-01` (`+07:00`)  
**Catalog Overall Status:** **Pending operator business approval** *(technical fail-closed production gates **Implemented and verified**)*

---

## 1. COMPLETE PRODUCT COMPARISON MATRIX (ALL 18 SKUS + 4 DEPRECATED/BLOCKED ALIASES)

Every SKU defined in [packages.py](file:///C:/Users/CYBORG/BiConnect/backend/app/domain/packages.py), [catalog.json](file:///C:/Users/CYBORG/BiConnect/public-web/src/features/packages/catalog.json), [admin.py](file:///C:/Users/CYBORG/BiConnect/backend/app/api/admin.py), and [M19_4_AUTHENTIC_PROFILE_MAPPING.md](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md) is cataloged below without altering approved prices or inventing mappings.

**Observed Local Inventory Summary (Read-Only):**
- `.private/customer_vault.sqlite` & `.private/staging_vault.sqlite`: `0` vouchers imported (`AVAILABLE: 0` across all 18 SKUs).
- `.private/pilot_isolated_vault.sqlite`: **`3 AVAILABLE / 1 RESERVED`** (`40` total pilot vouchers) across **each of the 10 `BOT_PACKAGES`**, and `0` across the 8 legacy `PACKAGES`. *(Note: VPS production vault is reported in M31.1 manifest as `39` available + `1` quarantined `INV-388279CFE5E1`, untouched.)*

| SKU | Display Name | Quota | Validity | Devices | Web Price | Bot Price | Ruijie Group ID | Actual Ruijie Profile Attributes (M19.4 Cloud / Nov 9 Doc) | Local Inventory Availability | Source of Business Approval | Conflict Classification | Recommended Resolution |
| :--- | :--- | :--- | :--- | :-: | :-: | :-: | :-: | :--- | :--- | :--- | :-: | :--- |
| `30HARI_80GB` | `80 GB / 30 hari` | 81,920 MB | 43,200 m | 1 | Rp100.000 | *(Peer `BOT_30HARI_80GB`: Rp80.000)* | `430305` | Cloud (`2026-11-22`): `BOT_30HARI_80GB`, `81,920 MB`, `43,200 m`, `5120/5120 kbps`, `price=80.0`, `authProfileId=40303967...` | `0` local vault | Nov 9 web catalog (pre-BOT); conflicts with M19.4 cloud price | **`CONFLICTED`** | Fail-closed blocked in prod checkout; retire in favor of `BOT_30HARI_80GB` OR approve new web tariff (`Decision A`). |
| `14HARI_50GB` | `50 GB / 14 hari` | 51,200 MB | 20,160 m | 1 | Rp65.000 | *(Peer `BOT_14HARI_50GB`: Rp50.000)* | `430316` | Cloud (`2026-11-22`): `BOT_14HARI_50GB`, `51,200 MB`, `20,160 m`, `5120/5120 kbps`, `price=50.0`, `authProfileId=07247026...` | `0` local vault | Nov 9 web catalog (pre-BOT); conflicts with M19.4 cloud price | **`CONFLICTED`** | Fail-closed blocked in prod checkout; retire in favor of `BOT_14HARI_50GB` OR approve new web tariff (`Decision A`). |
| `7HARI_25GB` | `25 GB / 7 hari` | 25,600 MB | 10,080 m | 1 | Rp40.000 | *(Replaced by `BOT_7HARI_30GB` / `ug=430317` is `BOT_30HARI_100GB`)* | `430317` | **MISMATCH:** Cloud (`2026-11-22`) `430317` = **`BOT_30HARI_100GB`** (`102,400 MB`, `43,200 m`, `price=100.0`, `authProfileId=35474051...`) | `0` local vault | Nov 9 web catalog; **invalidated on `430317`** by M19.4 | **`CONFLICTED`** | **CRITICAL:** Keep fail-closed blocked; replace web card with `BOT_7HARI_30GB` (`741679`, Rp30k) OR create distinct 25 GB Ruijie profile (`Decision B`). |
| `3HARI_12GB` | `12 GB / 3 hari` | 12,288 MB | 4,320 m | 1 | Rp22.000 | *(Peer `BOT_3HARI_15GB`: 15 GB, Rp20.000)* | `484370` | Absent from M19.4 10-group list; `authProfileId=None` | `0` local vault | Nov 9 web catalog; absent from M19.4 live cloud audit | **`REQUIRES_BUSINESS_APPROVAL`** | Fail-closed blocked in prod checkout; replace web SKU with `BOT_3HARI_15GB` OR re-verify `484370` on live Ruijie (`Decision A/C`). |
| `1HARI_5GB` | `5 GB / 1 hari` | 5,120 MB | 1,440 m | 1 | Rp11.000 | *(Peer `BOT_1HARI_5GB`: Rp10.000)* | `436676` | Absent from M19.4 10-group list; `authProfileId=None` | `0` local vault | Nov 9 web catalog; absent from M19.4 live cloud audit | **`REQUIRES_BUSINESS_APPROVAL`** | Fail-closed blocked in prod checkout; replace web SKU with `BOT_1HARI_5GB` OR re-verify `436676` on live Ruijie (`Decision A/C`). |
| `8JAM_2GB` | `2 GB / 8 jam` | 2,048 MB | 480 m | 1 | Rp6.000 | *(Peer `BOT_8JAM_2GB`: Rp5.000)* | `430324` | Absent from M19.4 10-group list; `authProfileId=None` | `0` local vault | Nov 9 web catalog; absent from M19.4 live cloud audit | **`REQUIRES_BUSINESS_APPROVAL`** | Fail-closed blocked in prod checkout; replace web SKU with `BOT_8JAM_2GB` OR re-verify `430324` on live Ruijie (`Decision A/C`). |
| `30HARI_140GB_2HP` | `140 GB · 2 HP · 30 Hari` | 143,360 MB | 43,200 m | 2 *(shared)* | Rp150.000 | *(Superseded by `BOT_2AKUN_150GB`: 150 GB, Rp150k)* | `None` | No Ruijie profile created (`PROFILE_NOT_AVAILABLE`) | `0` local vault | Unmapped placeholder | **`MOCK_ONLY`** | Permanently blocked (`MOCK_ONLY`); replace with `BOT_2AKUN_150GB` if web multi-device approved (`Decision D`). |
| `30HARI_190GB_3HP` | `190 GB · 3 HP · 30 Hari` | 194,560 MB | 43,200 m | 3 *(shared)* | Rp200.000 | *(Superseded by `BOT_3AKUN_200GB`: 200 GB, Rp200k)* | `None` | No Ruijie profile created (`PROFILE_NOT_AVAILABLE`) | `0` local vault | Unmapped placeholder | **`MOCK_ONLY`** | Permanently blocked (`MOCK_ONLY`); replace with `BOT_3AKUN_200GB` if web multi-device approved (`Decision D`). |
| `BOT_8JAM_2GB` | `2 GB · 8 Jam` | 2,048 MB | 480 m | 1 | *Not on web* | **Rp5.000** | `741674` | `BOT_8JAM_2GB`, `2,048 MB`, `480 m`, `1 dev`, `5M/5M`, `5.0`, `authProfileId=32950535561131570729195171460393` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** | Production-eligible on BOT API; publish to web only after `Decision A` approval. |
| `BOT_1HARI_5GB` | `5 GB · 24 Jam` | 5,120 MB | 1,440 m | 1 | *Not on web* | **Rp10.000** | `741675` | `BOT_1HARI_5GB`, `5,120 MB`, `1,440 m`, `1 dev`, `5M/5M`, `10.0`, `authProfileId=96141211864576049075804115818652` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** | Production-eligible on BOT API; publish to web only after `Decision A` approval. |
| `BOT_3HARI_15GB` | `15 GB · 3 Hari` | 15,360 MB | 4,320 m | 1 | *Not on web* | **Rp20.000** | `741676` | `BOT_3HARI_15GB`, `15,360 MB`, `4,320 m`, `1 dev`, `5M/5M`, `20.0`, `authProfileId=08192626599380983348880610812841` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** | Production-eligible on BOT API; publish to web only after `Decision A` approval. |
| `BOT_7HARI_30GB` | `30 GB · 7 Hari` | 30,720 MB | 10,080 m | 1 | *Not on web* | **Rp30.000** | `741679` | `BOT_7HARI_30GB`, `30,720 MB`, `10,080 m`, `1 dev`, `5M/5M`, `30.0`, `authProfileId=45472609227312587331892947510437` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** | Production-eligible on BOT API; preferred replacement for broken `7HARI_25GB` (`Decision B`). |
| `BOT_14HARI_50GB` | `50 GB · 14 Hari` | 51,200 MB | 20,160 m | 1 | *(Web `14HARI_50GB`: Rp65k)* | **Rp50.000** | `430316` | `BOT_14HARI_50GB`, `51,200 MB`, `20,160 m`, `1 dev`, `5M/5M`, `50.0`, `authProfileId=07247026058832460718608003352989` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** *(BOT)* / **`CONFLICTED`** *(ug shared w/ web)* | Production-eligible on BOT via M19.4; retire legacy `14HARI_50GB` (`Decision A`). |
| `BOT_30HARI_80GB` | `80 GB · 30 Hari` | 81,920 MB | 43,200 m | 1 | *(Web `30HARI_80GB`: Rp100k)* | **Rp80.000** | `430305` | `BOT_30HARI_80GB`, `81,920 MB`, `43,200 m`, `1 dev`, `5M/5M`, `80.0`, `authProfileId=40303967522470421851970081290112` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** *(BOT)* / **`CONFLICTED`** *(ug shared w/ web)* | Production-eligible on BOT via M19.4; retire legacy `30HARI_80GB` (`Decision A`). |
| `BOT_30HARI_100GB` | `100 GB · 30 Hari` | 102,400 MB | 43,200 m | 1 | *Not on web* | **Rp100.000** | `430317` | `BOT_30HARI_100GB`, `102,400 MB`, `43,200 m`, `1 dev`, `5M/5M`, `100.0`, `authProfileId=35474051005060156522593662159232` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** *(BOT)* / **`CONFLICTED`** *(ug shared w/ `7HARI_25GB`)* | Production-eligible on BOT via M19.4 while `7HARI_25GB` stays blocked (`Decision B`). |
| `BOT_30HARI_150GB_1HP` | `150 GB · 1 HP · 30 Hari` | 153,600 MB | 43,200 m | 1 | *Not on web* | **Rp135.000** *(M27)* | `613337` | `BOT_30HARI_150GB_1HP`, `153,600 MB`, `43,200 m`, `1 dev`, `5M/5M`, `135.0`, `authProfileId=60513786496415563070459272184092` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M27 Operator Price Correction (`Rp135k`) | **`APPROVED_AND_MAPPED`** | Ready on BOT; approve web inclusion in `Decision D`. |
| `BOT_2AKUN_150GB` | `150 GB · 2 HP · 30 Hari` | 153,600 MB | 43,200 m | 2 *(shared)* | *Not on web* | **Rp150.000** | `656991` | `BOT_2AKUN_150GB`, `153,600 MB`, `43,200 m`, `2 dev`, `5M/5M`, `150.0`, `authProfileId=99959192905946466810623180274796` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** | Production-eligible real multi-device SKU (`Decision D`). |
| `BOT_3AKUN_200GB` | `200 GB · 3 HP · 30 Hari` | 204,800 MB | 43,200 m | 3 *(shared)* | *Not on web* | **Rp200.000** | `430320` | `BOT_3AKUN_200GB`, `204,800 MB`, `43,200 m`, `3 dev`, `5M/5M`, `200.0`, `authProfileId=93226783096281228828121093287546` | `3 AVAIL / 1 RES` *(pilot vault)* | M19.4 Cloud + M19.4 Catalog Correction | **`APPROVED_AND_MAPPED`** | Production-eligible real multi-device SKU (`Decision D`). |
| `BOT_24JAM_6GB`, `24JAM_6GB`, `PKG_*` | — | *Claimed 6 GB* | 1,440 m | 1 | — | — | `None` | Blocked (6 GB claim conflicts with 5 GB canonical `BOT_1HARI_5GB`) | N/A | `test_catalog_consistency_master.py` | **`DEPRECATED`** | Permanently blocked (`is_package_blocked` -> HTTP `400`). |

*(Note on `APPROVED_BUT_UNMAPPED`: zero active SKUs fall in `APPROVED_BUT_UNMAPPED` because all 10 approved `BOT_*` SKUs have verified 32-char Ruijie `authProfileId`s, while the 2 unmapped web SKUs `30HARI_140GB_2HP` / `30HARI_190GB_3HP` are explicitly `MOCK_ONLY`.)*

---

## 2. OPERATOR BUSINESS DECISION PACKAGE (4 MINIMAL DECISIONS REQUIRED)

Instead of ad-hoc per-SKU edits, commercial launch requires **only four concrete business approvals** from the operator:

### Decision A — Canonical Channel Pricing Alignment (`30HARI_80GB`, `14HARI_50GB`, `8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB`)
- **Current Web (`catalog.json`):** `8JAM_2GB` Rp6k, `1HARI_5GB` Rp11k, `3HARI_12GB` 12GB/Rp22k, `14HARI_50GB` Rp65k, `30HARI_80GB` Rp100k.
- **Current Bot (`BOT_PACKAGES` / M19.4 Ruijie Cloud):** `BOT_8JAM_2GB` Rp5k, `BOT_1HARI_5GB` Rp10k, `BOT_3HARI_15GB` 15GB/Rp20k, `BOT_14HARI_50GB` Rp50k, `BOT_30HARI_80GB` Rp80k.
- **Risks:**
  - *Adopting Web prices without changing Ruijie Cloud:* Customers pay Rp65k/Rp100k on web for the exact same Ruijie group (`430316` / `430305`) that Bot sells at Rp50k/Rp80k, causing price-arbitrage complaints and portal mismatches (`50.0` / `80.0`).
  - *Adopting BOT catalog across web without sign-off:* Changes advertised retail prices on `public-web` and requires updating `catalog.json` and `test_packages_contract.py`.
- **Recommended Resolution (Evidence-Backed):** Retire the legacy 8-SKU retail catalog for live sales and adopt the M19.4 Ruijie-verified 10-SKU `BOT_PACKAGES` pricing on both Web and WhatsApp (preserving legacy codes read-only for historical receipts/vouchers).
- **Decision Required:** Confirm: **(1) Adopt `BOT_PACKAGES` retail pricing across Web & Bot**, OR **(2) Instruct separate Web retail prices & create dedicated Ruijie groups.**

### Decision B — Resolve `user_group_id=430317` Collision (`7HARI_25GB` vs `BOT_30HARI_100GB`)
- **Discrepancy:** Legacy `7HARI_25GB` (`25 GB / 7d / Rp40.000`) and active `BOT_30HARI_100GB` (`100 GB / 30d / Rp100.000`, verified live on Ruijie Cloud `430317` in M19.4) share `user_group_id=430317`.
- **Risks:** Selling `7HARI_25GB` against `430317` issues a **100 GB / 30-day** Ruijie voucher for **Rp40.000** (Rp60.000 revenue loss per voucher) or triggers `FulfillmentMismatchError`.
- **Recommended Resolution:** Permanently retire `7HARI_25GB` (`DEPRECATED`) and offer `BOT_7HARI_30GB` (`ug=741679`, 30 GB / 7d / Rp30.000) for weekly customers and `BOT_30HARI_100GB` (`ug=430317`, 100 GB / 30d / Rp100.000) for monthly customers.
- **Decision Required:** Approve **deprecating `7HARI_25GB`** in favor of `BOT_7HARI_30GB` + `BOT_30HARI_100GB` (or provide a separate new Ruijie `userGroupId` for 7d/25GB).

### Decision C — Legacy Pre-M19.4 Ruijie Groups (`430324`, `436676`, `484370`)
- **Discrepancy:** Legacy `8JAM_2GB` (`430324`), `1HARI_5GB` (`436676`), and `3HARI_12GB` (`484370`) did not appear in the M19.4 live cloud query (`GET /intl/usergroup/list/8141116`), where `741674`/`741675`/`741676` appeared instead. Live Ruijie API is currently blocked (`VENDOR_CODE_5`).
- **Decision Required:** Confirm whether legacy groups `430324`, `436676`, `484370` are retired on Ruijie Cloud so they can be marked `DEPRECATED` after Decision A.

### Decision D — Public Web Catalog Scope & Multi-Device Launch (`BOT_30HARI_150GB_1HP`, `BOT_2AKUN_150GB`, `BOT_3AKUN_200GB`)
- **Discrepancy:** Public website `catalog.json` shows 8 SKUs (where 2 multi-device cards `30HARI_140GB_2HP` & `30HARI_190GB_3HP` are `MOCK_ONLY`), whereas `BOT_PACKAGES` has live Ruijie-mapped `BOT_30HARI_150GB_1HP` (Rp135k), `BOT_2AKUN_150GB` (150 GB / 2 HP / Rp150k), and `BOT_3AKUN_200GB` (200 GB / 3 HP / Rp200k).
- **Decision Required:** Approve whether `public-web` should transition from the 8 legacy cards to the **10 unified `BOT_PACKAGES`** (with matching E2E contract/UI updates) once Decisions A & B are signed off.
