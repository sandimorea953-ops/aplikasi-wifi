# BiConnect M35 Interactive Compatibility

## Verified local dependency facts

- The adapter dependency is pinned to Baileys `7.0.0-rc14` in [whatsapp-direct-adapter/package.json](../../whatsapp-direct-adapter/package.json) and the existing bridge dependency.
- The installed module exports `WAProto.Message.create`, `WAProto.Message.encode/decode`, `WAProto.Message.InteractiveMessage.NativeFlowMessage`, and `generateWAMessageFromContent`.
- The installed WAProto definition includes `Message.InteractiveMessage.nativeFlowMessage` and a repeated `NativeFlowMessage.buttons` field. Local serialization and decode of a sample `single_select` payload succeeded.
- The adapter constructs list payloads using `single_select` and reply buttons using `quick_reply`, wrapped in `viewOnceMessage.message.interactiveMessage.nativeFlowMessage`.

## Compatibility matrix

| Payload | Local WAProto serialization | Reply parser | Live recipient client |
|---|---|---|---|
| Main menu list | PASS | `single_select` ID supported | UNVERIFIED |
| Ten-package catalog list | PASS, four sections and ten rows | `single_select` row ID supported | UNVERIFIED |
| Package-detail reply buttons | PASS | `quick_reply` ID supported | UNVERIFIED |
| Legacy list/button response shapes | Not applicable | PASS | UNVERIFIED |
| Plain text fallback | PASS | Plain text supported | Verified by prior M34.4 text pilot only |

The local tests are in [m35_interactive_payload.test.ts](../../whatsapp-direct-adapter/tests/m35_interactive_payload.test.ts). They verify protobuf serialization, constraints, fallback behavior, and extraction of native-flow/list/legacy reply IDs. They do **not** establish that a recipient's WhatsApp client renders or returns the native controls.

## Safe operating behavior

- The adapter defaults to `text_only`. This keeps the verified text path available until a separate live interactive pilot is approved.
- Native flow must be explicitly selected with `BICONNECT_BAILEYS_INTERACTIVE_MODE=native_flow`; that setting alone does not authorize outbound messages.
- A failed native-flow send uses the configured numbered text fallback. API/config typos fail explicitly rather than silently enabling native flow.
- Compatibility metadata continues to report live interactive rendering as unverified. No native button/list compatibility claim is made for WhatsApp clients.
- Real client validation requires a separately approved, time-limited pilot with customer consent, an intact emergency stop, preserved historical M34.4 budgets, and no purchase/payment/voucher scope.

## Addendum - 2026-12-02

The final Node adapter suite is 49 PASS / 0 FAIL / 0 SKIP, including the M35 WAProto serialization, reply-ID parsing, invalid-ID rejection, and text-fallback tests. The scoped strict TypeScript check passes. The deployed/default adapter mode remains `text_only`; the successful local WAProto serialization does not establish that WhatsApp accepted, delivered, or rendered an interactive control. No live pilot or message was sent.
