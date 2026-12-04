# BiConnect Admin Authentication Diagnosis, Fix, Deployment & Rotation Guide

- **Tanggal Verifikasi:** 10–11 November 2026 (`Asia/Jakarta` / UTC)
- **Domain Publik Admin:** `https://admin.biconnect.click`
- **Target VPS:** `139.190.99.196` (Ubuntu 24.04.4 LTS)
- **Release Sebelumnya:** `v2026.11.10-admin-auth-fix` (rollback target di `/opt/biconnect/previous`)
- **Release Aktif:** `v2026.11.10-admin-auth-fix-r2` (`/opt/biconnect/current`)
- **Status Proteksi Produksi:** `STOP_SALE` tetap aktif (`HTTP 503`), Cloudflare Access tetap aktif (`teamName: holy-flower-ec42`), DOKU sandbox / WhatsApp MOCK / Ruijie mock, SQLite vault (`orders=0, vouchers=0`), dan `/etc/biconnect/biconnect.env` tidak diubah.

---

## 1. Akar Masalah (Root Cause) & Bukti Log VPS

Investigasi log Nginx (`/var/log/nginx/access.log`), `cloudflared` (`journalctl -u cloudflared`), dan Chromium/Edge wire probe menemukan **tiga faktor penyebab gabungan**:

### A. Browser Operator Masih Menjalankan Bundle Lama (Stale Cache) Sebelum Deploy Fix
Bukti kronologis pada `/var/log/nginx/access.log`:
1. **`10/Nov/2026:23:06:32 +0700`** (17 menit sebelum deploy `v2026.11.10-admin-auth-fix` pada `23:24:04 +0700`), browser `Chrome/156.0.0.0` memuat `GET /?utm_source=chatgpt.com` dan mengambil aset **lama**:
   - `/assets/index-Dnkv37-F.js` (`326.646` B, masih menggunakan `credentials: 'omit'`)
   - `/assets/index-BhTwfqBw.css` (`31.992` B)
2. **`10/Nov/2026:23:24:04 +0700`**, release `v2026.11.10-admin-auth-fix` (`index-Bo_rloIy.js`, `325.380` B, `credentials: "same-origin"`) berhasil dideploy di VPS.
3. **`11/Nov/2026:00:12:02 +0700`** (lebih dari 36 menit setelah deploy dan restart backend `23:35:51`), sesi `Chrome/156.0.0.0` meminta `/assets/index-BhTwfqBw.css` (**hash CSS lama**). Antara `23:24:04` dan `00:27:40 +0700`, **tidak ada satu pun request `Chrome/156.0.0.0` yang mengambil `GET /` atau `GET /assets/index-Bo_rloIy.js`**. Artinya tab/cache browser masih menjalankan JS lama (`index-Dnkv37-F.js`) dengan `credentials: 'omit'`.
4. **`11/Nov/2026:00:14:10 +0700`**, navigasi langsung di address bar browser ke `GET /api/admin/me?utm_source=chatgpt.com` berhasil melewati Cloudflare Access lalu mencapai backend FastAPI tanpa header `Authorization: Basic`, sehingga backend merespons **`401 Unauthorized`** (`"Invalid admin credentials"`). Ini justru membuktikan tunnel `cloudflared` + cookie sesi Access di browser bekerja untuk navigasi langsung, dan backend Basic Auth memang aktif.

