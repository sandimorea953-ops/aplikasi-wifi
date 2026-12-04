# 02 — Endpoint Discovery & Authentication Proof

Dokumen ini memetakan endpoint aktual hasil audit source code, jaringan DevTools/wire probe, dan log Nginx produksi (`access.log` teranonimasi). Master inventory lengkap tersedia pada [`docs/security/BICONNECT_ENDPOINT_INVENTORY.md`](file:///C:/Users/CYBORG/BiConnect/docs/security/BICONNECT_ENDPOINT_INVENTORY.md).

---

## 1. Identifikasi Endpoint Login Administrator Sebenarnya

- **Kesimpulan Terbukti:** BiConnect **tidak memiliki endpoint `/auth/login`, `/login`, atau `POST /api/admin/login`**.
- **Mekanisme Autentikasi Aktual (2 Lapisan):**
  1. **Lapisan 1 — Cloudflare Zero Trust Access (`admin.biconnect.click`):**
     - Pengunjung tanpa cookie sesi `CF_Authorization` pada `https://admin.biconnect.click/` maupun `/api/admin/me` menerima **`HTTP 302 Found`** menuju `https://holy-flower-ec42.cloudflareaccess.com/cdn-cgi/access/login/admin.biconnect.click?...`.
  2. **Lapisan 2 — Aplikasi Dashboard (`admin-dashboard` -> Nginx `:8793` -> FastAPI `:8792`):**
     - Pada saat form login disubmit di [`Login()`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/App.tsx#L47-L63):
       1. [`setCredentials(username, password)`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/lib/api.ts#L5-L7) menyusun header `Authorization: Basic ...` **hanya di memori modul JavaScript** (tidak di `localStorage`/`sessionStorage`/cookie).
       2. [`get('/me')`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/lib/api.ts#L115-L119) memicu request **`GET https://admin.biconnect.click/api/admin/me`** dengan `credentials: 'same-origin'`, `cache: 'no-store'`, `redirect: 'manual'`.
       3. Nginx [`biconnect-admin.conf`](file:///C:/Users/CYBORG/BiConnect/deploy/nginx/biconnect-admin.conf) mem-proxy ke `http://127.0.0.1:8792/admin/me`.
       4. FastAPI [`require_admin`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/admin_auth.py#L63-L82) memverifikasi HTTPS, rate limiter kegagalan (`AdminAuthLimiter`), dan hash PBKDF2-SHA256 (`600_000` iterasi) lalu mengembalikan `HTTP 200` (`{"role":"administrator","read_only":true,"data_mode":"operational"}`), atau `HTTP 401` bila kredensial salah, atau `HTTP 429` (`Retry-After: 60`) setelah 5 kegagalan dalam 60 detik.
     - Setelah `loggedIn` menjadi `true`, dashboard langsung memanggil `GET /api/admin/settings`, `GET /api/admin/overview`, `GET /api/admin/orders`, `GET /api/admin/ruijie-readiness`, dll., yang juga diverifikasi log Nginx VPS (`4x GET /api/admin/me 200`, `4x GET /api/admin/settings 200`, `4x GET /api/admin/ruijie-readiness 200`, `1x GET /api/admin/overview 200`, `1x GET /api/admin/orders 200`).
     - Rute `/login` yang muncul `2x` pada `access.log` hanyalah navigasi SPA yang jatuh ke `try_files $uri $uri/ /index.html` milik Nginx; tidak ada handler login backend di `/login`.

---

## 2. Endpoint Operasional Kritis Lainnya

- **Health & Catalog (`api.biconnect.click`):** `GET /health` (`200`), `GET /packages` (`200`, 8 paket).
- **Pembelian & Pembayaran:**
  - `POST /orders`, `GET /orders/{order_id}` (`X-API-Key` + `STOP_SALE=true -> 503`).
  - `POST /api/v1/payments/doku/notify` & `POST /api/v1/payments/doku/snap-va/notify` (+ alias legacy DOKU) -> callback pembayaran HMAC.
  - `POST/GET /payments/orders/{order_id}/qris`, `POST /payments/midtrans/webhook` -> integrasi Midtrans dipertahankan (saat ini `503` nonaktif).
- **WhatsApp Webhook:**
  - `POST /webhooks/api-co-id/native` (dan `/webhooks/api-co-id`, `/webhook/api-co-id/native`) -> HMAC-SHA256 `X-Webhook-Signature` (`403` bila tanpa/salah signature). Endpoint `GET` diagnostiknya diblokir `404` pada `api.biconnect.click`.
  - `GET/POST /webhooks/meta` -> verifikasi token + `X-Hub-Signature-256`.
- **Ruijie Cloud:**
  - Inbound publik: tidak ada endpoint Ruijie live yang diekspos ke internet (`/ruijie/*` diblokir `404` pada `api.biconnect.click`).
  - Inbound admin (melalui Access + Basic Auth): `GET /api/admin/ruijie-readiness`, `GET /api/admin/network-devices`, `GET /api/admin/network-clients` (seluruhnya `MOCK`/`DRY_RUN`).
  - Outbound client: [`backend/app/integrations/ruijie_open_api/`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/client.py) saat ini dikunci `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`.
