"""Dedicated Webhook Receiver and Cloudflare Tunnel Launcher for DOKU Sandbox.

Runs:
1. Local FastAPI backend (uvicorn) on 127.0.0.1:8792 with isolated database.
2. Cloudflare HTTPS quick tunnel via .private/cloudflared.exe.
3. Captures and publishes the active trycloudflare.com URL.
4. Logs all incoming DOKU webhooks and transactions.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

BACKEND = Path(__file__).resolve().parents[1]
WORKSPACE = BACKEND.parent
PRIVATE = WORKSPACE / ".private"
STATUS_FILE = PRIVATE / "doku_active_tunnel.json"
STOP_FILE = PRIVATE / "doku_webhook_server.stop"
UVICORN_LOG = PRIVATE / "doku_uvicorn.log"
TUNNEL_LOG = PRIVATE / "doku_tunnel.log"

URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def check_port_free(port: int = 8792) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def find_cloudflared() -> Path:
    candidates = [
        PRIVATE / "cloudflared.exe",
        Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
        Path(r"C:\Program Files\cloudflared\cloudflared.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    raise FileNotFoundError("cloudflared.exe not found")


def main():
    parser = argparse.ArgumentParser(description="DOKU Webhook Receiver & Tunnel Launcher")
    parser.add_argument("--port", type=int, default=8792)
    parser.add_argument("--run-seconds", type=int, default=86400)
    args = parser.parse_args()

    PRIVATE.mkdir(parents=True, exist_ok=True)
    if STOP_FILE.exists():
        try:
            STOP_FILE.unlink()
        except Exception:
            pass

    port = args.port
    uvicorn_proc = None

    # Environment for isolated execution
    proc_env = dict(os.environ)
    proc_env["BICONNECT_VAULT_DB_PATH"] = str(PRIVATE / "sandbox_test_vault.sqlite")

    if check_port_free(port):
        print(f"Starting local Uvicorn on 127.0.0.1:{port}...")
        uvicorn_log_fp = open(UVICORN_LOG, "a", encoding="utf-8")
        uvicorn_cmd = [
            sys.executable, "-m", "uvicorn",
            "app.main:app",
            "--host", "127.0.0.1",
            "--port", str(port),
            "--log-level", "info",
        ]
        uvicorn_proc = subprocess.Popen(
            uvicorn_cmd,
            cwd=str(BACKEND),
            stdout=uvicorn_log_fp,
            stderr=subprocess.STDOUT,
            env=proc_env,
        )
        # Wait for port to become active
        for _ in range(30):
            time.sleep(0.5)
            if not check_port_free(port):
                print(f"Uvicorn is listening on port {port}.")
                break
        else:
            print("[ERROR] Uvicorn failed to start listening.")
            if uvicorn_proc:
                uvicorn_proc.kill()
            return 1
    else:
        print(f"Port {port} is already listening. Reusing existing listener.")

    # Start Cloudflare Tunnel
    cloudflared = find_cloudflared()
    print(f"Launching Cloudflare Tunnel with {cloudflared.name}...")
    tunnel_cmd = [
        str(cloudflared),
        "tunnel",
        "--url", f"http://127.0.0.1:{port}",
        "--no-autoupdate",
        "--metrics", "127.0.0.1:0",
    ]

    clean_env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT"}}
    tunnel_proc = subprocess.Popen(
        tunnel_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=clean_env,
    )

    public_url = None
    started_at = time.time()
    tunnel_log_fp = open(TUNNEL_LOG, "a", encoding="utf-8")

    # Read output until trycloudflare.com URL is discovered
    print("Discovering active Cloudflare HTTPS Tunnel URL...")
    while time.time() - started_at < 45:
        line = tunnel_proc.stdout.readline()
        if not line:
            if tunnel_proc.poll() is not None:
                break
            time.sleep(0.1)
            continue
        tunnel_log_fp.write(line)
        tunnel_log_fp.flush()
        m = URL_RE.search(line)
        if m:
            public_url = m.group(0)
            break

    if not public_url:
        print("[ERROR] Could not extract active Cloudflare Tunnel URL.")
        if tunnel_proc:
            tunnel_proc.kill()
        if uvicorn_proc:
            uvicorn_proc.kill()
        return 1

    import threading
    def _drain_tunnel():
        try:
            for l in iter(tunnel_proc.stdout.readline, ''):
                tunnel_log_fp.write(l)
                tunnel_log_fp.flush()
        except Exception:
            pass
    threading.Thread(target=_drain_tunnel, daemon=True).start()

    notification_url = f"{public_url}/api/v1/payments/doku/notify"
    alt_notification_url = f"{public_url}/checkout/notifications"

    status_data = {
        "status": "RUNNING",
        "public_base_url": public_url,
        "notification_url": notification_url,
        "alt_notification_url": alt_notification_url,
        "port": port,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "expires_in_seconds": args.run_seconds,
    }
    STATUS_FILE.write_text(json.dumps(status_data, indent=2), encoding="utf-8")

    print("=" * 80)
    print("   DOKU SANDBOX WEBHOOK RECEIVER & CLOUDFLARE HTTPS TUNNEL ACTIVE")
    print("=" * 80)
    print(f"Public HTTPS Base URL     : {public_url}")
    print(f"PRIMARY NOTIFICATION URL  : {notification_url}")
    print(f"ALTERNATE NOTIFICATION URL: {alt_notification_url}")
    print(f"Local Proxy Target        : http://127.0.0.1:{port}")
    print()
    print("PETUNJUK REGISTRASI DASHBOARD DOKU SANDBOX:")
    print("1. Buka DOKU Sandbox Merchant Dashboard (https://sandbox.doku.com).")
    print("2. Pilih menu: Integration -> Notification URL.")
    print("3. Masukkan Notification URL:")
    print(f"   {notification_url}")
    print("4. Klik Simpan / Save.")
    print("=" * 80)
    print(f"Server is actively waiting for DOKU webhooks (will run for {args.run_seconds}s or until {STOP_FILE.name} appears)...")
    sys.stdout.flush()

    # Keep server running until timeout or STOP_FILE
    try:
        deadline = time.time() + args.run_seconds
        while time.time() < deadline:
            if STOP_FILE.exists():
                print("Stop file detected. Shutting down gracefully...")
                break
            if tunnel_proc.poll() is not None:
                print("[WARN] Cloudflare tunnel exited unexpectedly.")
                break
            time.sleep(1.0)
    finally:
        print("Cleaning up processes...")
        if tunnel_proc and tunnel_proc.poll() is None:
            tunnel_proc.kill()
        if uvicorn_proc and uvicorn_proc.poll() is None:
            uvicorn_proc.kill()
        status_data["status"] = "STOPPED"
        status_data["stopped_at"] = datetime.now(timezone.utc).isoformat()
        STATUS_FILE.write_text(json.dumps(status_data, indent=2), encoding="utf-8")
        print("Shutdown complete.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
