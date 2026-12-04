# BICONNECT — INCIDENT MANAGEMENT & ROLLBACK SOP

**Document ID:** BICONNECT-SOP-INCIDENT-001  
**Classification:** Operational Security & Incident Response  
**Target Audience:** On-Call Engineers, Network Administrators, Support Operations  

---

## 1. INCIDENT SEVERITY CLASSIFICATION

| Severity | Definition | Examples | SLA Response | Escalation Target |
|:---:|:---|:---|:---:|:---|
| **P0 (Critical)** | Core revenue or security impact: customers charged but vouchers not delivered; unauthorized transactions; database corruption; security breach. | DOKU webhook forgery, customer vault corrupted, double billing. | **< 15 minutes** | Immediate Stop-Sale; Escalate to Principal Architect & Operator |
| **P1 (High)** | Degradation of primary service: WhatsApp bot disconnected; payment checkout timeouts; Ruijie Cloud unreachable. | API.CO.ID device unlinked, 429 rate limit hit. | **< 30 minutes** | Backend Engineer & Network Operator |
| **P2 (Medium)** | Secondary feature failure: Admin dashboard reporting delayed; non-critical package out of stock. | Admin chart slow, 1HARI_5GB inventory depleted. | **< 2 hours** | On-Duty Administrator |
| **P3 (Low)** | Minor cosmetic or non-blocking issues: typo in FAQ message; non-critical log formatting. | Clarification needed in `/help`. | **< 24 hours** | Support Staff |

---

## 2. EMERGENCY STOP-SALE KILL SWITCH

If an unexpected financial or security incident occurs, the **Emergency Stop-Sale Switch** must be activated immediately to prevent customers from making purchases or losing money.

### 2.1 Activation Procedure
#### Option A: Via Environment File & Service Reload (Fastest)
```bash
# SSH into production server
sudo sed -i 's/BICONNECT_STOP_SALE_ENABLED=false/BICONNECT_STOP_SALE_ENABLED=true/' /home/biconnect/app/.env.production
sudo systemctl restart biconnect-backend
```

#### Option B: Via Admin CLI
```bash
cd /home/biconnect/app/backend
source .venv/bin/activate
python -m app.scripts.emergency_controls --set-stop-sale=true --reason="Investigating payment discrepancy"
```

### 2.2 Customer Experience During Stop-Sale
When the stop-sale switch is active:
- Bot immediately halts invoice generation and payment checkout.
- If a customer types "Beli", "Menu", or selects a package, the bot responds:
  > *"Halo! Layanan pembelian voucher BiConnect saat ini sedang dalam pemeliharaan sistem berkala demi kenyamanan Anda. Pembelian akan segera dibuka kembali dalam beberapa saat. Untuk bantuan darurat, silakan hubungi admin kami di 08xxxxxxxxx. Terima kasih atas pengertian Anda."*
- Existing voucher lookups (`/status`, `/voucher`) and `/help` remain active.

---

## 3. DATABASE RESTORATION PROCEDURE

In the event of accidental data corruption or hardware failure:

### Step 1: Halt Application Services
```bash
sudo systemctl stop biconnect-worker
sudo systemctl stop biconnect-backend
```

### Step 2: Identify Latest Verified Backup
```bash
ls -lt /home/biconnect/backups/customer_vault_*.sqlite.gz | head -n 5
```

### Step 3: Verify Integrity & Checksum
```bash
# Decompress candidate backup
gunzip -k /home/biconnect/backups/customer_vault_20261109_020000.sqlite.gz

# Check SHA256 matches generated hash
sha256sum -c /home/biconnect/backups/customer_vault_20261109_020000.sqlite.sha256

# Execute SQLite integrity check
sqlite3 /home/biconnect/backups/customer_vault_20261109_020000.sqlite "PRAGMA integrity_check;"
# MUST return: ok
```

