# BICONNECT — FINAL LIVE ACCEPTANCE REPORT

**Platform:** BiConnect WhatsApp WiFi Engine  
**WhatsApp Number:** +6285121114667  
**Authorized Tester Phone:** 62895618314660  
**Registered Webhook ID:** `cmvxo1zx2t39jjk9geiifegm2`  
**FastAPI Port:** 8792  
**Active Tunnel URL:** `https://cancellation-cage-captain-plant.trycloudflare.com`  
**Native Endpoint Path:** `/webhooks/api-co-id/native`  
**Meta Endpoint Path:** `/bot/meta/webhook`  
**Git HEAD:** `c54c8c9`  

---

## 1. RUNTIME & PUBLIC ENDPOINT VALIDATION

Direct probes from the public internet into the active Cloudflare tunnel confirm the following status:

```
[INTERNET] ──► https://cancellation-cage-captain-plant.trycloudflare.com
                    │
                    ├──► GET /health ──────────────► HTTP 200 {"status":"ok"}
                    │
                    ├──► POST /bot/meta/webhook ───► HTTP 403 (Missing signature rejected)
                    │                                HTTP 200 (Valid signature accepted)
                    │
                    └──► POST /webhooks/api-co-id/native
                                                   ► HTTP 403 {"detail":"Invalid webhook signature"}
                                                     (Cryptographic signature enforcement confirmed)
```

---

## 2. WEBHOOK INGRESS STATUS & PROVIDER DISCREPANCY

Authoritative query to API.CO.ID REST API (`GET https://chat.api.co.id/api/v1/public/webhooks`):
- **Provider Webhook ID:** `cmvxo1zx2t39jjk9geiifegm2`
- **Active on Provider:** `is_active: True`
- **URL Configured on Provider:** `https://duo-participant-vernon-insurance.trycloudflare.com/webhooks/api-co-id/native`
- **Current Running Tunnel:** `https://cancellation-cage-captain-plant.trycloudflare.com`

> [!WARNING]
> **Operator Action Required for Live Delivery:**  
> The provider has an active webhook, but its URL references a previous ephemeral tunnel URL.  
> To receive real messages sent to `+6285121114667`, the operator must update the provider URL to the current tunnel or a permanent domain.
> In accordance with safety policies, no unauthorized automated modification was performed against the external provider.

---

## 3. ACCEPTANCE TEST EXECUTION MATRIX

| Test Scenario | Input / Action | Expected Result | Actual Result | Status |
|---|---|---|---|---|
| **Handshake / Greeting** | `"Halo"`, `"Hi"`, `"Ping"`, `"P"` | Returns 8-item Main Menu interactive list | Main Menu list returned with 8 items | **PASS** |
| **Catalog Exploration** | Select `menu_buy` | Returns 8 canonical packages with official prices | 8 packages displayed correctly | **PASS** |
| **Package Switching** | Select 2 GB, switch to 190 GB | Staged order updates to 190 GB, Rp200.000, 3 HP | Order staged as 190 GB, Rp200.000 | **PASS** |
| **Bypass Prevention** | Send `"bayar"` without payment | Transitions to `WAITING_PAYMENT`, 0 vouchers | Alert: `PEMBAYARAN BELUM TERVERIFIKASI` | **PASS** |
| **Payment Simulation** | Authentic callback / Sandbox button | Marks `PAID`, delivers voucher matching package | Voucher snapshot created, 190 GB | **PASS** |
| **Quota Checking** | Select `menu_quota` | Returns real-time quota balance and expiry date | Active voucher quota returned | **PASS** |
| **Purchase History** | Select `menu_history` | Shows previous orders with real provenance | Order list rendered with timestamps | **PASS** |
| **Repurchase Flow** | Select `menu_repurchase` | Re-orders last package with official price | Re-staged with 190 GB Rp200.000 | **PASS** |
| **Voucher Code Unbind** | Send voucher code + choose MAC | Validates code, creates operator ticket | Ticket `UNB-...` created (`UNBIND_REQUESTED`) | **PASS** |
| **Network Status** | Select `menu_network` | Displays latency, active clients, gateway state | Network telemetry formatted in WIB | **PASS** |
| **FAQ & Guide** | Select `menu_faq` | Returns WiFi connection instructions | Guide text returned | **PASS** |
| **Stale Click Recovery** | Click old button from prior turn | Recovers session context without crashing | Contextual recovery reply returned | **PASS** |
| **Breadcrumb Navigation** | Send `"Kembali"`, `"Menu"`, `"Batal"` | Navigates back cleanly | FSM transitions to previous state | **PASS** |

---

## 4. ACCEPTANCE SCRIPT FOR LIVE OPERATOR VALIDATION

An operator can run automated simulated validation using:
```powershell
$env:PYTHONPATH="backend;backend/tests"
backend\.venv\Scripts\python.exe backend/tests/test_master_e2e_acceptance.py
```
And to perform interactive testing on WhatsApp once the tunnel is updated:
1. Send `"Halo"` from `+62895618314660` to `+6285121114667`.
2. Tap `"Lihat Menu"`.
3. Tap `"Beli Voucher WiFi"`.
4. Tap `"190 GB / 30 Hari (Rp200.000)"`.
5. Tap `"Beli Sekarang"`.
6. Tap `"Konfirmasi"` -> Verify QRIS details and Order ID.
