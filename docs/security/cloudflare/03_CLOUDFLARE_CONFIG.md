# 03 — Cloudflare Free Security Configuration

Sumber konfigurasi deklaratif tervalidasi: [`cloudflare_rules_free.json`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cloudflare_rules_free.json).  
Snapshot terautentikasi acuan: [`.private/cf_pre_change_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_pre_change_snapshot.json) (`11.400` bytes, `2026-11-11T09:01:43.879149+00:00`, `cloudflare_api.available = true`).

---

## 1. Klasifikasi Audit Snapshot Field-by-Field (Snapshot `09:01:43Z`)

Snapshot berisi **keduanya**: hasil probe publik (`domains` + `public_probes`) **dan** data Cloudflare REST API v4 nyata (`cloudflare_api`). Berikut klasifikasi ketat tiap item:

| Item Pemeriksaan | Bukti di Snapshot `11.400` Bytes | Klasifikasi Ketat | Penjelasan Teknis |
| --- | --- | --- | --- |
| **Zone Metadata & Plan** | `zone: {"name": "biconnect.click", "status": "active", "plan": "Free Website", "paused": false}`, `zone_id: "ddbe76ed710e937b0a33375d6f94699c"` | **VERIFIED** | Zona aktif pada paket Cloudflare Free Website (maks 5 WAF custom rules, 1 rate limit rule). |
| **Zone Settings (8 subset keamanan)** | `always_use_https: "off"`, `automatic_https_rewrites: "on"`, `browser_check: "on"`, `min_tls_version: "1.0"`, `security_level: "medium"`, `security_header.strict_transport_security.enabled: false`, `ssl: "full"`, `tls_1_3: "on"` | **VERIFIED** | 8 setting utama terbaca eksplisit dari `/zones/{zone_id}/settings` (setting lain di luar 8 subset `wanted` tidak diambil skrip -> **NOT VERIFIED** di luar subset). |
| **SSL/TLS Configuration** | `ssl: "full"`, `min_tls_version: "1.0"` (`api` & `admin` menerima TLS 1.0/1.1 di uji `@SECLEVEL=0`), `tls_1_3: "on"`, `automatic_https_rewrites: "on"`, HSTS `enabled: false, max_age: 0, include_subdomains: false, preload: false, nosniff: false` | **VERIFIED** | **`min_tls_version: "1.0"` berisiko** (mengizinkan TLS 1.0/1.1 di edge -> Stage A1b `"1.2"`); HSTS nonaktif; `ssl: "full"` dipertahankan pada Stage A. |
| **Always Use HTTPS (A1a)** | `GET http://api.biconnect.click/health -> HTTP 301 https://`, root & admin `301` ([`.private/cf_stage_a1a_after.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_stage_a1a_after.json), `09:50Z`) | **VERIFIED BEHAVIOR ACTIVE** *(API setting `09:01:43Z` pre-A1a; refresh snapshot sebelum A1b)* | Stage A1a selesai; jangan diulang. |
| **WAF Custom Rules (`http_request_firewall_custom`)** | `success: true`, ruleset `id: 127cd0f2bf374af5bd6803ae063a376a`, `version: "3"`, **2 rule aktif** (`1d5b6a4a384e4dd69c9ce8a2e6b40817` v2 Sensitive Files & `b534649ae83249458c5a00e95b41451d` v1 Unsafe Methods) | **VERIFIED** | Terpakai **2 dari 5** kuota Free; kedua rule hanya menargetkan `api.biconnect.click` & Rule #1 case-sensitive (`/.ENV` belum terlindungi). |
| **Rate Limiting Rules (`http_ratelimit`)** | `{"http_error": 404}` | **VERIFIED** *(Entrypoint Kosong / 0 Rule)* | Endpoint `/phases/http_ratelimit/entrypoint` mengembalikan `404` bila belum ada ruleset Rate Limiting (`0/1` terpakai). Catatan: tidak memanggil `/zones/{id}/rulesets` terpisah. |
| **Cache Rules (`http_request_cache_settings`)** | `{"http_error": 404}` | **VERIFIED** *(Entrypoint Kosong / 0 Rule)* | Belum ada Cache Rule edge; respons API mengandalkan `Cache-Control: no-store` origin tanpa aturan edge eksplisit. |
| **Managed WAF (`http_request_firewall_managed`)** | `{"http_error": 404}` | **NOT AVAILABLE ON FREE PLAN / NOT VERIFIED** | Zone level `http_request_firewall_managed/entrypoint` bukan ruleset kustom yang dapat dikonfigurasi di Free tier; paket Free hanya membawa Cloudflare Free Managed Ruleset bawaan di latar belakang. |
| **Bot Fight Mode (`/bot_management`)** | Field `"bot_management"` **absen** di `cloudflare_api` | **NOT VERIFIED** *(kemungkinan `PERMISSION DENIED` / `NOT AVAILABLE ON FREE PLAN`)* | Versi skrip snapshot `09:01:43Z` mengabaikan respons non-`result`, sehingga tidak mencatat apakah `/bot_management` membalas `403` (izin token) atau fitur berbayar. Secara probe eksternal, POST webhook JSON melewati edge tanpa tantangan HTML. |
| **Security Events** | Tidak ada di snapshot `09:01:43Z` | **NOT VERIFIED** | Tidak dipanggil oleh versi skrip snapshot `09:01:43Z`; juga perlu dipastikan apakah token read-only memiliki scope `Analytics:Read` / `Logs:Read` di GraphQL `firewallEventsAdaptiveGroups`. |
| **DNS Proxy Status (`dns_records`)** | 4 record terbaca (`admin`, `api` -> Tunnel CNAME; root -> `biconnect-web.pages.dev`; `meta-test` -> `AAAA 100::`), **semua `proxied: true`** | **VERIFIED** | Origin IP VPS (`139.190.99.196`) tidak pernah diekspos ke DNS publik; `meta-test` dicatat sebagai record uji lama di luar Stage A. |
| **Cloudflare Access Configuration** | Tidak dipanggil di API snapshot (`NOT VERIFIED` dari sisi policy) | **NOT VERIFIED (API)** / **Runtime Verified via Probe** | Kebijakan email/rule Access tidak diaudit lewat API; probe eksternal mengonfirmasi `admin.biconnect.click` & `/api/admin/me` membalas `302` ke `holy-flower-ec42.cloudflareaccess.com`. |

---

## 2. Analisis Aturan Eksisting, Duplikasi, Urutan WAF & Anti-Duplikasi (A1–A5)

1. **Pencegahan Duplikasi Rule (A2 & A3 Wajib Update In-Place):**
   - `1d5b6a4a384e4dd69c9ce8a2e6b40817` (`BiConnect - Block Sensitive Files`) dan `b534649ae83249458c5a00e95b41451d` (`BiConnect - Block Unsafe Methods`) **sudah aktif** di produksi, tetapi hanya berlaku untuk `api.biconnect.click` (Rule #1 juga belum memakai `lower(...)`).
   - **Jangan menambah rule baru terpisah untuk A2/A3**, karena menambahkannya tanpa mengganti rule lama akan menghabiskan `4/5` slot Free dan menimbulkan rule duplikat. [`cf_validate_and_apply.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py#L90) mengganti seluruh rule berawalan `"BiConnect - "` secara **in-place** dalam fase `http_request_firewall_custom`, mempertahankan jumlah akhir tetap **3 dari 5** rule Free.
2. **Evaluasi Urutan Phase Cloudflare & WAF:**
   - Pada arsitektur Cloudflare Rulesets: **Zone Settings (`Always Use HTTPS`) -> WAF Custom Rules (`http_request_firewall_custom`) -> Cloudflare Access (`admin.biconnect.click`) -> Cache Rules (`http_request_cache_settings`) -> Origin Tunnel `biconnect-prod`**.
   - Urutan internal dalam `http_request_firewall_custom`:
     1. Rule #1 `BiConnect - Block Sensitive Files` (`block`)
     2. Rule #2 `BiConnect - Block Unsafe Methods` (`block`)
     3. Rule #3 `BiConnect - Block Restricted Paths on API Host` (`block`)
   - Karena ketiga rule beraksi `block` (bukan `skip`/`allow`) dan tidak saling bertentangan, perubahan urutan di antara ketiganya **tidak menimbulkan konflik urutan (`0` conflict)**.
3. **Konfigurasi Stage A yang Diselaraskan ([`cloudflare_rules_free.json`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cloudflare_rules_free.json)):**
   - **Stage A1a (`always_use_https = "on"`):** Prioritas utama menutup `http://api.biconnect.click/health -> 200`.
   - **Stage A1b (`min_tls_version = "1.2"`):** Mengganti setting zona `"1.0"` agar TLS 1.0/1.1 tidak diterima edge; `ssl = "full"` & `HSTS = OFF` tetap dipertahankan.
   - **Stage A2 (`BiConnect - Block Sensitive Files` — Update In-Place):** Memperluas ke `{ "api.biconnect.click" "admin.biconnect.click" }` + `lower(...)`.
   - **Stage A3 (`BiConnect - Block Unsafe Methods` — Update In-Place):** Memperluas ke `{ "api.biconnect.click" "admin.biconnect.click" }` untuk `TRACE`, `TRACK`, `CONNECT`.
   - **Stage A4 (`BiConnect - Block Restricted Paths on API Host` — Baru, Slot #3/5):** Memblokir `/admin`, `/api/admin`, `/docs`, `/redoc`, `/openapi.json`, `/ready`, `/bot`, `/ruijie`, `/doku/mock`, `/debug`, `/metrics`, `/internal`, `/config` **khusus** pada `http.host eq "api.biconnect.click"`.
   - **Stage A5 (`BiConnect - API & Admin API No Cache` — Baru):** Bypass cache (`cache: false`) pada `api.biconnect.click` dan `admin.biconnect.click/api/*`, membiarkan aset statis SPA `/assets/*` tetap ter-cache normal.
