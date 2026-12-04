# BiConnect M54 — Hardening and Pilot Safety

**Evidence date:** 2026-12-03  
**Status:** Implemented locally; not deployed.

## Changes verified

- Removed the scoped-pilot exception that allowed inbound-triggered replies to bypass the emergency stop. The stop now blocks all such replies and outbound dispatch.
- Persisted pilot `starts_at` in the adapter's SQLite authorization ledger, including a migration/backfill for older rows.
- Enforced offset-aware timestamps, `starts_at < expires_at`, a maximum 24-hour window, pre-start rejection, and fail-closed expiry after restart.
- Added regressions for stop precedence, restart persistence, pre-start/expired authorization, malformed timestamps, and overlong windows.

The adapter suite passed **57/57**, and the strict TypeScript build passed. Full backend regression evidence is recorded in [the M57 handover](./BICONNECT_M57_FINAL_HANDOVER.md).

## Safety state

These are local code/test results only. The test container explicitly used `STOP_SALE=true`, live writes disabled, DOKU sandbox, Ruijie mock, and Baileys live outbound disabled. No production environment file was read or changed. No VPS service, WhatsApp session, or live sender was touched.

The effective production emergency-stop state was not re-probed during this milestone; refer to the read-only M48 evidence until a separately authorized re-check.

## Remaining work

No 24-hour authorization is created by the persisted window support. A local MOCK soak still requires separately started isolated backend and adapter services. Real WhatsApp use remains behind the approval gates.
