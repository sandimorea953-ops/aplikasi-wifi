#!/usr/bin/env python3
"""BiConnect WhatsApp Commerce Simulator - Single-Command Staging Stack Runner.

Orchestrates the isolated local staging environment:
1. Validates and loads `.private/staging.env`.
2. Ensures the isolated staging SQLite vault (`.private/staging_vault.sqlite`) is initialized.
3. Enforces strict safety gates (MOCK WhatsApp, MOCK Ruijie, STOP_SALE active, live writes disabled).
4. Runs the FastAPI application on http://127.0.0.1:8795.
5. Runs the Node.js preview proxy server on http://127.0.0.1:4175.
6. Handles graceful shutdown on SIGINT / Ctrl+C.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import secrets
import signal
import string
import subprocess
import sys
import threading
import time

# Ensure repository root and backend are in sys.path
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

from dotenv import load_dotenv


def configure_environment(repo_root: Path) -> dict[str, str]:
    """Loads staging configuration and injects mandatory safety overrides."""
    staging_env = repo_root / ".private" / "staging.env"
    if staging_env.is_file():
        load_dotenv(str(staging_env), override=True)

    staging_db = repo_root / ".private" / "staging_vault.sqlite"
    staging_db.parent.mkdir(parents=True, exist_ok=True)

    mandatory_overrides = {
        "BICONNECT_ENVIRONMENT": "development",
        "BICONNECT_ADMIN_ENABLED": "true",
        "BICONNECT_ADMIN_SIMULATOR_ENABLED": "true",
        "BICONNECT_ADMIN_BACKEND": "http://127.0.0.1:8795",
        "BICONNECT_ADMIN_USERNAME": os.getenv("BICONNECT_ADMIN_USERNAME", "administrator"),
        "BICONNECT_VAULT_DB_PATH": str(staging_db),
        "BICONNECT_SIMULATOR_DB_PATH": str(staging_db),
        "BICONNECT_STOP_SALE_ENABLED": "true",
        "BICONNECT_AUTO_REPLENISHMENT_ENABLED": "false",
        "BICONNECT_LIVE_WRITES_DISABLED": "true",
        "BICONNECT_API_CO_ID_MODE": "MOCK",
        "BICONNECT_RUIJIE_MODE": "mock",
        "BICONNECT_RUIJIE_PRODUCTION_ENABLED": "false",
        "BICONNECT_DOKU_MODE": "sandbox",
        "BICONNECT_DOKU_PRODUCTION_ENABLED": "false",
    }

    # Load or dynamically generate strong staging admin credentials outside Git
    cred_file = repo_root / ".private" / "staging_admin_credentials.json"
    if cred_file.is_file():
        try:
            with open(cred_file, "r", encoding="utf-8") as f:
                creds = json.load(f)
            if creds.get("password_hash"):
                mandatory_overrides["BICONNECT_ADMIN_PASSWORD_HASH"] = creds["password_hash"]
            if creds.get("username"):
                mandatory_overrides["BICONNECT_ADMIN_USERNAME"] = creds["username"]
        except Exception as e:
            print(f"[WARN] Failed to load {cred_file}: {e}")

    if "BICONNECT_ADMIN_PASSWORD_HASH" not in mandatory_overrides and "BICONNECT_ADMIN_PASSWORD_HASH" not in os.environ:
        from app.core.admin_auth import hash_admin_password
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
        generated_pw = "".join([
            secrets.choice(string.ascii_lowercase),
            secrets.choice(string.ascii_uppercase),
            secrets.choice(string.digits),
            secrets.choice("!@#$%^&*()-_=+"),
            *(secrets.choice(alphabet) for _ in range(20))
        ])
        new_hash = hash_admin_password(generated_pw)
        mandatory_overrides["BICONNECT_ADMIN_PASSWORD_HASH"] = new_hash
        cred_file.parent.mkdir(parents=True, exist_ok=True)
        with open(cred_file, "w", encoding="utf-8") as f:
            json.dump({
                "username": mandatory_overrides["BICONNECT_ADMIN_USERNAME"],
                "password": generated_pw,
                "password_hash": new_hash,
                "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "note": "BiConnect isolated staging admin credentials. Keep strictly confidential and do not commit to version control."
            }, f, indent=2)

    for k, v in mandatory_overrides.items():
        os.environ[k] = v

    return mandatory_overrides


def ensure_staging_database(repo_root: Path):
    """Ensures customer data store and inventory tables are initialized in staging vault."""
    from app.domain.customer_store import CustomerDataStore
    staging_db = Path(os.environ["BICONNECT_SIMULATOR_DB_PATH"])
    store = CustomerDataStore(staging_db)
    summary = store.get_inventory_summary()
    return summary


def run_stack(backend_port: int = 8795, frontend_port: int = 4175, open_browser: bool = False, backend_only: bool = False):
    repo_root = _REPO_ROOT
    configure_environment(repo_root)
    ensure_staging_database(repo_root)

    print("=" * 72)
    print(" BICONNECT WHATSAPP COMMERCE SIMULATOR — LOCAL STAGING STACK")
    print("=" * 72)
    print(f" * Backend API Origin:    http://127.0.0.1:{backend_port}")
    if not backend_only:
        print(f" * Local Dashboard URL:   http://127.0.0.1:{frontend_port}")
    print(f" * Isolated Database:     {os.environ['BICONNECT_SIMULATOR_DB_PATH']}")
    print(f" * Admin Username:        {os.environ.get('BICONNECT_ADMIN_USERNAME', 'administrator')}")
    print(" * Admin Credentials:     Loaded securely from .private/staging_admin_credentials.json")
    print(" * Operational Mode:      STOP_SALE=ACTIVE | LIVE_WRITES=DISABLED (MOCK ONLY)")
    print("=" * 72)

    frontend_proc = None
    if not backend_only:
        # 1. Start Node preview server in subprocess
        dashboard_dir = repo_root / "admin-dashboard"
        preview_script = dashboard_dir / "scripts" / "preview.mjs"

        node_env = os.environ.copy()
        node_env["PORT"] = str(frontend_port)
        node_env["BICONNECT_ADMIN_BACKEND"] = f"http://127.0.0.1:{backend_port}"

        frontend_proc = subprocess.Popen(
            ["node", str(preview_script)],
            cwd=str(dashboard_dir),
            env=node_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        def stream_logs(pipe, prefix):
            for line in pipe:
                line = line.strip()
                if line:
                    print(f"[{prefix}] {line}")

        threading.Thread(target=stream_logs, args=(frontend_proc.stdout, "Preview"), daemon=True).start()
        threading.Thread(target=stream_logs, args=(frontend_proc.stderr, "Preview ERR"), daemon=True).start()

        time.sleep(1.0)
        if frontend_proc.poll() is not None:
            print("[ERROR] Frontend preview server failed to start!")
            return 1

    # 2. Run Uvicorn server in main thread
    import uvicorn
    from app.main import create_app

    app = create_app()

    config = uvicorn.Config(
        app=app,
        host="127.0.0.1",
        port=backend_port,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(config)

    def handle_sigint(sig, frame):
        print("\n[Shutdown] Shutting down BiConnect simulator stack...")
        if frontend_proc.poll() is None:
            frontend_proc.terminate()
            try:
                frontend_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                frontend_proc.kill()
        server.should_exit = True

    signal.signal(signal.SIGINT, handle_sigint)
    signal.signal(signal.SIGTERM, handle_sigint)

    try:
        server.run()
    finally:
        if frontend_proc.poll() is None:
            frontend_proc.terminate()
            try:
                frontend_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                frontend_proc.kill()
        print("[Shutdown] BiConnect simulator stack cleanly stopped.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run BiConnect WhatsApp Simulator Staging Stack")
    parser.add_argument("--backend-port", type=int, default=8795, help="Port for FastAPI backend (default: 8795)")
    parser.add_argument("--frontend-port", type=int, default=4175, help="Port for Admin Dashboard (default: 4175)")
    parser.add_argument("--open-browser", action="store_true", help="Automatically open browser on startup")
    parser.add_argument("--backend-only", action="store_true", help="Run only the FastAPI backend (skip frontend)")
    args = parser.parse_args()

    run_stack(
        backend_port=args.backend_port,
        frontend_port=args.frontend_port,
        open_browser=args.open_browser,
        backend_only=args.backend_only,
    )
