"""API.CO.ID polling preparation. No public listener, webhook or real send by default."""
import argparse
import json
import logging
from pathlib import Path
import sys
import time
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=BACKEND/'.env')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--read-only', action='store_true')
    mode.add_argument('--checkpoint', action='store_true')
    mode.add_argument('--worker', action='store_true')
    mode.add_argument('--observe', action='store_true', help='GET-only persistent observer; never constructs a sender')
    parser.add_argument('--approve-send', action='store_true')
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--interval', type=int, default=15)
    parser.add_argument('--run-seconds', type=int, default=3600)
    parser.add_argument('--commands', choices=('halo','all','menu'), default='halo', help='menu enables contextual numeric catalog; requires fresh explicit approval')
    parser.add_argument('--stop-file', type=Path, help='Existing file requests graceful worker shutdown; never removed automatically')
    args = parser.parse_args()
    if args.worker:
        print(json.dumps({'state':'STARTING','reason':'PREFLIGHT'}), flush=True)
    from app.core.config import Settings
    from app.integrations.whatsapp.api_co_id_polling import Reader, PollStore, PollingSender, authorize_send, worker_lock
    if not 15 <= args.interval <= 60: raise RuntimeError('INVALID_INTERVAL')
    if not 1 <= args.run_seconds <= 3600: raise RuntimeError('INVALID_DURATION')
    if args.approve_send and not args.worker: raise RuntimeError('SEND_APPROVAL_NOT_APPLICABLE')
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    config = Settings(_env_file=args.env_file)
    if args.worker: authorize_send(config, args.approve_send)
    reader = Reader(config, approved=True)
    if args.read_only:
        result = {'real_messages_sent': 0}
        operations = [('conversations_filtered', lambda: reader.conversations_check()),
            ('conversations_unfiltered_diagnostic', lambda: reader.conversations_check(with_channel=False)),
            ('inbound_messages', reader.page)]
        for name, operation in operations:
            try:
                value = operation(); result[name] = {'ok': True}
                if name == 'inbound_messages': result[name].update(test_recipient_found=True, normalized_count=len(value[0]), has_more=value[1])
            except Exception as error: result[name] = safe_error(error)
        result['status'] = 'POLLING_READ_ONLY_PASS' if all(result[n]['ok'] for n in ('conversations_unfiltered_diagnostic','inbound_messages')) else 'BLOCKED'
        print(json.dumps(result)); return 0 if result['status'] != 'BLOCKED' else 1
    reader.page()  # No store/checkpoint on failed GET or invalid scope/schema.
    private = BACKEND/'.private'; private.mkdir(exist_ok=True)
    with worker_lock(private/'api-co-id-polling.worker.lock'):
        allowed = {'halo','hai','hi'} if args.worker and args.commands=='halo' else None
        store = PollStore(private/'api-co-id-polling.sqlite', config, allowed_commands=allowed, menu_enabled=args.commands=='menu')
        if args.checkpoint:
            store.prepare(reader)
            print(json.dumps({'status':'POLLING_READ_ONLY_PASS','checkpoint_prepared':True,'send_armed':False,'real_messages_sent':0})); return 0
        if args.observe:
            from datetime import datetime, timedelta, timezone
            import uuid
            store.prepare(reader)
            path = private/('polling-observer-'+uuid.uuid4().hex+'.json')
            state = {'status':'POLLING_PILOT_READY_PENDING_APPROVAL','pid':__import__('os').getpid(),
                'observer_only':True,'send_armed':False,'real_messages_sent':0,'checkpoint_prepared':True,
                'started_at':datetime.now(timezone.utc).isoformat(),
                'expires_at':(datetime.now(timezone.utc)+timedelta(seconds=args.run_seconds)).isoformat(),
                'status_file':str(path)}
            def save():
                temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(state,indent=2),encoding='utf-8');temporary.replace(path)
            print(json.dumps(state),flush=True)
            deadline=time.monotonic()+args.run_seconds
            try:
                while time.monotonic()<deadline and not path.with_suffix('.stop').exists():
                    state['new_observed_count']=store.observe_tick(reader)
                    state['checked_at']=datetime.now(timezone.utc).isoformat()
                    with store.db() as db: opted_out=store.meta(db,'stopped')=='1'
                    if opted_out: state.update(status='BLOCKED',code='RECIPIENT_OPTED_OUT')
                    save()
                    if not args.watch or opted_out:break
                    for _ in range(args.interval*10):
                        if time.monotonic()>=deadline or path.with_suffix('.stop').exists():break
                        time.sleep(.1)
            except Exception:
                state['status']='BLOCKED';save();raise
            finally:
                if state['status']!='BLOCKED':state['status']='STOPPED'
                state['stopped_at']=datetime.now(timezone.utc).isoformat();save()
            return 0
        sender = PollingSender(config, approved=args.approve_send)
        store.arm(reader, approved=args.approve_send)
        print(json.dumps({'status':'READY_TO_RECEIVE_HALO','session_armed':True,'max_reply_attempts':3,'command_scope':args.commands,'phone_receipt_verified':False}),flush=True)
        from app.integrations.whatsapp.api_co_id_polling import run_worker
        run_worker(store, reader, sender, duration=args.run_seconds, interval=args.interval,
            watch=args.watch, stop_requested=lambda: bool(args.stop_file and args.stop_file.exists()))


def safe_error(error):
    import re
    known = error.__class__.__name__ == 'ProviderProblem' and error.__class__.__module__ == 'app.integrations.whatsapp.api_co_id'
    code = str(error) if known and re.fullmatch(r'[A-Z_]{3,80}', str(error)) else 'POLLING_BLOCKED'
    result = {'ok':False,'code':code}
    if known and isinstance(getattr(error,'http_status',None),int):
        result.update(http_status=error.http_status,operation=error.operation,reason=error.reason)
    return result


if __name__ == '__main__':
    try: raise SystemExit(main())
    except KeyboardInterrupt:
        print(json.dumps({'state':'STOPPED','reason':'STARTUP_INTERRUPTED'}),file=sys.stderr)
    except Exception as error:
        print(json.dumps({'state':'FAILED','reason':'STARTUP_OR_RUNTIME_FAILED'}),file=sys.stderr)
        print(json.dumps({'status':'BLOCKED',**safe_error(error)}),file=sys.stderr)
        raise SystemExit(1) from None
