# BICONNECT M31.6 — RUIJIE PROFILE MAPPING VALIDATION & COLLISION REGISTER

**Document Identifier:** `BICONNECT_M31_6_RUIJIE_MAPPING_VALIDATION.md`  
**Milestone:** `M31.6 — Approved Commercial Catalog Migration & End-to-End Validation (Section 4)`  
**Authoritative Evidence Source:** [`docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md`](file:///C:/Users/CYBORG/BiConnect/docs/M19_4_AUTHENTIC_PROFILE_MAPPING.md) (`GET /service/api/intl/usergroup/list/8141116`, observed `2026-11-22T07:50:37Z`) + `.private/pilot_isolated_vault.sqlite`  
**Policy Enforced:** Read-only offline evidence only (`BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_LIVE_WRITES_DISABLED=true`, zero live Ruijie Cloud mutations or deletions).

---

## 1. Active 10 Approved BOT Package Verification Table

| SKU | Quota | Validity | Devices | Approved Price | Ruijie Group | Auth Profile ID (32-Digit M19.4) | Verification Status | Website Visibility | Checkout Eligibility |
|---|---:|---|:-:|-:|:-:|:---|:---|:---|:---|
| `BOT_8JAM_2GB` | `2 GB` (`2,048 MB`) | `8 jam` (`480 m`) | `1` | `Rp5,000` | `741674` | `32950535561131570729195171460393` | `VERIFIED` *(M19.4 Cloud + M31.6)* | Visible (Card #1) | **ACTIVE / ELIGIBLE** |
| `BOT_1HARI_5GB` | `5 GB` (`5,120 MB`) | `1 hari` (`1,440 m`) | `1` | `Rp10,000` | `741675` | `96141211864576049075804115818652` | `VERIFIED` *(M19.4 Cloud + M31.6)* | Visible (Card #2) | **ACTIVE / ELIGIBLE** |
| `BOT_3HARI_15GB` | `15 GB` (`15,360 MB`) | `3 hari` (`4,320 m`) | `1` | `Rp20,000` | `741676` | `08192626599380983348880610812841` | `VERIFIED` *(M19.4 Cloud + M31.6; replaces 12 GB SKU cleanly)* | Visible (Card #3) | **ACTIVE / ELIGIBLE** |
| `BOT_7HARI_30GB` | `30 GB` (`30,720 MB`) | `7 hari` (`10,080 m`) | `1` | `Rp30,000` | `741679` | `45472609227312587331892947510437` | `VERIFIED` *(M19.4 Cloud + Decision B; NEVER `430317`)* | Visible (Card #4) | **ACTIVE / ELIGIBLE** |
| `BOT_14HARI_50GB` | `50 GB` (`51,200 MB`) | `14 hari` (`20,160 m`) | `1` | `Rp50,000` | `430316` | `07247026058832460718608003352989` | `VERIFIED` *(M19.4 Cloud + Decision A; `14HARI_50GB` retired)* | Visible (Card #5) | **ACTIVE / ELIGIBLE** |
| `BOT_30HARI_80GB` | `80 GB` (`81,920 MB`) | `30 hari` (`43,200 m`) | `1` | `Rp80,000` | `430305` | `40303967522470421851970081290112` | `VERIFIED` *(M19.4 Cloud + Decision A; `30HARI_80GB` retired)* | Visible (Card #6) | **ACTIVE / ELIGIBLE** |
| `BOT_30HARI_100GB` | `100 GB` (`102,400 MB`) | `30 hari` (`43,200 m`) | `1` | `Rp100,000` | `430317` | `35474051005060156522593662159232` | `VERIFIED` *(M19.4 Cloud + Decision B; sole occupant of `430317`)* | Visible (Card #7) | **ACTIVE / ELIGIBLE** |
| `BOT_30HARI_150GB_1HP` | `150 GB` (`153,600 MB`) | `30 hari` (`43,200 m`) | `1` | `Rp135,000` | `613337` | `60513786496415563070459272184092` | `VERIFIED` *(M19.4 Cloud + M27 tariff `135.0`)* | Visible (Card #8) | **ACTIVE / ELIGIBLE** |
| `BOT_2AKUN_150GB` | `150 GB` (`153,600 MB`) | `30 hari` (`43,200 m`) | `2` *(shared)* | `Rp150,000` | `656991` | `99959192905946466810623180274796` | `VERIFIED` *(M19.4 Cloud + Decision D)* | Visible (Card #9) | **ACTIVE / ELIGIBLE** |
| `BOT_3AKUN_200GB` | `200 GB` (`204,800 MB`) | `30 hari` (`43,200 m`) | `3` *(shared)* | `Rp200,000` | `430320` | `93226783096281228828121093287546` | `VERIFIED` *(M19.4 Cloud + Decision D)* | Visible (Card #10) | **ACTIVE / ELIGIBLE** |

---

## 2. Preserved Legacy & Conflicted Group Disposition (Non-Purchasable)

| Legacy SKU | Lifecycle Status | Preserved Group | Auth Profile | Verification Status | Preserved Disposition & Documented Replacement |
|---|---|:-:|:---:|---|---|
| `30HARI_80GB` (`Rp100k`) | **`DEPRECATED`** | `430305` | `None` | `CONFLICTED` *(Collision w/ `BOT_30HARI_80GB`)* | Blocked on checkout (`400`); replaced by `BOT_30HARI_80GB` (`Rp80,000`). Historical orders/vouchers preserved. |
| `14HARI_50GB` (`Rp65k`) | **`DEPRECATED`** | `430316` | `None` | `CONFLICTED` *(Collision w/ `BOT_14HARI_50GB`)* | Blocked on checkout (`400`); replaced by `BOT_14HARI_50GB` (`Rp50,000`). Historical orders/vouchers preserved. |
| `7HARI_25GB` (`25GB/7d Rp40k`) | **`DEPRECATED`** | `430317` | `None` | `CONFLICTED` *(Collision w/ `BOT_30HARI_100GB`)* | Blocked on checkout (`400`); replaced by `BOT_7HARI_30GB` (`ug=741679`, `Rp30,000`). Collision `430317` remains documented & protected. |
| `8JAM_2GB` (`Rp6k`) | **`DEPRECATED`** | `430324` | `None` | **`RUIJIE_PROFILE_VERIFICATION_PENDING`** | Group `430324` absent from M19.4 cloud list `8141116`; retained read-only without deletion. Replaced by `BOT_8JAM_2GB` (`ug=741674`). |
| `1HARI_5GB` (`Rp11k`) | **`DEPRECATED`** | `436676` | `None` | **`RUIJIE_PROFILE_VERIFICATION_PENDING`** | Group `436676` absent from M19.4 cloud list `8141116`; retained read-only without deletion. Replaced by `BOT_1HARI_5GB` (`ug=741675`). |
| `3HARI_12GB` (`12GB/3d Rp22k`) | **`DEPRECATED`** | `484370` | `None` | **`RUIJIE_PROFILE_VERIFICATION_PENDING`** | Group `484370` absent from M19.4 cloud list `8141116`; retained read-only without deletion. Replaced by distinct SKU `BOT_3HARI_15GB` (`15GB/3d Rp20k`, `ug=741676`). |
| `30HARI_140GB_2HP` (`Rp150k`) | **`MOCK_ONLY`** | `None` | `None` | `UNMAPPED` | Removed from website catalog; blocked on checkout (`400`); kept separate from `BOT_2AKUN_150GB`. |
| `30HARI_190GB_3HP` (`Rp200k`) | **`MOCK_ONLY`** | `None` | `None` | `UNMAPPED` | Removed from website catalog; blocked on checkout (`400`); kept separate from `BOT_3AKUN_200GB`. |
| `BOT_24JAM_6GB` / `24JAM_6GB` | **`BLOCKED`** | `None` | `None` | `CONFLICTED` *(6 GB vs 5 GB)* | Permanently blocked via `BLOCKED_PACKAGES` (`400`/`422`). |
