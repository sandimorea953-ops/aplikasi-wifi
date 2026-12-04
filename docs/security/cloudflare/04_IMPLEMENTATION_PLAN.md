# 04 — Implementation & Deployment Readiness Plan

Status Terkini: **`STAGE A1a APPLIED & BEHAVIOR VERIFIED`** — **`STAGE A1b–A5` & `STAGE B` READY FOR CONTROLLED DEPLOYMENT (MENUNGGU APPROVAL TERPISAH)**  
Acuan Baseline API: [`.private/cf_pre_change_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_pre_change_snapshot.json) (`11.400` bytes, `09:01:43Z` pre-A1a; wajib disegarkan sebelum eksekusi `A1b`) dan [`.private/cf_stage_a1a_after.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_stage_a1a_after.json) (`09:50Z` post-A1a). **A1b–A5 dan Stage B belum dimutasi.**

---

## 1. Evaluasi Kesiapan Stage A1a–A5 & Prinsip Tanpa Duplikasi

1. **A1a (`Always Use HTTPS`):** **APPLIED & VERIFIED (COMPLETE).** `cf_stage_smoke.py --stage A1a` lulus `1/1` (`GET http://api.biconnect.click/health -> HTTP 301`), `baseline` `7/7 PASS`. Jangan diulang.
2. **A1b (`Minimum TLS 1.2`):** **READY (NEEDS APPROVAL).** Probe wire [`cf_stage_smoke.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_stage_smoke.py) `--stage A1b` (`@SECLEVEL=0`) membuktikan `api.biconnect.click` & `admin.biconnect.click` masih menerima `TLSv1.0`/`TLSv1.1` (`2/3 FAIL` pre-deploy). Target `min_tls_version = "1.2"`, `ssl: "full"` & `HSTS: off` tetap dipertahankan.
2. **A2 (`BiConnect - Block Sensitive Files`):** **READY (UPDATE IN-PLACE, BUKAN RULE BARU).** Rule `1d5b6a4a384e4dd69c9ce8a2e6b40817` sudah ada di produksi tetapi hanya untuk `api.biconnect.click` dan case-sensitive (`/.ENV` & `admin.biconnect.click` belum terlindungi). Wajib diperbarui **in-place** agar tidak memakan 2 slot.
3. **A3 (`BiConnect - Block Unsafe Methods`):** **READY (UPDATE IN-PLACE, BUKAN RULE BARU).** Rule `b534649ae83249458c5a00e95b41451d` sudah aktif hanya pada `api.biconnect.click` (Cloudflare edge juga sudah menolak `TRACE -> 405`). Pembaruan in-place cukup menambahkan `admin.biconnect.click` agar cakupan `TRACK`/`CONNECT` seragam tanpa duplikasi slot.
4. **A4 (`BiConnect - Block Restricted Paths on API Host`):** **READY (SLOT BARU #3/5).** Belum ada di Cloudflare (baru origin FastAPI/Nginx `:8794` yang membalas `404`). Menambahkan rule ini memberi proteksi di edge sebelum tunnel, dengan **0** false positive pada webhook WhatsApp, DOKU/Midtrans, API pelanggan, telemetry, maupun Admin host.
5. **A5 (`BiConnect - API & Admin API No Cache`):** **READY (CACHE BYPASS BARU).** Entrypoint `http_request_cache_settings` saat ini kosong (`404`). Bypass cache menjamin respons dinamis JSON `api.biconnect.click` dan `admin.biconnect.click/api/*` tidak pernah disimpan edge cache tanpa memengaruhi `/assets/*`.

---

## 2. Validasi Kompatibilitas Keamanan & Layanan

Uji kompatibilitas di [`test_rules_compatibility.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/test_rules_compatibility.py) (`9/9 OK`) dan [`cf_compare_snapshot.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_compare_snapshot.py) (`0` konflik) memverifikasi tujuh layanan kritis tetap aman:

| Layanan / Kontrol | Dampak Stage A1–A5 | Status Kompatibilitas |
| --- | --- | --- |
| **Admin Basic Authentication (`admin.biconnect.click`)** | Rule A4 hanya menyentuh `api.biconnect.click`; Rule A6 Rate Limit Free tidak dipasang; A5 mem-bypass cache untuk `/api/admin/*`; `GET /api/admin/me` + [`AdminAuthLimiter`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/admin_auth.py) utuh | **SAFE (0 Conflict)** |
| **Cloudflare Access** | Tidak ada perubahan pada Zero Trust Access policy/tunnel ingress; halaman login Access dan cookie `CF_Authorization` pada `admin.biconnect.click` tetap utuh | **SAFE (0 Conflict)** |
| **WhatsApp Webhook (`API.CO.ID` & `Meta`)** | Rute `/webhooks/api-co-id/native`, `/webhooks/api-co-id`, `/webhook/api-co-id/native`, & `/webhooks/meta` memakai `https://` dan tidak cocok dengan rule A2/A3/A4 (`/bot/meta/webhook` sengaja diblokir sebagai namespace simulator) | **SAFE (0 Conflict)** |
| **DOKU & Midtrans** | Rute `/api/v1/payments/doku/notify`, `/api/v1/payments/doku/snap-va/notify`, `/checkout/notifications`, `/doku/webhook`, `/doku/notify`, `/doku/va/notifications`, `/payments/midtrans/webhook`, & `/payments/orders/{id}/qris` aman (Rule A4 hanya memblokir `/doku/mock`); `https://` sudah dipakai di seluruh konfigurasi | **SAFE (0 Conflict)** |
| **Ruijie Cloud** | Komunikasi outbound backend ke Ruijie Cloud tidak melewati edge Cloudflare inbound; endpoint admin (`/api/admin/ruijie-readiness`, `/network-devices`, `/network-clients`, `/vouchers/{id}/devices`) & `POST /network-ai/telemetry/report` tidak terkena A2/A3/A4; `/ruijie/mock/*` pada API host diblokir | **SAFE (0 Conflict)** |
| **Sistem Voucher** | Pembelian/status `/orders`, `/orders/{id}`, `/packages` dan seluruh endpoint admin `/api/admin/vouchers`, `/inventory`, `/voucher-recovery` tidak diblokir; A5 mencegah cache basi | **SAFE (0 Conflict)** |
| **`STOP_SALE` Production** | Switch `BICONNECT_STOP_SALE_ENABLED=true` di VPS FastAPI tidak disentuh; `POST https://api.biconnect.click/orders` tetap menembus langsung ke origin dan membalas `503` | **SAFE (0 Conflict)** |

---

## 3. Tabel Kesiapan Deployment (Approval Matrix)

| Change | Existing Configuration | Proposed Configuration | Risk | Approval Required | Rollback | Status Kesiapan |
| --- | --- | --- | --- | --- | --- | --- |
| **A1a. `Always Use HTTPS`** *(Selesai)* | `always_use_https: "off"` (`09:01Z`) | `always_use_https: "on"` (`301 -> https://`) | **Low** | **Approved & Applied** | `--rollback` (tidak perlu) | **APPLIED & VERIFIED** |
| **A1b. `Minimum TLS Version`** | `min_tls_version: "1.0"` (`api` & `admin` menerima `1.0`/`1.1`) | `min_tls_version: "1.2"` *(tetap `ssl: "full"` & `HSTS: off`)* | **Low** (TLS 1.0/1.1 usang; webhook/browser modern pakai TLS 1.2+) | **Yes** | `--stage A1b --rollback <fresh_snapshot>` | **READY** |
| **A2. `BiConnect - Block Sensitive Files`** | Aktif `id: 1d5b6a4a...` v2 (`api.biconnect.click` only, case-sensitive) | Update **in-place** `{ "api.biconnect.click" "admin.biconnect.click" }` + `lower(...)` -> `block` | **Low** (mengganti rule lama tanpa duplikasi slot; `0` false positive) | **Yes** | `--rollback <snapshot>` (pulihkan ruleset `version=3`) | **READY** |
| **A3. `BiConnect - Block Unsafe Methods`** | Aktif `id: b534649a...` v1 (`api.biconnect.click` only) | Update **in-place** `{ "api.biconnect.click" "admin.biconnect.click" }` (`TRACE`/`TRACK`/`CONNECT`) -> `block` | **Low** (tidak mengganggu `GET`/`POST`/`HEAD`/`OPTIONS`) | **Yes** | `--rollback <snapshot>` | **READY** |
| **A4. `BiConnect - Block Restricted Paths on API Host`** | **Tidak ada** (`2/5` terpakai; origin membalas `404`) | Tambah rule #3 dari 5 khusus `api.biconnect.click` (memblokir `/admin`, `/api/admin`, `/docs`, `/redoc`, `/openapi.json`, `/ready`, `/bot`, `/ruijie`, `/doku/mock`, `/debug`, `/metrics`, `/internal`, `/config`) | **Low** (tidak mengenai `admin.biconnect.click`, `/api/v1/payments/*`, `/webhooks/*`, `/doku/webhook`, `/orders`) | **Yes** | `--rollback <snapshot>` atau hapus rule #3 | **READY** |
| **A5. `BiConnect - API & Admin API No Cache`** | Entrypoint `http_request_cache_settings: 404` (`0` rule) | Tambah Cache Bypass (`cache: false`) untuk `api.biconnect.click` dan `admin.biconnect.click/api/*` | **Low** (aset statis SPA `/assets/*.js` & `biconnect.click/*` tidak tersentuh) | **Yes** | `--rollback <snapshot>` (`--rollback` otomatis set `rules: []`) | **READY** |
| **Bot Fight Mode / Managed WAF / Security Events / Access API** | `bot_management` absen; `managed`: `404` (Free); Security Events & Access API belum diambil | Audit UI/token lanjutan jika ingin mengonfirmasi toggle `Bot Fight Mode` & log `Security Events` sebelum/sesudah trafik live aktif | **Info** (`browser_check: on` teramati aman) | Optional check (`NEEDS REVIEW` via Dashboard atau token `Analytics/Logs:Read`) | Tidak ada perubahan | **NEEDS REVIEW** |
| **HSTS & `ssl: "strict"`** | `HSTS: enabled=false`; `ssl: "full"` | **Ditahan / Tidak diubah** pada Stage A | **—** | Deferred (terpisah) | — | **BLOCKED BY POLICY (Deferred)** |
| **Stage B: Backend Patch (`api_security.py` + `meta_webhook.py`)** | VPS pada `v2026.11.10-api-hardening` (`biconnect-backend` `0` err) | Release baru terpisah (`v2026.11.11-backend-security`) via [`deploy_release.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/deploy_release.sh) | **Low** (teruji `1037` tests: `817 PASS`, `0 FAIL`, `220 SKIP` PG) | Approval deployment VPS terpisah (setelah Stage A1b–A5) | [`rollback.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/rollback.sh) -> `v2026.11.10-api-hardening` | **READY (Separate Stage B)** |
