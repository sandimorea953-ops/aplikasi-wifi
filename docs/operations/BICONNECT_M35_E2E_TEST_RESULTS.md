# BiConnect M35 E2E Test Results

## Executed validations

| Validation | PASS | FAIL | SKIP | Result |
|---|---:|---:|---:|---|
| Strict TypeScript check of adapter source plus M35 test | 1 | 0 | 0 | PASS |
| Node direct-adapter suite (`npm test`) | 49 | 0 | 0 | PASS |
| Pylance syntax parse of tracked `customer_store.py` | 1 | 0 | 0 | PASS |
| Python M35 mock E2E runtime | 0 | 0 | 1 | SKIP - Python executable blocked |
| Python M34 regression runtime | 0 | 0 | 1 | SKIP - Python executable blocked |
| Full backend regression | 0 | 0 | 1 | SKIP - Python executable blocked |
| Real WhatsApp interactive client test | 0 | 0 | 1 | SKIP - no approved live pilot |

The Node run included existing M34.1-M34.4 adapter regression tests and the four new M35 interactive serialization, input-validation, reply-parsing, and fallback tests. Its existing mock-flow test now also sends `selected_id=menu_view_packages` through the authenticated mock inbound endpoint and verifies that the backend forwarder receives it as an `interactive_reply`. All 49 tests passed.

## TypeScript command

The adapter package has no `tsconfig.json` or `typecheck` script, so the scoped check used the installed bridge compiler and Node typings from the adapter directory:

```powershell
$files = @(Get-ChildItem src -Recurse -Filter '*.ts' -File | Select-Object -ExpandProperty FullName) + @((Resolve-Path 'tests\m35_interactive_payload.test.ts').Path)
& node '..\whatsapp-bot\bridge\node_modules\typescript\bin\tsc' --noEmit --target ES2022 --module NodeNext --moduleResolution NodeNext --allowImportingTsExtensions --strict --skipLibCheck --types node --typeRoots '..\whatsapp-bot\bridge\node_modules\@types' $files
```

The command exited successfully. An exploratory strict compile including all historical test files surfaced legacy test typing issues; `npm test` executes those tests successfully via Node's type stripping. No broad test typing cleanup was attempted.

## Python execution blocker

- `configurePythonEnvironment` and `getPythonExecutableCommand` could not find a configured Python environment for this workspace.
- The explicit `backend\.venv\Scripts\python.exe -m pytest --version` attempt was denied by Windows with: “the file contains a virus or potentially unwanted software.”
- The VS Code `runTests` tool did not discover Python tests in this workspace.
- No alternate interpreter or security bypass was used. Therefore the Python M35 E2E test was added but not executed; backend runtime results remain unknown.
- Pylance could parse the tracked `customer_store.py`, but the M35 bot/lifecycle/test files are not included in its user-file set, so their full-file syntax status is not claimed.

## Mock E2E coverage added, pending execution

[test_m35_interactive_mock_e2e.py](../../backend/tests/test_m35_interactive_mock_e2e.py) uses a temporary SQLite database and attempts to cover:

1. Main menu and all ten canonical package rows.
2. `Pilih Paket`, `Katalog`, package detail, back navigation, and the `Beli` text command.
3. Rp135000 checkout, unpaid-order reuse, stale confirmation rejection, and no fabricated checkout URL.
4. Invalid DOKU signature rejection followed by a locally signed DOKU sandbox callback.
5. Mock voucher fulfillment, callback replay idempotency, and order/voucher customer scoping.
6. Message-ID collision rejection across customers.
7. STOP_SALE, live-write disablement, the active emergency-stop file, and disabled live Baileys outbound.

Those assertions are not counted as passed until the Python test actually runs.

The adapter mock inbound route assertion is part of the executed Node suite; it verifies action-ID transport only, not a live WhatsApp client.

## Addendum - 2026-12-02

The earlier Python-blocked results above are superseded. The isolated backend regression now reports 137 modules, 1,427 discovered, 1,201 passed, 0 failed, 0 errors/import errors, and 226 skipped (222 PostgreSQL companion skips and four isolated-environment prerequisites). `compileall` passed. The focused M33/M34/M35/DOKU set passed 16/16 tests, including the M35 sandbox mock E2E and DOKU response/expiry cases. The full details and limitations are in [M35-M40 Backend Recovery](./BICONNECT_M35_BACKEND_RECOVERY.md) and [M38 Transaction E2E](./BICONNECT_M38_TRANSACTION_E2E.md).

The M35 E2E uses a mocked HTTP response for the DOKU Checkout request, locally signed callback bytes, a temporary SQLite database, and mock voucher fulfillment. No real DOKU API request, payment, WhatsApp message, or voucher issuance occurred.
