# 04. WhatsApp Integration Specification (API.CO.ID)

## 1. Overview
The customer conversational interface is powered by API.CO.ID via WhatsApp Business Platform native interactive messaging.

- **Ingress Route:** `POST /webhooks/api-co-id/native`
- **Method:** HTTPS POST with JSON payload
- **Security Header:** `X-Webhook-Signature: <hex HMAC-SHA256>`
- **Outbound Dispatch Endpoint:** `https://chat.api.co.id/api/v1/public/messages/send`
- **Sender ID / Phone Number ID:** `cmvua5domzxbljk9gl7u598tx`

---

## 2. Inbound Message Parsing & State Transitions
Incoming payloads are classified into:
1. `list_reply`: Contains `id`, `title`, and `description` from native List rows.
2. `button_reply`: Contains `id` and `title` from quick reply buttons.
3. `text`: Regular incoming text messages for fallback and command processing.

### Finite State Machine (FSM) States
- `MENU`: Displays main menu list of 8 canonical services.
- `CATALOG`: Displays 8 canonical packages with prices, quotas, and durations.
- `PACKAGE_DETAIL`: Interactive details for selected package with "Beli Sekarang", "Pilih Paket Lain", and "Menu Utama" buttons.
- `PURCHASE`: Order confirmation view with "Konfirmasi", "Ubah Paket", and "Batalkan" buttons.
- `WAITING_PAYMENT`: Awaiting payment confirmation, displays official DOKU Checkout URL or VA number with "Cek Status Bayar".
- `PAYMENT_CONFIRMED`: Fulfillment view displaying voucher code, package details, expiration, and usage instructions.
- `QUOTA`: Active voucher telemetry view displaying remaining MB and bound devices.
- `DEVICES` / `UNBIND`: Device management and MAC unbind request flow.
- `HISTORY`: Top 5 recent customer transactions tagged with `[SANDBOX]` or `[REAL]`.
- `REPURCHASE`: One-click repurchase flow for the customer's last fulfilled package.
- `SUPPORT`: Customer support, network status summary, and FAQ guidance.

---

## 3. Wire Constraints & Character Limits Compliance
All interactive messages constructed by `backend/app/domain/interactive_messages.py` adhere strictly to WhatsApp limits:
- List Header: Maximum 60 characters
- List Body: Maximum 1024 characters
- List Button Label: Maximum 20 characters
- List Section Title: Maximum 24 characters
- List Row ID: Maximum 200 characters
- List Row Title: Maximum 24 characters
- List Row Description: Maximum 72 characters
- Reply Button ID: Maximum 256 characters
- Reply Button Title: Maximum 20 characters
- Maximum Reply Buttons: 3 per message

---

## 4. Controlled Fallback
If interactive messaging fails or a non-interactive client is used, the system automatically falls back to clean, structured markdown text with numbered reply choices (e.g., "Ketik 1 untuk Beli, 2 untuk Cek Kuota").
