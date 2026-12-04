# BiConnect M32.2 — Security & Fail-Closed Hardening Report

- **Milestone:** `M32.2 — Official WhatsApp Channel Recovery & Live Pilot Readiness`
- **Security Status:** **`VERIFIED_LOCAL_FAIL_CLOSED`**

---

## 1. Fail-Closed Environment Defaults ([config.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/config.py))

All commercial, fulfillment, and unofficial transport toggles now start **fail-closed** when environment variables are omitted:

| Control | Previous Default | Hardened M32.2 Default |
|---|---|---|
| `Settings.stop_sale_enabled` | `False` | **`True`** (`BICONNECT_STOP_SALE_ENABLED`) |
| `Settings.live_writes_disabled` | *(no field; `getattr` fallback)* | **`True`** (`BICONNECT_LIVE_WRITES_DISABLED`) |
| `Settings.doku_mode` / `doku_production_enabled` | `"sandbox"` / `False` | `"sandbox"` / `False` |
| `Settings.doku_checkout_enabled` | `True` | **`False`** (`BICONNECT_DOKU_CHECKOUT_ENABLED`) |
| `Settings.ruijie_mode` / `ruijie_production_enabled` / `open_api_transport_mode` | `"mock"` / `False` / `"MOCK"` | `"mock"` / `False` / `"MOCK"` |
| `Settings.experimental_baileys_enabled` | *(no Pydantic field)* | **`False`** (`BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED`) |
| `Settings.direct_adapter_test_sender` / `test_recipient` | `"6285899221961"` / `"6285121114667"` | **`None`** / **`None`** *(reversed M30.4 defaults removed)* |
| `Settings.api_co_id_mode` / `meta_provider_mode` | `"MOCK"` / `"MOCK"` | `"MOCK"` / `"MOCK"` |

---

## 2. Structural Safety Invariants Enforced

1. **Model Validator (`_enforce_fail_closed_safety_invariants`):**
   - Rejects `experimental_baileys_enabled=True` in `"staging"` or `"production"`, or whenever `direct_adapter_test_sender` normalizes to `6285121114667` (`BOT_NUMBER`).
   - Rejects ambiguous `environment="production"` with `live_writes_disabled=False` unless `ruijie_production_enabled=True` is explicitly set.
2. **Explicit Env Flag Validator (`validate_safe_staging_posture`):**
   Requires explicit presence of all five controls in staging/production environments:
   - `BICONNECT_STOP_SALE_ENABLED=true`
   - `BICONNECT_LIVE_WRITES_DISABLED=true`
   - `BICONNECT_DOKU_MODE=sandbox`
   - `BICONNECT_RUIJIE_MODE=mock`
   - `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`
3. **Meta Webhook Allowlist Fail-Closed Fix ([meta_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/meta_webhook.py#L274-L299)):**
   - Fixed the empty-allowlist bypass in non-test environments (`if not allowlist_digits: continue`), explicitly blocks `BOT_NUMBER` (`6285121114667`) from acting as a customer recipient, and enforces `pilot_customer_allowlist` when populated.
4. **Origin Boundary & HTTPS Hardening ([admin_auth.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/admin_auth.py), [api_security.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/api_security.py)):**
   - Enforces HTTPS for `/admin*` and strict host header verification in both `"production"` and `"staging"`.
   - Exposes `STAGING_WEBHOOK_HOSTNAME` (`staging-wa.biconnect.internal`) strictly in `"staging"` ONLY for `GET /health` and `/webhooks/staging/*` (never in `"production"`).
5. **Template Hardening:**
   - Updated [.env.example](file:///c:/Users/CYBORG/BiConnect/.env.example) and [vps.safe-staging.env.example](file:///c:/Users/CYBORG/BiConnect/deploy/vps.safe-staging.env.example) to declare all five mandatory safety flags.
   - Created isolated [staging.official-whatsapp.env.example](file:///c:/Users/CYBORG/BiConnect/deploy/staging.official-whatsapp.env.example) for `BOT_NUMBER=6285121114667` and `TEST_CUSTOMER_NUMBER=6285899221961`.

---

## 3. Source Secret Scan

Automated regex scan across `475` source/config/operation files (`backend/app`, `backend/scripts`, `backend/tests`, `whatsapp-direct-adapter/src`, `whatsapp-direct-adapter/tests`, `deploy`, `docs/operations`) returned **`0` leaked live tokens or private keys** (`EAA*`, `AIza*`, `sk_live_*`, PEM keys = `0`; 4 historical `Bearer` string matches were verified to be test/placeholder documentation strings `offline-fixture-not-a-real-token` and `dev-direct-adapter-key-change-in-prod-0123456789`).
