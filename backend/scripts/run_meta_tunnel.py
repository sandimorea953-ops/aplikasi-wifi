"""Official Meta WhatsApp Cloud API HTTPS Tunnel & Webhook Handshake Harness.

Provides automated local FastAPI server startup, Cloudflare HTTPS quick tunnel,
and public callback verification for Meta WhatsApp Cloud API webhook configuration.

Usage:
  python backend/scripts/run_meta_tunnel.py start [--port 8792] [--timeout 3600]
  python backend/scripts/run_meta_tunnel.py test [--port 8792]
  python backend/scripts/run_meta_tunnel.py status
  python backend/scripts/run_meta_tunnel.py stop
"""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
PRIVATE = ROOT / ".private"
STATUS_FILE = PRIVATE / "meta_public_webhook_status.json"
STOP_FILE = PRIVATE / "stop_meta_tunnel.request"
LOG_FILE = PRIVATE / "meta_tunnel.log"
UVICORN_LOG_FILE = PRIVATE / "uvicorn.log"

sys.path.insert(0, str(BACKEND))
from app.core.config import Settings

URL_RE = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com(?![a-z0-9.-])")


def mask_secret(value: str | None) -> str:
    if not value:
        return "[NOT_CONFIGURED]"
    h = hashlib.sha256(value.encode()).hexdigest()[:8]
    return f"[CONFIGURED len={len(value)} sha256={h}]"


def find_cloudflared() -> Path:
    candidates = [
        PRIVATE / "cloudflared.exe",
        Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
        Path(r"C:\Program Files\cloudflared\cloudflared.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    raise FileNotFoundError("cloudflared.exe not found in expected locations")


class ChildJob:
    """Attaches child process to a Windows JobObject to guarantee termination on parent exit."""

    def __init__(self, process):
        self.handle = None
        if os.name != "nt":
            return
        class Basic(ctypes.Structure):
            _fields_ = [
                ("process_time", ctypes.c_longlong),
                ("job_time", ctypes.c_longlong),
                ("flags", wintypes.DWORD),
                ("minimum", ctypes.c_size_t),
                ("maximum", ctypes.c_size_t),
                ("active", wintypes.DWORD),
                ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD),
                ("scheduling", wintypes.DWORD),
            ]
        class Counters(ctypes.Structure):
            _fields_ = [
                (n, ctypes.c_ulonglong)
                for n in ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")
            ]
        class Extended(ctypes.Structure):
            _fields_ = [
                ("basic", Basic),
                ("io", Counters),
                ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t),
                ("peak_job", ctypes.c_size_t),
            ]

        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        api.SetInformationJobObject.restype = wintypes.BOOL
        api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        api.AssignProcessToJobObject.restype = wintypes.BOOL
        api.CloseHandle.argtypes = [wintypes.HANDLE]

        self.api = api
        handle = api.CreateJobObjectW(None, None)
        if not handle:
            return
        info = Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if api.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            if api.AssignProcessToJobObject(handle, wintypes.HANDLE(int(process._handle))):
                self.handle = handle

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def check_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def probe_handshake(base_url: str, verify_token: str, challenge: str = "challenge_meta_test") -> tuple[bool, int, str]:
    url = f"{base_url.rstrip('/')}/bot/meta/webhook?hub.mode=subscribe&hub.challenge={challenge}&hub.verify_token={verify_token}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BiConnect-Handshake-Probe/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status == 200 and body == challenge, resp.status, body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return False, e.code, body
    except Exception as exc:
        return False, 0, str(exc)


