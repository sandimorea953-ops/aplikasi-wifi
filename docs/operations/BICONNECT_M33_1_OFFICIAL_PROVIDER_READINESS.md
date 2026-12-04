# BICONNECT M33.1 — OFFICIAL PROVIDER READINESS & POLICY COMPLIANCE REPORT

**Generated:** 2026-12-02  
**Milestone:** M33.1  
**Authoritative Bot Number:** `6285121114667` (`WABA 938285798175147`, `Phone ID 632034683334775`)  
**Approved Test Customer Number:** `6285899221961`  
**Live Messaging Status:** **`BLOCKED`** (`live_messaging_ready: false`; zero live messages sent)

---

## 1. Policy Distinction: Service Messaging vs. Meta Commerce Catalogs

| Policy Scope | BiConnect M33.1 Posture | Basis |
|---|---|---|
| **M33 Native Meta Commerce Catalog Publish Gate** | **INTACT / `COMMERCE_NOT_ELIGIBLE`** | Retained untouched in [policy.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/meta_catalog/policy.py) & [sync.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/meta_catalog/sync.py) |
| **WhatsApp Conversational Interactive Lists, Reply Buttons & Support Texts** | **PERMITTED IN 24-HOUR CUSTOMER-INITIATED WINDOW** (once WABA/provider credentials are active & compliant) | Ordinary WhatsApp Business Platform customer-care & information messaging; does **not** use prohibited Commerce Shop `product`/`product_list` cards |
| **Baileys Experimental Transport** | **DISABLED / PROHIBITED** | Enforced by Settings validator (`experimental_baileys_enabled=False`) and `ProviderContractError` |

---

## 2. Live Read-Only Provider Probe Observed (`2026-12-02`)

Evaluated strictly read-only via `evaluate_m33_1_provider_readiness(settings, probe_external=True)` (zero messages sent):

| Readiness Dimension | Observed Status | Evidence / Detail |
|---|---|---|
| `META_TOKEN_STATUS` | `EXPIRED_OR_INVALID` | Meta Graph API returned `HTTP 401` (`error_code: 190`) |
| `META_WABA_STATUS` | `NOT_VERIFIED` | Historical WABA `938285798175147` policy restriction `131031` unverified/unresolved |
| `META_PHONE_STATUS` | `NOT_VERIFIED` | Cannot confirm phone ownership over expired Graph token |
| `API_CO_ID_LICENSE_STATUS` | `BLOCKED_EXPIRED` | Existing device license status is expired |
| `API_CO_ID_DEVICE_STATUS` | `VERIFIED` | Linked API.CO.ID device (`cmvua5domzxbljk9gl7u598tx`) reports `connected` for `+62 851-2111-4667` |
| `WEBHOOK_STAGING_STATUS` | `NOT_VERIFIED_PRODUCTION_ONLY` | Active remote webhook remains production-only; no isolated staging webhook registered |
| `CUSTOMER_ALLOWLIST_STATUS` | `BLOCKED_INVALID_OR_LEGACY_ALLOWLIST` | `.env` still carries legacy allowlist state rather than updated `6285899221961`-only runtime config |
| `INBOUND_READINESS` / `OUTBOUND_READINESS` | `NOT_VERIFIED` / `NOT_VERIFIED` | Live channel remains fail-closed |
| `PAYMENT_SANDBOX_STATUS` | `VERIFIED` | `DOKU_MODE=sandbox`, `doku_production_enabled=false` |
| `MOCK_VOUCHER_STATUS` | `VERIFIED` | `RUIJIE_MODE=mock`, `live_writes_disabled=true` |
| `EMERGENCY_STOP_STATUS` | `ACTIVE_STOPPED` | `STOP_SALE_ENABLED=true` and `.private/api-co-id-pilot.stop` active |
| `image_hosting_plan_summary` | `all_local_pngs_verified: true` (10 SKUs), `hosted_urls_deployed: false` | Static PNGs ready locally; remote `https://biconnect.click/catalog-assets/images/` returns `404` |

---

## 3. Remaining External Blockers Before Any Live Pilot

1. Refresh expired Meta Graph System User token (`error_code 190`) and verify WABA `938285798175147` lock `131031` is cleared in Meta Business Support Home, **or** renew API.CO.ID license (`cmvua5domzxbljk9gl7u598tx`).
2. Update runtime env allowlist/recipient config strictly to `6285899221961` and register an isolated HTTPS staging webhook URL (separate from production `https://api.biconnect.click/webhooks/api-co-id/native`).
3. Keep `STOP_SALE=true`, `DOKU=sandbox`, `RUIJIE=mock`, `BAILEYS=disabled` unless explicit scoped live pilot authorization is newly issued.
