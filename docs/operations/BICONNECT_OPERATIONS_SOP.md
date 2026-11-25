# BICONNECT — STANDARD OPERATING PROCEDURES (SOP)
## Master Network Operations, Financial Controls & Incident Response Manual

- **Document Version:** v2.0-master
- **Classification:** Internal Operations & Security Confidential
- **Target Audience:** NOC Operators, SREs, Tier-1/Tier-2 Support, Financial Administrators
- **Systems Covered:** BiConnect Core Engine, Ruijie Cloud APs, Starlink Ground Gateway, DOKU / Mayar Payment Pipelines, WhatsApp Cloud API / API.CO.ID, Admin Dashboard

---

## TABLE OF CONTENTS

1. [SOP-01: Admin Onboarding & Access Control](#sop-01-admin-onboarding--access-control)
2. [SOP-02: Daily Operational Checks & NOC Shift Handover](#sop-02-daily-operational-checks--noc-shift-handover)
3. [SOP-03: Voucher Inventory Monitoring](#sop-03-voucher-inventory-monitoring)
4. [SOP-04: Batch Voucher Replenishment Procedure](#sop-04-batch-voucher-replenishment-procedure)
5. [SOP-05: Quarantined Voucher Investigation & Clearance](#sop-05-quarantined-voucher-investigation--clearance)
6. [SOP-06: Payment Failure Investigation & Resolution](#sop-06-payment-failure-investigation--resolution)
7. [SOP-07: Settlement Verification Pending (Mayar / DOKU Reconciliation)](#sop-07-settlement-verification-pending-mayar--doku-reconciliation)
8. [SOP-08: Duplicate Transaction & Race-Condition Mitigation](#sop-08-duplicate-transaction--race-condition-mitigation)
9. [SOP-09: Customer Refund & Payment Reversal Protocol](#sop-09-customer-refund--payment-reversal-protocol)
10. [SOP-10: WhatsApp Provider (API.CO.ID) Outage Response](#sop-10-whatsapp-provider-apicoid-outage-response)
11. [SOP-11: Meta WABA Policy Lock (Error 131031) Resolution](#sop-11-meta-waba-policy-lock-error-131031-resolution)
12. [SOP-12: Ruijie Cloud & Local Gateway Connectivity Failures](#sop-12-ruijie-cloud--local-gateway-connectivity-failures)
13. [SOP-13: Starlink Uplink Outage & Local Mesh Degraded Mode](#sop-13-starlink-uplink-outage--local-mesh-degraded-mode)
14. [SOP-14: Emergency Stop Activation & Safe Resumption](#sop-14-emergency-stop-activation--safe-resumption)
15. [SOP-15: Database Backup, Snapshotting & Disaster Restoration](#sop-15-database-backup-snapshotting--disaster-restoration)
16. [SOP-16: Security Incidents & Credential Compromise Response](#sop-16-security-incidents--credential-compromise-response)
17. [SOP-17: Customer Complaint Handling & Voucher Resend](#sop-17-customer-complaint-handling--voucher-resend)
18. [SOP-18: Multi-Tier Support Escalation Framework](#sop-18-multi-tier-support-escalation-framework)
19. [SOP-19: Controlled Release Deployment (Zero-Downtime Rollout)](#sop-19-controlled-release-deployment-zero-downtime-rollout)
20. [SOP-20: Emergency Rollback & State Recovery](#sop-20-emergency-rollback--state-recovery)

---

## SOP-01: Admin Onboarding & Access Control

### 1. Purpose & Scope
Ensure all administrative users accessing the BiConnect Admin Dashboard or backend VPS infrastructure are strictly authenticated, authorized according to principle of least privilege, and audited.

### 2. Roles Responsible
- **Primary:** Security Lead / Infrastructure SRE
- **Secondary:** Operations Manager

### 3. Pre-requisites & Tools
- YubiKey or TOTP Authenticator (Google Authenticator / 1Password)
- Ed25519 SSH Keypair
- Admin Dashboard URL: `https://admin.biconnect.id`

### 4. Step-by-Step Execution
1. **SSH Key Registration (VPS Access):**
   - New admin submits public key (`id_ed25519.pub`).
   - SRE adds key to `/home/deploy/.ssh/authorized_keys` with strict permissions:
     ```bash
     chmod 600 /home/deploy/.ssh/authorized_keys
     chmod 700 /home/deploy/.ssh
     ```
2. **Dashboard Account Provisioning:**
   - Execute admin creation script with role assignment (`NOC_VIEWER`, `NOC_OPERATOR`, `FINANCE_ADMIN`, `SUPER_ADMIN`):
     ```bash
     sudo -u biconnect /opt/biconnect/current/venv/bin/python \
       /opt/biconnect/current/backend/scripts/inventory_cli.py create-admin \
       --username "op_jane" --role "NOC_OPERATOR" --require-mfa
     ```
3. **MFA Enrollment:**
   - User scans QR code displayed in terminal during initial interactive setup.
   - User verifies 2 consecutive 6-digit TOTP tokens.
4. **Audit Logging Verification:**
   - Ensure the new admin session emits audit logs to `/var/log/biconnect/admin_audit.log`.

### 5. Verification & Success Criteria
- User logs in successfully at dashboard with MFA.
- Session timeout is enforced at exactly 15 minutes of inactivity.
- Zero password-only logins permitted.

---

## SOP-02: Daily Operational Checks & NOC Shift Handover

### 1. Purpose & Scope
Systematically inspect all subsystems every 12 hours (07:00 WIB and 19:00 WIB shift changes) to ensure uptime, detect anomalies, and track voucher burn rates.

### 2. Roles Responsible
- **Outgoing & Incoming NOC Operators**

### 3. Pre-requisites & Tools
- BiConnect Admin Dashboard (`#overview`, `#ops-monitoring`, `#inventory`)
- VPS Healthcheck CLI

### 4. Step-by-Step Execution
1. **Run Production Healthcheck Script:**
   ```bash
   ssh deploy@139.190.99.196 "sudo /opt/biconnect/current/deploy/scripts/healthcheck.sh"
   ```
2. **Inspect Subsystem Statuses on Dashboard:**
   - **System Services:** `biconnect-api` (active), `biconnect-worker` (active).
   - **Emergency Stop:** Confirm status matches intended business mode (`STOP_SALE: AKTIF` during maintenance, `LIVE` during normal operations).
   - **Memory & Disk:** Disk usage `< 75%`, RAM usage `< 80%`.
3. **Inspect Active Gateway Health:**
   - DOKU Sandbox / Live: Check webhook latency `< 1200ms`.
   - Mayar Gateway: Check API error rate `< 0.5%`.
4. **Log Shift Handoff Record:**
   - Record voucher counts (`AVAILABLE`, `RESERVED`, `QUARANTINED`).
   - Document any customer tickets unresolved in ticket log.

### 5. Verification & Success Criteria
- Handover report signed off in NOC Slack channel `#biconnect-ops`.

---

## SOP-03: Voucher Inventory Monitoring

### 1. Purpose & Scope
Prevent service disruption by monitoring stock across all 10 BOT voucher packages and triggering replenishment before buffers deplete.

### 2. Roles Responsible
- **NOC Operator / Inventory Specialist**

### 3. Inventory Threshold Matrix

| Package Code | Nominal | Duration | Quota | Min Threshold | Critical Threshold |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `BOT-1` | Rp 5.000 | 2 Hours | 2 GB | 20 | 5 |
| `BOT-2` | Rp 10.000 | 6 Hours | 5 GB | 20 | 5 |
| `BOT-3` | Rp 15.000 | 12 Hours | 10 GB | 15 | 4 |
| `BOT-4` | Rp 20.000 | 24 Hours | 15 GB | 15 | 4 |
| `BOT-5` | Rp 30.000 | 2 Days | 25 GB | 10 | 3 |
| `BOT-6` | Rp 50.000 | 3 Days | 40 GB | 10 | 3 |
| `BOT-7` | Rp 70.000 | 5 Days | 60 GB | 8 | 2 |
| `BOT-8` | Rp 100.000 | 7 Days | 100 GB | 8 | 2 |
| `BOT-9` | Rp 150.000 | 14 Days | 150 GB | 5 | 2 |
| `BOT-10`| Rp 250.000 | 30 Days | 300 GB | 5 | 2 |

### 4. Step-by-Step Execution
1. Open Dashboard -> Navigate to `#inventory`.
2. Inspect Stock Indicators:
   - Green pill (`AVAILABLE` >= Min Threshold).
   - Amber pill (`LOW STOCK` < Min Threshold).
   - Red pill (`CRITICAL STOCK` <= Critical Threshold).
3. If any package displays Amber or Red, proceed immediately to **SOP-04: Batch Voucher Replenishment**.

---

## SOP-04: Batch Voucher Replenishment Procedure

### 1. Purpose & Scope
Generate, import, and cryptographically verify new voucher batches into the database while maintaining zero duplicate voucher codes.

### 2. Roles Responsible
- **Inventory Specialist & Infrastructure SRE**

### 3. Pre-requisites & Tools
- Ruijie Cloud Management Portal
- Ruijie Import CLI script

### 4. Step-by-Step Execution
1. **Generate Vouchers in Ruijie Cloud:**
   - Log into Ruijie Cloud -> Select Network `BiConnect`.
   - Navigate to **Auth > Vouchers > Add Voucher**.
   - Select targeted Package User Group (e.g., `BiConnect-BOT-1`).
   - Generate batch of 50 vouchers (alphanumeric, 8 characters, upper case).
   - Export CSV: `ruijie_batch_BOT1_YYYYMMDD.csv`.
2. **Transfer and Validate CSV File:**
   ```bash
   scp ruijie_batch_BOT1_YYYYMMDD.csv deploy@139.190.99.196:/tmp/
   ```
3. **Execute Safe Dry-Run Import:**
   ```bash
   sudo -u biconnect /opt/biconnect/current/venv/bin/python \
     /opt/biconnect/current/backend/scripts/inventory_cli.py import-vouchers \
     --file /tmp/ruijie_batch_BOT1_YYYYMMDD.csv \
     --package-code "BOT-1" \
     --dry-run
   ```
4. **Commit Production Import:**
   ```bash
   sudo -u biconnect /opt/biconnect/current/venv/bin/python \
     /opt/biconnect/current/backend/scripts/inventory_cli.py import-vouchers \
     --file /tmp/ruijie_batch_BOT1_YYYYMMDD.csv \
     --package-code "BOT-1" \
     --commit
   ```
5. **Clean Up Ephemeral CSV:**
   ```bash
   shred -u /tmp/ruijie_batch_BOT1_YYYYMMDD.csv
   ```

### 5. Verification
- Run inventory verification check:
  ```bash
  sudo -u biconnect /opt/biconnect/current/venv/bin/python \
    /opt/biconnect/current/backend/scripts/inventory_cli.py audit-stock
  ```
- Confirm dashboard reflects updated stock count within 30 seconds.

---

## SOP-05: Quarantined Voucher Investigation & Clearance

### 1. Purpose & Scope
Investigate vouchers flagged as `QUARANTINED` due to allocation collision, transmission timeout, or gateway webhook race conditions.

### 2. Roles Responsible
- **NOC Level-2 Engineer / SRE**

### 3. Pre-requisites
- Access to production SQLite database read-only replica or administrative CLI.

### 4. Step-by-Step Execution
1. **Identify Quarantined Row:**
   ```bash
   sudo -u biconnect /opt/biconnect/current/venv/bin/python \
     /opt/biconnect/current/backend/scripts/inventory_cli.py list-quarantined
   ```
2. **Correlate with Transaction Outbox:**
   - Check if voucher code was transmitted via WhatsApp to customer.
   - If voucher code **WAS** delivered to customer:
     - Mark voucher as `CONSUMED` / `ACTIVE`.
     - Link to confirmed Order ID.
   - If voucher code **WAS NOT** delivered to customer:
     - Verify with Ruijie Cloud API whether voucher has been used.
     - If unused: Clear quarantine and return to `AVAILABLE`:
       ```bash
       sudo -u biconnect /opt/biconnect/current/venv/bin/python \
         /opt/biconnect/current/backend/scripts/inventory_cli.py release-quarantine \
         --voucher-id "VCH-XXXX" --reason "Unsent and verified unused on Ruijie AP"
       ```
     - If used: Invalidate voucher code permanently and mark `DEPLETED`.

---

## SOP-06: Payment Failure Investigation & Resolution

### 1. Purpose & Scope
Diagnose why an order failed or expired without voucher fulfillment, and assist the customer accordingly.

### 2. Roles Responsible
- **Tier-1 Support / Billing Operations**

### 3. Step-by-Step Execution
1. Collect customer WhatsApp number or Order UUID.
2. Open Dashboard -> Navigate to `#orders` -> Filter by WhatsApp or Order UUID.
3. Check Order State:
   - `EXPIRED`: Customer did not pay within the 15-minute QRIS window. Direct customer to send "Menu" to create a fresh invoice.
   - `FAILED_SIGNATURE`: Potential webhook tampering or malformed signature. Escalate to Security SRE.
   - `UNDERPAID`: Customer modified payment nominal. Review bank settlement logs.
4. If payment was settled by customer bank but marked `EXPIRED` on BiConnect (due to upstream notification lag):
   - Verify payment settlement reference in DOKU Back Office or Mayar Portal.
   - Once verified, manually fulfill voucher via **SOP-07**.

---

## SOP-07: Settlement Verification Pending (Mayar / DOKU Reconciliation)

### 1. Purpose & Scope
Handle orders flagged as `SETTLEMENT_VERIFICATION_PENDING` where gateway reported ambiguous webhook status or API rate limits prevented immediate settlement confirmation.

### 2. Roles Responsible
- **Billing Specialist / NOC Lead**

### 3. Step-by-Step Execution
1. Navigate to `#payments` -> Filter by Status: `SETTLEMENT_VERIFICATION_PENDING`.
2. Inspect Payment ID, External Reference, and Provider (`DOKU` or `MAYAR`).
3. Query Payment Gateway API for authoritative status:
   - **For DOKU:**
     ```bash
     sudo -u biconnect /opt/biconnect/current/venv/bin/python \
       /opt/biconnect/current/backend/scripts/doku_reconciliation.py \
       --order-id "ORD-XXXX"
     ```
   - **For Mayar:**
     ```bash
     sudo -u biconnect /opt/biconnect/current/venv/bin/python \
       /opt/biconnect/current/backend/scripts/inventory_cli.py verify-mayar \
       --payment-id "PAY-XXXX"
     ```
4. **Resolution Logic:**
   - If upstream status is `SUCCESS` / `PAID`:
     - System automatically transitions order to `PAID` and triggers voucher dispatch.
   - If upstream status is `FAILED` / `EXPIRED`:
     - Transition order to `EXPIRED`, notify customer via template message.

---

## SOP-08: Duplicate Transaction & Race-Condition Mitigation

### 1. Purpose & Scope
Safely resolve situations where a customer triggers duplicate payments or two webhook calls arrive concurrently for the same invoice.

### 2. Roles Responsible
- **NOC Lead / Finance Admin**

### 3. Execution
1. Database idempotency keys (`payment_provider_ref` UNIQUE constraint) automatically reject second webhook execution with HTTP 200 `DUPLICATE_IGNORED`.
2. If customer actually paid twice (e.g., paid both QRIS and VA generated for separate orders):
   - System fulfills Voucher 1 for Order 1.
   - System fulfills Voucher 2 for Order 2.
   - If customer desires refund for second voucher, proceed to **SOP-09**.

---

## SOP-09: Customer Refund & Payment Reversal Protocol

### 1. Purpose & Scope
Execute financial refund for legitimate payment anomalies where service could not be rendered.

### 2. Roles Responsible
- **Finance Admin & Operations Lead**

### 3. Pre-requisites
- Customer confirmation of bank details (Bank name, Account number, Account name)
- Order ID showing valid settlement but unused voucher

### 4. Step-by-Step Execution
1. Verify voucher state in Ruijie Cloud. If voucher has active sessions or consumed data > 0 MB, refund is **REJECTED** per Terms of Service.
2. If voucher is completely unconsumed:
   - Invalidate voucher code in Ruijie Cloud.
   - Mark order state in BiConnect as `REFUNDED`:
     ```bash
     sudo -u biconnect /opt/biconnect/current/venv/bin/python \
       /opt/biconnect/current/backend/scripts/inventory_cli.py process-refund \
       --order-id "ORD-XXXX" --reason "Customer accidental double purchase"
     ```
3. Issue refund through payment gateway portal (DOKU/Mayar) or manual bank transfer.
4. Attach transfer receipt to customer ticket and notify customer via WhatsApp.

---

## SOP-10: WhatsApp Provider (API.CO.ID) Outage Response

### 1. Purpose & Scope
Maintain customer order state during intermediary connectivity loss with API.CO.ID webhook router or messaging API.

### 2. Roles Responsible
- **SRE / Tier-1 Support**

### 3. Symptoms
- Inbound messages to WhatsApp bot receive no reply.
- Outbox table accumulating messages in `PENDING` or `FAILED` state.

### 4. Step-by-Step Execution
1. Check API.CO.ID health status:
   ```bash
   curl -s -m 5 https://api.co.id/health || echo "API.CO.ID UNREACHABLE"
   ```
2. Enable Outbound Mock / Deferral:
   - System worker will automatically hold messages in the transactional outbox (`api-co-id-pilot.sqlite`).
3. If outage persists > 30 minutes:
   - Update customer status message on landing portal captive page.
   - Send notification on Telegram/Community channel.
4. Once API.CO.ID restores connectivity:
   - Monitor outbox processing drain rate (`< 50 msg/sec` to avoid rate limits).
   - Verify delivery statuses update to `DELIVERED` and `READ`.

---

## SOP-11: Meta WABA Policy Lock (Error 131031) Resolution

### 1. Purpose & Scope
Remediate Meta WhatsApp Business Account policy violation or temporary 24-hour rate limit lock (Error 131031).

### 2. Roles Responsible
- **Operations Manager & Meta Business Admin**

### 3. Trigger & Diagnostics
- Log message: `API.CO.ID returned HTTP 400: Error 131031 (Account has been locked or restricted)`.

### 4. Step-by-Step Execution
1. **Immediate Action:**
   - Engage `STOP_SALE=true` to prevent customers from purchasing vouchers they cannot receive:
     ```bash
     ssh deploy@139.190.99.196 "sudo touch /var/lib/biconnect/api-co-id-pilot.stop"
     ```
2. **Access Meta Business Suite:**
   - Log into `https://business.facebook.com` -> Select WABA for `+62 851-2111-4667`.
   - Navigate to **WhatsApp Manager > Account Quality**.
   - Review policy violation notice (e.g., Template quality score drop, Spam flag, Payment method failure).
3. **Submit Official Review:**
   - Submit business verification documents if re-KYC requested.
   - If false-positive spam flag: Request appeal explaining transactional ISP voucher delivery nature.
4. **Resumption:**
   - When Meta Account Quality displays "Active / Low / Medium" status:
     - Follow **SOP-14: Safe Resumption**.

---

## SOP-12: Ruijie Cloud & Local Gateway Connectivity Failures

### 1. Purpose & Scope
Handle disconnection between BiConnect backend and Ruijie Reyee Cloud AP gateway.

### 2. Symptoms
- Voucher validation requests timing out.
- Local clients unable to authenticate with generated vouchers at captive portal.

### 3. Step-by-Step Execution
1. Verify Cloud Controller status:
   ```bash
   ping -c 4 cloud-as.ruijienetworks.com
   ```
2. Verify Local Gateway / Master AP Heartbeat:
   - Log into Ruijie Cloud Dashboard.
   - Inspect status of `BiConnect-AP-Core`.
   - If gateway shows "Offline", contact on-site local technician to inspect physical power and PoE injector.
3. If Cloud API is down but local AP is operating:
   - Local Reyee AP retains offline voucher cache for previously provisioned vouchers. Existing customers continue browsing uninterrupted.
   - Suspend new voucher purchases until cloud controller synchronizes.

---

## SOP-13: Starlink Uplink Outage & Local Mesh Degraded Mode

### 1. Purpose & Scope
Respond to Starlink satellite uplink disconnection caused by severe weather (rain fade) or satellite handover disruption.

### 2. Roles Responsible
- **Local On-Site Technician & NOC Operator**

### 3. Step-by-Step Execution
1. Check Starlink Dishy Status:
   - Access Starlink Management Console: `http://192.168.100.1` (or local management subnet).
   - Check status: `ONLINE`, `SEARCHING`, `OBSTRUCTED`, or `OFFLINE`.
2. Inspect Starlink Obstruction Map:
   - Confirm no physical tree branches or debris on Dishy surface.
3. If Weather Outage (Severe Monsoonal Rain):
   - Rain fade typically clears within 15–30 minutes.
   - Captive portal displays: "Koneksi Satelit Sedang Terganggu Cuaca Ekstrem. Mohon Tunggu Beberapa Menit."
4. If Outage > 2 Hours:
   - Activate secondary LTE / 4G cellular backup gateway on WAN-2 if available.

---

## SOP-14: Emergency Stop Activation & Safe Resumption

### 1. Purpose & Scope
Immediately cease all outbound messaging, public sales, and automated transactions during a major security or operational incident.

### 2. Roles Responsible
- **Any NOC Operator / SRE on Duty**

### 3. Immediate Activation Steps (Stop Sale & Messaging)
1. **Via CLI:**
   ```bash
   ssh deploy@139.190.99.196 "sudo touch /var/lib/biconnect/api-co-id-pilot.stop && sudo systemctl reload biconnect-api"
   ```
2. **Via Admin Dashboard:**
   - Click topbar badge **STOP_SALE** -> Select **"EMERGENCY LOCKDOWN"** -> Confirm dialog.
3. **Behavior Verification:**
   - Any customer messaging "Beli" receives automated maintenance notice:
     *"Layanan pembelian voucher sedang dalam pemeliharaan sistem terjadwal. Mohon coba kembali beberapa saat lagi."*
   - Payment webhooks accept signatures but hold fulfillment in `HELD_EMERGENCY_STOP`.

### 4. Safe Resumption Steps
1. Verify underlying issue is 100% resolved.
2. Verify inventory and database integrity.
3. Remove emergency stop lock:
   ```bash
   ssh deploy@139.190.99.196 "sudo rm -f /var/lib/biconnect/api-co-id-pilot.stop && sudo systemctl reload biconnect-api"
   ```
4. Verify system logs confirm `EMERGENCY_STOP_CLEARED`.

---

## SOP-15: Database Backup, Snapshotting & Disaster Restoration

### 1. Purpose & Scope
Ensure zero data loss for orders, vouchers, payments, and audit trails through automated snapshots and verified point-in-time recovery.

### 2. Roles Responsible
- **SRE / Database Administrator**

### 3. Automated Backup Configuration
- Automated SQLite `.backup` runs every 6 hours via cron:
  `/var/backups/biconnect/biconnect_YYYYMMDD_HHMMSS.sqlite.gz`
- Daily offsite snapshot synced to encrypted S3 / Cloudflare R2 bucket.

### 4. On-Demand Pre-Deployment Backup
```bash
sudo -u biconnect /opt/biconnect/current/deploy/scripts/verify_safe_r2_sqlite.py --snapshot-now
```

### 5. Disaster Restoration Procedure
1. Stop API and Worker services:
   ```bash
   sudo systemctl stop biconnect-api biconnect-worker
   ```
2. Move corrupted database to quarantine:
   ```bash
   sudo mv /var/lib/biconnect/biconnect.sqlite /var/lib/biconnect/biconnect.sqlite.corrupt.$(date +%s)
   ```
3. Restore from verified backup:
   ```bash
   gunzip -c /var/backups/biconnect/latest_verified_backup.sqlite.gz > /var/lib/biconnect/biconnect.sqlite
   sudo chown biconnect:biconnect /var/lib/biconnect/biconnect.sqlite
   sudo chmod 660 /var/lib/biconnect/biconnect.sqlite
   ```
4. Perform integrity check:
   ```bash
   sqlite3 /var/lib/biconnect/biconnect.sqlite "PRAGMA integrity_check;"
   ```
5. Restart services and verify health:
   ```bash
   sudo systemctl start biconnect-api biconnect-worker
   sudo /opt/biconnect/current/deploy/scripts/healthcheck.sh
   ```

---

## SOP-16: Security Incidents & Credential Compromise Response

### 1. Purpose & Scope
Contain, eradicate, and recover from any suspected leak of API keys, database credentials, or server compromise.

### 2. Roles Responsible
- **Security Incident Commander & Lead SRE**

### 3. Execution
1. **Immediate Revocation & Isolation:**
   - Execute **SOP-14: Emergency Stop Activation**.
   - If VPS access compromised: Isolate server via firewall (`ufw default deny incoming`).
2. **Credential Rotation:**
   - **Mayar API Key:** Rotate secret in Mayar Dashboard -> Update `/etc/biconnect/biconnect.env`.
   - **DOKU Secret Key:** Rotate secret in DOKU Back Office -> Update `/etc/biconnect/biconnect.env`.
   - **API.CO.ID Webhook Secret:** Execute rotation script:
     ```bash
     sudo -u biconnect /opt/biconnect/current/deploy/scripts/install_api_co_id_webhook_secret.ps1
     ```
   - **Ruijie Open API Token:** Invalidate existing app secret in Ruijie Cloud Portal and issue new token.
3. Restart all services:
   ```bash
   sudo systemctl restart biconnect-api biconnect-worker
   ```
4. Conduct forensic audit on `/var/log/biconnect/` and auth logs.

---

## SOP-17: Customer Complaint Handling & Voucher Resend

### 1. Purpose & Scope
Provide prompt, professional resolution for customers reporting missing vouchers, login difficulties, or slow speeds.

### 2. Roles Responsible
- **Tier-1 Support Specialist**

### 3. Step-by-Step Execution
1. Obtain Customer Phone Number.
2. In Dashboard -> Navigate to `#orders` -> Locate settled order.
3. If voucher code is active and unused:
   - Click **"Resend Voucher"** button on the order detail card.
   - System re-queues outbound message to customer WhatsApp with high priority.
4. If customer reports "Code Invalid" on Reyee Captive Portal:
   - Check MAC binding: Customer may have used voucher on Phone 1, then tried on Laptop.
   - Advise customer of 1-device policy for that tier.
   - If needed, release MAC binding in Ruijie Cloud Console.

---

## SOP-18: Multi-Tier Support Escalation Framework

### 1. Purpose & Scope
Define clear response times (SLA) and escalation tiers for operational incidents.

### 2. Escalation Hierarchy

```
[Tier 1: Customer Support]
       │
       ▼ (Issue unresolved after 10 min)
[Tier 2: NOC Operator / Systems Admin]
       │
       ▼ (Bug, API Outage, Database issue > 20 min)
[Tier 3: Lead SRE / Backend Engineer / Security Officer]
       │
       ▼ (Critical security breach / total business halt)
[Executive: CTO / Managing Director]
```

### 3. SLA Targets
- **P0 (Total Service Down / Security Breach):** Response < 5 minutes, Resolution < 1 hour.
- **P1 (Payment or WhatsApp Down, Sales Halted):** Response < 15 minutes, Resolution < 2 hours.
- **P2 (Single Customer Voucher Failure):** Response < 30 minutes, Resolution < 4 hours.
- **P3 (General Query / UI Bug):** Response < 4 hours, Resolution < 24 hours.

---

## SOP-19: Controlled Release Deployment (Zero-Downtime Rollout)

### 1. Purpose & Scope
Deploy verified release candidates to production VPS `139.190.99.196` safely using symlink switching and automatic rollback triggers.

### 2. Roles Responsible
- **Release Commander & SRE**

### 3. Pre-Deployment Verification Gate
- [ ] Working tree clean and committed to Git master.
- [ ] 100% automated tests passing (backend pytest + frontend unit & Playwright).
- [ ] Release archive artifact verified (`.tar.gz` with SHA-256 manifest).
- [ ] Database backup snapshot verified (**SOP-15**).
- [ ] Operator authorization obtained.

### 4. Execution Commands
```bash
# 1. Upload release package to target
scp biconnect-release-v2026.XX.tar.gz deploy@139.190.99.196:/opt/biconnect/releases/

# 2. Extract and verify integrity
ssh deploy@139.190.99.196
cd /opt/biconnect/releases/
tar -xzf biconnect-release-v2026.XX.tar.gz -C /opt/biconnect/releases/v2026.XX/

# 3. Run database migrations in dry-run mode
sudo -u biconnect /opt/biconnect/releases/v2026.XX/venv/bin/alembic upgrade head --sql

# 4. Apply migrations and atomic symlink switch
sudo -u biconnect /opt/biconnect/releases/v2026.XX/venv/bin/alembic upgrade head
sudo ln -sfn /opt/biconnect/releases/v2026.XX /opt/biconnect/current

# 5. Reload services
sudo systemctl reload biconnect-api
sudo systemctl restart biconnect-worker
sudo systemctl reload nginx

# 6. Run post-deployment smoke verification
sudo /opt/biconnect/current/deploy/scripts/healthcheck.sh
```

---

## SOP-20: Emergency Rollback & State Recovery

### 1. Purpose & Scope
Revert to previous stable release within 60 seconds if post-deployment verification fails.

### 2. Roles Responsible
- **Release Commander & On-Call SRE**

### 3. Trigger Criteria
- `healthcheck.sh` returns exit code != 0.
- 5xx error rate spikes > 1% on `/api/` endpoints.
- Database deadlock or unhandled exception loops.

### 4. Step-by-Step Rollback Execution
1. **Atomic Symlink Reversion:**
   ```bash
   ssh deploy@139.190.99.196
   # Revert symlink to previous release (e.g. M21.1)
   sudo ln -sfn /opt/biconnect/releases/biconnect-release-20261123T060126Z-efa96e8f4f /opt/biconnect/current
   ```
2. **Reload Processes:**
   ```bash
   sudo systemctl reload biconnect-api
   sudo systemctl restart biconnect-worker
   sudo systemctl reload nginx
   ```
3. **If Database Schema Changed:**
   - Execute database restore using pre-deployment snapshot per **SOP-15**.
4. **Post-Rollback Verification:**
   ```bash
   sudo /opt/biconnect/current/deploy/scripts/healthcheck.sh
   ```
5. **Issue Incident Alert:**
   - Post incident notification in `#biconnect-ops` and initiate Root Cause Analysis (RCA).

---

## DOCUMENT APPROVAL & AUDIT SIGN-OFF

- **Author:** Principal Software Architect, SRE & Operations Lead
- **Security Sign-Off:** SRE Security & Network Operations Team
- **Production Status:** Approved for Reference — Deployment Deferred Pending External Clearances (Meta WABA & Mayar KYC)
