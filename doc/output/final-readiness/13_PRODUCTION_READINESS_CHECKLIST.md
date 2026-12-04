# 13. PRODUCTION READINESS CHECKLIST — BICONNECT

**Date:** 2026-11-08  
**Scope:** Prerequisites, security gates, infrastructure requirements, and approval criteria for production launch.  
**Classification:** `[AUDIT & GO-LIVE GATE]`

---

## 1. Sandbox vs. Production Status Matrix

| Category | Sandbox / Pilot (Current) | Production (Target) | Status |
| :--- | :--- | :--- | :---: |
| **Payment Mode** | DOKU Sandbox (`https://api-sandbox.doku.com`) | DOKU Production (`https://api.doku.com`) | `BLOCKED_PENDING_APPROVAL` |
| **Payment Credentials** | Sandbox Client ID / Secret Key | Production Merchant Credentials | `NOT_CONFIGURED` |
| **Ruijie Hotspot** | Read-Only / In-Memory MOCK Vouchers | Ruijie Cloud Open API Live Provisioning | `BLOCKED_READ_ONLY` |
| **Database** | `.private/sandbox_test_vault.sqlite` | PostgreSQL / RDS or Dedicated Production SQLite | `PREPARED` |
| **Hosting Domain** | Temporary Cloudflare Quick Tunnel | Dedicated Stable Domain (`BiConnect.id`) | `NOT_ESTABLISHED` |
| **WhatsApp Scope** | Pilot Allowlist (`62895618314660`) | Unrestricted Customer Audience | `PREPARED` |

---

## 2. Hard Security Gates for Production Go-Live

The system must not transition to production until each of the following gates is signed off:

### Gate 1: Stable Domain & SSL Infrastructure
- [ ] Registered domain: `BiConnect.id` with dedicated SSL/TLS certificate.
- [ ] Permanent Cloudflare Tunnel (Named Tunnel) configured via `cloudflared service install` with fixed token.
- [ ] No dependency on ephemeral `trycloudflare.com` quick tunnels.

### Gate 2: Commercial Payment Gateway Agreement
- [ ] Production DOKU merchant contract signed and activated.
- [ ] Production credentials (`DOKU_CHECKOUT_CLIENT_ID`, `DOKU_CHECKOUT_SECRET_KEY`) stored securely.
- [ ] Production Notification URL registered and tested in DOKU Merchant Dashboard.
- [ ] Minimum channel transaction limits validated against package pricing (e.g. VA min Rp10.000 vs 2GB Rp6.000).

### Gate 3: Hotspot Vendor API Provisioning
- [ ] Commercial Ruijie Cloud Open API subscription verified (`app_id`, `secret`, `group_id`).
- [ ] Two-phase commit voucher provisioning adapter implemented and tested with live AP hardware.
- [ ] Hotspot captive portal configured with BiConnect branding and voucher login flow.

### Gate 4: Database Hardening & High Availability
- [ ] PostgreSQL production database configured with connection pooling (`psycopg3`).
- [ ] Automated daily encrypted backup to off-site object storage (S3 / Cloud Storage).
- [ ] Tested disaster recovery runbook.

### Gate 5: WhatsApp Commercial Account Compliance
- [ ] Meta WhatsApp Business Account (WABA) verified.
- [ ] API.CO.ID production billing account funded and outbound rate limits confirmed.
- [ ] Template messages approved by Meta for transactional payment notifications.

---

## 3. Production Deployment Sign-Off Procedure

1. **Step 1:** Complete Phase 12 (Operator Quick Start) Sandbox acceptance.
2. **Step 2:** Operator and Project Sponsor review and sign this checklist.
3. **Step 3:** Switch `BICONNECT_ENVIRONMENT=production` in secure server environment.
4. **Step 4:** Execute supervised production canary test (1 low-value real purchase).
5. **Step 5:** Final operational sign-off.
