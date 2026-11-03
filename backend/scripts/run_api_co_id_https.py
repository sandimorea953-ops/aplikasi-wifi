"""Temporary public HTTPS for DEFAULT-DENY STANDBY ONLY, never pilot sending."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from scripts.run_api_co_id import create_standby, serve, safe_failure

URL_RE = re.compile(r'https://[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com(?![a-z0-9.-])')
DETAIL = 'API_CO_ID standby: processing disabled'


class WorkflowProblem(Exception):
    pass


def probe(base):
    """TLS validation, no redirects/proxies, known body not just status503."""
    import httpx
    with httpx.Client(base_url=base, timeout=8, follow_redirects=False, trust_env=False) as client:
        response = client.post('/webhooks/api-co-id', json={})
        if response.status_code != 503 or response.json() != {'detail': DETAIL}:
            raise WorkflowProblem('STANDBY_IDENTITY_CHECK_FAILED')
        results = {'POST /webhooks/api-co-id': 503}
        for path in ('/docs', '/admin', '/orders', '/health', '/openapi.json', '/payments', '/doku'):
            response = client.get(path)
            if response.status_code != 404 or response.json() != {'detail': 'Not Found'}:
                raise WorkflowProblem('ROUTE_ISOLATION_FAILED')
            results['GET '+path] = 404
        return results


class ChildJob:
    """Windows kills the owned cloudflared if supervisor exits unexpectedly."""
    def __init__(self, process):
        self.handle = None
        if os.name != 'nt':
            return
        class Basic(ctypes.Structure):
            _fields_ = [('process_time', ctypes.c_longlong), ('job_time', ctypes.c_longlong),
                ('flags', wintypes.DWORD), ('minimum', ctypes.c_size_t), ('maximum', ctypes.c_size_t),
                ('active', wintypes.DWORD), ('affinity', ctypes.c_size_t),
                ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]
        class Counters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('basic', Basic), ('io', Counters), ('process_memory', ctypes.c_size_t),
                ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        api.SetInformationJobObject.restype = wintypes.BOOL
        api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        api.AssignProcessToJobObject.restype = wintypes.BOOL
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        self.api = api
        handle = api.CreateJobObjectW(None, None)
        info = Extended(); info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not handle:
            raise WorkflowProblem('CHILD_LIFETIME_GUARD_FAILED')
        self.handle = handle
        if not api.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)) or not api.AssignProcessToJobObject(handle, wintypes.HANDLE(int(process._handle))):
            self.close()
            raise WorkflowProblem('CHILD_LIFETIME_GUARD_FAILED')

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def write_status(directory, values):
    temp = directory/'status.tmp'
    temp.write_text(json.dumps(values, indent=2), encoding='utf-8')
    temp.replace(directory/'status.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approve-public-standby', action='store_true', help='Explicit approval for temporary public exposure of standby only')
    parser.add_argument('--cloudflared', type=Path, default=Path(r'C:\Program Files (x86)\cloudflared\cloudflared.exe'))
    parser.add_argument('--run-seconds', type=int, default=3600)
    parser.add_argument('--reuse-verified-standby', action='store_true', help='Only after operator-standby identity/expiry verification; never stops the borrowed listener')
    parser.add_argument('--wait-for-port-seconds', type=int, default=0, help='Bounded wait for existing owner to release8791; never terminates it')
    args = parser.parse_args()
    if not args.approve_public_standby:
        raise WorkflowProblem('PUBLIC_STANDBY_APPROVAL_REQUIRED')
    if not 1 <= args.run_seconds <= 3600 or not 0 <= args.wait_for_port_seconds <= 900 or not args.cloudflared.is_file():
        raise WorkflowProblem('EXECUTABLE_OR_DURATION_INVALID')
    # Precheck before creating workflow files. Never attach to somebody else's listener.
    import socket
    borrowed = False
    port_deadline = time.monotonic()+args.wait_for_port_seconds
    waiting_announced = False
    while True:
        with socket.socket() as port:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                port.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                port.bind(('127.0.0.1', 8791)); break
            except OSError:
                if args.reuse_verified_standby:
                    probe('http://127.0.0.1:8791'); borrowed = True; break
                if time.monotonic() >= port_deadline:
                    raise WorkflowProblem('PORT_UNAVAILABLE') from None
                if not waiting_announced:
                    print(json.dumps({'status': 'WAITING_FOR_PORT', 'supervisor_pid': os.getpid(), 'port': 8791,
                                      'max_wait_seconds': args.wait_for_port_seconds}), flush=True)
                    waiting_announced = True
        time.sleep(1)
    directory = BACKEND/'.private'/('api-co-id-https-'+uuid.uuid4().hex)
    directory.mkdir(parents=True)
    # Empty, isolated config prevents loading an existing named-tunnel configuration.
    config_path = directory/'cloudflared.yml'
    config_path.write_text('{}\n', encoding='utf-8')
    now = datetime.now(timezone.utc)
    state = {'kind': 'BICONNECT_STANDBY_HTTPS', 'status': 'STARTING', 'supervisor_pid': os.getpid(),
             'started_at': now.isoformat(), 'expires_at': (now+timedelta(seconds=args.run_seconds)).isoformat(),
             'origin': 'http://127.0.0.1:8791', 'whatsapp_send': False, 'run_directory': str(directory),
             'listener_owned': not borrowed}
    print(json.dumps(state), flush=True)
    write_status(directory, state)
    stop = threading.Event()
    errors = []
    def listener_main():
        try:
            serve(create_standby(), 8791, args.run_seconds, stop_event=stop)
        except Exception as error:
            errors.append(safe_failure(error, standby=True)); stop.set()
    listener = None if borrowed else threading.Thread(target=listener_main, daemon=True)
    child = None
    job = None
    deadline = time.monotonic()+args.run_seconds
    try:
        if listener is not None: listener.start()
        for _ in range(100):
            if stop.is_set():
                raise WorkflowProblem('LOCAL_LISTENER_START_FAILED')
            try:
                state['local_http'] = probe(state['origin']); break
            except Exception:
                time.sleep(.1)
        else:
            raise WorkflowProblem('LOCAL_STANDBY_NOT_READY')
        # Provider keys never enter cloudflared's environment, command or logs.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('BICONNECT_', 'TUNNEL_', 'NO_TLS_VERIFY', 'NO_AUTOUPDATE'))}
        command = [str(args.cloudflared), 'tunnel', '--config', str(config_path), '--no-autoupdate',
            '--metrics', '127.0.0.1:0', '--loglevel', 'info', '--url', state['origin']]
        child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        job = ChildJob(child)
        state['cloudflared_pid'] = child.pid
        observed = {'url': None, 'connected': False}
        def read_output():
            # Raw tunnel logs stay only in memory and are never copied to reports.
            for line in child.stdout:
                match = URL_RE.search(line)
                if match: observed['url'] = match.group(0)
                if 'Registered tunnel connection' in line: observed['connected'] = True
        reader = threading.Thread(target=read_output, daemon=True); reader.start()
        startup_deadline = min(deadline, time.monotonic()+120)
        while time.monotonic() < startup_deadline and not stop.is_set():
            if child.poll() is not None:
                raise WorkflowProblem('CLOUDFLARED_EXITED_BEFORE_READY')
            if observed['url'] and observed['connected']:
                try:
                    state['public_http'] = probe(observed['url'])
                    break
                except Exception:
                    pass
            time.sleep(1)
        else:
            raise WorkflowProblem('PUBLIC_HTTPS_NOT_VERIFIED')
        state.update(status='WEBHOOK_HTTPS_READY_FOR_DASHBOARD', webhook_url=observed['url']+'/webhooks/api-co-id',
                     checked_at=datetime.now(timezone.utc).isoformat(), tunnel_connected=True)
        write_status(directory, state); print(json.dumps(state), flush=True)
        while time.monotonic() < deadline and not stop.is_set() and not (directory/'stop.request').exists():
            if child.poll() is not None or listener is not None and not listener.is_alive():
                raise WorkflowProblem('WORKFLOW_PROCESS_EXITED')
            # Refresh public and local evidence; never silently claim stale readiness.
            try:
                state['local_http'] = probe(state['origin'])
                state['public_http'] = probe(observed['url'])
                state['checked_at'] = datetime.now(timezone.utc).isoformat()
                state['status'] = 'WEBHOOK_HTTPS_READY_FOR_DASHBOARD'
            except Exception:
                state['status'] = 'HTTPS_HEALTH_DEGRADED'
            write_status(directory, state)
            stop.wait(15)
    finally:
        stop.set()
        if child is not None and child.poll() is None:
            child.terminate()
            try: child.wait(10)
            except subprocess.TimeoutExpired: child.kill(); child.wait(5)
        if job is not None: job.close()
        if listener is not None: listener.join(10)
        state.update(status='STOPPED', stopped_at=datetime.now(timezone.utc).isoformat(), tunnel_connected=False)
        write_status(directory, state)
        print(json.dumps({'status': 'STOPPED', 'run_directory': str(directory)}), flush=True)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
    except Exception as error:
        # Only our allowlisted constant codes are printable; no provider body/config.
        allowed = {'PUBLIC_STANDBY_APPROVAL_REQUIRED', 'EXECUTABLE_OR_DURATION_INVALID', 'PORT_UNAVAILABLE',
            'CHILD_LIFETIME_GUARD_FAILED', 'LOCAL_LISTENER_START_FAILED', 'LOCAL_STANDBY_NOT_READY',
            'CLOUDFLARED_EXITED_BEFORE_READY', 'PUBLIC_HTTPS_NOT_VERIFIED', 'WORKFLOW_PROCESS_EXITED'}
        code = str(error) if type(error) is WorkflowProblem and str(error) in allowed else 'HTTPS_WORKFLOW_FAILED'
        print(json.dumps({'status': 'BLOCKED', 'code': code}), file=sys.stderr)
        raise SystemExit(1) from None