def probe_signature_post(base_url: str, payload_bytes: bytes, signature: str | None = None) -> tuple[int, str]:
    url = f"{base_url.rstrip('/')}/bot/meta/webhook"
    headers = {"Content-Type": "application/json", "User-Agent": "BiConnect-Signature-Probe/1.0"}
    if signature:
        headers["X-Hub-Signature-256"] = signature
    req = urllib.request.Request(url, data=payload_bytes, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return e.code, body
    except Exception as exc:
        return 0, str(exc)


def sync_meta_subscription(callback_url: str, settings: Settings) -> bool:
    app_id = settings.meta_app_id
    app_secret = settings.meta_app_secret.get_secret_value() if settings.meta_app_secret else None
    verify_token = settings.meta_verify_token.get_secret_value() if settings.meta_verify_token else None
    if not (app_id and app_secret and verify_token):
        return False
    # 1. Update App-level subscription
    url = f"https://graph.facebook.com/v18.0/{app_id}/subscriptions"
    post_data = urllib.parse.urlencode({
        "object": "whatsapp_business_account",
        "callback_url": callback_url,
        "fields": "messages,message_template_status_update,account_update",
        "verify_token": verify_token,
        "access_token": f"{app_id}|{app_secret}",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=post_data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("success"):
                print(f"[INFO] Auto-synced Callback URL with Meta App Subscriptions (HTTP {resp.status})")
    except Exception as exc:
        print(f"[WARN] Failed to auto-sync Callback URL with Meta Graph API: {exc}")
        return False

    # 2. Ensure WABA is subscribed to App
    waba_id = getattr(settings, "meta_waba_id", None)
    access_token = settings.meta_access_token.get_secret_value() if settings.meta_access_token else None
    if waba_id and access_token:
        url_waba = f"https://graph.facebook.com/v18.0/{waba_id}/subscribed_apps"
        req_waba = urllib.request.Request(url_waba, data=b"", headers={"Authorization": f"Bearer {access_token}"}, method="POST")
        try:
            with urllib.request.urlopen(req_waba, timeout=10) as resp:
                data_waba = json.loads(resp.read().decode("utf-8"))
                if data_waba.get("success"):
                    print(f"[INFO] Confirmed WABA {waba_id} subscribed to App {app_id} (HTTP {resp.status})")
        except Exception as exc:
            print(f"[WARN] WABA auto-subscription check note: {exc}")
    return True


def run_session(keep_alive: bool = True, port: int = 8792, max_seconds: int = 3600) -> int:
    PRIVATE.mkdir(parents=True, exist_ok=True)
    if STOP_FILE.exists():
        try:
            STOP_FILE.unlink()
        except Exception:
            pass

    settings = Settings()
    verify_token = settings.meta_verify_token.get_secret_value() if settings.meta_verify_token else None
    app_secret = settings.meta_app_secret.get_secret_value() if settings.meta_app_secret else None

    if not verify_token:
        print("[ERROR] BICONNECT_META_VERIFY_TOKEN is missing in backend/.env")
        return 1
    if not app_secret:
        print("[ERROR] BICONNECT_META_APP_SECRET is missing in backend/.env")
        return 1

    print("=" * 72)
    print("BICONNECT — OFFICIAL META WHATSAPP CLOUD API WEBHOOK HARNESS")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 72)
    print(f"Verify Token Configured: {mask_secret(verify_token)}")
    print(f"App Secret Configured:   {mask_secret(app_secret)}")
    print(f"Target Port:             {port}")

    if not check_port_free(port):
        print(f"[WARN] Port {port} is already in use. Attempting probe...")
        ok, code, _ = probe_handshake(f"http://127.0.0.1:{port}", verify_token)
        if not ok:
            print(f"[ERROR] Port {port} occupied by non-BiConnect service.")
            return 1
        print(f"[INFO] Reusing existing BiConnect service on port {port}.")
        uvicorn_proc = None
        uvicorn_job = None
    else:
        # Start uvicorn
        uvicorn_cmd = [
            sys.executable, "-m", "uvicorn",
            "app.main:app",
            "--host", "127.0.0.1",
            "--port", str(port),
            "--log-level", "warning",
        ]
        print(f"Launching local FastAPI backend on port {port}...")
        uvicorn_log_file = UVICORN_LOG_FILE.open("a", encoding="utf-8")
        uvicorn_proc = subprocess.Popen(
            uvicorn_cmd,
            cwd=str(BACKEND),
            stdout=uvicorn_log_file,
            stderr=subprocess.STDOUT,
        )
        uvicorn_job = ChildJob(uvicorn_proc)

        # Wait for local server to respond
        local_ready = False
        for _ in range(60):
            time.sleep(0.4)
            if uvicorn_proc.poll() is not None:
                uvicorn_log_file.flush()
                print("[ERROR] Backend exited prematurely:")
                if UVICORN_LOG_FILE.exists():
                    print(UVICORN_LOG_FILE.read_text(encoding="utf-8")[-1000:])
                return 1
            ok, status, _ = probe_handshake(f"http://127.0.0.1:{port}", verify_token)
            if ok:
                local_ready = True
                break

        if not local_ready:
            print("[ERROR] Local FastAPI backend failed to respond to handshake.")
            if uvicorn_proc:
                uvicorn_proc.kill()
            return 1
        print("Backend Status: RUNNING (Verified local handshake HTTP 200)")

    # Start Cloudflare tunnel
    cloudflared_path = find_cloudflared()
    print(f"Found Cloudflared binary: {cloudflared_path}")

    tunnel_cmd = [
        str(cloudflared_path),
        "tunnel",
        "--url", f"http://127.0.0.1:{port}",
        "--no-autoupdate",
        "--metrics", "127.0.0.1:0",
    ]

    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT"}}
    tunnel_proc = subprocess.Popen(
        tunnel_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    tunnel_job = ChildJob(tunnel_proc)

    discovered_url = {"url": None}

    def read_tunnel_output():
        with LOG_FILE.open("a", encoding="utf-8") as log_f:
            for line in tunnel_proc.stdout:
                log_f.write(line)
                log_f.flush()
                match = URL_RE.search(line)
                if match and not discovered_url["url"]:
                    discovered_url["url"] = match.group(0)

    reader_thread = threading.Thread(target=read_tunnel_output, daemon=True)
    reader_thread.start()

    print("Waiting for Cloudflare tunnel URL...")
    for _ in range(50):
        time.sleep(0.5)
        if discovered_url["url"]:
            break
        if tunnel_proc.poll() is not None:
            print("[ERROR] Cloudflared exited unexpectedly.")
            return 1

    public_base = discovered_url["url"]
    if not public_base:
        print("[ERROR] Failed to discover public Cloudflare tunnel URL.")
        return 1

    public_webhook_url = f"{public_base}/bot/meta/webhook"
    print(f"Public HTTPS Tunnel Established: {public_base}")
    print(f"Public Webhook Endpoint URL:     {public_webhook_url}")

    # Automated Public Tests
    print("\n--- INITIATING PUBLIC VERIFICATION PROBES (FROM INTERNET) ---")
    time.sleep(2)  # Give Cloudflare edge DNS a moment to converge

    # Test 1: Public Handshake GET with valid token & challenge
    test_challenge = "meta_hub_challenge_verify_998877"
    pub_ok, pub_status, pub_body = False, 0, ""
    for attempt in range(5):
        pub_ok, pub_status, pub_body = probe_handshake(public_base, verify_token, test_challenge)
        if pub_ok:
            break
        time.sleep(1.5)

    print(f"1. Public GET Handshake: status={pub_status}, body_match={pub_ok}")

    # Test 2: Public Handshake GET with invalid token
    _, bad_status, _ = probe_handshake(public_base, "invalid_wrong_token_probe", test_challenge)
    token_rejected = (bad_status == 403)
    print(f"2. Public GET Invalid Token: status={bad_status} (Rejected 403: {token_rejected})")

    # Test 3: Public POST without signature
    dummy_payload = json.dumps({"object": "whatsapp_business_account"}).encode("utf-8")
    status_no_sig, _ = probe_signature_post(public_base, dummy_payload, None)
    no_sig_rejected = (status_no_sig == 403)
    print(f"3. Public POST Missing Signature: status={status_no_sig} (Rejected 403: {no_sig_rejected})")

    # Test 4: Public POST with bad signature
    status_bad_sig, _ = probe_signature_post(public_base, dummy_payload, "sha256=0000000000000000000000000000000000000000000000000000000000000000")
    bad_sig_rejected = (status_bad_sig == 403)
    print(f"4. Public POST Bad Signature: status={status_bad_sig} (Rejected 403: {bad_sig_rejected})")

    # Test 5: Public POST with valid signature
    valid_sig = "sha256=" + hmac.new(app_secret.encode(), dummy_payload, hashlib.sha256).hexdigest()
    status_valid_sig, post_resp_body = probe_signature_post(public_base, dummy_payload, valid_sig)
    valid_sig_accepted = (status_valid_sig == 200)
    print(f"5. Public POST Valid Signature: status={status_valid_sig} (Accepted 200: {valid_sig_accepted})")

    all_passed = pub_ok and token_rejected and no_sig_rejected and bad_sig_rejected and valid_sig_accepted
    if all_passed:
        sync_meta_subscription(public_webhook_url, settings)

    status_data = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "backend_status": "RUNNING",
        "public_https_status": "REACHABLE" if pub_ok else "FAILED",
        "public_base_url": public_base,
        "public_callback_url": public_webhook_url,
        "handshake_status": "PASS" if pub_ok else "FAIL",
        "invalid_token_rejected_403": token_rejected,
        "missing_signature_rejected_403": no_sig_rejected,
        "invalid_signature_rejected_403": bad_sig_rejected,
        "valid_signature_accepted_200": valid_sig_accepted,
        "verify_token_storage": "backend/.env & .private/meta-webhook.env",
        "verify_token_masked": mask_secret(verify_token),
        "app_secret_masked": mask_secret(app_secret),
        "uvicorn_pid": uvicorn_proc.pid if uvicorn_proc else None,
        "cloudflared_pid": tunnel_proc.pid,
        "ready_for_meta_console": all_passed,
    }

    STATUS_FILE.write_text(json.dumps(status_data, indent=2), encoding="utf-8")

    print("\n" + "=" * 72)
    print("RESULT SUMMARY FOR META DEVELOPER CONSOLE:")
    print("=" * 72)
    print(f"• Status backend:                 {status_data['backend_status']}")
    print(f"• Status public HTTPS callback:   {status_data['public_https_status']}")
    print(f"• URL Callback HTTPS lengkap:     {status_data['public_callback_url']}")
    print(f"• Status handshake webhook:       {status_data['handshake_status']}")
    print(f"• Lokasi konfigurasi privat:      {status_data['verify_token_storage']}")
    print(f"• Verify Token (Masked):          {status_data['verify_token_masked']}")
    print(f"• Kesiapan Verifikasi Meta:       {'READY' if all_passed else 'NOT_READY'}")
    print("=" * 72)

    if not keep_alive:
        print("Test mode completed. Cleaning up processes...")
        if tunnel_proc.poll() is None:
            tunnel_proc.terminate()
        if uvicorn_proc and uvicorn_proc.poll() is None:
            uvicorn_proc.terminate()
        return 0 if all_passed else 1

    # Keep running
    print(f"\n[INFO] Harness is ACTIVE. Tunnel will remain alive for Meta Console verification.")
    print(f"[INFO] To stop, create '{STOP_FILE}' or press Ctrl+C.")

    start_time = time.time()
    try:
        while time.time() - start_time < max_seconds:
            if STOP_FILE.exists():
                print("\nStop file detected. Shutting down gracefully...")
                break
            if tunnel_proc.poll() is not None:
                print("\n[ERROR] Tunnel died unexpectedly.")
                break
            if uvicorn_proc and uvicorn_proc.poll() is not None:
                print("\n[ERROR] Backend died unexpectedly.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutdown requested by user.")
    finally:
        print("Cleaning up processes...")
        if tunnel_proc.poll() is None:
            tunnel_proc.terminate()
            try:
                tunnel_proc.wait(5)
            except Exception:
                tunnel_proc.kill()
        if uvicorn_proc and uvicorn_proc.poll() is None:
            uvicorn_proc.terminate()
            try:
                uvicorn_proc.wait(5)
            except Exception:
                uvicorn_proc.kill()
        try:
            if 'uvicorn_log_file' in locals() and uvicorn_log_file and not uvicorn_log_file.closed:
                uvicorn_log_file.close()
        except Exception:
            pass
        if STOP_FILE.exists():
            try:
                STOP_FILE.unlink()
            except Exception:
                pass
        status_data["backend_status"] = "STOPPED"
        status_data["public_https_status"] = "STOPPED"
        STATUS_FILE.write_text(json.dumps(status_data, indent=2), encoding="utf-8")
        print("Harness stopped cleanly.")

    return 0


def cmd_stop() -> int:
    STOP_FILE.write_text("STOP", encoding="utf-8")
    print(f"Created stop request: {STOP_FILE}")
    time.sleep(2)
    return 0


def cmd_status() -> int:
    if not STATUS_FILE.exists():
        print("No active webhook session status found.")
        return 1
    data = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    print(json.dumps(data, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser(description="BiConnect Meta Webhook Tunnel Harness")
    subparsers = parser.add_subparsers(dest="subcommand")

    start_p = subparsers.add_parser("start", help="Start tunnel and keep alive")
    start_p.add_argument("--port", type=int, default=8792)
    start_p.add_argument("--timeout", type=int, default=3600)

    test_p = subparsers.add_parser("test", help="Test tunnel and exit")
    test_p.add_argument("--port", type=int, default=8792)

    subparsers.add_parser("status", help="Check status")
    subparsers.add_parser("stop", help="Stop running tunnel")

    args = parser.parse_args()

    if args.subcommand == "test":
        sys.exit(run_session(keep_alive=False, port=args.port))
    elif args.subcommand == "stop":
        sys.exit(cmd_stop())
    elif args.subcommand == "status":
        sys.exit(cmd_status())
    else:  # default to start
        port = getattr(args, "port", 8792)
        timeout = getattr(args, "timeout", 3600)
        sys.exit(run_session(keep_alive=True, port=port, max_seconds=timeout))


if __name__ == "__main__":
    main()

