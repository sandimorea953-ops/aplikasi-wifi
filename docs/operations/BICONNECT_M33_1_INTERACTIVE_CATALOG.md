# BICONNECT M33.1 — WHATSAPP-NATIVE INTERACTIVE CATALOG ARCHITECTURE

**Generated:** 2026-12-02  
**Milestone:** M33.1  
**Orchestrator Service:** [whatsapp_catalog_bot.py](file:///c:/Users/CYBORG/BiConnect/backend/app/services/whatsapp_catalog_bot.py) (`WhatsAppInteractiveCatalogBot`)  
**Canonical Data Source:** `BOT_PACKAGES` / `CANONICAL_CATALOG_REGISTRY` in [packages.py](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/packages.py) & M33 [specs.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/meta_catalog/specs.py)

---

## 1. Interactive Catalog Design (No Meta Commerce Dependency)

BiConnect's conversational WhatsApp catalog runs natively inside the WhatsApp customer session using ordinary `INTERACTIVE_LIST`, `REPLY_BUTTON`, and `TEXT` fallback messages. It does **not** invoke Meta Commerce Manager native `product` / `product_list` cards while `COMMERCE_NOT_ELIGIBLE` remains active.

### Conversational Navigation Flow
1. **Greeting (`Halo` / `Hi` / `Menu`) -> Main Menu (`INTERACTIVE_LIST`, 5 rows + Text Fallback):**
   - `1. Lihat Paket WiFi` (`menu_view_packages`)
   - `2. Beli Voucher` (`menu_buy_voucher`)
   - `3. Cek Pesanan` (`menu_check_order`)
   - `4. Cek Voucher` (`menu_check_voucher`)
   - `5. Bantuan` (`menu_help`)
2. **10-Package Grouped List (`Lihat Paket WiFi` or `Beli Voucher` -> `INTERACTIVE_LIST`, 4 Sections / 10 Rows Total):**
   - Strictly obeys Meta WhatsApp Cloud API **max 10 total rows** per interactive list (`2 + 3 + 3 + 2 = 10`), row titles `<= 24` chars, descriptions `<= 72` chars, button `Pilih Paket` (`11 <= 20` chars).
   - **Multi-Step Category Menu (`kategori` / `cat_*`):** Also provides a 2-step category selector (`cat_harian`, `cat_mingguan`, `cat_bulanan`, `cat_multi`) and full numbered text fallback (`1`..`10` or SKU code).
3. **Package Detail View (`sku:BOT_*` -> `REPLY_BUTTON`, 3 Buttons):**
   - Renders product title, quota, validity (`Masa Aktif`), concurrent devices (`1`..`3`), official server price, availability (`Tersedia — Aktivasi Digital`), transparent M33 description, verified local PNG card path & SHA-256 checksum, plus up to 3 buttons (`Beli Paket` [`buy:<SKU>`], `Lihat Paket Lain` [`nav:catalog`], `Menu Utama` [`nav:menu`]).

---

## 2. Canonical 10-Package Grouping & Price Parity

| Section | SKU (`id`) | List Row Title | Quota | Validity | Devices | Official Price | Local M33 Image Verified |
|---|---|---|---:|---:|---:|---:|---|
| `Paket Harian` | `BOT_8JAM_2GB` | `2 GB / 8 Jam` | 2 GB | 8 Jam | 1 | Rp5.000 | `BOT_8JAM_2GB.png` |
| `Paket Harian` | `BOT_1HARI_5GB` | `5 GB / 1 Hari` | 5 GB | 1 Hari | 1 | Rp10.000 | `BOT_1HARI_5GB.png` |
| `Paket Mingguan` | `BOT_3HARI_15GB` | `15 GB / 3 Hari` | 15 GB | 3 Hari | 1 | Rp20.000 | `BOT_3HARI_15GB.png` |
| `Paket Mingguan` | `BOT_7HARI_30GB` | `30 GB / 7 Hari` | 30 GB | 7 Hari | 1 | Rp30.000 | `BOT_7HARI_30GB.png` |
| `Paket Mingguan` | `BOT_14HARI_50GB` | `50 GB / 14 Hari` | 50 GB | 14 Hari | 1 | Rp50.000 | `BOT_14HARI_50GB.png` |
| `Paket Bulanan` | `BOT_30HARI_80GB` | `80 GB / 30 Hari` | 80 GB | 30 Hari | 1 | Rp80.000 | `BOT_30HARI_80GB.png` |
| `Paket Bulanan` | `BOT_30HARI_100GB` | `100 GB / 30 Hari` | 100 GB | 30 Hari | 1 | Rp100.000 | `BOT_30HARI_100GB.png` |
| `Paket Bulanan` | `BOT_30HARI_150GB_1HP` | `150 GB / 30 Hari (1 HP)` | 150 GB | 30 Hari | 1 | **Rp135.000** | `BOT_30HARI_150GB_1HP.png` |
| `Paket Multi-Perangkat` | `BOT_2AKUN_150GB` | `150 GB / 30 Hari (2 HP)` | 150 GB | 30 Hari | 2 | Rp150.000 | `BOT_2AKUN_150GB.png` |
| `Paket Multi-Perangkat` | `BOT_3AKUN_200GB` | `200 GB / 30 Hari (3 HP)` | 200 GB | 30 Hari | 3 | Rp200.000 | `BOT_3AKUN_200GB.png` |

---

## 3. Image Reuse & Public HTTPS Hosting Plan

- **M33 Reuse:** Existing PNG masters in `integrations/meta_catalog/images/BOT_*.png` were verified by path existence, non-zero byte size, and SHA-256 digest (`build_whatsapp_image_hosting_plan()`) without regenerating assets unnecessarily.
- **Unmodified Production Safety:** Remote asset deployment (`https://biconnect.click/catalog-assets/images/{SKU}.png`) remains `currently_deployed = false` (HTTP `404` live). When `verified_remote_image_urls=False`, WhatsApp message rendering automatically keeps detail/image payloads in verified text-only / text-header interactive mode instead of referencing broken media links.