### Step 4: Quarantine Damaged Database & Restore
```bash
mv /home/biconnect/data/.private/customer_vault.sqlite /home/biconnect/data/.private/customer_vault_quarantine_$(date +%s).sqlite
cp /home/biconnect/backups/customer_vault_20261109_020000.sqlite /home/biconnect/data/.private/customer_vault.sqlite
chmod 600 /home/biconnect/data/.private/customer_vault.sqlite
```

### Step 5: Restart Application & Run Health Check
```bash
sudo systemctl start biconnect-backend
sudo systemctl start biconnect-worker
curl -s http://127.0.0.1:8000/health | jq .
```

---

## 4. ENCRYPTION KEYRING ROTATION SOP

BiConnect supports seamless AES-256-GCM key rotation using primary and secondary keychains:

1. **Generate New Master Key:**
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
2. **Update Environment File:**
   - Move the current `AES_ENCRYPTION_KEY` to `AES_KEYRING_PREVIOUS`.
   - Set the newly generated key as `AES_ENCRYPTION_KEY`.
3. **Execute In-Place Re-Encryption CLI:**
   ```bash
   python -m app.scripts.rotate_voucher_keys --dry-run=false
   ```
   *The script decrypts stored voucher passwords with the previous key and re-encrypts them with the new primary key in an atomic transaction.*
4. **Restart Services:**
   ```bash
   sudo systemctl restart biconnect-backend
   ```

---

## 5. PAYMENT RECONCILIATION DISCREPANCY SOP

### Scenario A: Customer Charged, Order Shows `PENDING` (Late Webhook)
1. Query order via CLI:
   ```bash
   python -m app.scripts.order_reconciliation --order-id=ORD-PRD-XXXXXXXX
   ```
2. The reconciliation worker queries DOKU Check Status API.
3. If DOKU reports `SUCCESS`, the order is automatically settled, voucher decrypted and dispatched to the customer's WhatsApp outbox.

### Scenario B: Customer Paid, Stock Depleted (`PAID_AWAITING_STOCK`)
1. **Option 1 (Restock):** Ingest new vouchers via `import_pre_provisioned_vouchers.py`. The background worker will automatically fulfill and dispatch the voucher.
2. **Option 2 (Refund):** If customer requests a refund:
   - Perform bank transfer or e-wallet refund from merchant account.
   - Obtain formal transaction reference (e.g. `DOKU-REF-20261109-082`).
   - Confirm refund via Admin Dashboard or CLI:
     ```bash
     python -m app.scripts.confirm_refund --order-id=ORD-PRD-XXXXXXXX --reference="DOKU-REF-20261109-082" --proof="SETTLED:BCA-TRANSFER-TRX992812"
     ```
   - System updates order to `REFUNDED` and sends confirmation message to customer.

---

## 6. RUIJIE HARDWARE / CAPTIVE PORTAL OUTAGE SOP

If the physical gateway EG310GH-P-E stops responding or captive portal fails to load:

```mermaid
flowchart TD
    A["Customer reports captive portal not loading"] --> B{"Check Gateway Ping"}
    B -->|"Timeout"| C["Physical Power Cycle Gateway"]
    B -->|"Reachable"| D{"Check DNS & Captive Redirect"}
    D -->|"Port 80/443 Blocked"| E["Restart Ruijie Web Portal Engine"]
    D -->|"Authentication Server Error"| F["Check Local Radius/User Database on Gateway"]
    C --> G["Verify Captive Portal on SSID BiConnect-WiFi"]
    E --> G
    F --> G
```

1. **Power & Network Check:** Verify PoE power to EG310GH-P-E and fiber ONT uplink status.
2. **Gateway Diagnostic Check:** Log into gateway local WebUI (`https://192.168.110.1` or management IP) and inspect CPU/RAM usage and user session capacity.
3. **Emergency Bypass Mode:** In the event of prolonged gateway malfunction, enable "Free WiFi / Auth Bypass" temporarily in Ruijie WebUI so users maintain internet connectivity while hardware is repaired.
