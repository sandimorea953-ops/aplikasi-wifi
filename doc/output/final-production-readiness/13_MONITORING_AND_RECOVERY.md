# 13. Monitoring, Observability & Disaster Recovery Runbook

## 1. System Health & Observability Endpoints
BiConnect provides real-time diagnostic endpoints for monitoring uptime, service health, and queues:

### 1.1 Webhook Health Check
`GET /webhooks/api-co-id/native`
- Response: `HTTP 200 OK`
- Diagnostic fields:
  - `status`: `"ready"`
  - `sender_configured`: `true`
  - `secret_configured`: `true`
  - `phone_number_id`: `"cmvua5domzxbljk9gl7u598tx"`
  - `pilot_budget`: Outbound dispatch stats, cost alerts.
  - `reminder_scheduler`: Background cron stats, total cycles, last scanned vouchers.

### 1.2 Administrative Status Dashboard
`GET /api/admin/overview`
- Order volume by status (`WAITING_PAYMENT`, `PAID`, `FULFILLED`).
- Reconciliation recovery statistics.
- Storage capacity and database integrity status.

---

## 2. Disaster Recovery Scenarios & Procedures

### Scenario A: Server Crash or Restart During Active Transaction
- **Impact:** An order was initiated and the customer paid, but the server crashed before the callback was received.
- **Recovery Procedure:**
  1. Server restarts and loads `CustomerDataStore`.
  2. When the customer sends "Cek Status Bayar" or when `DokuReconciliationService` runs, it queries DOKU Check Status API for the order invoice.
  3. DOKU confirms `transaction.status == "SUCCESS"`.
  4. `VoucherFulfillmentService` authoritatively issues the voucher and updates the database.
  5. The voucher is delivered to the customer via WhatsApp.
  6. **Zero loss of customer funds or vouchers.**

### Scenario B: Cloudflare Tunnel Transient Failure
- **Impact:** DOKU attempts to send a webhook while the tunnel is reconnecting, receiving a 502/504 error.
- **Recovery Procedure:**
  1. DOKU automatically queues retries according to its notification retry policy.
  2. If all retries are exhausted before the tunnel recovers, the customer clicks "Cek Status Bayar" in WhatsApp.
  3. BiConnect triggers active reconciliation directly to DOKU's Check Status API, fulfilling the order immediately.

### Scenario C: WhatsApp API.CO.ID Outage
- **Impact:** Customer paid and voucher was fulfilled in the database, but API.CO.ID returned 500 or timed out.
- **Recovery Procedure:**
  1. `VoucherFulfillmentService` stores the notification in `notification_outbox` with status `PENDING`.
  2. The background outbox dispatcher periodically scans `notification_outbox` for `PENDING` or `FAILED` notifications.
  3. Once API.CO.ID recovers, the message is dispatched with full deduplication.
  4. The customer can also view their voucher at any time by selecting "Cek Kuota" or "Riwayat Pembelian".

---

## 3. Database Backup & Restore Runbook
- **Automated Backup:** Run `powershell -File deploy/scripts/backup.ps1`. Creates gzipped snapshot in `deploy/backups/`.
- **Integrity Verification:** Run `sqlite3 .private/customer_vault.sqlite "PRAGMA integrity_check;"`.
- **Restoration:** Run `powershell -File deploy/scripts/restore.ps1 -BackupFile <path>`.
