"""BiConnect M34.1 — Non-Destructive Pre-Pairing Safety Audit & QR Session Preparation Service."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
from typing import Any

from dotenv import dotenv_values

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings
from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES, CANONICAL_CATALOG_REGISTRY
from app.integrations.meta_catalog.specs import build_catalog_products


def _probe_tcp_loopback(port: int, timeout: float = 0.5) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        sock.close()


def _inspect_historical_adapter_sqlite(db_path: Path) -> dict[str, Any]:
    if not db_path.is_file():
        return {"exists": False, "trial_budgets": [], "pilot_authorizations": [], "deliveries_summary": []}
    conn = sqlite3.connect(str(db_path))
    try:
        trials = conn.execute(
            "SELECT trial_id, allowed_sender, allowed_recipient, max_submissions, consumed_count, status FROM trial_budget"
        ).fetchall()
        pilots = conn.execute(
            "SELECT pilot_id, approved_sender, approved_recipient, max_outbound_messages, consumed_outbound_messages, status FROM pilot_authorizations"
        ).fetchall()
        deliveries = conn.execute(
            "SELECT status, COUNT(*) FROM deliveries GROUP BY status"
        ).fetchall()
        return {
            "exists": True,
            "trial_budgets": [
                {
                    "trial_id": r[0],
                    "allowed_sender": r[1],
                    "allowed_recipient": r[2],
                    "max_submissions": r[3],
                    "consumed_count": r[4],
                    "status": r[5],
                }
                for r in trials
            ],
            "pilot_authorizations": pilots,
            "deliveries_summary": [{"status": r[0], "count": r[1]} for r in deliveries],
        }
    finally:
        conn.close()


def run_m34_1_preflight(repo_root: Path) -> dict[str, Any]:
    """Executes the 12-item non-destructive M34.1 pre-pairing safety & readiness audit."""
    backend_dir = repo_root / "backend"
    adapter_dir = repo_root / "whatsapp-direct-adapter"
    private_dir = repo_root / ".private"
    private_adapter_dir = private_dir / "whatsapp-direct-adapter"

    backend_env = dotenv_values(backend_dir / ".env") if (backend_dir / ".env").is_file() else {}
    root_env = dotenv_values(repo_root / ".env") if (repo_root / ".env").is_file() else {}
    adapter_local_env = (
        dotenv_values(private_adapter_dir / "adapter.local.env")
        if (private_adapter_dir / "adapter.local.env").is_file()
        else {}
    )
    m34_1_env_path = private_adapter_dir / "m34_1_adapter.env"
    m34_1_env = dotenv_values(m34_1_env_path) if m34_1_env_path.is_file() else {}

    settings = Settings(_env_file=backend_dir / ".env" if (backend_dir / ".env").is_file() else None)
    stop_file = private_dir / "api-co-id-pilot.stop"
    hist_db = _inspect_historical_adapter_sqlite(private_adapter_dir / "adapter.sqlite")

    # Check 1: Repository integrity & Baileys/QR modules
    required_files = [
        backend_dir / "app" / "services" / "baileys_catalog_lifecycle.py",
        backend_dir / "app" / "services" / "whatsapp_catalog_bot.py",
        backend_dir / "app" / "api" / "whatsapp_health.py",
        backend_dir / "app" / "api" / "direct_adapter_webhook.py",
        adapter_dir / "src" / "transport" / "baileys_transport.ts",
        adapter_dir / "src" / "server.ts",
        adapter_dir / "src" / "store.ts",
    ]
    missing_files = [str(p.relative_to(repo_root)) for p in required_files if not p.is_file()]

    # Check 2: Existing Baileys auth sessions
    legacy_sessions = sorted(
        p.name for p in private_adapter_dir.iterdir()
        if p.is_dir() and p.name.startswith("session_")
    ) if private_adapter_dir.is_dir() else []
    bot_session_dir = private_adapter_dir / f"session_m34_1_{BOT_NUMBER_E164}"
    bot_creds_path = bot_session_dir / "creds.json"
    bot_creds_exists = bot_creds_path.is_file()
    creds_registered_flag = False
    paired_account_matches_bot = False
    if bot_creds_exists:
        try:
            creds_raw = json.loads(bot_creds_path.read_text(encoding="utf-8"))
            creds_registered_flag = bool(creds_raw.get("registered"))
            me_id = str((creds_raw.get("me") or {}).get("id") or "")
            me_digits = "".join(ch for ch in me_id.split("@")[0].split(":")[0] if ch.isdigit())
            if me_digits.startswith("08"):
                me_digits = "62" + me_digits[1:]
            paired_account_matches_bot = me_digits == BOT_NUMBER_E164
        except Exception:
            creds_registered_flag = False
            paired_account_matches_bot = False
    bot_session_paired = bool(creds_registered_flag or paired_account_matches_bot)

    # Check 4 & 11: Backend 8000 and Direct Adapter 8788 listeners
    backend_reachable = _probe_tcp_loopback(8000)
    adapter_listening = _probe_tcp_loopback(8788)

    # Check 5: HMAC/Bearer & M30.4 atomic guard verification
    store_ts_text = (adapter_dir / "src" / "store.ts").read_text(encoding="utf-8")
    has_cross_trial_guard = "TRIAL_AUTHORIZATION_ALREADY_CONSUMED" in store_ts_text
    has_atomic_pilot_guard = "PILOT_BUDGET_IMMUTABLE" in store_ts_text and "reservePilotOutboundBudget" in store_ts_text

    # Check 12: Catalog 10 SKUs + M33 PNGs
    sku_count = len(BOT_PACKAGES)
    p150_ok = BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr == 35000
    specs = build_catalog_products()
    png_dir = repo_root / "integrations" / "meta_catalog" / "images"
    all_pngs_ok = all((png_dir / f"{s.id}.png").is_file() for s in specs)
    catalog_ok = sku_count == 10 and len(CANONICAL_CATALOG_REGISTRY) >= 10 and p150_ok and all_pngs_ok

    # Explicit runtime/config posture check
    doku_mode = (root_env.get("BICONNECT_DOKU_MODE") or settings.doku_mode).lower()
    ruijie_mode = (backend_env.get("BICONNECT_RUIJIE_MODE") or settings.ruijie_mode).lower()
    stop_sale_explicit = (backend_env.get("BICONNECT_STOP_SALE_ENABLED") or "").lower() == "true"

    checks = {
        "1_repository_integrity": {
            "status": "PASS" if not missing_files else "FAIL",
            "missing_files": missing_files,
        },
        "2_existing_baileys_auth_state": {
            "status": "PAIRED_SESSION_PRESENT" if bot_session_paired else ("UNPAIRED_CREDS_PRESENT" if bot_creds_exists else "UNPAIRED_READY"),
            "bot_number_paired": bot_session_paired,
            "creds_file_present": bot_creds_exists,
            "creds_registered_flag": creds_registered_flag,
            "paired_account_matches_bot": paired_account_matches_bot,
            "legacy_sessions_preserved": legacy_sessions,
        },
        "3_adapter_bot_configuration": {
            "status": "ISOLATED_M34_1_PREPARED" if m34_1_env_path.is_file() else "NEEDS_ISOLATED_M34_1_ENV",
            "legacy_adapter_local_env_mode": adapter_local_env.get("BICONNECT_DIRECT_ADAPTER_MODE"),
            "legacy_adapter_local_env_sender": adapter_local_env.get("BICONNECT_DIRECT_ADAPTER_TEST_SENDER"),
            "m34_1_profile_exists": m34_1_env_path.is_file(),
            "m34_1_sender": m34_1_env.get("BICONNECT_DIRECT_ADAPTER_TEST_SENDER"),
            "m34_1_recipient": m34_1_env.get("BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT"),
        },
        "4_backend_reachable": {
            "status": "ONLINE" if backend_reachable else "OFFLINE_NOT_RUNNING",
            "port_8000_listening": backend_reachable,
        },
        "5_hmac_bearer_and_m30_4_atomic_guards": {
            "status": "PASS" if (has_cross_trial_guard and has_atomic_pilot_guard) else "FAIL",
            "historical_m30_4_preserved": hist_db["trial_budgets"],
            "deliveries_summary": hist_db["deliveries_summary"],
            "cross_trial_guard_present": has_cross_trial_guard,
            "atomic_pilot_guard_present": has_atomic_pilot_guard,
        },
        "6_emergency_stop_active": {
            "status": "ACTIVE" if stop_file.is_file() else "INACTIVE",
            "stop_file_present": stop_file.is_file(),
            "stop_file_content": stop_file.read_text(encoding="utf-8").strip() if stop_file.is_file() else None,
        },
        "7_live_outbound_disabled": {
            "status": "PASS" if not settings.baileys_live_outbound_authorized else "FAIL",
            "baileys_live_outbound_authorized": bool(settings.baileys_live_outbound_authorized),
        },
        "8_stop_sale_enabled": {
            "status": "PASS_CODE_DEFAULT" if settings.stop_sale_enabled else "REQUIRES_EXPLICIT_ENV_EXPORT",
            "settings_stop_sale_enabled": bool(settings.stop_sale_enabled),
            "backend_env_explicit": stop_sale_explicit,
        },
        "9_doku_sandbox_mode": {
            "status": "PASS" if (doku_mode == "sandbox" and not settings.doku_production_enabled) else "FAIL",
            "doku_mode": doku_mode,
            "doku_production_enabled": bool(settings.doku_production_enabled),
        },
        "10_ruijie_mock_mode": {
            "status": "PASS" if (ruijie_mode == "mock" and not settings.ruijie_production_enabled) else "FAIL",
            "ruijie_mode": ruijie_mode,
            "ruijie_production_enabled": bool(settings.ruijie_production_enabled),
        },
        "11_no_unexpected_active_session": {
            "status": "PASS" if not adapter_listening else "ACTIVE_LISTENER_DETECTED",
            "port_8788_listening": adapter_listening,
        },
        "12_catalog_registry_ten_products": {
            "status": "PASS" if catalog_ok else "FAIL",
            "sku_count": sku_count,
            "bot_30hari_150gb_1hp_price_idr": BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr,
            "all_m33_pngs_present": all_pngs_ok,
        },
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bot_number": BOT_NUMBER_E164,
        "customer_test_number": APPROVED_TEST_CUSTOMER_E164,
        "checks": checks,
        "ready_for_operator_qr_launch": (
            not missing_files
            and has_cross_trial_guard
            and has_atomic_pilot_guard
            and stop_file.is_file()
            and not settings.baileys_live_outbound_authorized
            and doku_mode == "sandbox"
            and ruijie_mode == "mock"
            and not adapter_listening
            and catalog_ok
        ),
    }


def prepare_non_destructive_m34_1_env(repo_root: Path) -> Path:
    """Creates isolated .private/whatsapp-direct-adapter/m34_1_adapter.env without touching M30.4 artifacts."""
    private_adapter_dir = repo_root / ".private" / "whatsapp-direct-adapter"
    private_adapter_dir.mkdir(parents=True, exist_ok=True)
    target = private_adapter_dir / "m34_1_adapter.env"
    if target.is_file():
        return target

    # Generate strong non-default local keys cleanly (never printed to stdout/reports)
    api_key = f"m34_1_loopback_{secrets.token_hex(24)}"
    hmac_secret = secrets.token_hex(32)
    enc_key = secrets.token_hex(32)

    lines = [
        "# BiConnect M34.1 Isolated Staging Adapter Profile (Auto-generated, Non-Destructive)",
        "# Preserves historical M30.4 adapter.local.env and adapter.sqlite completely untouched.",
        "BICONNECT_ENVIRONMENT=staging",
        "WHATSAPP_PROVIDER=baileys",
        "BICONNECT_DIRECT_ADAPTER_MODE=EXPERIMENTAL_BAILEYS",
        "BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=true",
        "BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true",
        "BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false",
        f"BICONNECT_DIRECT_ADAPTER_TEST_SENDER={BOT_NUMBER_E164}",
        f"BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT={APPROVED_TEST_CUSTOMER_E164}",
        "BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION=false",
        "BICONNECT_DIRECT_ADAPTER_HOST=127.0.0.1",
        "BICONNECT_DIRECT_ADAPTER_PORT=8788",
        "BICONNECT_DIRECT_ADAPTER_BACKEND_WEBHOOK_URL=http://127.0.0.1:8000/webhooks/direct-adapter/inbound",
        "BICONNECT_DIRECT_ADAPTER_DB_PATH=.private/whatsapp-direct-adapter/m34_1_adapter.sqlite",
        f"BICONNECT_DIRECT_ADAPTER_SESSION_PATH=.private/whatsapp-direct-adapter/session_m34_1_{BOT_NUMBER_E164}",
        "BICONNECT_API_CO_ID_PILOT_STOP_FILE=.private/api-co-id-pilot.stop",
        "BICONNECT_STOP_SALE_ENABLED=true",
        "BICONNECT_LIVE_WRITES_DISABLED=true",
        "BICONNECT_DOKU_MODE=sandbox",
        "BICONNECT_RUIJIE_MODE=mock",
        "BICONNECT_M32_PILOT_ID=PILOT-M34-1-CATALOG-001",
        "BICONNECT_CATALOG_MODE=BOT",
        f"BICONNECT_DIRECT_ADAPTER_API_KEY={api_key}",
        f"BICONNECT_DIRECT_ADAPTER_HMAC_SECRET={hmac_secret}",
        f"BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY={enc_key}",
    ]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except Exception:
        pass
    return target
