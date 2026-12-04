# BiConnect M37 Business Catalog

**Conversational catalog:** `VERIFIED`  
**Native WhatsApp Business Commerce Catalog:** `OPERATOR_ACTION_REQUIRED`  
**Evidence date:** 2026-12-02

## Work completed

- Audited the canonical backend package registry, conversational catalog, catalog feeds, product image assets, and native-catalog manifest.
- Confirmed ten canonical SKUs and server-owned price mapping. `BOT_30HARI_150GB_1HP` is Rp135000.
- Confirmed ten local package images exist, are valid PNGs, and are 1080 x 1080. The image QA sheet and SKU mapping were checked.
- Confirmed the product feed hashes are recorded in the manifest and the conversational catalog exposes all ten packages.
- Kept native Commerce Manager status separate from conversational catalog capability.

## Catalog files and surfaces audited

- `backend/app/domain/packages.py`
- `backend/app/integrations/meta_catalog/specs.py`
- `integrations/meta_catalog/catalog_manifest.json`
- `integrations/meta_catalog/catalog.csv`
- `integrations/meta_catalog/catalog.json`
- `integrations/meta_catalog/images/`
- `integrations/meta_catalog/images/visual_qa_sheet.png`

The ten SKUs are `BOT_8JAM_2GB`, `BOT_1HARI_5GB`, `BOT_3HARI_15GB`, `BOT_7HARI_30GB`, `BOT_14HARI_50GB`, `BOT_30HARI_80GB`, `BOT_30HARI_100GB`, `BOT_30HARI_150GB_1HP`, `BOT_2AKUN_150GB`, and `BOT_3AKUN_200GB`.

## Tests and results

| Validation | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| M33 interactive catalog focused tests | 4 | 0 | 0 |
| Full backend regression | 1,201 | 0 | 226 |
| Adapter Node suite | 49 | 0 | 0 |

The full backend suite contains the catalog consistency and package integrity coverage. Overall totals are 137 modules, 1,427 discovered, 1,201 passed, 0 failed, 0 errors/import errors, 226 skipped.

## Evidence and remaining blockers

The current [catalog manifest](../../integrations/meta_catalog/catalog_manifest.json) records `sku_count: 10`, `policy_classification: COMMERCE_NOT_ELIGIBLE`, and `hosted_image_urls_verified: false`. Therefore native catalog publication is not verified. Conversational package display is not proof of a Meta Business Commerce Catalog.

Operator work is still required to confirm account eligibility, host/verify official product images, import/update the native catalog through the authorized WhatsApp Business/Meta workflow, and verify the resulting catalog in the official client. Do not replace the linked-device session to perform that work.

## Security and deployment state

- No catalog publication or external account mutation was performed.
- Prices are server-side canonical values; customer-supplied prices are not used.
- No production deployment occurred. Native catalog remains `OPERATOR_ACTION_REQUIRED`.
