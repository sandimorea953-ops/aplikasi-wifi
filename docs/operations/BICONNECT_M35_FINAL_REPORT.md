# BiConnect M35 Final Report

## Final verdict: `M35_PARTIAL`

Adapter-side interactive payload generation and inbound reply parsing were implemented and verified against the installed Baileys WAProto using the local Node suite. The backend sandbox checkout/callback E2E test was added but could not be run because Windows blocked the configured Python executable as potentially unwanted software. The work therefore does not meet the evidence threshold for `M35_INTERACTIVE_MOCK_VERIFIED`.

## Delivered

- Safe M35 recovery snapshot of the pre-edit tracked diff and all 770 untracked files, plus exact path manifests.
- Fixed `Pilih Paket`/`Detail Paket` routing, cross-customer inbound message-ID collisions, and unpaid-order lookup beyond the previous ten-order window.
- Removed self-confirmation of unpaid sandbox orders and the fabricated DOKU checkout URL. Only a verified sandbox callback can transition the test order to paid/fulfilled.
- Made text fallback the default while keeping native-flow generation explicitly opt-in. Invalid interactive mode config and malformed native-flow payloads are rejected; emergency-stop checks fail closed.
- Added structured interactive replies to the mock inbound endpoint and verified that action IDs reach the backend forwarder as interactive replies.
- Added M35 Node payload/parser/fallback tests and a temporary-database Python E2E test for DOKU sandbox callback and Ruijie mock fulfillment.
- Added this audit, compatibility, test-results, and final report.

## Verification totals

- TypeScript scoped strict check: PASS 1, FAIL 0, SKIP 0.
- Node adapter suite: PASS 49, FAIL 0, SKIP 0.
- Tracked `customer_store.py` syntax parse: PASS 1, FAIL 0, SKIP 0.
- Python M35 E2E, Python M34 regression, and full backend regression: PASS 0, FAIL 0, SKIP 3, blocked by the Windows executable security rejection.
- Live WhatsApp-client compatibility: not tested and remains UNVERIFIED. No live messaging or production deployment occurred.

See [Recovery Audit](./BICONNECT_M35_RECOVERY_AUDIT.md), [Interactive Compatibility](./BICONNECT_M35_INTERACTIVE_COMPATIBILITY.md), and [E2E Test Results](./BICONNECT_M35_E2E_TEST_RESULTS.md).

## Remaining steps

1. Restore or select an approved Python interpreter through the organization's security process; do not bypass the Windows malware/PUP block.
2. Run [test_m35_interactive_mock_e2e.py](../../backend/tests/test_m35_interactive_mock_e2e.py), [test_m34_baileys_post_pairing_catalog.py](../../backend/tests/test_m34_baileys_post_pairing_catalog.py), [test_m33_1_interactive_catalog_e2e.py](../../backend/tests/test_m33_1_interactive_catalog_e2e.py), then the full backend regression suite.
3. Resolve any implementation-related failures and update the test-results and final reports with actual totals.
4. Keep native-flow mode text-only until a separately approved, consented real-client pilot is authorized. Do not reset M34.4 pilot budgets or relax STOP_SALE, live-write, DOKU, Ruijie, or emergency-stop controls.

## Addendum - 2026-12-02

The Python execution blocker and test totals in the original report are historical. The updated M35 mock path and full backend suite were subsequently run in an isolated, network-disabled Docker workspace. See [M35-M40 Backend Recovery](./BICONNECT_M35_BACKEND_RECOVERY.md), [M38 Transaction E2E](./BICONNECT_M38_TRANSACTION_E2E.md), and [M40 Final Acceptance](./BICONNECT_M40_FINAL_ACCEPTANCE.md) for current evidence. Current verdict: `M35_INTERACTIVE_MOCK_VERIFIED`; this does not verify native buttons on a live WhatsApp client or authorize production transactions/deployment.
