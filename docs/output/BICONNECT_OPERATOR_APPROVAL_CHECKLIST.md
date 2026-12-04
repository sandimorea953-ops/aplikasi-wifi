# BICONNECT — OPERATOR APPROVAL & EXTERNAL CUTOVER CHECKLIST

Execute sequentially with written operator approval. **Do not bypass any safety gate.**

---

## Gate 1 — Infrastructure & Ubuntu 24.04 VPS Provisioning (Pending External)
- [ ] Biznet Gio NEO Lite VPS (`2 vCPU`, `4 GB RAM`, `60 GB SSD`, Ubuntu 24.04 LTS) active with Ed25519 SSH key access.
- [ ] Executed `sudo bash deploy/scripts/bootstrap_vps.sh` cleanly (`biconnect` user created, UFW active denying public `8792`/`8793`, `fail2ban` active).
- [ ] Populated root-owned `/etc/biconnect/biconnect.env` (`chmod 0600`) with unique `BICONNECT_VOUCHER_ENCRYPTION_KEY`, `BICONNECT_VAULT_SECRET`, and PBKDF2-SHA256 `BICONNECT_ADMIN_PASSWORD_HASH`.
- [ ] Executed `deploy/scripts/deploy_release.sh` & verified `healthcheck.sh` passes (`/health -> ok`, `/ready -> ready`).

## Gate 2 — Cloudflare DNS, Named Tunnel & Zero Trust Access (Pending External)
- [ ] `api.biconnect.click` & `admin.biconnect.click` DNS records routed via `biconnect-prod` Cloudflare Named Tunnel.
- [ ] Confirmed Cloudflare Access login policy is **enabled** on `admin.biconnect.click` AND **disabled** on `api.biconnect.click` webhook routes (`POST /webhooks/api-co-id/native`, `POST /api/v1/payments/doku/notify`, `POST /api/v1/payments/doku/snap-va/notify`).
- [ ] Added Cloudflare WAF rule blocking external `/admin*` access on `api.biconnect.click` (alongside `cloudflared` ingress `/admin* -> 404` guard).

## Gate 3 — Backups & Verification Automation (Pending VPS Cron)
- [ ] Installed daily cron executing `deploy/scripts/backup_sqlite.sh` + `deploy/scripts/verify_restore_sqlite.sh`.
- [ ] Executed one manual live test backup & isolated restore check (`PRAGMA integrity_check == ok`) and off-VPS copy test.

## Gate 4 — Path A Pre-Provisioned Voucher Inventory (Pending Operator Export)
- [ ] Exported unused single-device vouchers from Ruijie Cloud Web Console (`8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB`, `7HARI_25GB`, `14HARI_50GB`, `30HARI_80GB`).
- [ ] Ran `inventory_cli.py preflight` -> `READY_FOR_IMPORT` and `inventory_cli.py import` cleanly.
- [ ] Verified multi-device mock-only packages (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`) remain `PROFILE_NOT_AVAILABLE` (`0` sellable live inventory).

## Gate 5 — API.CO.ID WhatsApp Pilot & Live Promotion (Pending Operator Auth)
- [ ] Confirmed WhatsApp phone session (`628***4667`) online via read-only API.CO.ID check and registered `https://api.biconnect.click/webhooks/api-co-id/native`.
- [ ] Verified round-trip pilot flow in `BICONNECT_API_CO_ID_MODE=PILOT` using `BICONNECT_API_CO_ID_TEST_RECIPIENT`.
- [ ] Operator explicitly authorizes promotion to `BICONNECT_API_CO_ID_MODE=LIVE`.

## Gate 6 — DOKU Production Gateway & Controlled Rp 11.000 Pilot (Pending External)
- [ ] DOKU Live Merchant KYC approved; production `Client ID`, `Secret Key`, and notification URL `https://api.biconnect.click/api/v1/payments/doku/notify` configured.
- [ ] Verified in `BICONNECT_DOKU_MODE=sandbox` on the live VPS domain first (`UAT-A`).
- [ ] Operator authorizes live switch (`BICONNECT_DOKU_MODE=production` + `BICONNECT_DOKU_PRODUCTION_ENABLED=true`) and completes 1 controlled real-money test (`1HARI_5GB`, exact amount **Rp 11.000**), confirming WhatsApp voucher delivery + captive portal login on Ruijie hardware (`UAT-B`).

## Gate 7 — Emergency & Optional Probe Verification
- [ ] Verified operator knows how to trigger `BICONNECT_STOP_SALE_ENABLED=true` + `systemctl restart biconnect-backend` and `deploy/scripts/rollback.sh`.
- [ ] Kept AI Network Controller strictly at `DRY_RUN` / `READ_ONLY` (`BICONNECT_LOCAL_AGENT_ENABLED=false` unless physical probe hardware is deployed).

---

**Operator Authorization Record:**
- **Lead Operator Name:** _______________________________
- **Approval Date / Time (WIB):** ________________________
- **Authorized Scope:** `[ ] VPS Bootstrap & Sandbox Deploy`  `[ ] UAT-B Rp11.000 Pilot`  `[ ] General Availability`
- **Signature:** _______________________________
