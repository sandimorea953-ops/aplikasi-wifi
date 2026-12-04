# BiConnect M57 — Feature and Verification Matrix

**Evidence date:** 2026-12-03

| Feature | Local implementation/evidence | Production/live status |
|---|---|---|
| Emergency-stop precedence | Adapter regression passed; scoped-pilot bypass removed | Not changed or re-probed on VPS |
| Persisted pilot start/expiry | SQLite migration and restart/window tests passed | Not migrated on VPS |
| Current 150 GB / 30 day / 1 device price | Local canonical catalog and projections now Rp35.000 | Not deployed; production catalog not changed |
| 150 GB / 30 day / 2 device price | Remains Rp150.000; catalog consistency tests | Not deployed |
| Adapter bidirectional MOCK soak | Loopback-only synthetic harness added | Timed run not executed |
| Backend duplicate recovery | Existing M46.1 tests included in backend regression | Production backend remains the older M48-observed build |
| Adapter release package | Offline install, manifest/hash, mock startup and shutdown verified | Not installed |
| Native interactive WhatsApp UI | WAProto serialization/parsing tests | Recipient handset compatibility not verified |
| Payments and voucher fulfillment | Local sandbox/mock coverage only | Real transactions/issuance disabled |
| 24-hour stability | No completed 24-hour run | Unverified |
| WhatsApp live pilot | No live messages sent | Not authorized |
