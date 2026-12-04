# BICONNECT M33 — CATALOG PRODUCT IMAGES & VISUAL QA EVIDENCE

**Generated:** 2026-12-02  
**Milestone:** M33  
**Image Generator Module:** [images.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/meta_catalog/images.py)  
**PNG Renderer Helper:** [render_images.mjs](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/render_images.mjs)

---

## 1. Visual Identity & Brand Alignment

Product cards (`1080 × 1080` square PNG + vector SVG masters) were generated programmatically using official BiConnect brand assets:
- **Brand Mark:** Exact `#1764ec` rounded badge geometry and white Wi-Fi arc paths extracted from [favicon.svg](file:///c:/Users/CYBORG/BiConnect/public-web/public/favicon.svg).
- **Palette:** Official dark navy / blue gradients (`#081124`, `#10223f`, `#173b6e`, `#7ce4ee`, `#1764ec`) matching [og-cover.svg](file:///c:/Users/CYBORG/BiConnect/public-web/public/og-cover.svg).
- **Information Hierarchy per Card:**
  1. Official BiConnect header (`BiConnect · VOUCHER WIFI HOTSPOT`) + top-right SKU pill (`BOT_*`)
  2. Large hero quota (`2 GB` .. `200 GB`)
  3. Two balanced spec cards: **MASA AKTIF** (`8 Jam` .. `30 Hari`) and **KAPASITAS AKSES** (`1 Perangkat` / `2 Perangkat` / `3 Perangkat` + `1 Akun Aktif` or `Kuota Bersama` + `Profil hingga 5 Mbps`)
  4. High-contrast blue CTA banner showing exact IDR price (`Rp5.000` .. `Rp200.000`, including **`BOT_30HARI_150GB_1HP` = `Rp135.000`**) and `biconnect.click/paket`
  5. Honest coverage & support footer (`Berlaku di area jaringan Wi-Fi BiConnect · Verifikasi & info resmi: WhatsApp 6285121114667`).

---

## 2. Generated Asset Inventory & SHA-256 Verification

All 10 SVG/PNG pairs plus the composite Visual QA sheet were rendered cleanly via headless Chrome (`1080×1080` PNG):

| SKU | Local PNG Path | PNG Bytes | PNG SHA-256 | Target Hosted `image_link` (Current Live HTTP Status) |
|---|---|---:|---|---|
| `BOT_8JAM_2GB` | [BOT_8JAM_2GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_8JAM_2GB.png) | 376,823 | `fcf3cddf7c0f4ffcac76487eefcd4ec3e666c59846af1012b9e86c2cdc61a41d` | `https://biconnect.click/catalog-assets/images/BOT_8JAM_2GB.png` (`HTTP 404`) |
| `BOT_1HARI_5GB` | [BOT_1HARI_5GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_1HARI_5GB.png) | 375,464 | `1ef43cd3f58f5081ca54e9da7a4c8d8004d5e0970f81fafba70cb02f71a777b0` | `https://biconnect.click/catalog-assets/images/BOT_1HARI_5GB.png` (`HTTP 404`) |
| `BOT_3HARI_15GB` | [BOT_3HARI_15GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_3HARI_15GB.png) | 377,636 | `dd17cfd045bc043d480b6da5c7d077766a4fad7d2f6c3bf986fefab6f6f19a7c` | `https://biconnect.click/catalog-assets/images/BOT_3HARI_15GB.png` (`HTTP 404`) |
| `BOT_7HARI_30GB` | [BOT_7HARI_30GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_7HARI_30GB.png) | 381,591 | `021a77796a95015eaf3479238be9f11bd9dd8a2ca9d11967de57aa84bb36ee99` | `https://biconnect.click/catalog-assets/images/BOT_7HARI_30GB.png` (`HTTP 404`) |
| `BOT_14HARI_50GB` | [BOT_14HARI_50GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_14HARI_50GB.png) | 381,148 | `02d7c465b7b10829dc9f6b6ef879ab2f0412de8442da7683403dd29685e79ecd` | `https://biconnect.click/catalog-assets/images/BOT_14HARI_50GB.png` (`HTTP 404`) |
| `BOT_30HARI_80GB` | [BOT_30HARI_80GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_30HARI_80GB.png) | 385,218 | `5a649ddba9ffb6b6c7f0ed4ab25b9a34aaad3a3ef3c09f6ca573e2223192d6a1` | `https://biconnect.click/catalog-assets/images/BOT_30HARI_80GB.png` (`HTTP 404`) |
| `BOT_30HARI_100GB` | [BOT_30HARI_100GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_30HARI_100GB.png) | 381,734 | `2f633662a8f6d2a0525a2982e6a061b2bcef2cfc20ea918c142da3706a3bc0a4` | `https://biconnect.click/catalog-assets/images/BOT_30HARI_100GB.png` (`HTTP 404`) |
| `BOT_30HARI_150GB_1HP` | [BOT_30HARI_150GB_1HP.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_30HARI_150GB_1HP.png) | 381,890 | `13a9b3c326101f2caeede301400953238348b2fa64c508577ebda2700998ce17` | `https://biconnect.click/catalog-assets/images/BOT_30HARI_150GB_1HP.png` (`HTTP 404`) |
| `BOT_2AKUN_150GB` | [BOT_2AKUN_150GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_2AKUN_150GB.png) | 382,218 | `747581c6000f285f3387b10915ee47f34b2d5f4edfa116285231e907d26f0c1f` | `https://biconnect.click/catalog-assets/images/BOT_2AKUN_150GB.png` (`HTTP 404`) |
| `BOT_3AKUN_200GB` | [BOT_3AKUN_200GB.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_3AKUN_200GB.png) | 385,183 | `562a3fa908fec0febb2b7526da30622aceacefbc0869e2cffdccaabd3a36ac03` | `https://biconnect.click/catalog-assets/images/BOT_3AKUN_200GB.png` (`HTTP 404`) |
| Composite QA Sheet | [visual_qa_sheet.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/visual_qa_sheet.png) | 333,721 | Inspected visually | Local QA artifact (`visual_qa_sheet.html` companion) |

---

## 3. Visual QA & Hosting Gate Status

- **Visual QA Inspection:** Confirmed directly on rendered [visual_qa_sheet.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/visual_qa_sheet.png) and [BOT_30HARI_150GB_1HP.png](file:///c:/Users/CYBORG/BiConnect/integrations/meta_catalog/images/BOT_30HARI_150GB_1HP.png): crisp text contrast, zero clipping/overflow across all 10 cards, accurate quotas, durations, concurrent device counts, and canonical pricing.
- **Public HTTPS Hosting Gate (`hosted_image_urls_verified = false`):** Live `HEAD` probes to all 10 `https://biconnect.click/catalog-assets/images/{SKU}.png` URLs returned **`HTTP 404`** because static assets have intentionally NOT been deployed to production web hosting/CDN without operator approval and while `COMMERCE_NOT_ELIGIBLE` remains active.
