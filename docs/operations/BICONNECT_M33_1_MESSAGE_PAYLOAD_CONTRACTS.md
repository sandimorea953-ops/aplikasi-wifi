# BICONNECT M33.1 — NORMALIZED WHATSAPP MESSAGE PAYLOAD CONTRACTS & ADAPTERS

**Generated:** 2026-12-02  
**Milestone:** M33.1  
**Normalized Contract & Adapter Module:** [normalized_messages.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/normalized_messages.py)  
**Wire Schema Extension:** [interactive_messages.py](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/interactive_messages.py) (`grouped_list_message`)

---

## 1. Normalized Internal Contract (`NormalizedWhatsAppMessage`)

Supports four normalized message types with strict Pydantic platform-limit validation:

| Message Type | Validated Structural & Character Caps | Fallback Guarantee |
|---|---|---|
| `TEXT` | `body_text` `1..4096` chars; non-bot numeric E.164 recipient | `body_text` |
| `INTERACTIVE_LIST` | `1..10` sections; **max 10 rows total** across all sections; unique `row.id` (`1..200`); `section.title <= 24`; `row.title <= 24`; `row.description <= 72`; `list_button_text <= 20`; `header <= 60`; `footer <= 60`; `body <= 4096` | Required `fallback_text` (`1..4096`) |
| `REPLY_BUTTON` | `1..3` reply buttons; unique `button.id` (`1..256`); `button.title <= 20`; `body <= 1024`; optional `header <= 60` or verified HTTPS `image` header; `footer <= 60` | Required `fallback_text` (`1..4096`) |
| `IMAGE` | Valid `https://` URL or verified local asset reference; caption (`body_text`) `<= 1024` | Required `fallback_text` (`1..4096`) |

Forbidden contracts:
- Native Meta Commerce ecommerce `product` / `product_list` types are omitted and rejected while `COMMERCE_NOT_ELIGIBLE` holds.
- `BAILEYS` transport raises `ProviderContractError("BAILEYS_PROHIBITED_FOR_BOT_NUMBER")`.

---

## 2. Official Provider Payload Mapping & Fallback Rules

### Meta WhatsApp Cloud API (`to_meta_cloud_payload`)
- `TEXT` -> `{messaging_product: "whatsapp", recipient_type: "individual", to, type: "text", text: {preview_url: false, body}}`
- `INTERACTIVE_LIST` -> `{..., type: "interactive", interactive: {type: "list", header, body, footer, action: {button, sections}}}`
- `REPLY_BUTTON` -> `{..., type: "interactive", interactive: {type: "button", header (text OR image when verified_remote_image_urls=True), body, footer, action: {buttons}}}`
- `IMAGE` -> `{..., type: "image", image: {link, caption}}` **when** `verified_remote_image_urls=True`; otherwise cleanly falls back to `type: "text"` (`fallback_text`) without sending broken `404` URLs.

### API.CO.ID Chat API (`to_api_co_id_payload`)
- Grounded in repository provider contract ([api_co_id_interactive.py](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_interactive.py), endpoint `https://chat.api.co.id/api/v1/public/messages/send`):
  - `TEXT` outbound (`message_type: "text"`, `channel: "whatsapp"`, `whatsapp_phone_number_id`) is verified by repository fixtures.
  - Because live API.CO.ID interactive/media capability is **not assumed supported without verification**, `interactive_capability_verified=False` automatically renders `INTERACTIVE_LIST`, `REPLY_BUTTON`, and `IMAGE` messages as clean structured `message_type: "text"` payloads containing full `fallback_text` (`fallback_applied: "API_CO_ID_INTERACTIVE_UNVERIFIED"` / `"API_CO_ID_IMAGE_TEXT_FALLBACK"`).
  - Only when `interactive_capability_verified=True` does it emit `message_type: "interactive"` or `message_type: "image"` (requires `verified_remote_image_urls=True`).
