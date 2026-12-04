# 01 — Security Audit (BiConnect & Cloudflare Free)

- **Tanggal Audit Terbaru:** 11 November 2026 (`2026-11-11T09:50Z` post-A1a probes; baseline API snapshot `cf_pre_change_snapshot.json` pada `2026-11-11T09:01:43Z`)
- **Domain Terverifikasi:** `biconnect.click` (`zone_id: ddbe76ed710e937b0a33375d6f94699c`, plan **`Free Website`**, status `active`), `api.biconnect.click`, `admin.biconnect.click`
- **Target VPS:** `139.190.99.196` (Ubuntu 24.04.4 LTS, release aktif VPS `v2026.11.10-api-hardening`)
- **Mode Keamanan Saat Ini:** `BICONNECT_ENVIRONMENT=production`, `BICONNECT_STOP_SALE_ENABLED=true`, DOKU `sandbox` (`CHECKOUT_ENABLED=false`, `PRODUCTION_ENABLED=false`), WhatsApp `MOCK` (`API_CO_ID_NATIVE_ENABLED=false`), Ruijie `mock` (`PRODUCTION_ENABLED=false`).

---

## 1. Ringkasan Eksekutif

Snapshot API Cloudflare read-only (`2026-11-11T09:01:43Z`) mengonfirmasi bahwa DNS, Tunnel `biconnect-prod`, dan Zero Trust Access telah mengisolasi IP asal VPS (`139.190.99.196` tidak pernah terekspos di DNS publik). Namun audit konfigurasi live menemukan gap & ketidakselarasan penting dibanding [`cloudflare_rules_free.json`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cloudflare_rules_free.json):

| ID | Temuan | Tingkat Risiko | Bukti Verifikasi (Live API + Probe) | Status & Rekomendasi |
| --- | --- | --- | --- | --- |
| **AUD-01** | `always_use_https` sebelumnya `"off"` (`http://api.biconnect.click/health -> 200`) | **HIGH -> RESOLVED (A1a)** | Probe post-A1a [`.private/cf_stage_a1a_after.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_stage_a1a_after.json) & `cf_stage_smoke.py --stage A1a` (`1/1 PASS`) membuktikan `GET http://api.biconnect.click/health -> HTTP 301 https://` | **APPLIED & BEHAVIOR VERIFIED** — A1a aktif di production (`always_use_https` via API menunggu token refresh snapshot). |
| **AUD-02** | `min_tls_version` di Cloudflare masih `"1.0"` pada `api.biconnect.click` & `admin.biconnect.click` | **MEDIUM-HIGH** | Uji wire `ALL:@SECLEVEL=0` di [`cf_stage_smoke.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_stage_smoke.py) (`--stage A1b -> 2/3 FAIL` pre-deploy) membuktikan edge masih menerima `TLSv1.0`/`TLSv1.1` pada `api` & `admin` (Pages root sudah menolak) | **PREPARED (A1b)** — Naikkan ke `min_tls_version = "1.2"` setelah approval batch `A1b–A5`. |
| **AUD-03** | Sudah ada 2 WAF Custom Rules di produksi (`1d5b6a4a...` & `b534649a...`), namun cakupan sempit (hanya `api.biconnect.click`) dan case-sensitive (`/.ENV` lolos) | **MEDIUM** | Snapshot `http_request_firewall_custom` v3 (`2/5` terpakai): tanpa `lower(...)` dan tanpa `admin.biconnect.click`; `Rule #3` (`Restricted Paths`) & `Cache Rule` (`http_error: 404`) belum terpasang | **PREPARED (Update In-Place)** — Ganti in-place 2 rule `BiConnect - *` eksisting + tambah Rule #3 (`3/5` slot) + Cache Bypass (`api` & `admin/api/`) tanpa duplikasi. |
| **AUD-04** | Zone `ssl` mode saat ini **`"full"`** (manifest sebelumnya mengusulkan `"strict"` tanpa pengecekan sertifikat origin Pages/`100::`) | **LOW / PREVENTED** | Snapshot `settings.ssl = "full"`; DNS mencakup Tunnel, `biconnect-web.pages.dev`, dan `meta-test.biconnect.click` (`AAAA 100::`) | **RESOLVED IN MANIFEST** — `ssl: strict` dipindahkan ke `optional_post_verification_settings` agar Stage A tidak memicu error `526`. |
| **AUD-05** | Header `Strict-Transport-Security` (HSTS) nonaktif (`enabled: false`, `max_age: 0`) | **INFO / DEFERRED** | Snapshot `security_header.strict_transport_security.enabled = false` + probe HTTPS `hsts: null` | **DEFERRED** — Tetap nonaktif sesuai instruksi hingga pasca-verifikasi Stage A dan approval terpisah. |
| **AUD-06** | Autentikasi Admin (`GET /api/admin/me` HTTP Basic + Cloudflare Access) | **DESIGN VERIFIED** | Rate limit `http_ratelimit` kosong (`404`); [`AdminAuthLimiter`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/admin_auth.py) aktif (`5/60s -> 429`) | **VERIFIED SAFE** — Tetap `0` Cloudflare Free Rate Limit rule agar tidak terjadi false-positive lockout / rusak oleh challenge HTML. |
| **AUD-07** | Patch lokal [`api_security.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py) + [`meta_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/meta_webhook.py#L318-L369) belum dideploy ke VPS | **MEDIUM** | VPS aktif pada `v2026.11.10-api-hardening` | **APPLIED LOCALLY ONLY (Stage B Terpisah)** — Jangan dideploy bersamaan dengan Stage A. |
| **AUD-08** | Verifikasi token (`/user/tokens/verify`), `Bot Protection` (`/bot_management`), dan `Security Events` GraphQL belum dapat dieksekusi langsung dari sub-shell agen ini | **BLOCKED / NOT VERIFIED** | `CLOUDFLARE_API_TOKEN` & `CLOUDFLARE_ZONE_ID` hanya berada pada sesi shell operator (`len=0` di subprocess agen/registry/env files); snapshot awal tidak memuat `/bot_management` | **BLOCKED IN AGENT SHELL** — Jalankan `cf_audit_snapshot.py` versi baru dari shell bertoken untuk melengkapi data verify + Security Events. |

---

## 2. Evaluasi Arsitektur & Catatan DNS

1. **DNS (`ddbe76ed710e937b0a33375d6f94699c`):**
   - `admin.biconnect.click` -> `CNAME` `7d45a46d-1171-45b1-8a6d-87ad846a6098.cfargotunnel.com` (`proxied: true`)
   - `api.biconnect.click` -> `CNAME` `7d45a46d-1171-45b1-8a6d-87ad846a6098.cfargotunnel.com` (`proxied: true`)
   - `biconnect.click` -> `CNAME` `biconnect-web.pages.dev` (`proxied: true`)
   - `meta-test.biconnect.click` -> `AAAA 100::` (`proxied: true`) — record uji coba Meta webhook lama (**tidak disentuh** pada Stage A; catat untuk pembersihan opsional terpisah).
2. **Isolasi Origin VPS:** `127.0.0.1:8792` (FastAPI), `127.0.0.1:8793` (Nginx Admin), `127.0.0.1:8794` (Nginx API loopback), UFW hanya membuka port `22/tcp`.
3. **Observasi `TRACE`:** Probe `TRACE https://api.biconnect.click/health` menghasilkan `HTTP 405` dengan header tunggal `server: cloudflare` (tanpa header Nginx `x-content-type-options` / `cache-control: no-store`), menunjukkan proxy HTTP edge Cloudflare sudah menahan `TRACE` sebelum mencapai origin.
