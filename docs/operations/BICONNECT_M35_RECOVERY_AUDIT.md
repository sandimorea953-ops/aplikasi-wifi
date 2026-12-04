# BiConnect M35 Recovery Audit

## Verdict

`M35_PARTIAL`. Adapter-side native-flow payload construction and reply parsing are covered by passing local Node tests. The Python sandbox E2E and backend regression suites could not be executed because Windows blocked the configured Python executable as potentially unwanted software. No live WhatsApp client test was performed.

## Forensic baseline

- Repository root: `C:\Users\CYBORG\BiConnect`
- HEAD before recovery: `b1091f1` (`docs: finalize release candidate tag and sha256 in sign-off document`)
- Pre-edit worktree: 77 modified tracked paths and 770 untracked files. `git status` compressed several untracked directories into directory entries.
- The pre-edit snapshot is outside the repository at `C:\Users\CYBORG\.copilot\session-state\369110a9-dbde-49db-a97d-96143f72630f\files\m35-pre-edit-snapshot`. It contains the binary tracked diff, the original status, a list of the tracked modified paths, a complete list of the 770 copied untracked files, and copies of those untracked files.
- The tracked patch snapshot was 13,548,588 bytes. The broad pre-existing changes include other milestone work; they were not reverted, staged, or overwritten.
- The repository history ends before the worktree M35 files. The adapter directory and several backend M33/M34 services were already untracked before this recovery.

## M35 surfaces inspected

- Adapter contracts/configuration/server/transport: [types.ts](../../whatsapp-direct-adapter/src/types.ts), [config.ts](../../whatsapp-direct-adapter/src/config.ts), [server.ts](../../whatsapp-direct-adapter/src/server.ts), [baileys_transport.ts](../../whatsapp-direct-adapter/src/transport/baileys_transport.ts)
- Backend bot/lifecycle/webhook/provider contract: [whatsapp_catalog_bot.py](../../backend/app/services/whatsapp_catalog_bot.py), [baileys_catalog_lifecycle.py](../../backend/app/services/baileys_catalog_lifecycle.py), [direct_adapter_webhook.py](../../backend/app/api/direct_adapter_webhook.py), [normalized_messages.py](../../backend/app/integrations/whatsapp/normalized_messages.py)
- Related storage and test surfaces: [customer_store.py](../../backend/app/domain/customer_store.py), [M34 lifecycle tests](../../backend/tests/test_m34_baileys_post_pairing_catalog.py), [M33 interactive tests](../../backend/tests/test_m33_1_interactive_catalog_e2e.py), [M35 mock E2E test](../../backend/tests/test_m35_interactive_mock_e2e.py), [M35 adapter tests](../../whatsapp-direct-adapter/tests/m35_interactive_payload.test.ts)

## Completed versus incomplete at recovery

Already present:

- Canonical ten-SKU catalog and server-side pricing, including `BOT_30HARI_150GB_1HP = Rp135000`.
- Interactive menu, package list/details, session persistence, legacy text fallback, and reply ID extraction.
- Existing signed DOKU notification verification and mock Ruijie fulfillment services.
- Existing STOP_SALE, live-write, Baileys authorization, emergency-stop, and pilot-budget gates.

Incomplete or unsafe edges addressed:

- The text command `Pilih Paket` and explicit `Detail Paket` were not consistently routed; both are now handled and registered without removing legacy aliases.
- Inbound deduplication keyed only by message ID could return another phone's cached reply if IDs collided. The bot now rejects a cross-customer message-ID collision without returning the cached response.
- Reuse of unpaid orders searched only the ten most recent customer orders. A targeted storage query now finds a matching unpaid order independent of that display limit.
- A stale `confirm_pay` action could mark an unpaid sandbox order paid by calling the verifier with a hard-coded successful flag. It now remains pending until the signed DOKU callback is processed.
- Checkout previously displayed a fabricated DOKU checkout URL. M35 mock orders now expose no payment URL and clearly wait for the verified sandbox callback.
- Native-flow mode previously defaulted on, and invalid mode strings silently selected it. Text-only is now the default; native flow requires the explicit `BICONNECT_BAILEYS_INTERACTIVE_MODE=native_flow` setting. Invalid values fail configuration.
- Adapter interactive payloads now reject invalid counts, empty/oversized IDs and titles, duplicate IDs, and oversized list sections/rows before protobuf construction. Baileys package resolution is independent of the process working directory.
- The mock inbound endpoint previously accepted text only. It now validates and forwards structured interactive reply IDs and message types so the adapter-to-backend action path can be exercised offline.
- Emergency-stop lookup now fails closed if the stop-file check throws.

## Safety and preservation

- No WhatsApp messages, DOKU requests, Ruijie writes, production deployment, credential removal, or unlink action occurred.
- `.private\api-co-id-pilot.stop` was present during the audit. The application defaults keep STOP_SALE and live writes disabled; Baileys live outbound authorization defaults to false. `.env` had DOKU mode set to sandbox.
- No historical M34.4 budget or pilot database was intentionally opened or modified. Tests that ran on Node used their existing temporary test storage.
- The Python E2E test is configured with a temporary database, test-only allowlist authorization, a present temporary emergency-stop file, DOKU sandbox signature verification, Ruijie mock mode, and live outbound authorization disabled.
- `git diff --check` reports two whitespace-only additions in the pre-existing `customer_store.py` diff; both are present in the pre-edit snapshot and were left unchanged as unrelated.

## Outstanding

- Execute the new Python M35 E2E, Python M34 regression, and full backend suite after an approved Python interpreter is available.
- Review Python test failures, if any, and only then promote the verdict.
- A separately approved and consented handset pilot is still required to establish native-flow rendering/replies on a real WhatsApp client. No such approval or test is implied by this recovery.

## Addendum - 2026-12-02

The Python blocker above is historical and is superseded by the isolated Docker validation in [M35-M40 Backend Recovery](./BICONNECT_M35_BACKEND_RECOVERY.md). The full backend run completed with 137 modules, 1,427 discovered, 1,201 passed, 0 failed, 0 errors/import errors, and 226 skipped. The new isolated workspace was built from the pre-edit snapshot plus current changes, excluded real credentials and protected pilot state, and ran with Docker networking disabled.

The M35 mock transaction now also exercises a mocked DOKU sandbox Checkout response, signed synthetic callback, expiry rejection, and Ruijie mock fulfillment. This is not a request to DOKU and is not evidence of a live sandbox transaction. M35 mock verification is complete; real-client button rendering remains unverified.
