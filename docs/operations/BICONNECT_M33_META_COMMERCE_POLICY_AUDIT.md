# BICONNECT M33 — META COMMERCE & WHATSAPP BUSINESS POLICY AUDIT

**Generated:** 2026-12-02  
**Milestone:** M33  
**Policy Evaluator Module:** [policy.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/meta_catalog/policy.py)

---

## 1. Policy Classification Verdict

**Verdict:** **`COMMERCE_NOT_ELIGIBLE`** (`remote_publish_permitted = false`)

BiConnect's 10 canonical products are **prepaid digital Wi-Fi hotspot access vouchers** (`prepaid_digital_wifi_access_voucher`) fulfilled purely electronically after payment verification, without physical shipment.

---

## 2. Meta Policy Findings

1. **Meta Commerce Policy — Digital Services, Digital Content & Digital Vouchers/Codes:**
   - Standard Meta Commerce Manager shops/catalogs and WhatsApp native catalog commerce surfaces prohibit intangible digital products, digital subscriptions, downloadable services, and prepaid digital vouchers/codes unless an explicit written Meta Business Support or official BSP program exemption is verified for the business entity and category.
2. **WhatsApp Business Commerce Policy & Anti-Circumvention:**
   - Re-labeling or misclassifying Wi-Fi hotspot access vouchers as physical electronics/router hardware in `google_product_category` or product copy to slip past automated review violates Meta Commerce Policy and risks permanent WABA and Business Manager enforcement.
   - BiConnect's descriptions explicitly state `voucher diberikan dalam bentuk akses digital (tanpa pengiriman barang/kurir)` (`truthful classification`), and `evaluate_meta_commerce_policy()` blocks remote publishing unless `meta_commerce_exemption_verified=True` with a non-empty `exemption_reference`.
3. **WABA Account Compliance Lock (`131031`):**
   - Historical BiConnect audits confirmed WABA `938285798175147` previously carried policy lock `131031`. While Graph API access remains expired (`HTTP 401`, `OAuthException`, `error_code = 190`), remote account health cannot be confirmed clear.

---

## 3. Compliant Alternative Flow Implemented

`build_compliant_whatsapp_web_catalog_message()` in [policy.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/meta_catalog/policy.py) generates a policy-compliant WhatsApp message listing all 10 official BiConnect Wi-Fi packages and linking directly to the official BiConnect web catalog at **`https://biconnect.click/paket`** without creating a non-compliant native Meta Commerce Shop/Catalog.

---

## 4. Operator Requirements to Re-Evaluate Eligibility

Remote catalog upload remains fail-closed until **all** of the following occur:
1. Operator obtains **written Meta Business Support or official BSP confirmation** stating whether Indonesian prepaid Wi-Fi access vouchers are eligible for Commerce Catalog attachment on WABA `938285798175147`.
2. Operator resolves any active **`131031`** restriction in Meta Business Support Home / Account Quality.
3. Operator issues a fresh non-expired System User Meta Graph token with `business_management`, `catalog_management`, and `whatsapp_business_management` permissions.
4. Operator deploys the 10 PNG cards to public HTTPS hosting (`HTTP 200`, `image/png`) under `https://biconnect.click/catalog-assets/images/{SKU}.png`.
