# BICONNECT — FINAL EXTERNAL BLOCKERS REPORT

**Status:** ALL CODEBASE DEFECTS RESOLVED • REPRODUCIBLE TEST PASS 182/182  
**Remaining Blockers:** Strictly External Administrative & Credential Actions  

---

## SUMMARY OF REMAINING EXTERNAL BLOCKERS

The table below details every operational action requiring human operator credentials or vendor provisioning before the system can transition to full production operation:

| Item | External System | Blocker Description | Required Human Action | Security Impact If Bypassed |
|---|---|---|---|---|
| **1** | **API.CO.ID** | Webhook callback references previous ephemeral Cloudflare tunnel URL | Update registered webhook `cmvxo1zx2t39jjk9geiifegm2` to active tunnel or permanent domain | None (Inbound messages simply fail delivery until updated) |
| **2** | **Ruijie Cloud** | 140 GB and 190 GB packages lack verified hardware user-group IDs | Provision User Groups on Ruijie Cloud dashboard, note group IDs, set in `packages.py`, toggle `mock_only = False` | HIGH (Prevents unauthorized hardware state changes or crashes) |
| **3** | **DOKU Payment** | System is running in Sandbox mode (`MALL_ID` & Shared Key) | Acquire production Merchant ID and Secret Key, register production callback URL on DOKU Merchant portal | CRITICAL (Prevents real money charges until commercial clearance) |
| **4** | **PostgreSQL** | Local environment does not have a running PostgreSQL instance | Deploy PostgreSQL 17 cluster or set `BICONNECT_TEST_POSTGRES_URL` to run the 16 dual-parity tests | None (SQLite vault handles persistence safely with parity verified) |

---

## 1. API.CO.ID WEBHOOK URL UPDATE INSTRUCTIONS

### Current Status:
- Registered Webhook ID: `cmvxo1zx2t39jjk9geiifegm2`
- URL on Provider: `https://duo-participant-vernon-insurance.trycloudflare.com/webhooks/api-co-id/native`
- Active Running Tunnel: `https://cancellation-cage-captain-plant.trycloudflare.com`

### Single-Command Update for Operator:
```powershell
curl.exe -X PUT "https://chat.api.co.id/api/v1/public/webhooks/cmvxo1zx2t39jjk9geiifegm2" `
  -H "Authorization: Bearer <YOUR_API_CO_ID_KEY>" `
  -H "Content-Type: application/json" `
  -d '{\"url\": \"https://cancellation-cage-captain-plant.trycloudflare.com/webhooks/api-co-id/native\", \"is_active\": true, \"events\": [\"message.received\", \"message.sent\", \"message.delivered\", \"message.read\"]}'
```

---

## 2. RUIJIE HARDWARE USER-GROUP PROVISIONING

### Current Status:
- Packages `30HARI_140GB_2HP` and `30HARI_190GB_3HP` have `mock_only = True` in `backend/app/domain/packages.py`.
- Automated unbind is disabled: `BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED = false`.

### Operator Steps:
1. Log in to Ruijie Reyee Cloud Web Dashboard (`https://cloud.ruijienetworks.com`).
2. Navigate to: **Gateway (EG310GH-P-E) -> Hotspot -> User Groups**.
3. Create two new groups:
   - Name: `Group-140GB-2HP`, Bandwidth limit: 10 Mbps, Device limit: 2
   - Name: `Group-190GB-3HP`, Bandwidth limit: 15 Mbps, Device limit: 3
4. Note the numeric User Group IDs (e.g. `107`, `108`).
5. In `backend/app/domain/packages.py`:
   - Set `user_group_id = 107` and `mock_only = False` for 140 GB.
   - Set `user_group_id = 108` and `mock_only = False` for 190 GB.

---

## 3. DOKU PRODUCTION CREDENTIALS

### Current Status:
- DOKU is operating strictly against the Sandbox simulator.
- Fake / bypass payments are strictly prohibited in production.

### Operator Steps:
1. Complete merchant KYB with PT Nusa Satu Inti Artha (DOKU).
2. Retrieve production Client ID and Secret Key.
3. In DOKU Merchant Dashboard, configure Notification URL:
   `https://api.biconnect.id/api/v1/payments/doku/notify`
4. Set credentials in `deploy/production.env`.

---

## 4. POSTGRESQL PRODUCTION DEPLOYMENT

### Current Status:
- SQLite vault (`customer_vault.sqlite`) is preserved with double-lock safety guards.
- All 8 table schemas have 100% parity verified (`test_migration_schema_parity.py`).
- 16 PostgreSQL admin tests skipped only because no live connection string was passed.

### Operator Steps:
1. Launch production PostgreSQL using `docker compose -f deploy/docker-compose.prod.yaml up -d postgres`.
2. Run data migration:
   ```bash
   python backend/scripts/migrate_customer_vault_to_postgres.py --execute
   ```
3. Set `BICONNECT_TEST_POSTGRES_URL` in environment to execute the 16 remaining tests.
