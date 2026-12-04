# BiConnect M36 Interactive UX

**Status:** `PARTIAL`  
**Evidence date:** 2026-12-02

## Work completed

- Recovered the M35 conversational flow: Halo/Menu/Mulai, catalog, package detail, back/menu navigation, Beli, order/voucher status, and help.
- Preserved stable internal reply IDs and parsing for native-flow, list, and legacy quick-reply shapes.
- Added structured interactive replies to the mock inbound endpoint and tested forwarding of selected IDs.
- Kept text fallback available and made `text_only` the adapter default. Native-flow is opt-in and does not itself authorize outbound messaging.
- Added bounds and duplicate-ID validation before WAProto construction.

## Files modified

- `whatsapp-direct-adapter/src/config.ts`
- `whatsapp-direct-adapter/src/server.ts`
- `whatsapp-direct-adapter/src/transport/baileys_transport.ts`
- `whatsapp-direct-adapter/src/transport/mock_transport.ts`
- `whatsapp-direct-adapter/tests/m35_interactive_payload.test.ts`
- `whatsapp-direct-adapter/tests/mock_flow.test.ts`
- `backend/app/services/whatsapp_catalog_bot.py`
- `backend/app/services/baileys_catalog_lifecycle.py`
- `backend/app/api/direct_adapter_webhook.py`
- `backend/app/integrations/whatsapp/normalized_messages.py`

## Tests and results

| Validation | PASS | FAIL | SKIP |
|---|---:|---:|---:|
| Adapter Node suite | 49 | 0 | 0 |
| Scoped strict TypeScript check | 1 | 0 | 0 |
| Backend M33/M34/M35 focused tests | 9 | 0 | 0 |

The backend focused count is the four M33, four M34, and one M35 test run; the combined M33/M34/M35/DOKU run passed 16/16. Full backend totals are 1,201 PASS / 0 FAIL / 226 SKIP.

## Compatibility evidence

| Stage | Result |
|---|---|
| Installed Baileys WAProto payload serialization | PASS |
| Stable action-ID extraction in local parser tests | PASS |
| Mock inbound route forwarding | PASS |
| Actual adapter send to WhatsApp | NOT TESTED |
| WhatsApp acceptance and recipient delivery | NOT TESTED |
| Recipient rendering and interactive selection | NOT TESTED |

The local tests prove serialization and parsing only. They do not prove a customer-facing interactive experience. Text-only remains the safe default.

## Remaining blockers

- A separately approved, time-limited, consented handset pilot is required to verify rendering, reply handling, and navigation.
- Do not use the historical M34.4 authorization; its budget is exhausted. A new pilot requires exact recipient, permitted message types, reply cap, duration, and pilot ID.

## Security and deployment state

- No live WhatsApp messages were sent; emergency stop remained active during test coverage.
- Live Baileys outbound authorization remains false in the tested configuration.
- No service or production deployment was changed.
