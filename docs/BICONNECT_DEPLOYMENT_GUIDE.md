# BiConnect — Production Deployment Guide (v1.0.0-RC1)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Document Version:** 1.0.0-RC1  
**Target:** DevOps, SRE & Infrastructure Engineers  
**Date:** 2026-11-02  

---

## 1. Arsitektur Deployment Produksi

Arsitektur produksi BiConnect menggunakan stack 3-tier terisolasi yang diorkestrasi via Docker Compose:

```
[Internet: Klien WhatsApp & Pengguna Web]
                    |
                    v
    +-------------------------------+
    |  biconnect-gateway (Caddy)    |  <-- Port 80, 443 (TLS 1.3 / HTTP/3)
    |  * Rate Limiting & HSTS       |
    |  * Route /admin* -> SPA Admin |
    |  * Route / -> SPA Public Web  |
    |  * Reverse Proxy -> Backend   |
    +---------------+---------------+
                    |
                    | biconnect_web_network
                    v
    +-------------------------------+
    |  biconnect-backend (FastAPI)  |  <-- Port 8000 (Internal, Non-Root appuser)
    |  * Webhook Ingestion Gate     |
    |  * Stateful FSM Router        |
    |  * Mount /app/.private Volume |  <-- Persistent SQLite Inbox
    +---------------+---------------+
                    |
                    | biconnect_internal_network (internal: true)
                    v
    +-------------------------------+
    |  biconnect-postgres (PG 17)   |  <-- Port 5432 (Terisolasi dari Internet)
    |  * Volume postgres_data       |
    +-------------------------------+
```

*Catatan Penting Arsitektur:* Modul `whatsapp-bot/bridge` (Baileys) **secara sengaja dikeluarkan dari konfigurasi produksi** karena BiConnect menggunakan API.CO.ID via Webhook resmi. Menjalankan Baileys secara paralel pada nomor bisnis yang sama akan menimbulkan konflik soket dan risiko balasan ganda.

---

## 2. Rute Webhook Resmi & Reverse Proxy

FastAPI secara kanonikal melayani rute webhook pada:
- **Rute Kanonikal:** `POST /webhooks/api-co-id/native`
- **Rute Alias (Kompatibilitas):** `POST /webhook/api-co-id/native`

Keduanya aktif dan dipetakan oleh Caddy dan Nginx menuju backend port 8000 dengan proteksi tanda tangan HMAC-SHA256 (`X-Hub-Signature-256` / `X-Webhook-Signature`).

---

## 3. Langkah-Langkah Deployment Produksi

### Langkah 1: Kloning & Persiapan Direktori
```bash
git clone https://github.com/your-org/BiConnect.git /opt/biconnect
cd /opt/biconnect
```

### Langkah 2: Build Frontend Assets
Sebelum menjalankan kontainer gateway, pastikan bundle frontend telah dibuild:
```bash
# Build Admin Dashboard
cd admin-dashboard && npm ci && npm run build && cd ..

# Build Public Web Portal
cd public-web && npm ci && npm run build && cd ..
```

### Langkah 3: Konfigurasi Environment Produksi
Salin template dan isi kredensial produksi:
```bash
cp deploy/production.env.example deploy/production.env
chmod 600 deploy/production.env
nano deploy/production.env
```

**Generate Kunci Kriptografis Mandiri:**
```bash
# 1. Kunci Enkripsi Fernet untuk antrian asinkron
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# 2. Secret Key untuk JWT / sesi admin
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

# 3. Password acak untuk PostgreSQL
openssl rand -base64 32
```

### Langkah 4: Validasi Pra-Deployment (Dry-Run Audit)
Jalankan audit konfigurasi untuk memastikan tidak ada kesalahan konfigurasi atau kebocoran kunci:
```powershell
.\biconnect.ps1 deploy-check
# atau: pwsh deploy/scripts/dry_run_deploy.ps1
```
*Pastikan hasil audit menunjukkan: `DEPLOYMENT READINESS VERDICT: DEPLOYMENT_DRY_RUN_PASS` (13/13 Checks Passed).*

### Langkah 5: Bangun & Jalankan Kontainer Produksi
```bash
docker compose -f deploy/docker-compose.prod.yaml up -d --build
```

### Langkah 6: Eksekusi Migrasi Database (Alembic Head)
Pastikan skema database terinisialisasi pada revisi `0014`:
```bash
docker exec -i biconnect-backend alembic upgrade head
```

### Langkah 7: Verifikasi Status & Healthcheck
```bash
# Periksa status seluruh kontainer
docker compose -f deploy/docker-compose.prod.yaml ps

# Periksa healthcheck internal backend
docker exec -i biconnect-backend curl -s http://127.0.0.1:8000/health
# Response: {"status":"ok"}

# Periksa endpoint publik melalui reverse proxy
curl -s https://api.biconnect.click/health
```

---

## 4. Prosedur Pencadangan & Pemulihan (Hot DR)

### 4.1 Pencadangan Harian (Automated Hot Backup)
Jalankan pencadangan aman biner dengan verifikasi SHA256 otomatis:
```powershell
& deploy\scripts\backup.ps1 -RetentionDays 14
# Linux Bash: bash deploy/scripts/backup.sh
```
File backup disimpan di `deploy/backups/biconnect_dump_<dbname>_<timestamp>.sql.gz`.

### 4.2 Pemulihan Bencana (Disaster Recovery Restore)
Untuk memulihkan database secara utuh ke kontainer target:
```powershell
& deploy\scripts\restore.ps1 -BackupFile deploy\backups\biconnect_dump_biconnect_prod_20261102_090452.sql.gz
# Linux Bash: bash deploy/scripts/restore.sh deploy/backups/...
```
Skrip memvalidasi checksum integritas SHA256, memutuskan sesi aktif, membuat database bersih, dan merestore seluruh tabel secara aman via `docker cp`.

---

## 5. Rollback & Penanganan Gangguan

Jika terjadi anomali saat pembaruan versi:
1. Kembalikan image kontainer backend ke versi stabil sebelumnya:
   ```bash
   docker compose -f deploy/docker-compose.prod.yaml down backend
   docker tag biconnect-backend:previous biconnect-backend:rc1
   docker compose -f deploy/docker-compose.prod.yaml up -d backend
   ```
2. Volume PostgreSQL (`postgres_data`) dan volume antrian privat (`backend_private`) bersifat persisten dan tidak akan terhapus saat kontainer dihentikan atau direstart.