### B. Fallback SPA Nginx Menyamarkan Aset Lama yang Hilang dengan `HTTP 200`
Pada konfigurasi [deploy/nginx/biconnect-admin.conf](file:///C:/Users/CYBORG/BiConnect/deploy/nginx/biconnect-admin.conf), blok `location / { try_files $uri $uri/ /index.html; }` ikut menangkap `/assets/*` yang sudah dihapus pada rilis baru. Akibatnya, permintaan `/assets/index-BhTwfqBw.css` pada `00:12:02` menerima **`HTTP 200`** berisi `index.html` terkompresi (`347` B gzipped), bukan `404 Not Found`.

### C. Penanganan Redirect Cloudflare Access (`redirect: 'error'`) pada `fetch()` di `api.ts`
Sebelum perbaikan `r2`, [admin-dashboard/src/lib/api.ts](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/lib/api.ts) memakai `redirect: 'error'`:
- Ketika cookie `CF_Authorization` belum ada atau kedaluwarsa saat XHR `fetch('/api/admin/me')`, Cloudflare Access merespons `HTTP 302` ke `https://holy-flower-ec42.cloudflareaccess.com/cdn-cgi/access/login/admin.biconnect.click?...`.
- Dengan `redirect: 'error'`, browser langsung menggagalkan `fetch` menjadi `TypeError: Failed to fetch` (`net::ERR_FAILED`), sehingga penyebab `302` Access tersembunyi di balik pesan error umum dan header `Cookie` maupun `Authorization` tidak terlihat pada hop tujuan redirect `cloudflareaccess.com`.

### D. Status Tunnel `cloudflared`
Berdasarkan `journalctl -u cloudflared` (`22:20:35 +0700`, PID `19002`, 4 koneksi QUIC `sin11`/`cgk02`), ingress aktif yang terpasang saat ini memetakan:
- `admin.biconnect.click` → `http://127.0.0.1:8793` dengan verifikasi Access JWT (`required: true`, `teamName: holy-flower-ec42`, `audTag: d66a1f475e8faddb32fce4f919c7d7770a2b3ce0e0408cd1d440159584e6bc7b`).
- Catch-all → `http_status:404` (`api.biconnect.click` belum masuk ingress tunnel aktif, namun tidak diubah sesuai batasan tugas).

---

## 2. Alur Request Saat Halaman Pertama Dimuat vs Submit Login

1. **Pemuatan Awal (`!loggedIn` di [admin-dashboard/src/App.tsx](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/App.tsx#L1-L227)):**
   - Merender form `<Login />` saja.
   - **0 request otomatis** ke `/api/admin/*` (terbukti lewat wire probe Chromium: `INITIAL_LOAD_API_CALLS: []`).
2. **Submit Form Login ([`login()`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/App.tsx) -> [`get('/me')`](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/lib/api.ts#L1-L118)):**
   - Inisiator: event submit form login oleh operator (bukan fetch otomatis saat mount).
   - Method & Path: `GET /api/admin/me` (relative same-origin).
   - Opsi `fetch`: `credentials: 'same-origin'`, `cache: 'no-store'`, `redirect: 'manual'`, dan header `Authorization: Basic ...` (disimpan hanya di memori modul, tanpa `localStorage`/`sessionStorage`/`cookie`).
   - Klasifikasi Respons di `adminFetch` / `adminPost`:
     - **`response.type === 'opaqueredirect'` atau status `300..399`:** dilempar sebagai `ApiError(302)` dengan pesan `"Sesi Cloudflare Access belum aktif atau kedaluwarsa. Muat ulang halaman untuk login Access."` (tidak mengikuti redirect lintas origin).
     - **`401 Unauthorized`:** dilempar sebagai `ApiError(401)` dengan pesan sesi/kredensial tidak valid (tetap terpisah dari `302`).
     - **`429` / `503`:** ditangani eksplisit tanpa menebak status login.

---

## 3. File yang Diubah

1. [admin-dashboard/src/lib/api.ts](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/src/lib/api.ts) — Pemusatan helper `adminFetch` / `adminPost` dengan `credentials: 'same-origin'`, `cache: 'no-store'`, `redirect: 'manual'`, deteksi eksplisit `opaqueredirect`/`3xx` ke `ApiError(302)` terpisah dari `401`/`429`/`503`, serta kompatibilitas TypeScript Node `--experimental-strip-types`.
2. [admin-dashboard/unit/api.test.ts](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/unit/api.test.ts) — Unit test baru untuk seluruh 8 endpoint `/api/admin/*`, `credentials: 'same-origin'`, `cache: 'no-store'`, `redirect: 'manual'`, pengiriman `Authorization: Basic`, pembedaan `opaqueredirect`/`302` vs `401`, `clearCredentials`, dan guard regex agar `credentials: 'omit'` tidak muncul kembali.
3. [admin-dashboard/package.json](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/package.json) — Menambahkan `unit/api.test.ts` ke skrip `test:unit`.
4. [admin-dashboard/tests/admin.spec.ts](file:///C:/Users/CYBORG/BiConnect/admin-dashboard/tests/admin.spec.ts#L229-L271) — Pengujian Playwright E2E untuk memverifikasi `0` request `/api/admin/*` saat initial load, pengiriman cookie `CF_Authorization` + `Authorization: Basic` saat submit, penanganan `401`, dan penanganan `302` Access tanpa redirect lintas origin.
5. [deploy/nginx/biconnect-admin.conf](file:///C:/Users/CYBORG/BiConnect/deploy/nginx/biconnect-admin.conf#L1-L41) — Menambahkan `location ^~ /assets/ { try_files $uri =404; }` agar aset JS/CSS lama yang tidak ada mengembalikan `404` asli, bukan fallback `index.html`.

---

## 4. Hasil Pengujian Aktual (Setelah Perubahan Final)

| Pengujian / Pemeriksaan | Lingkup | Hasil Aktual |
| --- | --- | --- |
| `npm --prefix admin-dashboard run typecheck` | TypeScript frontend (`tsc --noEmit`) | **PASS** (exit 0) |
| `npm --prefix admin-dashboard run lint` | ESLint frontend | **PASS** (exit 0) |
| `npm --prefix admin-dashboard run check:bundle` | Audit kebocoran rahasia pada `dist/` | **PASS** (4 artefak teks dipindai, tanpa kredensial/file privat) |
| `npm --prefix admin-dashboard run test:unit` | Unit test kontrak, format, devices, API auth | **35/35 PASS, 0 FAIL, 0 SKIP** |
| `npm --prefix admin-dashboard test` | Playwright E2E (`desktop`, `mobile`, `tablet`) | **72/72 PASS, 0 FAIL, 0 SKIP** (`36.3s`) |
| `node .../scratch/probe_browser_wire.mjs` | Wire probe Microsoft Edge headless terhadap `dist/` | **PASS** (`INITIAL_LOAD_API_CALLS: []`, `SUBMIT` mengirim `Authorization: Basic` + cookie `CF_Authorization`, pesan `401` dan `302` terpisah, `PAGE_ERRORS: []`) |
| `python -m unittest discover -s tests -p test_admin.py -v` | Backend unit & auth test suite | **16 PASS (`AdminTests`), 16 SKIP (`PostgreSQLAdminTests`: PostgreSQL test URL not configured), 0 FAIL** (`18.539s`) |
| `python deploy/scripts/dry_run_ubuntu_vps.py` | Dry-run konfigurasi Ubuntu VPS | **14/14 PASS** |
| Verifikasi SQLite vault lokal | `.private/customer_vault.sqlite` | **PASS** (`size=106496`, `integrity=ok`, `tables=9`, SHA-256 tidak berubah: `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`) |

---

## 5. Status Deployment Atomik, Backup, Rollback & Verifikasi Origin VPS

Deployment ke VPS `139.190.99.196` selesai tanpa mengubah backend, database, password admin, Cloudflare Access, tunnel, atau `STOP_SALE`:

- **Backup & Verifikasi Restore SQLite Pra-Deploy:**
  - Snapshot: `/var/backups/biconnect/customer_vault_20261110_173757.sqlite.gz` (SHA-256 `586d34ba660b1e4768f250420576fec0fe18edf5320e23a419956a66ce43bc50`)
  - Restore sandbox terisolasi: `VERIFIED RESTORE: integrity=ok, tables=14, orders=0, vouchers=0`
- **Integritas Release `v2026.11.10-admin-auth-fix-r2`:**
  - Diff terhadap `backend/` dari rilis sebelumnya: `BACKEND_DIFF=NONE_IDENTICAL`
  - `dist/index.html` SHA-256: `ed893d65734af9e41f50aba0e094bf40c1d73a2fa83b9cacfbb3341a3af5924b`
  - `dist/assets/index-Dxx7vFFX.js` SHA-256: `cfc28a6195d1d73dcd90ffccf9de1a6c5694f9d7a6bae5f396f78417b058ef6d`
- **Pengujian Rollback & Re-Aktivasi:**
  - `rollback.sh` diuji aktif ke `/opt/biconnect/releases/v2026.11.10-admin-auth-fix` (`ROLLBACK_JS=/assets/index-Bo_rloIy.js`) + `healthcheck.sh` **PASS**.
  - Symlink diaktifkan kembali ke `/opt/biconnect/releases/v2026.11.10-admin-auth-fix-r2` (`previous -> v2026.11.10-admin-auth-fix`) + `healthcheck.sh` **PASS**.
- **Smoke Test Origin & Nginx (`127.0.0.1:8793` / `127.0.0.1:8792`):**
  - JS yang dilayani Nginx `/`: `/assets/index-Dxx7vFFX.js` (`HTTP 200`, SHA-256 identik dengan build lokal, memuat `credentials:"same-origin"`, `redirect:"manual"`, `credentials:"omit"` count `0`)
  - Aset CSS lama `/assets/index-BhTwfqBw.css`: **`HTTP 404`**
  - Nginx HTTPS-forwarded `/api/admin/me` (tanpa Basic Auth & Basic Auth salah): **`HTTP 401`**
  - Direct loopback backend `127.0.0.1:8792` tanpa header HTTPS: **`HTTP 403`**
  - Pembelian publik `STOP_SALE`: **`HTTP 503`**
- **Pemeriksaan Publik HTTPS Tanpa Cookie Access (`curl`):**
  - `GET https://admin.biconnect.click/` -> **`HTTP 302`** ke `https://holy-flower-ec42.cloudflareaccess.com/cdn-cgi/access/login/admin.biconnect.click?...`
  - `GET https://admin.biconnect.click/assets/index-Dxx7vFFX.js` -> **`HTTP 302`** ke Cloudflare Access login
  - `GET https://admin.biconnect.click/api/admin/me` -> **`HTTP 302`** ke Cloudflare Access login
- **Immutabilitas Pasca-Deploy:**
  - `ENV_UNCHANGED=YES`, `CLOUDFLARED_UNCHANGED=YES`, `VAULT_INTEGRITY=ok`, `VAULT_COUNTS=0|0`, seluruh layanan aktif (`SERVICES=active active active active active`).

> **Penting:** Validasi login penuh (Cloudflare Access + Basic Auth `biconnect_ops` -> `HTTP 200` atau `HTTP 401` apabila password lama tidak cocok) **belum** dilakukan di browser publik karena sesi Cloudflare Access interaktif dimiliki oleh operator.

---

## 6. Langkah Verifikasi Akhir di Browser Operator

1. Buka tab baru ke `https://admin.biconnect.click`, lalu tekan **`Ctrl + Shift + R`** (atau DevTools -> **Network** -> centang **Disable cache** lalu reload) agar browser tidak memakai cache `index-Dnkv37-F.js`.
2. Selesaikan autentikasi Cloudflare Access terlebih dahulu bila diminta.
3. Pada DevTools tab **Network**:
   - Pastikan HTML utama memuat skrip **`/assets/index-Dxx7vFFX.js`** (bukan `index-Dnkv37-F.js` maupun `index-Bo_rloIy.js`).
   - Pastikan sebelum form login disubmit, **tidak ada** request ke `/api/admin/*`.
4. Masukkan username `biconnect_ops` dan password admin, lalu submit form login:
   - Pastikan request **`GET /api/admin/me`** muncul dari inisiator script dashboard (`fetch`).
   - Pada tab **Headers**, pastikan **kedua** header berikut terkirim oleh browser ke origin `admin.biconnect.click`:
     - `Cookie` berisi `CF_Authorization=...`
     - `Authorization: Basic ...`
5. Interpretasi hasil:
   - Jika `GET /api/admin/me` berstatus **`200`**, login berhasil penuh.
   - Jika `GET /api/admin/me` berstatus **`401`**, cookie Access + header Basic sudah sampai ke backend dengan benar, dan artinya password yang dimasukkan tidak cocok dengan `BICONNECT_ADMIN_PASSWORD_HASH` di VPS — jalankan prosedur rotasi password interaktif di Bagian 7 tanpa mengirimkan password lewat chat.
   - Jika muncul pesan `"Sesi Cloudflare Access belum aktif atau kedaluwarsa..."`, muat ulang halaman (`F5`) untuk memperbarui sesi Cloudflare Access.

---

## 7. Prosedur Rotasi Password `biconnect_ops` yang Aman & Interaktif (Jangan Bagikan Password di Chat)

Prosedur ini dijalankan langsung oleh operator lewat SSH interaktif (`ssh -t`), membaca password secara tersembunyi melalui `getpass`, menjaga `BICONNECT_ADMIN_USERNAME=biconnect_ops`, mempertahankan izin `/etc/biconnect/biconnect.env` (`0600 root:root`), dan tidak menyentuh SQLite maupun konfigurasi lainnya:

```bash
ssh -t -i "C:\Users\CYBORG\.ssh\biconnect_ed25519" biconnectadmin@139.190.99.196
```

Setelah masuk shell VPS, jalankan:

```bash
sudo bash -c '
set -euo pipefail
ENV_FILE="/etc/biconnect/biconnect.env"
BACKUP_DIR="/root/biconnect_env_backups"
mkdir -p "$BACKUP_DIR" && chmod 0700 "$BACKUP_DIR"
BAK_FILE="$BACKUP_DIR/biconnect.env.$(date +%Y%m%d_%H%M%S)"
install -m 0600 -o root -g root "$ENV_FILE" "$BAK_FILE"
echo "Backup tersimpan (0600 root:root): $BAK_FILE"

PYTHONPATH=/opt/biconnect/current/backend /opt/biconnect/venv/bin/python - << "PY"
import getpass, os, sys
from app.core.admin_auth import hash_admin_password

p1 = getpass.getpass("Password admin baru (>= 12 karakter): ")
p2 = getpass.getpass("Ulangi password admin baru: ")
if p1 != p2:
    sys.exit("GAGAL: Konfirmasi password tidak cocok.")
if len(p1) < 12 or any(c in p1 for c in ("\r", "\n", "\x00")):
    sys.exit("GAGAL: Password harus >= 12 karakter tanpa newline/null.")

new_hash = hash_admin_password(p1)
env_path = "/etc/biconnect/biconnect.env"
with open(env_path, "r", encoding="utf-8") as fh:
    lines = fh.readlines()

updated = False
out = []
for line in lines:
    if line.startswith("BICONNECT_ADMIN_PASSWORD_HASH="):
        out.append(f"BICONNECT_ADMIN_PASSWORD_HASH={new_hash}\n")
        updated = True
    else:
        out.append(line)
if not updated:
    out.append(f"BICONNECT_ADMIN_PASSWORD_HASH={new_hash}\n")

tmp_path = env_path + ".tmp"
fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
try:
    os.write(fd, "".join(out).encode("utf-8"))
    os.fsync(fd)
finally:
    os.close(fd)
os.chown(tmp_path, 0, 0)
os.chmod(tmp_path, 0o600)
os.replace(tmp_path, env_path)
print("BICONNECT_ADMIN_PASSWORD_HASH berhasil diperbarui (izin 0600 root:root).")
PY

systemctl restart biconnect-backend
sleep 2
/opt/biconnect/current/deploy/scripts/healthcheck.sh
'
```

Setelah selesai:
1. Lakukan hard reload pada `https://admin.biconnect.click` dan login sebagai `biconnect_ops` dengan password baru.
2. Catat fakta bahwa rotasi tidak menampilkan plaintext maupun hash di terminal, dan jangan menyisakan salinan plaintext password di riwayat chat atau clipboard publik.
