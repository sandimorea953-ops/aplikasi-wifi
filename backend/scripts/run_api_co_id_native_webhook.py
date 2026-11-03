"""Loopback-only native webhook launcher. Never starts a public tunnel."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--standby', action='store_true')
    modes.add_argument('--capture', action='store_true')
    modes.add_argument('--pilot-ingress', action='store_true')
    modes.add_argument('--worker', action='store_true')
    modes.add_argument('--report-shape', action='store_true')
    p.add_argument('--env-file', type=Path, default=BACKEND / '.env')
    p.add_argument('--permit', type=Path)
    p.add_argument('--approve-ingress', action='store_true')
    p.add_argument('--approve-send', action='store_true')
    p.add_argument('--port', type=int, default=8792)
    p.add_argument('--run-seconds', type=int, default=1200)
    p.add_argument('--stop-file', type=Path, default=BACKEND / '.private/api-co-id-native-webhook.stop')
    args = p.parse_args()
    if not 1 <= args.run_seconds <= 1200:
        raise RuntimeError('INVALID_DURATION')
    from scripts.run_api_co_id import serve

    permit_obj = None

    def serve_owned(app):
        import threading
        stop = threading.Event()

        def observe_stop():
            while not stop.wait(.1):
                if args.stop_file.exists():
                    stop.set()
                    return
                if permit_obj is not None:
                    if datetime.now(timezone.utc) >= permit_obj.expires_at:
                        stop.set()
                        return

        monitor = threading.Thread(target=observe_stop, daemon=True)
        monitor.start()
        try:
            serve(app, args.port, args.run_seconds, stop_event=stop)
        finally:
            stop.set()
            monitor.join(timeout=1)

    if args.standby:
        from fastapi import FastAPI, HTTPException
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @app.post('/webhooks/api-co-id/native')
        async def deny():
            raise HTTPException(503, 'Native webhook processing disabled', headers={'Cache-Control': 'no-store'})

        if args.stop_file.exists():
            raise RuntimeError('STOP_FILE_PRESENT')
        serve_owned(app)
        return 0

    from app.integrations.whatsapp.api_co_id_native_webhook import (
        create_native_webhook, WebhookInbox, PendingWebhookEnvelope,
        envelope_gate, run_webhook_worker, capture_shape_report
    )
    from app.core.config import Settings
    from app.integrations.whatsapp.api_co_id_native_pilot import (
        load_permit, NativeStore, NativePilotSender,
        PendingProviderContract, worker_lock
    )

    config = Settings(_env_file=args.env_file)
    inbox_path = BACKEND / '.private/api-co-id-native-webhook.sqlite'
    if args.report_shape:
        print(json.dumps(capture_shape_report(inbox_path, config)))
        return 0
    if args.permit is None:
        raise RuntimeError('FRESH_PRIVATE_PERMIT_REQUIRED')
    permit = load_permit(args.permit, config)
    permit_obj = permit
    contract = PendingWebhookEnvelope()
    if args.stop_file.exists():
        raise RuntimeError('STOP_FILE_PRESENT')
    if args.worker:
        if not args.approve_send or config.api_co_id_native_webhook_mode != 'PILOT':
            raise RuntimeError('FRESH_SEND_APPROVAL_REQUIRED')
        envelope_gate(config, contract)  # pending envelope blocks before client/store
        with worker_lock(BACKEND / '.private/api-co-id-polling.worker.lock'):
            store = NativeStore(BACKEND / '.private/api-co-id-native.sqlite', config)
            sender = NativePilotSender(config, permit, store, PendingProviderContract())
            inbox = WebhookInbox(inbox_path, config)
            run_webhook_worker(
                config, permit, inbox, store, sender, contract,
                stop_requested=args.stop_file.exists,
                on_ready=lambda info: print(json.dumps(info), flush=True)
            )
        return 0

    mode = 'CAPTURE' if args.capture else 'PILOT'
    if not args.approve_ingress or config.api_co_id_native_webhook_mode != mode or not config.api_co_id_webhook_secret:
        raise RuntimeError('FRESH_INGRESS_APPROVAL_AND_SECRET_REQUIRED')
    if mode == 'PILOT':
        envelope_gate(config, contract)
    inbox = WebhookInbox(inbox_path, config)
    inbox.expire_captures()
    serve_owned(create_native_webhook(config, inbox, permit, contract))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        reason = str(exc) if str(exc) else type(exc).__name__
        print(json.dumps({
            'status': 'NATIVE_WEBHOOK_BLOCKED_OR_FAILED',
            'reason': reason,
            'error_type': type(exc).__name__,
            'outbound': None
        }), file=sys.stderr)
        raise SystemExit(2)
