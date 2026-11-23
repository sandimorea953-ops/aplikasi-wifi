"""Isolated API.CO.ID local listener/worker. Never starts a public tunnel."""
import argparse
import json
from pathlib import Path
import sys
import time

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
_VENV_SITE = BACKEND / ".venv" / "Lib" / "site-packages"
if _VENV_SITE.is_dir() and str(_VENV_SITE) not in sys.path:
    sys.path.insert(0, str(_VENV_SITE))


class LauncherProblem(Exception):
    """Only constant safe codes, never secret-containing exception text."""


def create_standby():
    # Do not import Settings/provider/queue/bot modules: standby needs no secrets,
    # database, outbound transport, or LIVE approval, even if .env is invalid.
    from fastapi import FastAPI, HTTPException
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post('/webhooks/api-co-id')
    async def deny():
        raise HTTPException(503, 'API_CO_ID standby: processing disabled', headers={'Cache-Control': 'no-store'})

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--ingress', action='store_true')
    mode.add_argument('--worker', action='store_true')
    mode.add_argument('--report', action='store_true')
    mode.add_argument('--mock-rehearsal', action='store_true')
    mode.add_argument('--standby', action='store_true', help='Loopback default-deny bootstrap; no queue, secret or sending')
    parser.add_argument('--approve-ingress', action='store_true', help='Explicit approval of loopback pilot listener only, NOT a public tunnel')
    parser.add_argument('--approve-send', action='store_true', help='Explicit operator approval for one bounded real pilot session')
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--port', type=int, default=8791)
    parser.add_argument('--run-seconds', type=int, default=900, help='Listener lifetime, 1..3600 seconds')
    args = parser.parse_args()
    if args.standby:
        # Explicit --standby approves only a bounded loopback default-deny server.
        # --env-file/--approve-ingress remain accepted for backward compatibility.
        serve(create_standby(), args.port, args.run_seconds)
        return 0
    if args.mock_rehearsal:
        import unittest
        result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover(str(BACKEND/'tests'), pattern='test_api_co_id*.py'))
        return 0 if result.wasSuccessful() else 1
    if args.env_file is None or not args.env_file.is_file():
        raise LauncherProblem('PRIVATE_ENV_FILE_REQUIRED')
    from app.core.config import Settings
    from app.integrations.whatsapp.api_co_id import LocalQueue, create_ingress
    from app.integrations.whatsapp.api_co_id_pilot import PilotApproval, PilotAdapter, authorize_pilot, bounded_process, validate_configuration
    config = Settings(_env_file=args.env_file)
    approval = PilotApproval(args.approve_ingress, args.approve_send)
    if args.check:
        from cryptography.fernet import Fernet
        fields = ('api_co_id_api_key', 'api_co_id_webhook_secret', 'api_co_id_queue_key',
                  'api_co_id_test_recipient', 'api_co_id_phone_number_id', 'api_co_id_sender_e164',
                  'api_co_id_approval_reference', 'api_co_id_consent_reference', 'api_co_id_expires_at')
        present = {field: bool(getattr(config, field)) for field in fields}
        valid_key = False
        if config.api_co_id_queue_key:
            try:
                Fernet(config.api_co_id_queue_key.get_secret_value().encode()); valid_key = True
            except (ValueError, TypeError):
                pass
        valid_config = False
        try:
            validate_configuration(config, send=True); valid_config = True
        except Exception:
            pass
        print(json.dumps({'presence_only': present, 'queue_key_format_valid': valid_key, 'pilot_configuration_valid': valid_config,
                          'vendor_authentication': 'NOT_TESTED', 'public_https': 'NOT_PUBLISHED'}))
        return 0 if all(present.values()) and valid_key and valid_config else 1
    private = BACKEND/'.private'
    path = private/'api-co-id-pilot.sqlite'
    if args.report:
        # No queue creation/mutation or key needed for a masked report.
        import sqlite3
        if not path.is_file():
            print('No pilot queue has been initialized.'); return 0
        db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)
        try:
            print(json.dumps({'outcomes': db.execute('SELECT status,count(*) FROM api_co_id_queue GROUP BY status').fetchall(),
                              'audit_events': db.execute('SELECT count(*) FROM api_co_id_audit').fetchone()[0],
                              'phone_delivery': 'NOT_PROVEN_BY_SEND_RESPONSE'}))
        finally:
            db.close()
        return 0
    authorize_pilot(config, approval, send=args.worker)
    private.mkdir(exist_ok=True)
    queue = LocalQueue(path, config)
    if args.ingress:
        from datetime import datetime, timezone
        remaining = (datetime.fromisoformat(config.api_co_id_expires_at.replace('Z', '+00:00'))-datetime.now(timezone.utc)).total_seconds()
        serve(create_ingress(config, queue, approval), args.port, min(args.run_seconds, max(1, int(remaining))))
    else:
        from app.integrations.whatsapp.api_co_id_polling import worker_lock
        # All API.CO.ID responding launchers share one host-local ownership lock.
        # Receipt CUID/wamid aliases are not assumed equivalent across channels.
        with worker_lock(private/'api-co-id-polling.worker.lock'):
            adapter = PilotAdapter(config, approval)
            while True:
                attempted = bounded_process(queue, adapter)
                print('Pilot worker: '+('attempt recorded' if attempted else 'no eligible send')+'; phone receipt not verified.')
                if not args.watch:
                    break
                time.sleep(5)
    return 0


def serve(app, port, duration, stop_event=None):
    if not 1024 <= port <= 65535 or not 1 <= duration <= 3600:
        raise LauncherProblem('INVALID_LISTENER_LIMITS')
    import socket
    import threading
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, access_log=False,
        proxy_headers=False, log_level='error', limit_concurrency=10, timeout_keep_alive=3))
    timer = threading.Timer(duration, lambda: setattr(server, 'should_exit', True))
    timer.daemon = True
    if stop_event is not None:
        def watch_stop():
            stop_event.wait()
            server.should_exit = True
        threading.Thread(target=watch_stop, daemon=True).start()
    listener = socket.socket()
    try:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(('127.0.0.1', port))
            listener.listen(128)
        except OSError:
            raise LauncherProblem('PORT_UNAVAILABLE') from None
        timer.start()
        server.run(sockets=[listener])
    finally:
        timer.cancel()
        listener.close()
        if stop_event is not None:
            stop_event.set()


def safe_failure(error, standby=False):
    code = 'STANDBY_STARTUP_FAILED' if standby else 'API_CO_ID_STARTUP_FAILED'
    result = {'code': code}
    if (isinstance(error, LauncherProblem) or error.__class__.__name__ == 'LauncherProblem') and str(error) in {
        'PRIVATE_ENV_FILE_REQUIRED', 'INVALID_LISTENER_LIMITS', 'PORT_UNAVAILABLE'}:
        result['code'] = str(error)
    else:
        try:
            from pydantic import ValidationError
        except ImportError:
            return json.dumps(result)
        if isinstance(error, ValidationError):
            import re
            result['code'] = 'CONFIG_INVALID'
            result['variables'] = sorted({
                'BICONNECT_'+str(e['loc'][0]).upper()
                for e in error.errors(include_input=False, include_context=False)
                if e['loc'] and re.fullmatch(r'[a-zA-Z0-9_]+', str(e['loc'][0]))})
        elif error.__class__.__name__ == 'ProviderProblem':
            result['code'] = 'PILOT_AUTHORIZATION_OR_CONFIGURATION_DENIED'
    return json.dumps(result)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
    except Exception as error:
        print(safe_failure(error, standby='--standby' in sys.argv), file=sys.stderr)
        raise SystemExit(1) from None
