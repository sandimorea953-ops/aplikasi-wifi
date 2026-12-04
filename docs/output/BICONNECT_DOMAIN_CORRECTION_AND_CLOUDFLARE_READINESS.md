# BICONNECT — DOMAIN CORRECTION (`biconnect.click`) & CLOUDFLARE READINESS REPORT

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**VPS:** `biconnectadmin@139.190.99.196` (Ubuntu 24.04.4 LTS, active release `v2026.11.10-safe-staging`)  
**Canonical Production Domains:**
- Main website: `biconnect.click`
- Backend API & Webhooks: `api.biconnect.click` -> `http://127.0.0.1:8792`
- Admin Dashboard: `admin.biconnect.click` -> `http://127.0.0.1:8793`

---

## 1. Domain Registration, Registrar/RDAP & Authoritative DNS Audit (`biconnect.click`)

Unlike the previously referenced `biconnect.id` (which returned PANDI RDAP `404 Domain Not Found`), **`biconnect.click` IS REGISTERED, ACTIVE, AND ALREADY DELEGATED TO CLOUDFLARE**:

| Source | Query / Endpoint | Observed Result |
|---|---|---|
| **IANA RDAP Bootstrap** | `https://data.iana.org/rdap/dns.json` | Authoritative `.click` RDAP: `https://rdap.registry.click/rdap/` |
| **Authoritative `.click` RDAP** | `https://rdap.registry.click/rdap/domain/biconnect.click` | **`HTTP 200 OK`** — `ldhName: "biconnect.click"`, `status: ["client transfer prohibited"]`, Registrar: `CV. Rumahweb Indonesia` (handle `1675`), Registered: `2026-10-29T09:04:51.587Z`, Expires: `2027-10-29T09:04:51.587Z`, Last Changed: `2026-11-03T09:05:14.384Z` |
| **Authoritative Nameservers (RDAP + `1.1.1.1` + `8.8.8.8`)** | `NS biconnect.click` | `heidi.ns.cloudflare.com`, `joaquin.ns.cloudflare.com` (SOA: `heidi.ns.cloudflare.com` / `dns.cloudflare.com`) |
| **Main Website DNS & HTTP** | `A`/`AAAA` & `https://biconnect.click` | `A`: `104.21.52.52`, `172.67.195.147`; `AAAA`: `2606:4700:3031::6815:3434`, `2606:4700:3033::ac43:c393`; `HTTP/1.1 200 OK` (`Server: cloudflare`, hardened CSP/headers) |
| **API Subdomain DNS** | `api.biconnect.click` (`1.1.1.1`, `8.8.8.8`, VPS `dig`) | `NXDOMAIN` (awaiting Cloudflare Named Tunnel DNS route) |
| **Admin Subdomain DNS** | `admin.biconnect.click` (`1.1.1.1`, `8.8.8.8`, VPS `dig`) | `NXDOMAIN` (awaiting Zero Trust Access policy + Cloudflare Named Tunnel DNS route) |

---

## 2. Workspace & VPS Domain Reference Correction (`biconnect.id` -> `biconnect.click`)

Updated all active runtime, deployment, reverse-proxy, webhook template, local agent, automated test, and operational runbook/checklist references while intentionally preserving historical audit records and third-party domains untouched:

