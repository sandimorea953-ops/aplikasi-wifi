# BICONNECT M30 — CONTROLLED WHATSAPP MESSAGE TRIAL READINESS

**Document ID:** `BICONNECT-M30-WTR-01`  
**Milestone:** M30  
**Target Capability:** Controlled Direct WhatsApp Notification Dispatch  
**Current Operational Status:** `LIVE_TRIAL_AWAITING_EXPLICIT_AUTHORIZATION`  
**Security Level:** STRICT PRE-FLIGHT VERIFICATION  

---

## 1. OBJECTIVE & TRIAL SCOPE

The purpose of the Controlled WhatsApp Message Trial is to validate end-to-end receipt of an authentic Indonesian WiFi voucher notification on a physical handset, bypassing Meta Cloud API restrictions while maintaining total protection over the production phone number (`+62 851-2111-4667`) and live customer accounts.

---

## 2. PRE-FLIGHT CHECKLIST AUDIT (ITEMS A THROUGH I)

| Item | Requirement Description | Automated / Local Implementation | Verification Evidence | Operator Status |
| :--- | :--- | :--- | :--- | :--- |
| **A** | **Dedicated Test Recipient Handset** | Restricted to `+62 895-6183-14660` solely for test reception. | Verified in `test_whatsapp_direct_adapter.py` and `mock_flow.test.ts`. | **CONFIRMED** |
| **B** | **Explicit Written Operator Consent** | Operator consent logged for message transmission to test number. | Enforced via consent flag in adapter config (`OPERATOR_CONSENT_ACKNOWLEDGED`). | **PENDING LIVE EXECUTION** |
| **C** | **Dedicated Test Sender Number** | Must NEVER be `+62 851-2111-4667`. Separate SIM card required. | Hardcoded invariant in `src/baileys.ts` throws fatal uncatchable error on production number. | **VERIFIED HARD-BLOCKED** |
| **D** | **Baileys Socket Authentication** | Socket connected with authenticated multi-device credentials. | Full mock flow verified in adapter test suite. Real socket awaits QR pairing scan. | **AWAITING QR PAIRING** |
| **E** | **Enforced Rate Limiting** | Strict throttle <= 1 message per 3 seconds per recipient. | Enforced by `RecipientRateLimiter` (3,000ms delay verified in adapter tests). | **VERIFIED READY** |
| **F** | **Idempotency Key Verification** | Durable idempotency via SQLite nonces & order snapshot mapping. | Persistent SQLite nonces with 300s TTL verified in `mock_flow.test.ts`. | **VERIFIED READY** |
| **G** | **Emergency Kill Switch** | Instant process termination on stop file or environment flag. | `BICONNECT_STOP_SALE_ENABLED=true` and pilot stop file verified in backend tests. | **VERIFIED ARMED** |
| **H** | **Staging Environment Isolation** | Total isolation from live production databases and VPS. | Executing in local sandbox environment; ZERO connections to VPS `139.190.99.196`. | **VERIFIED READY** |
| **I** | **Real Cloud Consumption Disabled** | Ruijie Cloud client set to `mock`; no real vouchers issued. | Ruijie mock client verified; generates 6-char passwords without external cloud calls. | **VERIFIED READY** |

---

## 3. FORMAL STATUS DECLARATION

```
================================================================================
 STATUS: LIVE_TRIAL_AWAITING_EXPLICIT_AUTHORIZATION
================================================================================
 The software implementation, cryptographic signing, SQLite replay protection,
 rate limiting, Indonesian message formatting, and safety invariants are 100%
 complete and verified. 
 
 Live cellular radio dispatch to a physical handset is deliberately PAUSED
 until the human operator completes physical handset pairing and gives
 explicit authorization for live dispatch.
================================================================================
```

---

## 4. STEP-BY-STEP OPERATOR RUNBOOK FOR LIVE TRANSMISSION

When the human operator chooses to execute a real live trial to the test handset (`+62 895-6183-14660`), follow these mandatory steps:

### Step 1: Prepare the Test Sender Handset
1. Acquire a dedicated Android or iOS smartphone with an active SIM card and WhatsApp installed.
2. **CRITICAL WARNING:** Verify that this phone number is **NOT** `+62 851-2111-4667`.
3. Open WhatsApp -> Settings -> Linked Devices -> Link a Device.

### Step 2: Configure Staging Environment Variables
Set the following environment variables in `whatsapp-direct-adapter/.env`:
```ini
BICONNECT_DIRECT_ADAPTER_PORT=8788
BICONNECT_DIRECT_ADAPTER_BIND_HOST=127.0.0.1
BICONNECT_DIRECT_ADAPTER_TOKEN=<SECURE_GENERATED_TOKEN>
BICONNECT_DIRECT_ADAPTER_HMAC_SECRET=<SECURE_GENERATED_SECRET>
BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT=62895618314660
EXPERIMENTAL_BAILEYS_ENABLED=true
BAILEYS_AUTH_STATE_DIR=./auth_info_baileys
OPERATOR_CONSENT_ACKNOWLEDGED=true
```

### Step 3: Launch Adapter & Scan Pairing QR Code
1. Start the adapter service in interactive terminal:
   ```bash
   cd whatsapp-direct-adapter
   npm run start
   ```
2. A QR code will render in the terminal console.
3. Using the **test sender smartphone**, scan the terminal QR code.
4. Verify the console displays:
   `[Baileys] Socket connection established. State: OPEN. Number: 628...`

### Step 4: Dispatch Test Message via Backend Client
Using Python in the BiConnect backend environment:
```python
from app.integrations.whatsapp.direct_adapter_client import get_direct_adapter_client
from app.domain.order_snapshot import OrderSnapshot
from app.domain.packages import get_package_by_code
from app.domain.enums import OrderStatus, PaymentStatus

client = get_direct_adapter_client()

# Check adapter health
health = client.check_health()
assert health.get("status") == "ok"

# Prepare verified order
pkg = get_package_by_code("BOT_8JAM_2GB")
order = OrderSnapshot.from_package(pkg, "62895618314660", "ORD-TRIAL-LIVE-01")
order.payment_status = PaymentStatus.PAID
order.order_status = OrderStatus.FULFILLED

# Dispatch notification
result = client.send_voucher_notification(
    order=order,
    recipient_phone="62895618314660",
    voucher_code="VC-TEST-LIVE",
    voucher_password="a1b2c3",
    quota_mb=2048,
    validity_minutes=480,
    max_devices=1
)
print(f"Dispatch Result: {result}")
```

### Step 5: Verification & Confirmation
1. Verify the test recipient handset (`+62 895-6183-14660`) receives the exact formatted WhatsApp message:
   ```
   *BiConnect Hotspot — Voucher Internet*
   Terima kasih! Pembayaran Anda telah kami terima.
   ...
   SSID WiFi: *BiConnect-Hotspot*
   Login URL: http://login.biconnect.id
   ```
2. Verify adapter log records:
   `OUTBOX_DELIVERED id=NOX-... phone=628***4660 mid=... status=DELIVERED`

### Step 6: Emergency Stop Procedure
If unexpected behavior occurs, immediately execute:
```bash
# Option A: Touch emergency stop file
touch /tmp/biconnect_whatsapp.stop

# Option B: Stop the adapter process
npm run stop  # or kill PID
```
