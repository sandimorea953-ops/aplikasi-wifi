# BICONNECT — CLOUDFLARE TUNNEL PREPARATION & PUBLIC HTTPS VERIFICATION REPORT

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Target VPS:** `139.190.99.196` (Ubuntu 24.04.4 LTS, user `biconnectadmin`, active release `v2026.11.10-safe-staging`)  
**Verification Verdict:** **`PREREQUISITES_PASS_EXTERNAL_DOMAIN_AND_AUTH_BLOCKED`** *(Official `cloudflared 2026.10.7` installed on VPS, hardened ingress template validated locally with `cloudflared tunnel ingress validate`, Host-header and webhook signature fail-closed checks passed on loopback, and all safe-staging gates preserved; tunnel creation, DNS routing, Zero Trust Access, and public HTTPS tests are `BLOCKED` pending `biconnect.id` registration/delegation and operator Cloudflare authentication.)*

---

## 1. Existing Cloudflare Configuration & Account Access Audit

- **Local Workstation (`C:\Users\CYBORG\BiConnect`):**
  - Repository ingress template: [`deploy/cloudflared/config.yml.example`](file:///C:/Users/CYBORG/BiConnect/deploy/cloudflared/config.yml.example) (`api.biconnect.id -> http://127.0.0.1:8792`, `admin.biconnect.id -> http://127.0.0.1:8793`).
  - Workstation `%USERPROFILE%\.cloudflared`: absent (`Test-Path == False`).
  - Process environment variables (`CLOUDFLARE*`, `CF_*`): none defined.
  - `.private/` folder inspection (filenames only): contains `cloudflared.exe` (used earlier for temporary Quick Tunnels) and zero Cloudflare Named Tunnel `cert.pem`, `.json` tunnel credentials, or API tokens.
- **Ubuntu VPS (`139.190.99.196`):**
  - `/etc/cloudflared/`: contains `config.yml.template` (`0644 root:root`) only (`CERT_PEM_COUNT=0`).
  - `/root/.cloudflared`, `/home/biconnectadmin/.cloudflared`, `/var/lib/cloudflared`: absent.
  - Cloudflared systemd units: none installed (`CLOUDFLARE_SYSTEMD_UNITS=` empty).
  - Existing tunnel lookup (`cloudflared tunnel list`): `BLOCKED` (requires interactive `cloudflared tunnel login` / `cert.pem` or Cloudflare API credentials; no duplicate tunnel created).

---

## 2. Authoritative DNS & Domain Registration Verification (`biconnect.id`)

| Check Source | Target | Query / Endpoint | Observed Result |
|---|---|---|---|
| Public Resolver `1.1.1.1` | `biconnect.id`, `api.biconnect.id`, `admin.biconnect.id` | `NS`, `SOA`, `A`, `CNAME` | `DNS name does not exist` (**NXDOMAIN**) |
| Public Resolver `8.8.8.8` | `biconnect.id`, `api.biconnect.id`, `admin.biconnect.id` | `NS`, `SOA`, `A`, `CNAME` | `DNS name does not exist` (**NXDOMAIN**) |
| VPS `dig @1.1.1.1` | `biconnect.id` | `NS` | `status: NXDOMAIN`, `flags: qr rd ra ad`, authority `id. 86400 IN SOA b.dns.id. hostmaster.pandi.id.` |
| PANDI `.id` RDAP Registry | `biconnect.id` | `https://rdap.pandi.id/rdap/domain/biconnect.id` | `HTTP 404` (`{"errorCode":404,"title":"Not Found","description":["Domain Not Found","biconnect.id"]}`) |

**Exact Root Cause:** The domain `biconnect.id` is **not currently registered/active in PANDI's `.id` registry** and has **no authoritative delegation to Cloudflare nameservers**. Until `biconnect.id` is registered (or an operator-owned alternate domain is specified) and delegated to a Cloudflare zone, `cloudflared tunnel route dns` and public edge TLS issuance cannot proceed.

---

## 3. Official `cloudflared` Installation on Ubuntu 24.04 (`139.190.99.196`)

Installed cleanly from Cloudflare's official GPG-signed APT repository (`https://pkg.cloudflare.com`):

- Keyring installed: `/usr/share/keyrings/cloudflare-main.gpg` (`0644`, downloaded from `https://pkg.cloudflare.com/cloudflare-main.gpg`)
- APT source: `/etc/apt/sources.list.d/cloudflared.list` (`deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main`)
- Binary path: `/usr/local/bin/cloudflared`
- Version (`cloudflared --version`): `cloudflared version 2026.10.7 (built 2026-10-30-17:05 UTC)` (`Package: cloudflared`, `Status: install ok installed`, `Architecture: amd64`)

---

## 4. Ingress Route Validation & `/admin` Path Isolation Hardening

During host-header testing on `127.0.0.1:8792`, requesting `/admin/me` directly with `X-Forwarded-Proto: https` (simulating proxied Cloudflare Tunnel traffic over loopback) returned `401` instead of `403` because Uvicorn trusts loopback proxy headers (`--forwarded-allow-ips=127.0.0.1`), making `request.url.scheme == "https"`.

To provide defense-in-depth at the tunnel daemon layer in addition to a Cloudflare WAF rule, [`deploy/cloudflared/config.yml.example`](file:///C:/Users/CYBORG/BiConnect/deploy/cloudflared/config.yml.example#L33-L52) and `/etc/cloudflared/config.yml.template` on the VPS were updated to explicitly reject `/admin` and `/admin/*` on `api.biconnect.id` before proxying to `127.0.0.1:8792`:

- `cloudflared tunnel ingress validate`: **`OK`**
- `ingress rule https://api.biconnect.id/admin/me` -> Matched rule `#0` (`hostname: api.biconnect.id`, `path: ^/admin(/.*)?$`, `service: http_status:404`)
- `ingress rule https://api.biconnect.id/webhooks/api-co-id/native` -> Matched rule `#1` (`hostname: api.biconnect.id`, `service: http://127.0.0.1:8792`)
- `ingress rule https://admin.biconnect.id/` -> Matched rule `#2` (`hostname: admin.biconnect.id`, `service: http://127.0.0.1:8793`)
- `ingress rule https://unknown.biconnect.id/` -> Matched rule `#3` (`service: http_status:404`)
- Local dry-run suite ([`dry_run_ubuntu_vps.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/dry_run_ubuntu_vps.py)): re-verified **`14/14 CHECKS PASSED`** after template update.

---

## 5. Loopback Host-Header & Webhook Fail-Closed Verification

Verified on VPS (`139.190.99.196`) without transmitting any outbound customer WhatsApp messages or mutating database state (`VAULT_COUNTS=0|0|0`):

- **Host-Header Routing Checks:**
  - `GET http://127.0.0.1:8792/health` (`Host: api.biconnect.id`, `X-Forwarded-Proto: https`) -> `200`
  - `GET http://127.0.0.1:8792/ready` (`Host: api.biconnect.id`, `X-Forwarded-Proto: https`) -> `200`
  - `GET http://127.0.0.1:8792/packages` (`Host: api.biconnect.id`, `X-Forwarded-Proto: https`) -> `200`
  - `GET http://127.0.0.1:8793/` (`Host: admin.biconnect.id`) -> `200`
  - `GET http://127.0.0.1:8793/api/admin/me` (`Host: admin.biconnect.id`) -> `401`
- **Webhook Routing & Cryptographic Rejection Checks:**
  - `GET /webhooks/api-co-id/native` (`Host: api.biconnect.id`) -> `200` (`"status":"ready"`, `"mode":"MOCK"`, `"pilot_budget.sent":0`)
  - `POST /webhooks/api-co-id/native` (missing `X-Webhook-Signature`) -> `403` (`{"detail":"Invalid webhook signature"}`)
  - `POST /webhooks/api-co-id/native` (invalid 64-hex `X-Webhook-Signature`) -> `403` (`{"detail":"Invalid webhook signature"}`)
  - `POST /api/v1/payments/doku/notify` (unconfigured/unsigned) -> `503` (`{"detail":"DOKU Checkout credentials not configured"}`)
  - `POST /api/v1/payments/doku/snap-va/notify` (unconfigured/unsigned) -> `503` (`{"detail":"DOKU SNAP credentials not configured"}`)
- **Network Exposure (`ss -tulpn` & `ufw status verbose`):** Only `22/tcp` (`sshd`) is externally reachable; `8792` (`uvicorn`) and `8793` (`nginx`) remain bound exclusively to `127.0.0.1`. `BICONNECT_STOP_SALE_ENABLED=true`, DOKU sandbox/disabled, WhatsApp `MOCK`, and Ruijie `mock` remain intact.

---

## 6. Required Operator Approval & Exact Proposed Changes (Paused Before Execution)

No tunnel creation, public DNS change, Cloudflare Access edit, or public hostname activation was executed. Before continuing public exposure, the operator must confirm/approve:

1. **Domain Ownership & Cloudflare Zone Delegation:**
   - Register `biconnect.id` at a PANDI registrar (or designate an owned domain) and add the zone to Cloudflare with Cloudflare's assigned nameservers active.
2. **Interactive Tunnel Authentication & Reuse/Creation Check on VPS (`139.190.99.196`):**
   - Authenticate via `cloudflared tunnel login` (creates `/root/.cloudflared/cert.pem`) or provide scoped Cloudflare Tunnel + DNS + Access credentials.
   - Run `cloudflared tunnel list` to reuse an existing tunnel if present, or approve creating Named Tunnel `biconnect-prod` (`cloudflared tunnel create biconnect-prod`).
3. **Mandatory Zero Trust Protection on `admin.biconnect.id` BEFORE DNS Exposure:**
   - Attach Cloudflare Zero Trust Access application policy (`admin.biconnect.id/*`, Email/OTP or SSO/MFA allowlist) BEFORE routing `admin.biconnect.id`.
   - Confirm API webhook paths on `api.biconnect.id` remain bypassable by server-to-server callers (protected by HMAC signatures), while `/admin*` remains blocked by both Cloudflare WAF and `cloudflared` ingress rule `#0` (`http_status:404`).
4. **Proposed DNS & Systemd Tunnel Cutover Commands (Approve Before Running):**
   - `cloudflared tunnel route dns <TUNNEL_NAME_OR_UUID> api.biconnect.id`
   - `cloudflared tunnel route dns <TUNNEL_NAME_OR_UUID> admin.biconnect.id`
   - Render `/etc/cloudflared/config.yml` from `/etc/cloudflared/config.yml.template` with `<TUNNEL_UUID_HERE>` replaced, `cloudflared tunnel ingress validate`, `cloudflared service install`, and verify live `https://api.biconnect.id/health`, `https://api.biconnect.id/webhooks/api-co-id/native`, `https://api.biconnect.id/admin/me` (`404`), and Cloudflare Access login gate on `https://admin.biconnect.id/`.