- **Deployment, Proxy, Ingress & Test Suite:**
  - [`deploy/cloudflared/config.yml.example`](file:///C:/Users/CYBORG/BiConnect/deploy/cloudflared/config.yml.example) (`api.biconnect.click`, `admin.biconnect.click`, `/admin(/.*)?$` -> `http_status:404`)
  - [`deploy/nginx/biconnect-admin.conf`](file:///C:/Users/CYBORG/BiConnect/deploy/nginx/biconnect-admin.conf) (`server_name admin.biconnect.click localhost;`)
  - [`deploy/nginx.conf`](file:///C:/Users/CYBORG/BiConnect/deploy/nginx.conf) (`api.biconnect.click`)
  - [`deploy/production.env.example`](file:///C:/Users/CYBORG/BiConnect/deploy/production.env.example) (`BICONNECT_DOMAIN=api.biconnect.click`, `ACME_EMAIL=admin@biconnect.click`)
  - [`deploy/vps.env.example`](file:///C:/Users/CYBORG/BiConnect/deploy/vps.env.example) (`BICONNECT_DOKU_NOTIFICATION_URL=https://api.biconnect.click/api/v1/payments/doku/notify`)
  - [`deploy/scripts/dry_run_ubuntu_vps.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/dry_run_ubuntu_vps.py#L187-L197) (explicitly asserts `api.biconnect.click` & `admin.biconnect.click` alignment)
  - [`local_agent/agent.py`](file:///C:/Users/CYBORG/BiConnect/local_agent/agent.py#L171) & [`local_agent/README.md`](file:///C:/Users/CYBORG/BiConnect/local_agent/README.md) (`https://api.biconnect.click/network-ai/telemetry/report`)
  - [`backend/tests/test_production_hardening_e2e.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_production_hardening_e2e.py#L326) (`https://api.biconnect.click/network-ai/telemetry/report`)
- **Active Operator Guides & Checklists Updated:**
  - [`docs/BICONNECT_DEPLOYMENT_GUIDE.md`](file:///C:/Users/CYBORG/BiConnect/docs/BICONNECT_DEPLOYMENT_GUIDE.md), [`docs/BICONNECT_FINAL_DEPLOYMENT_RUNBOOK.md`](file:///C:/Users/CYBORG/BiConnect/docs/BICONNECT_FINAL_DEPLOYMENT_RUNBOOK.md), [`docs/DOKU_MERCHANT_ACTIVATION_CHECKLIST.md`](file:///C:/Users/CYBORG/BiConnect/docs/DOKU_MERCHANT_ACTIVATION_CHECKLIST.md), [`docs/output/BICONNECT_DEPLOYMENT_RUNBOOK.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_DEPLOYMENT_RUNBOOK.md), [`docs/output/BICONNECT_OPERATOR_APPROVAL_CHECKLIST.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_OPERATOR_APPROVAL_CHECKLIST.md), [`docs/output/BICONNECT_FINAL_OPERATOR_APPROVAL_CHECKLIST.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_FINAL_OPERATOR_APPROVAL_CHECKLIST.md), [`docs/output/BICONNECT_DOKU_PRODUCTION_READINESS.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_DOKU_PRODUCTION_READINESS.md), [`docs/output/BICONNECT_WHATSAPP_UAT.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_WHATSAPP_UAT.md), [`docs/output/BICONNECT_PRODUCTION_DEPLOYMENT_PACKAGE.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_PRODUCTION_DEPLOYMENT_PACKAGE.md), [`docs/output/BICONNECT_SECURITY_AUDIT.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_SECURITY_AUDIT.md), [`docs/output/BICONNECT_GO_LIVE_SIGNOFF.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_GO_LIVE_SIGNOFF.md).
- **Webhook Target Alignment (Ready Upon Future Activation):**
  - API.CO.ID Native WhatsApp webhook target: `https://api.biconnect.click/webhooks/api-co-id/native`
  - DOKU Checkout / QRIS notification target: `https://api.biconnect.click/api/v1/payments/doku/notify`
  - DOKU SNAP VA notification target: `https://api.biconnect.click/api/v1/payments/doku/snap-va/notify`

---

## 3. VPS Ingress, Nginx, Test & Dry-Run Verification Results

Without repeating backend release deployment or restarting `biconnect-backend` / `biconnect-worker` (both already `active` and `PASS`):

- **VPS Configs Synced:**
  - Updated `/etc/cloudflared/config.yml.template` and `/etc/nginx/sites-available/biconnect-admin.conf` (`nginx -t` OK, `systemctl reload nginx` OK).
  - Checked `/etc/biconnect/biconnect.env`: `ENV_OLD_ID_COUNT=0` (zero `biconnect.id` occurrences).
  - Checked service health: `SERVICES_ACTIVE=active active active active` (`biconnect-backend`, `biconnect-worker`, `nginx`, `fail2ban`).
- **Cloudflared Ingress Validation (`cloudflared tunnel --config ... ingress validate` -> `OK`):**
  - Rule `#0`: `https://api.biconnect.click/admin/me` -> `hostname: api.biconnect.click`, `path: ^/admin(/.*)?$`, `service: http_status:404`
  - Rule `#1`: `https://api.biconnect.click/webhooks/api-co-id/native` & `https://api.biconnect.click/api/v1/payments/doku/notify` -> `hostname: api.biconnect.click`, `service: http://127.0.0.1:8792`
  - Rule `#2`: `https://admin.biconnect.click/` -> `hostname: admin.biconnect.click`, `service: http://127.0.0.1:8793`
  - Rule `#3`: `https://unknown.biconnect.click/` -> `service: http_status:404`
- **Loopback Host-Header & Stop-Sale Verification on VPS:**
  - `Host: api.biconnect.click`: `/health` (`200`), `/ready` (`200`), `/webhooks/api-co-id/native` (`200`), `POST /orders` (`503` stop-sale active).
  - `Host: admin.biconnect.click`: `Nginx /` (`200`), `/api/admin/me` (`401`).
- **Local Automated Verification (After Domain Correction Edits):**
  - `backend.tests.test_production_hardening_e2e`: **`10/10 OK`** (`1.151s`).
  - [`deploy/scripts/dry_run_ubuntu_vps.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/dry_run_ubuntu_vps.py): **`14/14 CHECKS PASSED`** (exit code `0`).
  - Local `.private/customer_vault.sqlite`: untouched (`106,496` bytes, SHA-256 `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`, `integrity=ok`, `9` tables).

---

## 4. Cloudflare Access, Account Auth & Remaining Operator Gate

- **Cloudflare Account Auth (`CERT_PEM_COUNT=0`):** No `cert.pem` or Cloudflare API credentials exist on workstation or VPS yet, so listing/reusing/creating Named Tunnels and routing DNS cannot run autonomously.
- **Zero Trust Access Gate:** Before executing DNS routing for `admin.biconnect.click`, operator must attach a Cloudflare Zero Trust Access policy (Email/OTP/MFA allowlist) protecting `admin.biconnect.click/*`, keep `api.biconnect.click` webhook routes open to HMAC-signed POST callbacks, and optionally add an edge WAF rule blocking `/admin*` on `api.biconnect.click` (reinforcing `cloudflared` ingress rule `#0`).
- **Exact Next Operator Actions (Upon Authorization):**
  1. Authenticate on VPS (`139.190.99.196`): `sudo cloudflared tunnel login` (select `biconnect.click` zone).
  2. Check existing tunnels (`cloudflared tunnel list`) and reuse if appropriate, or create `biconnect-prod` (`sudo cloudflared tunnel create biconnect-prod`).
  3. Enable Cloudflare Zero Trust Access policy on `admin.biconnect.click` BEFORE routing DNS.
  4. Route DNS CNAMEs:
     - `sudo cloudflared tunnel route dns <TUNNEL_NAME_OR_UUID> api.biconnect.click`
     - `sudo cloudflared tunnel route dns <TUNNEL_NAME_OR_UUID> admin.biconnect.click`
  5. Render `/etc/cloudflared/config.yml` from `/etc/cloudflared/config.yml.template` (replacing `<TUNNEL_UUID_HERE>`), run `cloudflared tunnel ingress validate`, install & start systemd unit (`sudo cloudflared service install && sudo systemctl enable --now cloudflared`), and verify `https://api.biconnect.click/health`, `https://api.biconnect.click/admin/me` (`404`), and Zero Trust login gate on `https://admin.biconnect.click/`.
