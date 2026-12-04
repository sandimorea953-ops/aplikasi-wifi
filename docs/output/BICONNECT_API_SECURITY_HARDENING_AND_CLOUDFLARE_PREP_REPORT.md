# BiConnect Public API Security Hardening & Cloudflare Route Readiness Report

- **Tanggal:** 11 November 2026
- **Workspace:** `C:\Users\CYBORG\BiConnect`
- **Target VPS:** `139.190.99.196` (Ubuntu 24.04.4 LTS)
- **Domain:** `biconnect.click` (`api.biconnect.click`, `admin.biconnect.click`)
- **Cloudflare Tunnel:** `biconnect-prod` (`--no-autoupdate tunnel run --token-file /etc/cloudflared/token`, remote-managed)
- **Release Aktif di VPS:** `v2026.11.10-api-hardening` (`/opt/biconnect/current`)
- **Target Rollback di VPS:** `v2026.11.10-admin-auth-fix-r2` (`/opt/biconnect/previous`)
- **Keputusan Akhir:** **`READY_FOR_API_ROUTE`**

---

## 1. Inventaris Endpoint & Klasifikasi Risiko (Audit Fase 1)

Audit seluruh router di [`backend/app/main.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/main.py) dan runtime VPS (`/etc/biconnect/biconnect.env`, Nginx, UFW, `cloudflared`):

### A. Endpoint Publik yang Diperlukan & Sah (`api.biconnect.click`)

| Endpoint | Method | Autentikasi / Guard | Risiko | Kebijakan `api.biconnect.click` |
| --- | --- | --- | --- | --- |
| `/health` ([`routes.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/routes.py)) | `GET`, `HEAD` | Publik (liveness `{"status":"ok"}` tanpa DB/config) | Low | **ALLOW** |
| `/packages` ([`routes.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/routes.py)) | `GET` | Publik (katalog 8 paket statis) | Low | **ALLOW** |
| `/orders`, `/orders/{order_id}` ([`orders.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/orders.py)) | `POST`, `GET` | `X-API-Key` (`caller_scope`) + `STOP_SALE` (`503`) | Medium | **ALLOW** (`503` saat `STOP_SALE=true`) |
| `/payments/orders/{order_id}/qris`, `/payments/midtrans/webhook` ([`payments.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/payments.py)) | `GET`/`POST`, `POST` | `caller_scope` + `STOP_SALE`, atau `midtrans_enabled` (`503`) + SHA-512 sig | High | **ALLOW** (`503` saat disabled/stop-sale) |
| `/api/v1/payments/doku/notify`, `/api/v1/payments/doku/snap-va/notify`, `/checkout/notifications`, `/doku/webhook`, `/doku/notify`, `/doku/va/notifications` ([`doku_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/doku_webhook.py)) | `POST` | HMAC-SHA256 / SNAP HMAC-SHA512 + nominal eksak IDR (`503` jika kredensial produksi kosong, `403` jika signature salah) | Critical (Webhook) | **ALLOW** |
| `/webhooks/api-co-id/native`, `/webhooks/api-co-id`, `/webhook/api-co-id/native` ([`api_co_id_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/api_co_id_webhook.py)) | **`POST` saja** | `X-Webhook-Signature` HMAC-SHA256 raw body (`403` jika salah/hilang) | Critical (Webhook) | **ALLOW POST** |
| `/webhooks/meta` ([`meta_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/meta_webhook.py)) | `GET`, `POST` | `GET`: `hub.verify_token` (`503`/`403`); `POST`: `X-Hub-Signature-256` (`403`) | High (Webhook) | **ALLOW** |
| `/network-ai/telemetry/report` ([`network_controller.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/network_controller.py)) | `POST` | `local_agent_enabled` (`503` jika `false`) + per-agent HMAC/Bearer + nonce replay + rate limit | High (Agent) | **ALLOW** (`503` saat disabled) |

### B. Endpoint Sensitif & Temuan Audit Sebelum Hardening

1. **`/admin` & `/admin/*` (CRITICAL — Potensi Bypass Cloudflare Access):**
   - [`admin.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/admin.py), [`communications.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/communications.py), [`voucher_operations.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/voucher_operations.py), [`m7.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/m7.py), [`mac_requests.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/mac_requests.py), [`interactive_admin.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/interactive_admin.py), [`network_controller.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/network_controller.py) `admin_router`.
   - Sebelum hardening, `:8792` tidak melakukan pembatasan `Host`, sehingga mengekspos `api.biconnect.click -> 127.0.0.1:8792` akan membuat `/admin/*` dapat diakses langsung tanpa melewati Cloudflare Zero Trust Access yang melindungi `admin.biconnect.click`.
   - **Tindakan:** **BLOCK (`404`)** di Nginx `:8794` dan FastAPI `:8792` untuk host `api.biconnect.click` dan varian path/encoding/traversal; hanya diizinkan pada `admin.biconnect.click` (melalui Access + Nginx `:8793` + `require_admin` HTTPS Basic Auth).
2. **Sub-App Swagger UI, ReDoc & OpenAPI di Production (CRITICAL — Information Leakage):**
   - [`backend/app/main.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/main.py) sebelumnya hanya mematikan `/docs` dan `/openapi.json` pada `application` utama (tanpa `redoc_url=None`), sementara sub-app `payments` (`/payments/docs`, `/payments/openapi.json`, `/payments/redoc`), `doku` (`/doku/docs`, `/doku/openapi.json`, `/doku/redoc`), dan `ruijie` (`/ruijie/docs`, `/ruijie/openapi.json`, `/ruijie/redoc`) **masih aktif di `environment == "production"`**.
   - **Tindakan:** Nonaktifkan `docs_url`, `redoc_url`, `openapi_url` di semua app (`application`, `payments`, `doku`, `ruijie`, `admin`, `bot_app`) saat `production` **dan** blok (`404`) pada Nginx `:8794` & middleware.
3. **`GET /ready` & `GET /webhooks/api-co-id*` (HIGH — Information Disclosure Tanpa Auth):**
   - `GET /ready` mengembalikan status `vault_sqlite`, `production_config`, dan `ai_controller_mode` tanpa auth.
   - `GET /webhooks/api-co-id/native`, `GET /webhooks/api-co-id`, dan `GET /bot/webhooks/api-co-id/native` mengembalikan `phone_number_id`, `secret_configured`, `mode`, `pilot_budget`, dan status `reminder_scheduler` tanpa auth.
   - **Tindakan:** **BLOCK (`404`)** dari `api.biconnect.click` (baik di Nginx `:8794` maupun FastAPI `:8792`), sambil mempertahankan `/ready` khusus untuk loopback langsung VPS tanpa header proxy/Cloudflare (`healthcheck.sh`).
4. **Simulator, Mock & Internal Routes (`/bot/*`, `/ruijie/*`, `/doku/mock/*`, `/doku/sandbox/*`, `/doku/checkout/*`, `/doku/qris-snap/*`, `/debug*`, `/metrics*`, `/internal*`, `/config*`) (HIGH):**
   - **Tindakan:** **BLOCK (`404` fail-closed default-deny)** pada `api.biconnect.click` baik di Nginx `:8794` maupun [`OriginBoundaryMiddleware`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py).

---

## 2. Perubahan Hardening yang Diterapkan (Fase 2)

1. **Origin Fail-Closed Host & Anti-Spoofing ASGI Middleware — [`backend/app/core/api_security.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py):**
   - Kelas [`OriginBoundaryMiddleware`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py) mengevaluasi setiap HTTP request sebelum router & mounted sub-apps:
     - Menolak `Host` hilang/ganda/malformed (`400`) dan `Host` eksternal tak dikenal pada `production` (`403`).
     - Menolak header override/smuggling (`X-Original-URL`, `X-Rewrite-URL`, `X-Forwarded-Prefix`, `X-Original-Host`, `X-Host`) -> `403`.
     - Menolak konflik `X-Forwarded-Host` atau `Forwarded: host=` yang berbeda dari `Host` kanonik -> `403`.
     - Menolak spoofing loopback (`Host: 127.0.0.1` / `localhost` / `testserver`) bila terdapat header proxy/Cloudflare (`CF-Connecting-IP`, `CF-Ray`, `CF-Visitor`, `X-Forwarded-For`, `X-Real-IP`) atau koneksi non-`TestClient` -> `403`.
     - Kanonisasi URL encoding berulang & dot-segment (`..`, `;matrix`, `//`, `\`, `%00`) pada `raw_path` dan `path` (`404`).
     - Menerapkan allowlist ketat [`is_public_api_allowed`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py) untuk `api.biconnect.click` (`404` untuk `/admin*`, `/docs*`, `/redoc*`, `/openapi.json`, `/ready`, `GET /webhooks/api-co-id*`, `/bot*`, `/ruijie*`, `/doku/mock*`, dll.), serta isolasi `/admin` & `/admin/*` untuk `admin.biconnect.click`.
2. **Penutupan Docs/OpenAPI Sub-App di Production — [`backend/app/main.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/main.py):**
   - Menonaktifkan `docs_url`, `redoc_url`, dan `openapi_url` pada `application`, `payments`, `doku`, dan `ruijie` saat `config.environment == "production"` serta memasang `OriginBoundaryMiddleware`.
3. **Reverse Proxy API Loopback Khusus — [`deploy/nginx/biconnect-api.conf`](file:///C:/Users/CYBORG/BiConnect/deploy/nginx/biconnect-api.conf):**
   - Listen eksklusif di `127.0.0.1:8794`, menolak header spoofing, mengunci `proxy_set_header Host api.biconnect.click;` & `X-Forwarded-Proto https;` + menghapus `X-Forwarded-Host`/`Forwarded`/`X-Original-URL`/`X-Rewrite-URL`/`X-Forwarded-Prefix`, membatasi ukuran body (`client_max_body_size 256k`), rate-limiting per `$http_cf_connecting_ip` (`15r/s` API, `30r/s` webhook), allowlist eksplisit per endpoint/method, serta `location / { return 404; }`.
4. **Hardening Header Proxy Admin — [`deploy/nginx/biconnect-admin.conf`](file:///C:/Users/CYBORG/BiConnect/deploy/nginx/biconnect-admin.conf):**
   - Menolak override headers / mismatch `X-Forwarded-Host`, memaksa `proxy_set_header Host admin.biconnect.click;` dan membersihkan header forwarded spoofable sebelum meneruskan ke `:8792/admin/`.
5. **Skrip Deploy, Rollback & Referensi Tunnel — [`deploy_release.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/deploy_release.sh), [`rollback.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/rollback.sh), [`dry_run_ubuntu_vps.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/dry_run_ubuntu_vps.py), [`config.yml.example`](file:///C:/Users/CYBORG/BiConnect/deploy/cloudflared/config.yml.example):**
   - Menyelaraskan otomasi Nginx API + Admin saat deploy/rollback serta mendokumentasikan arsitektur remote-managed `biconnect-prod`.

---

## 3. Hasil Pengujian Aktual (Setelah Edit Final — Fase 3)

### A. Pengujian Otomatis Lokal & CI Dry-Run

| Pengujian | Cakupan | Hasil Aktual |
| --- | --- | --- |
| `python -m unittest discover -s tests` (full backend suite) | Seluruh unit, integrasi, kontrak, dan [`test_api_hardening.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_api_hardening.py) | **1036 ran in 181.460s — OK (816 PASS, 220 SKIP [PostgreSQL test URL not configured], 0 FAIL)** |
| [`deploy/scripts/dry_run_ubuntu_vps.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/dry_run_ubuntu_vps.py) | LF line endings, `bash -n`, systemd, SQLite WAL, backup/restore, Nginx Admin/API, tunnel config, rollback | **14/14 CHECKS PASSED** |
| Vault SQLite lokal (`.private/customer_vault.sqlite`) | Keutuhan data pelanggan lokal | **PASS** (`size=106496`, `integrity=ok`, `tables=9`, SHA-256 tidak berubah `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`) |

### B. Pengujian Langsung pada VPS `139.190.99.196` (Rilis `v2026.11.10-api-hardening`)

- In-release `test_api_hardening.py` pada `/opt/biconnect/venv/bin/python`: **11/11 PASS (`3.311s`)**.
- `nginx -t`: **PASS** (`syntax is ok`, `test is successful`).
- `healthcheck.sh`: **PASS** (`biconnect-backend` & `biconnect-worker` active, `/health` 200, `/ready` 200).
- **Nginx API Reverse Proxy `127.0.0.1:8794` (`Host: api.biconnect.click`):**
  - `GET /health` -> **`200`**; `GET /packages` -> **`200`**
  - `GET /admin/me`, `/Admin/me`, `/docs`, `/doku/docs`, `/payments/openapi.json`, `/ruijie/docs`, `/ready`, `GET /webhooks/api-co-id/native`, `/bot/readiness` -> **`404`**
  - `X-Forwarded-Host: admin.biconnect.click`, `Host: localhost` + `CF-Connecting-IP: 203.0.113.10` -> **`403`**
  - `POST /webhooks/api-co-id/native` tanpa signature -> **`403`**
  - `POST /api/v1/payments/doku/notify` tanpa auth/credentials -> **`503`**
  - `POST /orders` JSON valid dengan `STOP_SALE=true` -> **`503`** (`"Voucher sales temporarily paused by operator stop-sale switch"`)
- **Hardened FastAPI Direct `127.0.0.1:8792` (`Host: api.biconnect.click`):**
  - `GET /health` -> **`200`**
  - `GET /admin/me`, `/ready`, `/doku/docs`, `GET /webhooks/api-co-id/native` -> **`404`**
  - `POST /orders` valid JSON (`STOP_SALE=true`) -> **`503`**
  - Loopback internal `GET http://127.0.0.1:8792/ready` tanpa header Cloudflare/proxy -> **`200`**; dengan `CF-Connecting-IP` -> **`403`**
- **Nginx Admin Origin `127.0.0.1:8793` (`Host: admin.biconnect.click`):**
  - `GET /` -> **`200`**, `GET /api/admin/me` -> **`401`**, `X-Forwarded-Host: api.biconnect.click` -> **`403`**
- **Publik HTTPS & Isolasi Port:**
  - `https://admin.biconnect.click/` & `/api/admin/me` -> **`HTTP 302`** menuju Cloudflare Access (`holy-flower-ec42.cloudflareaccess.com`).
  - `https://api.biconnect.click/health` -> DNS belum dipublikasikan (`Could not resolve host`, sesuai larangan sebelum persetujuan operator).
  - `ss -tlnp` & `ufw status`: hanya port `22/tcp` terbuka di UFW; `8792`, `8793`, `8794` terikat eksklusif di `127.0.0.1`.
  - Immutabilitas: `ENV_UNCHANGED=YES`, `CLOUDFLARED_UNCHANGED=YES`, `VAULT_COUNTS_UNCHANGED=YES (0|0)`, `VAULT_INTEGRITY=ok`, seluruh layanan aktif (`biconnect-backend`, `biconnect-worker`, `nginx`, `cloudflared`, `fail2ban`).

---

## 4. Evaluasi Direct `:8792` vs Reverse Proxy Loopback `:8794` & Konfigurasi Rute API yang Direkomendasikan (Fase 4)

- **Apakah routing langsung ke `http://127.0.0.1:8792` memenuhi persyaratan hardening?**
  - *Sebelum* hardening pada task ini: **TIDAK** (karena `/admin*`, `/payments/docs`, `/doku/docs`, `/ruijie/docs`, `/ready`, dan `GET /webhooks/api-co-id/native` terbuka tanpa pembatasan host).
  - *Setelah* hardening [`OriginBoundaryMiddleware`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py) + penutupan docs sub-app di [`main.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/main.py): **FastAPI `:8792` kini SUDAH fail-closed di layer aplikasi**, namun Uvicorn tunggal tetap tidak menyediakan rate limit L7 per-`CF-Connecting-IP` maupun batas ukuran body HTTP sebelum ASGI membaca body.
- **Konfigurasi Rute Cloudflare Tunnel (`biconnect-prod`, Remote-Managed) yang Direkomendasikan:**
  - **Public Hostname:** `api.biconnect.click`
  - **Origin Type & URL:** **`HTTP`** -> **`http://127.0.0.1:8794`** *(Nginx API Loopback Reverse Proxy -> meneruskan dengan `Host: api.biconnect.click` ke `http://127.0.0.1:8792`)*
  - **HTTP Host Header (Origin Request Setting):** `api.biconnect.click`
  - **Cloudflare Zero Trust Access:** **TIDAK dipasang** pada `api.biconnect.click` (agar webhook server-to-server DOKU & API.CO.ID tidak diblokir `302`; tetap pertahankan Cloudflare Access pada `admin.biconnect.click`!).
  - **Cloudflare Edge WAF Custom Rule (Defense-in-Depth):**
    - Ekspresi: `(http.host eq "api.biconnect.click" and (starts_with(http.request.uri.path, "/admin") or starts_with(http.request.uri.path, "/api/admin") or starts_with(http.request.uri.path, "/docs") or starts_with(http.request.uri.path, "/redoc") or http.request.uri.path eq "/openapi.json" or starts_with(http.request.uri.path, "/ready") or starts_with(http.request.uri.path, "/bot") or starts_with(http.request.uri.path, "/ruijie") or starts_with(http.request.uri.path, "/doku/mock") or starts_with(http.request.uri.path, "/debug") or starts_with(http.request.uri.path, "/metrics") or starts_with(http.request.uri.path, "/internal")))`
    - Action: `Block`

---

## 5. Prosedur Deployment & Rollback

- **Deployment:**
  - Backup online SQLite + uji restore terisolasi (`/var/backups/biconnect/customer_vault_20261111_052423.sqlite.gz`, `integrity=ok, tables=14, orders=0, vouchers=0`).
  - Rilis atomik `v2026.11.10-api-hardening` aktif di `/opt/biconnect/current` via [`deploy_release.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/deploy_release.sh).
- **Rollback Teruji:**
  - [`rollback.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/rollback.sh) telah diuji live di VPS kembali ke `v2026.11.10-admin-auth-fix-r2` (melepas symlink `biconnect-api.conf`, `nginx -t && systemctl reload nginx`, restart backend/worker, `healthcheck.sh` PASS), lalu `v2026.11.10-api-hardening` diaktifkan kembali (`/opt/biconnect/previous` menunjuk ke `v2026.11.10-admin-auth-fix-r2`).
  - Perintah rollback darurat di VPS:
    ```bash
    sudo /opt/biconnect/current/deploy/scripts/rollback.sh
    ```
  - Jika rute Cloudflare `api.biconnect.click` sudah ditambahkan lalu ingin ditarik: hapus public hostname `api.biconnect.click` pada Tunnel `biconnect-prod` di Cloudflare Zero Trust Dashboard (dan hapus DNS record CNAME `api` jika diperlukan).

---

## 6. Instruksi Operator Berikutnya untuk Konfigurasi Cloudflare

Karena `biconnect-prod` dikelola secara **remote-managed** dan kredensial akun Cloudflare tidak berada di workstation/VPS, jalankan langkah berikut setelah otorisasi operator:

1. Buka **Cloudflare Zero Trust Dashboard -> Networks -> Tunnels -> `biconnect-prod` -> Public Hostname -> Add a public hostname**:
   - **Subdomain:** `api` | **Domain:** `biconnect.click`
   - **Service Type:** `HTTP`
   - **URL:** `127.0.0.1:8794` *(Nginx API loopback reverse proxy; `127.0.0.1:8792` juga sudah terhardening)*
   - Di bawah **Additional application settings -> HTTP Settings -> HTTP Host Header**, isi: `api.biconnect.click`.
   - **Jangan** tambahkan policy Cloudflare Access login pada `api.biconnect.click`.
   - **Jangan** ubah route atau policy Access untuk `admin.biconnect.click` (`127.0.0.1:8793`).
2. Tambahkan **WAF Custom Rule** pada zona `biconnect.click` untuk memblokir `/admin*`, `/api/admin*`, `/docs*`, `/redoc*`, `/openapi.json`, `/ready`, `/bot*`, `/ruijie*`, `/doku/mock*`, `/debug*`, `/metrics*`, `/internal*` pada `http.host eq "api.biconnect.click"`.
3. Setelah DNS propagasi, jalankan verifikasi akhir:
   - `https://api.biconnect.click/health` -> `200 {"status":"ok"}`
   - `https://api.biconnect.click/packages` -> `200` (8 paket)
   - `https://api.biconnect.click/admin/me`, `/docs`, `/doku/docs`, `/openapi.json`, `/ready`, `GET /webhooks/api-co-id/native` -> `404` / Cloudflare Block `403`
   - `POST https://api.biconnect.click/webhooks/api-co-id/native` tanpa signature -> `403`
   - `POST https://api.biconnect.click/orders` (`STOP_SALE` aktif) -> `503`
   - `https://admin.biconnect.click/` -> tetap redirect `302` ke Cloudflare Access.
