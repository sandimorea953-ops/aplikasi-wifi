# API.CO.ID standby startup correction

Status: **STANDBY_PASS**. Local only; no tunnel, real send or production database access.

## Proven root cause

The reported command was reproduced before the fix. `main()` required an explicit existing `--env-file` before handling standby, raising PRIVATE_ENV_FILE_REQUIRED. With an env-file but no approval flag, the next blocker was LOOPBACK_LISTENER_APPROVAL_REQUIRED. A catch-all handler hid both behind the generic BLOCKED/FAILED message. This was a launcher contract defect, not evidence of an invalid API key, Fernet key or signing secret.

## Minimal correction

`backend/scripts/run_api_co_id.py` now branches on standby before loading Settings, provider modules, queue or pilot approval. A small restricted app has only POST /webhooks/api-co-id and always returns503. Standby does not read `.env`; supplied old env-file/approval arguments remain accepted but unnecessary. No keys/configuration are created, changed or reset.

The listener prebinds an exclusive loopback socket and passes it to Uvicorn, closing it on timeout. Port conflicts produce PORT_UNAVAILABLE, invalid listener limits INVALID_LISTENER_LIMITS, unexpected standby errors STANDBY_STARTUP_FAILED. Configuration validation for other modes reports CONFIG_INVALID with variable names only; no input values or traceback. Ingress/worker still require private configuration and explicit pilot authorization before creating a queue or sender.

New tests: `backend/tests/test_api_co_id_launcher.py`.

## Actual validation

- API_CO_ID rehearsal: **31 passed, zero failures/skips**, including7 launcher cases and the previous24 provider/pilot cases.
- Existing bridge boundary regression: **5 passed**.
- Actual subprocess command on port8791, with no env-file or approval flag, used a10-second timeout for verification. OS netstat confirmed only127.0.0.1:8791 was LISTENING.
- POST /webhooks/api-co-id:503. GET /docs, /admin, /orders and /health:404.
- Process exited normally with code0 after timeout; port was released. Existing pilot queue existence/size/mtime were unchanged.
- Tests also cover MODE=MOCK with empty API key/signing secret/key/approval, invalid global settings and a nonexistent env-file (ignored by standby), port conflicts, redacted configuration errors, and denied ingress/worker even when approval flags are supplied with incomplete MOCK configuration.
- A guarded-import test proves standby does not load Settings, provider, bot or SQLAlchemy dependencies. No outgoing send or active queue is installed in the standby app.
- The earlier645-test PostgreSQL regression is historical; it was not rerun for this localized launcher correction. Current results above are the executed relevant regressions.

## Command

From C:\Users\CYBORG\BiConnect:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id.py --standby --port 8791 --run-seconds 600
```

600 seconds uses the same validated listener path; the actual timeout smoke used10 seconds. Ctrl+C also stops the listener. No Cloudflare Tunnel starts automatically. This command grants no ingress processing or sending capability.
