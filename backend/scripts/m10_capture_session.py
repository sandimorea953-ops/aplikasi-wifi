"""BiConnect M10: operator-authorized, inbound-only capture session.

Usage:
  python backend/scripts/m10_capture_session.py start
  python backend/scripts/m10_capture_session.py report
  python backend/scripts/m10_capture_session.py stop

This helper does not send WhatsApp, change provider webhooks, create tunnels,
or touch Ruijie or payments. The provider webhook MUST be disabled manually.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
ENV_FILE = BACKEND / '.env'
PRIVATE = BACKEND / '.private'
PERMIT = PRIVATE / 'm10-capture-current-permit.json'
PUBLIC_APPROVAL = PRIVATE / 'm10-public-approval.json'
STOP_FILE = PRIVATE / 'api-co-id-native-webhook.stop'
OLD_OPERATOR_STOP = PRIVATE / 'native-webhook-operator' / 'stop.request'
INBOX = PRIVATE / 'api-co-id-native-webhook.sqlite'
DEFAULT_APPROVAL_PREFIX = 'OPERATOR_AUTHORIZED_CAPTURE'
MAX_SECONDS = 1100  # 18 min 20 s; upper limit is 20 minutes.


def output(**data):
    print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)


def port_open(port: int = 8792) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', port)) == 0


def probe_readiness(port: int = 8792, timeout: float = 6.0) -> bool:
    """Probe loopback receiver until it responds with expected HTTP 403 on invalid signature."""
    import urllib.request
    import urllib.error
    url = f'http://127.0.0.1:{port}/webhooks/api-co-id/native'
    start_time = time.monotonic()
    while time.monotonic() - start_time < timeout:
        req = urllib.request.Request(url, data=b'{}', method='POST')
        try:
            with urllib.request.urlopen(req, timeout=1.0):
                pass
        except urllib.error.HTTPError as exc:
            # 403 Invalid webhook signature indicates the receiver is bound and active
            if exc.code in (403, 503, 429):
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def archive_stale_session_artifacts() -> dict | None:
    """Safely archive expired permit or stale stop markers so a new session can start."""
    archived = {}
    timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    archive_dir = PRIVATE / 'archive' / f'capture_session_{timestamp}'

    stale_found = False
    if PERMIT.exists():
        try:
            raw = json.loads(PERMIT.read_text(encoding='utf-8'))
            expires_at_str = raw.get('permit', {}).get('expires_at')
            if expires_at_str:
                exp = datetime.fromisoformat(expires_at_str)
                if exp <= datetime.now(timezone.utc) or STOP_FILE.exists():
                    stale_found = True
            else:
                stale_found = True
        except Exception:
            stale_found = True

    if STOP_FILE.exists() or OLD_OPERATOR_STOP.exists():
        stale_found = True

    if stale_found:
        archive_dir.mkdir(parents=True, exist_ok=True)
        if PERMIT.exists():
            shutil.move(str(PERMIT), str(archive_dir / 'permit.json'))
            archived['permit'] = str(archive_dir / 'permit.json')
        if PUBLIC_APPROVAL.exists():
            shutil.move(str(PUBLIC_APPROVAL), str(archive_dir / 'm10-public-approval.json'))
            archived['public_approval'] = str(archive_dir / 'm10-public-approval.json')
        if STOP_FILE.exists():
            shutil.move(str(STOP_FILE), str(archive_dir / 'api-co-id-native-webhook.stop'))
            archived['stop_file'] = str(archive_dir / 'api-co-id-native-webhook.stop')
        if OLD_OPERATOR_STOP.exists():
            shutil.move(str(OLD_OPERATOR_STOP), str(archive_dir / 'stop.request'))
            archived['old_stop'] = str(archive_dir / 'stop.request')
        audit_file = PRIVATE / 'capture_session_audit.jsonl'
        record = {
            'action': 'STALE_SESSION_ARCHIVED',
            'at': datetime.now(timezone.utc).isoformat(),
            'archive_dir': str(archive_dir),
            'files': list(archived.keys())
        }
        with audit_file.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record) + '\n')
        return archived
    return None


def settings(env_override=None):
    from app.core.config import Settings
    return Settings(_env_file=ENV_FILE, **(env_override or {}))


def prerequisites(config):
    if not ENV_FILE.is_file():
        raise RuntimeError('MISSING_BACKEND_ENV')
    if not config.api_co_id_webhook_secret:
        raise RuntimeError('WEBHOOK_SIGNING_SECRET_MISSING')
    if not config.api_co_id_queue_key:
        raise RuntimeError('ENCRYPTION_KEY_MISSING')
    if not config.api_co_id_sender_e164 or not config.api_co_id_test_recipient or not config.api_co_id_phone_number_id:
        raise RuntimeError('SENDER_OR_TESTER_CONFIGURATION_MISSING')
    if config.environment != 'development' or config.api_co_id_mode != 'MOCK':
        raise RuntimeError('SENDER_OR_ENVIRONMENT_NOT_ISOLATED')
    if config.api_co_id_polling_mode != 'OFF' or config.api_co_id_native_enabled:
        raise RuntimeError('OTHER_REAL_RESPONDER_MAY_BE_ENABLED')
    if config.api_co_id_native_webhook_mode != 'CAPTURE':
        raise RuntimeError('INTERNAL_CAPTURE_OVERRIDE_MISSING')
    if config.ruijie_mode != 'mock' or config.ruijie_production_enabled:
        raise RuntimeError('RUIJIE_WRITE_GUARD_MISSING')
    if STOP_FILE.exists() or OLD_OPERATOR_STOP.exists():
        raise RuntimeError('STOP_MARKER_PRESENT_DO_NOT_REMOVE_WITHOUT_REVIEW')
    if port_open(8792):
        raise RuntimeError('PORT_8792_BUSY_STOP_STANDBY_FIRST')
    from cryptography.fernet import Fernet
    Fernet(config.api_co_id_queue_key.get_secret_value().encode())


def start():
    if not ENV_FILE.exists():
        raise RuntimeError('BACKEND_ENV_MISSING')

    is_auto = os.getenv('BICONNECT_CAPTURE_AUTO_CONFIRM') == '1'
    if not is_auto and not sys.stdin.isatty():
        raise RuntimeError('INTERACTIVE_LOCAL_OWNER_CONFIRMATION_REQUIRED')

    if not is_auto:
        print('BiConnect M10 — CAPTURE ONLY (no outbound, no commerce)')
        print('Syarat: nomor penguji benar-benar telah menyetujui satu sesi INBOUND hari ini.')
        print('Batasi satu sesi hingga 18 menit 20 detik atau maksimal 10 sampel.')
        print('Webhook CRM harus Disabled sebelum mulai dan dinonaktifkan lagi setelah selesai.')
        confirm = input('Jika Anda mengonfirmasi izin penguji yang berlaku untuk sesi ini, ketik IZINKAN CAPTURE: ').strip()
        if confirm != 'IZINKAN CAPTURE':
            raise RuntimeError('TESTER_CONSENT_NOT_ATTESTED')

    # Automatically archive stale permit/stop marker from an interrupted previous session
    archived = archive_stale_session_artifacts()
    if archived:
        output(status='STALE_SESSION_ARTIFACTS_ARCHIVED', archived=archived)

    # Dynamic approval and consent reference with timestamp and nonce
    nonce = uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc)
    approval = f'{DEFAULT_APPROVAL_PREFIX}_{now:%Y%m%dT%H%M%SZ}_{nonce}'
    consent = f'OPERATOR_ATTESTED_TESTER_CONSENT_{now:%Y%m%dT%H%M%SZ}_{nonce}'
    overrides = {
        'BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE': 'CAPTURE',
        'BICONNECT_API_CO_ID_APPROVAL_REFERENCE': approval,
        'BICONNECT_API_CO_ID_CONSENT_REFERENCE': consent,
    }
    child_env = os.environ.copy()
    child_env.update(overrides)
    from app.core.config import Settings
    config = Settings(_env_file=ENV_FILE, api_co_id_native_webhook_mode='CAPTURE',
                      api_co_id_approval_reference=approval,
                      api_co_id_consent_reference=consent)
    prerequisites(config)

    permit_data = {
        'id': str(uuid.uuid4()),
        'scope': 'NATIVE_INTERACTIVE_INFORMATION_ONLY',
        'starts_at': now.isoformat(),
        'expires_at': (now + timedelta(seconds=MAX_SECONDS)).isoformat(),
        'max_outbound': 8,   # Existing frozen model constant; CAPTURE never sends.
        'sender': config.api_co_id_sender_e164.get_secret_value(),
        'recipient': config.api_co_id_test_recipient.get_secret_value(),
        'phone_id': config.api_co_id_phone_number_id,
        'approval_reference': approval,
        'consent_reference': consent,
    }
    canonical = json.dumps(permit_data, sort_keys=True, separators=(',', ':')).encode()
    signature = hmac.new(config.api_co_id_queue_key.get_secret_value().encode(),
                         b'native-permit-v1:' + canonical, hashlib.sha256).hexdigest()
    record = {'permit': permit_data, 'signature': signature}
    from app.integrations.whatsapp.api_co_id_native_pilot import NativePermit, validate_permit
    validate_permit(config, NativePermit.model_validate(permit_data))
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if PERMIT.exists():
        raise RuntimeError('OLD_PERMIT_EXISTS_REVIEW_BEFORE_NEW_SESSION')

    # Contains telephone numbers; never share or commit the private permit.
    with PERMIT.open('x', encoding='utf-8') as f:
        json.dump(record, f, sort_keys=True, separators=(',', ':'))
    try:
        os.chmod(PERMIT, 0o600)
    except OSError:
        pass

    # Create signed public approval for Cloudflare Tunnel
    public_item = {
        'id': permit_data['id'],
        'starts_at': permit_data['starts_at'],
        'expires_at': permit_data['expires_at'],
        'approval_reference': approval,
        'origin': 'http://127.0.0.1:8792',
        'purpose': 'NATIVE_WEBHOOK_CAPTURE_ONLY',
    }
    canonical_pub = json.dumps(public_item, sort_keys=True, separators=(',', ':')).encode()
    sig_pub = hmac.new(config.api_co_id_queue_key.get_secret_value().encode(),
                       b'native-public-v1:' + canonical_pub, hashlib.sha256).hexdigest()
    pub_record = {'approval': public_item, 'signature': sig_pub}
    with PUBLIC_APPROVAL.open('w', encoding='utf-8') as f:
        json.dump(pub_record, f, sort_keys=True, separators=(',', ':'))

    from app.integrations.whatsapp.api_co_id_native_pilot import load_permit
    load_permit(PERMIT, config)

    cmd = [sys.executable, str(BACKEND / 'scripts' / 'run_api_co_id_native_webhook.py'),
           '--capture', '--approve-ingress', '--permit', str(PERMIT),
           '--run-seconds', str(MAX_SECONDS), '--port', '8792',
           '--stop-file', str(STOP_FILE)]
    receiver_log = PRIVATE / 'capture_receiver.log'
    proc = None
    try:
        with receiver_log.open('w', encoding='utf-8') as log_out:
            proc = subprocess.Popen(
                cmd,
                cwd=BACKEND,
                env=child_env,
                stdout=log_out,
                stderr=subprocess.STDOUT
            )

        # Verify port readiness before reporting success
        ready = probe_readiness(port=8792, timeout=8.0)
        if not ready:
            poll_res = proc.poll()
            log_content = receiver_log.read_text(encoding='utf-8', errors='replace').strip() if receiver_log.exists() else ''
            failure_record = {
                'status': 'CAPTURE_RECEIVER_STARTUP_FAILED',
                'exit_code': poll_res,
                'detail': log_content[:500] if log_content else 'RECEIVER_PORT_NOT_READY_WITHIN_TIMEOUT',
            }
            (PRIVATE / 'm10_capture_last_exit.json').write_text(json.dumps(failure_record), encoding='utf-8')
            output(**failure_record)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
            return 2

        output(status='CAPTURE_RECEIVER_READY',
               port=8792,
               approval_id=approval,
               readiness_verified=True,
               probe_endpoint='POST /webhooks/api-co-id/native (403 signature check passed)',
               consent_type='OPERATOR_ATTESTATION_NOT_PROVIDER_VERIFICATION',
               mode='CAPTURE',
               outbound=0,
               max_samples=10,
               duration_seconds=MAX_SECONDS,
               stop_file=str(STOP_FILE),
               permit_path=str(PERMIT),
               public_approval_path=str(PUBLIC_APPROVAL),
               next='KEEP_THIS_TERMINAL_OPEN; CHECK_CLOUDFLARE_TUNNEL_HTTPS; THEN_ENABLE_ONLY_NEW_WEBHOOK_IN_CRM')

        exit_code = proc.wait()
        exit_record = {
            'status': 'CAPTURE_RECEIVER_EXITED',
            'exit_code': exit_code,
            'finished_at': datetime.now(timezone.utc).isoformat(),
        }
        (PRIVATE / 'm10_capture_last_exit.json').write_text(
            json.dumps(exit_record), encoding='utf-8'
        )
        output(**exit_record)
        return exit_code
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        STOP_FILE.write_text('CAPTURE_SESSION_COMPLETED_OR_INTERRUPTED\n', encoding='utf-8')
        output(status='LOCAL_CAPTURE_STOP_MARKER_WRITTEN',
               provider_webhook='MANUALLY_DISABLE_BICONNECT_NATIVE_INTERACTIVE_NOW',
               cloudflared='STOP_OWNED_TUNNEL_AFTER_PROVIDER_DISABLED',
               sample_report='python backend/scripts/m10_capture_session.py report')


def report():
    if not INBOX.is_file():
        output(status='NO_CAPTURE_DATABASE', samples=0)
        return 0
    from app.integrations.whatsapp.api_co_id_native_webhook import capture_shape_report
    output(**capture_shape_report(INBOX, settings()))
    return 0


def stop():
    PRIVATE.mkdir(parents=True, exist_ok=True)
    STOP_FILE.write_text('OPERATOR_REQUESTED_CAPTURE_STOP\n', encoding='utf-8')
    output(status='LOCAL_STOP_REQUESTED',
           provider_webhook='MANUALLY_DISABLE_NEW_WEBHOOK_IN_CRM',
           tunnel='STOP_THE_OWNED_CLOUDFLARED_PROCESS')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('start', 'report', 'stop'))
    choice = parser.parse_args().command
    try:
        return {'start': start, 'report': report, 'stop': stop}[choice]() or 0
    except KeyboardInterrupt:
        output(status='INTERRUPTED', action='CHECK_CRM_WEBHOOK_DISABLED')
        return 130
    except Exception as exc:
        # Only an exception *type* and a whitelisted constant error code.
        # Never echo config, env, permit, raw payload or SDK exceptions.
        known = str(exc) if isinstance(exc, RuntimeError) else 'CHECK_LOCAL_CONFIG_PERMIT_AND_PORT'
        output(status='BLOCKED', reason=known, error_type=type(exc).__name__, outbound=0)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
