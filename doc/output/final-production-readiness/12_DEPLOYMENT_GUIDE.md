# 12. Deployment Guide & Permanent Domain Setup

## 1. Target Production Architecture
- **Canonical Production Domain:** `api.biconnect.id`
- **Customer Portal:** `https://biconnect.id`
- **Reverse Proxy / Ingress Options:**
  1. Cloudflare Named Tunnel (`cloudflared` daemon pointing to `http://127.0.0.1:8792`).
  2. Nginx / Caddy reverse proxy with Let's Encrypt automated TLS certificate.
  3. Docker Compose multi-container deployment (`deploy/docker-compose.prod.yaml`).

---

## 2. Cloudflare Named Tunnel Setup (`api.biconnect.id`)
1. **Install cloudflared on host:**
   ```powershell
   # Windows
   winget install Cloudflare.cloudflared
   ```
2. **Authenticate with Cloudflare:**
   ```bash
   cloudflared tunnel login
   ```
3. **Create the tunnel:**
   ```bash
   cloudflared tunnel create biconnect-prod
   ```
4. **Route DNS record:**
   ```bash
   cloudflared tunnel route dns biconnect-prod api.biconnect.id
   ```
5. **Configure tunnel (`deploy/cloudflared/config.yml`):**
   ```yaml
   tunnel: <TUNNEL_UUID>
   credentials-file: /etc/cloudflared/<TUNNEL_UUID>.json

   ingress:
     - hostname: api.biconnect.id
       service: http://127.0.0.1:8792
     - service: http_status:404
   ```
6. **Install as background service:**
   ```bash
   cloudflared service install
   ```

---

## 3. Webhook Registration with Permanent Domain
Once `api.biconnect.id` is active:
1. **API.CO.ID Dashboard:**
   - Inbound Webhook URL:
     `https://api.biconnect.id/webhooks/api-co-id/native`
2. **DOKU Merchant Dashboard:**
   - Payment Notification URL:
     `https://api.biconnect.id/api/v1/payments/doku/notify`

---

## 4. Service Supervision Options

### Option A: Systemd (Linux Production Host)
Copy `deploy/systemd/biconnect.service` to `/etc/systemd/system/biconnect.service`:
```bash
sudo systemctl daemon-reload
sudo systemctl enable biconnect
sudo systemctl start biconnect
sudo systemctl status biconnect
```

### Option B: PM2 (Windows / Linux)
```bash
pm2 start deploy/pm2/ecosystem.config.js
pm2 save
pm2 startup
```

### Option C: Standalone Python (Current Workspace)
```powershell
$env:PYTHONPATH="backend"
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8792 --log-level info
```
