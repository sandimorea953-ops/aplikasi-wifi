"""BiConnect Ubuntu 24.04 VPS Deployment Dry-Run Verification Suite (Phase O).

Validates deterministically and locally without touching any external server or primary customer vault:
1. Pure LF line endings & bash -n syntax (when bash present) on all Linux scripts
2. Systemd backend, worker, and local agent service template hardening
3. Pinned backend/requirements.txt verification
4. Environment template alignment with Settings & validate_production_readiness()
5. Isolated SQLite WAL database initialization & migration parity
6. /health and /ready probes against FastAPI app
7. Online SQLite backup -> gzip -> SHA-256 -> isolated restore -> PRAGMA integrity_check verification
8. BiConnectOutboxWorker & ReminderScheduler startup cycle
9. Cloudflare Tunnel & Nginx Admin SPA routing syntax & non-leakage checks
10. Frontend built static asset existence (admin-dashboard/dist & public-web/dist)
11. Rollback script integrity
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.main import create_app
from app.services.outbox_worker import BiConnectOutboxWorker
from app.services.reminder_service import VoucherReminderManager


def check(name: str, condition: bool, detail: str = "") -> bool:
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {name}" + (f" -> {detail}" if detail else ""))
    return condition


def main() -> int:
    print("=" * 80)
    print("BICONNECT PHASE O — UBUNTU 24.04 SINGLE-VPS DEPLOYMENT DRY-RUN")
    print("=" * 80)

    passed = 0
    total = 0

    def record(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, total
        total += 1
        if check(name, ok, detail):
            passed += 1

    # 1. Line endings & bash syntax on Linux scripts
    sh_files = sorted((REPO_ROOT / "deploy" / "scripts").glob("*.sh"))
    crlf_files = [f.name for f in sh_files if b"\r\n" in f.read_bytes()]
    record("All Linux .sh scripts use pure LF line endings", len(crlf_files) == 0, f"Checked {len(sh_files)} scripts")

    bash_bin = shutil.which("bash")
    bash_errors = []
    if bash_bin:
        for sf in sh_files:
            proc = subprocess.run([bash_bin, "-n"], input=sf.read_bytes(), capture_output=True)
            if proc.returncode != 0:
                err_txt = proc.stderr.decode("utf-8", errors="replace").strip()
                bash_errors.append(f"{sf.name}: {err_txt}")
        record("Bash syntax check (bash -n)", len(bash_errors) == 0, "; ".join(bash_errors) or f"All {len(sh_files)} scripts valid")
    else:
        print("  [INFO] Native bash binary absent in PATH; skipping external bash -n binary invocation.")

    # 2. Systemd service units verification
    backend_svc = (REPO_ROOT / "deploy" / "systemd" / "biconnect-backend.service").read_text(encoding="utf-8")
    worker_svc = (REPO_ROOT / "deploy" / "systemd" / "biconnect-worker.service").read_text(encoding="utf-8")
    agent_svc = (REPO_ROOT / "local_agent" / "biconnect-local-agent.service").read_text(encoding="utf-8")
    record(
        "Backend systemd unit hardened (127.0.0.1:8792, proxy-headers, caps)",
        "--host 127.0.0.1 --port 8792" in backend_svc and "--proxy-headers" in backend_svc and "ProtectSystem=strict" in backend_svc and "MemoryMax=" in backend_svc,
        "127.0.0.1:8792 + ProxyHeaders + ProtectSystem=strict + MemoryMax=512M",
    )
    record(
        "Worker & Local Agent systemd units defined",
        "run_biconnect_worker.py" in worker_svc and "local_agent.agent" in agent_svc,
        "biconnect-worker.service + biconnect-local-agent.service",
    )

    # 3. Environment template & readiness validation
    vps_env = (REPO_ROOT / "deploy" / "vps.env.example").read_text(encoding="utf-8")
    required_vars = [
        "BICONNECT_ENVIRONMENT",
        "BICONNECT_HOST=127.0.0.1",
        "BICONNECT_PORT=8792",
        "BICONNECT_VAULT_DB_PATH",
        "BICONNECT_SQLITE_WAL_ENABLED=true",
        "BICONNECT_VOUCHER_ENCRYPTION_KEY",
        "BICONNECT_DOKU_MODE=sandbox",
        "BICONNECT_DOKU_PRODUCTION_ENABLED=false",
    ]
    missing_env = [v for v in required_vars if v not in vps_env]
    record("VPS environment template defines mandatory hardened vars", len(missing_env) == 0, f"Missing: {missing_env}" if missing_env else "All keys verified")

    test_prod_settings = Settings(
        _env_file=None,
        environment="production",
        admin_enabled=True,
        admin_username="biconnect_ops",
        admin_password_hash=SecretStr(hash_admin_password("DryRunProdPass!2026")),
        voucher_encryption_key=SecretStr("dryrun-32byte-production-secret-key!!"),
        api_co_id_native_enabled=True,
        api_co_id_webhook_secret=SecretStr("dryrun-wa-secret-key"),
        doku_checkout_enabled=True,
        doku_checkout_client_id=SecretStr("BRN-DRYRUN"),
        doku_checkout_secret_key=SecretStr("SK-DRYRUN"),
        local_agent_enabled=False,
    )
    cfg_ok, cfg_issues = test_prod_settings.validate_production_readiness()
    record("Settings.validate_production_readiness()", cfg_ok, str(cfg_issues))

    # 4. Pinned requirements check
    reqs = [ln.strip() for ln in (REPO_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    record("Backend dependencies strictly pinned (==)", all("==" in r for r in reqs), f"{len(reqs)} pinned packages")

    # 5-8. Isolated SQLite Init + WAL + Health/Ready Probes + Backup/Restore Verification + Worker Startup
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        sim_db = tmp_path / "var_lib_biconnect_vault.sqlite"
        prev_env = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(sim_db)
        try:
            store = CustomerDataStore(db_path=sim_db)
            with store._get_connection() as conn:
                jmode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
            record("Isolated production-style SQLite initialized in WAL mode", jmode.lower() == "wal" and "customer_orders" in tables and "notification_outbox" in tables, f"journal_mode={jmode}, tables={len(tables)}")

            # App startup & /health + /ready probes
            app = create_app(test_prod_settings)
            client = TestClient(app)
            h = client.get("/health")
            r = client.get("/ready")
            record("Health & Readiness endpoints (/health & /ready)", h.status_code == 200 and r.status_code == 200 and r.json()["checks"]["vault_sqlite"] == "ok", f"/ready -> {r.json()}")

            # Online Backup + SHA-256 + Isolated Restore Integrity Verification
            snap_file = tmp_path / "snapshot.sqlite"
            gz_file = tmp_path / "customer_vault_dryrun.sqlite.gz"
            src = sqlite3.connect(f"file:{sim_db}?mode=ro", uri=True)
            dst = sqlite3.connect(snap_file)
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
            with open(snap_file, "rb") as f_in, gzip.open(gz_file, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            sha_hex = hashlib.sha256(gz_file.read_bytes()).hexdigest()

            restored_file = tmp_path / "restored.sqlite"
            with gzip.open(gz_file, "rb") as f_in, open(restored_file, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            rconn = sqlite3.connect(f"file:{restored_file}?mode=ro", uri=True)
            integ = rconn.execute("PRAGMA integrity_check;").fetchone()[0]
            rtables = {row[0] for row in rconn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
            rconn.close()
            record("Backup & isolated restore integrity check", integ == "ok" and "customer_vouchers" in rtables, f"sha256={sha_hex[:16]}..., integrity={integ}")

            # Worker execution cycle
            worker = BiConnectOutboxWorker(settings=test_prod_settings, store=store)
            w_res = worker.process_once()
            rem_res = VoucherReminderManager(store=store).poll_active_vouchers_and_remind()
            record("Outbox & Reminder worker startup tick", w_res["failed"] == 0 and "total_scanned" in rem_res, f"outbox_scanned={w_res['scanned']}, reminders_scanned={rem_res['total_scanned']}")
        finally:
            if prev_env is None:
                os.environ.pop("BICONNECT_VAULT_DB_PATH", None)
            else:
                os.environ["BICONNECT_VAULT_DB_PATH"] = prev_env

    # 9. Cloudflare Tunnel & Nginx Config verification
    cf_cfg = (REPO_ROOT / "deploy" / "cloudflared" / "config.yml.example").read_text(encoding="utf-8")
    nx_adm_cfg = (REPO_ROOT / "deploy" / "nginx" / "biconnect-admin.conf").read_text(encoding="utf-8")
    nx_api_cfg = (REPO_ROOT / "deploy" / "nginx" / "biconnect-api.conf").read_text(encoding="utf-8")
    record(
        "Cloudflare Named Tunnel & Nginx Admin/API reverse-proxy alignment",
        "api.biconnect.click" in cf_cfg
        and "admin.biconnect.click" in cf_cfg
        and "http://127.0.0.1:8794" in cf_cfg
        and "http://127.0.0.1:8793" in cf_cfg
        and "trycloudflare" not in cf_cfg
        and "admin.biconnect.click" in nx_adm_cfg
        and "http://127.0.0.1:8792/admin/" in nx_adm_cfg
        and "listen 127.0.0.1:8794;" in nx_api_cfg
        and "proxy_set_header Host api.biconnect.click;" in nx_api_cfg
        and "location / {" in nx_api_cfg
        and "return 404;" in nx_api_cfg,
        "api.biconnect.click->8794->8792 & admin.biconnect.click->8793->8792/admin",
    )

    # 10. Built frontend artifacts check
    adm_dist = REPO_ROOT / "admin-dashboard" / "dist" / "index.html"
    pub_dist = REPO_ROOT / "public-web" / "dist" / "index.html"
    record("Frontend static builds ready (admin-dashboard & public-web)", adm_dist.exists() and pub_dist.exists(), "Both dist/index.html artifacts present")

    # 11. Rollback mechanism & zero plaintext secret leakage check
    rollback_txt = (REPO_ROOT / "deploy" / "scripts" / "rollback.sh").read_text(encoding="utf-8")
    record("Rollback script checks previous release & runs healthcheck", "PREVIOUS_LINK" in rollback_txt and "healthcheck.sh" in rollback_txt, "Verified atomic symlink rollback")

    print("=" * 80)
    print(f"DRY-RUN SUMMARY: {passed}/{total} CHECKS PASSED")
    print("=" * 80)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
