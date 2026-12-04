# BiConnect M55 — Isolated MOCK Soak Harness

**Evidence date:** 2026-12-03  
**Status:** Harness implemented and syntax-checked; timed runs not executed.

## Harness

`whatsapp-direct-adapter/scripts/m55-soak.mjs` supports real-time `15m`, `1h`, `6h`, and `24h` runs against already-running local services. It:

- refuses non-loopback HTTP endpoints;
- requires an explicit isolated-services attestation and an API key from the environment;
- requires a synthetic test identity matching `628500xxxxxx` and verifies the adapter's masked recipient;
- requires adapter `MOCK`, production-blocked, emergency-stop-inactive, and backend health preflight;
- sends synthetic inbound requests, requires backend processing and a MOCK reply dispatch, and periodically checks service safety/health;
- retries identical event identities and checks duplicate rejection; every fourth cycle checks payload-conflict rejection;
- writes timestamped JSONL evidence without message bodies, phone numbers, or secrets.

Example from the adapter source directory:

```powershell
$env:BICONNECT_M55_ISOLATED_SERVICES = 'YES'
$env:BICONNECT_M55_ADAPTER_URL = 'http://127.0.0.1:18788'
$env:BICONNECT_M55_BACKEND_URL = 'http://127.0.0.1:18792'
$env:BICONNECT_M55_ADAPTER_API_KEY = '<isolated-test-key>'
$env:BICONNECT_M55_TEST_RECIPIENT = '628500000001'
$env:BICONNECT_M55_EVIDENCE_FILE = 'test-results/m55-15m.jsonl'
node scripts/m55-soak.mjs --preset 15m
```

Only use fresh local services, a disposable database, synthetic identities, and MOCK-only provider configuration. The harness does not start services or establish database isolation itself; the operator must confirm those prerequisites before setting the attestation variable.

## Execution result

Syntax validation passed. **No 15-minute, 1-hour, 6-hour, or 24-hour run was performed** because no independently running isolated backend/adapter stack with a disposable database was provisioned during this task. The harness is not evidence of runtime uptime or delivery.
