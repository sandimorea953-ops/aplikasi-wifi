# 11. DEPLOYMENT RUNBOOK — BICONNECT

**Date:** 2026-11-08  
**Target Environment:** Windows 11 / Sandbox & Pilot  
**Audience:** DevOps Engineers & System Operators

---

## 1. Prerequisites & Environment Setup

1. **Operating System:** Windows 11 Pro / Enterprise (64-bit).
2. **Python Runtime:** Python 3.13 installed in `backend/.venv`.
3. **Tunnel Utility:** `.private/cloudflared.exe` present in workspace.
4. **Environment Variables:** Defined in `.env` (root workspace) and `backend/.env`.

---

## 2. Standard Service Lifecycle Operations

### A. Starting the Complete BiConnect Sandbox Stack

To start the isolated Uvicorn server and the Cloudflare tunnel in a single coordinated command:
```powershell
# From project root (C:\Users\CYBORG\BiConnect)
backend\.venv\Scripts\python.exe backend/scripts/run_doku_webhook_server.py --port 8792 --run-seconds 86400
```
- This script automatically:
  1. Detects port 8792; starts Uvicorn if not listening.
  2. Sets `BICONNECT_VAULT_DB_PATH` to `.private/sandbox_test_vault.sqlite`.
  3. Launches `.private/cloudflared.exe` proxying to `http://127.0.0.1:8792`.
  4. Discovers the active `https://<random>.trycloudflare.com` URL.
  5. Writes current connection details to `.private/doku_active_tunnel.json`.

### B. Graceful Shutdown
To shut down the server and tunnel cleanly without terminating unrelated processes:
```powershell
# Create stop request file
New-Item -Path .private\doku_webhook_server.stop -ItemType File -Force
```
Or directly terminate specific background processes:
```powershell
Get-Process | Where-Object { $_.ProcessName -eq 'cloudflared' -or ($_.ProcessName -eq 'python' -and $_.Path -like '*BiConnect*') } | Stop-Process -Force
```

### C. Port Conflict Resolution
If port 8792 is already occupied by a stale process:
```powershell
$conn = Get-NetTCPConnection -LocalPort 8792 -ErrorAction SilentlyContinue
if ($conn) {
    Stop-Process -Id $conn.OwningProcess -Force
    Write-Host "Port 8792 freed (PID: $($conn.OwningProcess))."
}
```

---

## 3. Webhook Health Probes

Verify endpoint health immediately after startup:
```powershell
# 1. WhatsApp Ingress Probe (Expect HTTP 200 OK)
backend\.venv\Scripts\python.exe -c "import httpx, json; d = json.load(open('.private/doku_active_tunnel.json')); r = httpx.get(d['public_base_url'] + '/webhooks/api-co-id/native'); print('WhatsApp GET:', r.status_code)"

# 2. DOKU Ingress Probe (Expect HTTP 403 Forbidden for unsigned POST)
backend\.venv\Scripts\python.exe -c "import httpx, json; d = json.load(open('.private/doku_active_tunnel.json')); r = httpx.post(d['public_base_url'] + '/api/v1/payments/doku/notify'); print('DOKU POST:', r.status_code)"
```

---

## 4. Manual Payment Reconciliation Trigger

To manually trigger reconciliation for an individual order:
```powershell
backend\.venv\Scripts\python.exe -c "import sys; from pathlib import Path; sys.path.insert(0, 'backend'); from app.core.config import get_settings; from app.domain.customer_store import CustomerDataStore; from app.services.doku_reconciliation import DokuReconciliationService; s = get_settings(); db = CustomerDataStore(db_path=Path('.private/sandbox_test_vault.sqlite')); rec = DokuReconciliationService(settings=s, store=db); print(rec.reconcile_order('ORD-SBX-322546D3', notify_whatsapp=True))"
```

---

## 5. Database Backup & Disaster Recovery

### Creating a Safe Database Backup
```powershell
$date = Get-Date -Format "yyyyMMdd_HHmmss"
Copy-Item .private\customer_vault.sqlite ".private\backups\customer_vault_backup_$date.sqlite"
Write-Host "Backup created: customer_vault_backup_$date.sqlite"
```

### Verifying Database Integrity
```powershell
backend\.venv\Scripts\python.exe -c "import sqlite3; conn = sqlite3.connect('.private/customer_vault.sqlite'); print(conn.cursor().execute('PRAGMA integrity_check;').fetchall())"
```
Expect output: `[('ok',)]`
