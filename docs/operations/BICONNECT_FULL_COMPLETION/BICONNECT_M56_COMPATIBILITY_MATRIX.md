# BiConnect M56 — Compatibility Matrix

**Evidence date:** 2026-12-03

| Component | Local evidence | Status / limitation |
|---|---|---|
| Node.js | `24.21.0`; runtime validator passed | Supported local build runtime |
| Adapter TypeScript | Strict build passed | Local source only |
| Adapter tests | 57 passed, 0 failed, 0 skipped | MOCK/unit evidence |
| Baileys package | Locked `7.0.0-rc14` | Experimental dependency; production runtime guard remains |
| Interactive payloads | Installed WAProto serialization, identifiers, parsing, and text fallback tests passed | No recipient handset/client compatibility test |
| Public web | Build passed; 57 browser tests passed; catalog check passed | Local build only |
| Admin dashboard | Typecheck and production build passed | Local build only |
| Python backend | Full regression result recorded in [M57 handover](./BICONNECT_M57_FINAL_HANDOVER.md) | Linux test image; no production DB |
| VPS adapter | M48 read-only evidence identifies `0.1.0-node24` | Not rechecked or modified in M57 |

Native WhatsApp button/list compatibility is **not live-verified**. Unit serialization does not establish handset rendering, delivery, or read status.
