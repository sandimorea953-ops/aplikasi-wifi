# BICONNECT — DEPLOYMENT, BACKUP & SRE OPERATIONAL RUNBOOK

**Document ID**: `BICONNECT-DOC-RUNBOOK-01`  
**Date**: 4 November 2026  
**Author**: DevOps & Site Reliability Engineering Lead  
**Status**: APPROVED & VERIFIED ON WINDOWS WORKSPACE  

---

## 1. PRE-REQUISITES & ENVIRONMENT SETUP

### 1.1. System Requirements
- **OS**: Windows Server 2022 / Windows 11 / Linux Ubuntu 22.04 LTS
- **Runtime**: Python 3.12+ (tested on Python 3.13)
- **Virtualenv**: `backend\.venv` with all dependencies installed (`fastapi`, `uvicorn`, `sqlalchemy`, `pydantic`, `httpx`, `psycopg`)
- **Gateway**: Ruijie Reyee EG310GH-P-E
- **WhatsApp Provider**: API.CO.ID with registered sender `+6285121114667`

---

## 2. PRODUCTION & PILOT SERVICE LAUNCH

### 2.1. Menjalankan Server & HTTPS Webhook Ingress
Untuk menjalankan backend Uvicorn terintegrasi bersama HTTPS tunnel Cloudflare:
```powershell
backend\.venv\Scripts\python.exe -u backend\scripts\run_meta_tunnel.py start --port 8792 --timeout 86400
```
- Menjalankan Uvicorn pada `127.0.0.1:8792`.
- Membuka Cloudflare Quick Tunnel secara otomatis.
- Mengaktifkan `ReminderSchedulerWorker` di background.
- Mencatat status operasional ke `.private/meta_public_webhook_status.json`.

### 2.2. Verifikasi Status Webhook Ingress
Uji ketersediaan endpoint publik API.CO.ID Native menggunakan PowerShell:
```powershell
Invoke-RestMethod -Uri "https://<TUNNEL_DOMAIN>/webhooks/api-co-id/native" -Method GET
```
**Respons yang Diharapkan (HTTP 200)**:
```json
{
  "status": "ready",
  "service": "BiConnect API.CO.ID Native Webhook",
  "sender_configured": true,
  "secret_configured": true,
  "mode": "PILOT",
  "outbound_limit_mode": "UNLIMITED",
  "reminder_scheduler": {
    "is_running": true,
    "total_cycles": 100
  }
}
```

---

## 3. PROSEDUR BACKUP & RESTORE DATABASE

### 3.1. Backup Berkala SQLite Customer Vault
Database utama pilot berada di:
`C:\Users\CYBORG\BiConnect\.private\customer_vault.sqlite`

Jalankan script pencadangan snapshot:
```powershell
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
Copy-Item "C:\Users\CYBORG\BiConnect\.private\customer_vault.sqlite" `
          "C:\Users\CYBORG\BiConnect\.private\backups\customer_vault_$timestamp.sqlite"
```

### 3.2. Prosedur Migrasi Aman ke PostgreSQL
Jika PostgreSQL produksi telah aktif pada host:
1. Pastikan URL PostgreSQL terkonfigurasi di `backend/.env` (`BICONNECT_DATABASE_URL`).
2. Uji coba dengan mode *dry-run* terlebih dahulu:
   ```powershell
   backend\.venv\Scripts\python.exe backend\scripts\migrate_customer_vault_to_postgres.py --dry-run
   ```
3. Eksekusi migrasi data lengkap:
   ```powershell
   backend\.venv\Scripts\python.exe backend\scripts\migrate_customer_vault_to_postgres.py
   ```
   *Script bersifat idempoten (`ON CONFLICT DO NOTHING / UPDATE`) dan dapat dijalankan berulang tanpa duplikasi.*

---

## 4. REKOMENDASI HOSTING PERMANEN (ROADMAP PRODUKSI)

Cloudflare Quick Tunnel (`trycloudflare.com`) adalah sarana uji coba development/pilot. Untuk penyebaran produksi permanen berskala penuh:
1. **Domain Otoritatif**: Gunakan domain resmi (misal: `webhook.biconnect.id`).
2. **Reverse Proxy & SSL**: Nginx / Caddy dengan sertifikat SSL Let's Encrypt atau Cloudflare Tunnel Enterprise bertoken permanen (`cloudflared service install`).
3. **Supervisor Layanan**: Konfigurasikan Uvicorn sebagai layanan sistem (systemd service pada Linux atau NSSM Windows Service pada Windows Server) dengan auto-restart on failure.
