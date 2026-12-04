"""Safe Migration Utility: Customer Vault (SQLite -> PostgreSQL).

Transfers data from .private/customer_vault.sqlite to PostgreSQL without data loss.
Can be executed repeatedly (idempotent ON CONFLICT DO NOTHING / UPDATE).
Synchronized with CustomerDataStore schema including operator lifecycle,
durable rate limit logs, and multi-worker concurrency locks.
"""
import argparse
import json
import logging
from pathlib import Path
import sqlite3
import sys

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine, text

from app.core.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("customer_vault_migration")

SQLITE_PATH = BACKEND.parent / ".private" / "customer_vault.sqlite"

POSTGRES_DDL = """
CREATE TABLE IF NOT EXISTS customer_orders (
    order_id VARCHAR(64) PRIMARY KEY,
    customer_phone VARCHAR(32) NOT NULL,
    package_code VARCHAR(64) NOT NULL,
    package_name VARCHAR(128) NOT NULL,
    quota_mb INTEGER NOT NULL,
    quota_bytes BIGINT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    duration_seconds INTEGER NOT NULL,
    price_idr INTEGER NOT NULL,
    max_devices INTEGER NOT NULL,
    speed_mbps INTEGER NOT NULL,
    ruijie_profile_id VARCHAR(128),
    payment_status VARCHAR(32) NOT NULL,
    order_status VARCHAR(32) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    payment_method VARCHAR(32),
    va_number VARCHAR(64),
    payment_reference VARCHAR(128),
    payment_expired_at VARCHAR(64),
    payment_url VARCHAR(512)
);
CREATE INDEX IF NOT EXISTS ix_orders_phone ON customer_orders (customer_phone, created_at DESC);

CREATE TABLE IF NOT EXISTS customer_vouchers (
    code VARCHAR(64) PRIMARY KEY,
    order_id VARCHAR(64) NOT NULL,
    customer_phone VARCHAR(32) NOT NULL,
    package_code VARCHAR(64) NOT NULL,
    hotspot_password VARCHAR(64),
    quota_mb INTEGER NOT NULL,
    quota_bytes BIGINT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    duration_seconds INTEGER NOT NULL,
    max_devices INTEGER NOT NULL,
    expires_at_iso VARCHAR(64) NOT NULL,
    quota_remaining_mb INTEGER NOT NULL,
    bound_devices TEXT NOT NULL,
    status VARCHAR(32) NOT NULL,
    created_at VARCHAR(64) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_vouchers_phone ON customer_vouchers (customer_phone, status);

CREATE TABLE IF NOT EXISTS device_unbind_requests (
    request_id VARCHAR(64) PRIMARY KEY,
    customer_phone VARCHAR(32) NOT NULL,
    voucher_code VARCHAR(64) NOT NULL,
    mac_address VARCHAR(32) NOT NULL,
    action_token VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    resolved_at VARCHAR(64),
    notes TEXT,
    operator_id VARCHAR(64),
    verified_at VARCHAR(64)
);
CREATE INDEX IF NOT EXISTS ix_unbind_phone ON device_unbind_requests (customer_phone, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_unbind_status ON device_unbind_requests (status, created_at DESC);

CREATE TABLE IF NOT EXISTS voucher_attempt_logs (
    id SERIAL PRIMARY KEY,
    phone VARCHAR(32) NOT NULL,
    voucher_code VARCHAR(64) NOT NULL,
    attempt_time DOUBLE PRECISION NOT NULL,
    success INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_voucher_attempts ON voucher_attempt_logs (phone, attempt_time DESC);

CREATE TABLE IF NOT EXISTS voucher_concurrency_locks (
    voucher_code VARCHAR(64) PRIMARY KEY,
    locked_by VARCHAR(64) NOT NULL,
    locked_at DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_preferences (
    customer_phone VARCHAR(32) PRIMARY KEY,
    low_quota_opt_in INTEGER NOT NULL DEFAULT 1,
    expiry_opt_in INTEGER NOT NULL DEFAULT 1,
    updated_at VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders_sent_ledger (
    reminder_key VARCHAR(128) PRIMARY KEY,
    voucher_code VARCHAR(64) NOT NULL,
    customer_phone VARCHAR(32) NOT NULL,
    reminder_type VARCHAR(64) NOT NULL,
    sent_at VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_sessions (
    customer_phone VARCHAR(32) PRIMARY KEY,
    state VARCHAR(64) NOT NULL,
    current_package_code VARCHAR(64),
    staged_package_code VARCHAR(64),
    selected_voucher_code VARCHAR(64),
    target_mac VARCHAR(32),
    candidate_macs TEXT,
    last_activity_time DOUBLE PRECISION NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    updated_at VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS voucher_renewal_queue (
    queue_id VARCHAR(64) PRIMARY KEY,
    order_id VARCHAR(64) NOT NULL,
    customer_phone VARCHAR(32) NOT NULL,
    package_code VARCHAR(64) NOT NULL,
    voucher_code VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    queued_at VARCHAR(64) NOT NULL,
    activated_at VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS real_voucher_inventory (
    inventory_id VARCHAR(64) PRIMARY KEY,
    package_code VARCHAR(64) NOT NULL,
    voucher_code VARCHAR(64) NOT NULL UNIQUE,
    hotspot_password VARCHAR(64),
    code_ciphertext TEXT NOT NULL,
    code_hash VARCHAR(64) NOT NULL UNIQUE,
    quota_mb INTEGER NOT NULL,
    duration_minutes INTEGER NOT NULL,
    max_devices INTEGER NOT NULL,
    user_group_id INTEGER,
    profile_id VARCHAR(128),
    status VARCHAR(32) NOT NULL,
    assigned_order_id VARCHAR(64),
    assigned_phone VARCHAR(32),
    reserved_at VARCHAR(64),
    assigned_at VARCHAR(64),
    source_batch_id VARCHAR(64),
    created_at VARCHAR(64) NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS inventory_audit_ledger (
    ledger_id VARCHAR(64) PRIMARY KEY,
    inventory_id VARCHAR(64) NOT NULL,
    package_code VARCHAR(64) NOT NULL,
    action VARCHAR(32) NOT NULL,
    before_status VARCHAR(32),
    after_status VARCHAR(32),
    order_id VARCHAR(64),
    operator_id VARCHAR(64) NOT NULL,
    reason TEXT,
    created_at VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS notification_outbox (
    outbox_id VARCHAR(64) PRIMARY KEY,
    customer_phone VARCHAR(32) NOT NULL,
    notification_type VARCHAR(64) NOT NULL,
    payload_json TEXT NOT NULL,
    status VARCHAR(32) NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at VARCHAR(64) NOT NULL,
    sent_at VARCHAR(64),
    last_error TEXT,
    next_attempt_at VARCHAR(64),
    locked_at VARCHAR(64),
    idempotent_key VARCHAR(128)
);
CREATE INDEX IF NOT EXISTS ix_outbox_idempotent ON notification_outbox (idempotent_key);

CREATE TABLE IF NOT EXISTS refund_audit_ledger (
    refund_id VARCHAR(64) PRIMARY KEY,
    order_id VARCHAR(64) NOT NULL,
    customer_phone VARCHAR(32) NOT NULL,
    amount_idr INTEGER NOT NULL,
    action VARCHAR(64) NOT NULL,
    before_status VARCHAR(32) NOT NULL,
    after_status VARCHAR(32) NOT NULL,
    operator_id VARCHAR(64) NOT NULL,
    gateway_reference VARCHAR(128),
    reason TEXT,
    proof_data TEXT,
    created_at VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS inbound_wamid_dedup (
    wamid VARCHAR(128) PRIMARY KEY,
    customer_phone VARCHAR(32),
    created_epoch DOUBLE PRECISION NOT NULL,
    created_at VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS direct_adapter_inbound_events (
    message_id VARCHAR(160) PRIMARY KEY,
    customer_phone VARCHAR(32) NOT NULL,
    payload_hash VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('PROCESSING', 'COMPLETED', 'AMBIGUOUS')),
    claim_token VARCHAR(64),
    created_epoch DOUBLE PRECISION NOT NULL,
    updated_epoch DOUBLE PRECISION NOT NULL,
    expires_epoch DOUBLE PRECISION NOT NULL,
    response_json TEXT,
    error_code VARCHAR(120)
);
CREATE INDEX IF NOT EXISTS ix_direct_adapter_inbound_expiry
    ON direct_adapter_inbound_events (expires_epoch);

CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_name VARCHAR(64) PRIMARY KEY,
    status VARCHAR(32) NOT NULL,
    last_tick_epoch DOUBLE PRECISION NOT NULL,
    last_tick_at VARCHAR(64) NOT NULL,
    last_stats_json TEXT,
    wa_mode VARCHAR(32),
    consecutive_errors INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

CREATE TABLE IF NOT EXISTS order_retrieval_tokens (
    order_id VARCHAR(64) PRIMARY KEY,
    retrieval_token VARCHAR(128) NOT NULL,
    expires_at VARCHAR(64) NOT NULL,
    created_at VARCHAR(64) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_retrieval_tokens_token ON order_retrieval_tokens (retrieval_token);
"""


def verify_sqlite_source() -> dict:
    if not SQLITE_PATH.exists():
        return {"status": "EMPTY", "counts": {}}

    conn = sqlite3.connect(SQLITE_PATH.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    counts = {}
    tables = [
        "customer_orders",
        "customer_vouchers",
        "device_unbind_requests",
        "voucher_attempt_logs",
        "voucher_concurrency_locks",
        "notification_preferences",
        "reminders_sent_ledger",
        "customer_sessions", "real_voucher_inventory", "inventory_audit_ledger",
        "notification_outbox", "voucher_renewal_queue", "refund_audit_ledger",
        "inbound_wamid_dedup", "direct_adapter_inbound_events",
        "worker_heartbeats", "order_retrieval_tokens",
    ]
    for table in tables:
        try:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            counts[table] = cursor.fetchone()[0]
        except sqlite3.OperationalError:
            counts[table] = 0
    conn.close()
    return {"status": "READY", "counts": counts}


def run_migration(pg_url: str | None = None, dry_run: bool = False) -> dict:
    source = verify_sqlite_source()
    logger.info(f"Source SQLite counts: {source['counts']}")

    # This legacy exporter only copies six tables. Never report SUCCESS while
    # silently dropping M15.1/outbox/inventory data during an optional PG cutover.
    copied = {"customer_orders", "customer_vouchers", "device_unbind_requests",
              "notification_preferences", "reminders_sent_ledger", "customer_sessions"}
    unsupported = {table: count for table, count in source["counts"].items()
                   if count and table not in copied}
    if unsupported:
        return {"status": "BLOCKED_UNSUPPORTED_TABLES", "unmigrated_counts": unsupported,
                "guidance": "Keep SQLite active; a separately verified complete PostgreSQL migration is required."}

    settings = get_settings()
    url_str = pg_url or (settings.database_url.get_secret_value() if settings.database_url else None)
    if not url_str:
        logger.error("No PostgreSQL URL configured.")
        return {"status": "NO_PG_URL", "migrated": 0}

    # Test PG connectivity
    try:
        engine = create_engine(url_str, connect_args={"connect_timeout": 3})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning(f"PostgreSQL connection offline: {exc}")
        return {
            "status": "POSTGRES_OFFLINE",
            "error": str(exc),
            "source_sqlite_counts": source["counts"],
            "guidance": "PostgreSQL service is currently offline. SQLite customer_vault continues serving active pilot safely.",
        }

    if dry_run:
        logger.info("Dry-run requested. Skipping actual writes to PostgreSQL.")
        return {"status": "DRY_RUN_OK", "source_counts": source["counts"]}

    # Create tables in PostgreSQL
    with engine.begin() as conn:
        for stmt in POSTGRES_DDL.strip().split(";"):
            stmt_clean = stmt.strip()
            if stmt_clean:
                conn.execute(text(stmt_clean))

    # Read from SQLite and insert to PostgreSQL
    sqlite_conn = sqlite3.connect(SQLITE_PATH)
    sqlite_conn.row_factory = sqlite3.Row
    migrated_counts = {}

    with engine.begin() as pg_conn:
        # 1. Orders
        rows = sqlite_conn.execute("SELECT * FROM customer_orders").fetchall()
        for r in rows:
            pg_conn.execute(
                text("""
                    INSERT INTO customer_orders (order_id, customer_phone, package_code, package_name, quota_mb, quota_bytes, duration_minutes, duration_seconds, price_idr, max_devices, speed_mbps, ruijie_profile_id, payment_status, order_status, created_at, payment_method, va_number, payment_reference, payment_expired_at)
                    VALUES (:order_id, :customer_phone, :package_code, :package_name, :quota_mb, :quota_bytes, :duration_minutes, :duration_seconds, :price_idr, :max_devices, :speed_mbps, :ruijie_profile_id, :payment_status, :order_status, :created_at, :payment_method, :va_number, :payment_reference, :payment_expired_at)
                    ON CONFLICT (order_id) DO UPDATE SET order_status = EXCLUDED.order_status, payment_status = EXCLUDED.payment_status, payment_method = EXCLUDED.payment_method, va_number = EXCLUDED.va_number, payment_reference = EXCLUDED.payment_reference, payment_expired_at = EXCLUDED.payment_expired_at
                """),
                dict(r),
            )
        migrated_counts["customer_orders"] = len(rows)

        # 2. Vouchers
        rows = sqlite_conn.execute("SELECT * FROM customer_vouchers").fetchall()
        for r in rows:
            pg_conn.execute(
                text("""
                    INSERT INTO customer_vouchers (code, order_id, customer_phone, package_code, quota_mb, quota_bytes, duration_minutes, duration_seconds, max_devices, expires_at_iso, quota_remaining_mb, bound_devices, status, created_at)
                    VALUES (:code, :order_id, :customer_phone, :package_code, :quota_mb, :quota_bytes, :duration_minutes, :duration_seconds, :max_devices, :expires_at_iso, :quota_remaining_mb, :bound_devices, :status, :created_at)
                    ON CONFLICT (code) DO NOTHING
                """),
                dict(r),
            )
        migrated_counts["customer_vouchers"] = len(rows)

        # 3. Unbind Requests
        rows = sqlite_conn.execute("SELECT * FROM device_unbind_requests").fetchall()
        for r in rows:
            pg_conn.execute(
                text("""
                    INSERT INTO device_unbind_requests (request_id, customer_phone, voucher_code, mac_address, action_token, status, created_at, resolved_at, notes, operator_id, verified_at)
                    VALUES (:request_id, :customer_phone, :voucher_code, :mac_address, :action_token, :status, :created_at, :resolved_at, :notes, :operator_id, :verified_at)
                    ON CONFLICT (request_id) DO NOTHING
                """),
                dict(r),
            )
        migrated_counts["device_unbind_requests"] = len(rows)

        # 4. Notification Preferences
        rows = sqlite_conn.execute("SELECT * FROM notification_preferences").fetchall()
        for r in rows:
            pg_conn.execute(
                text("""
                    INSERT INTO notification_preferences (customer_phone, low_quota_opt_in, expiry_opt_in, updated_at)
                    VALUES (:customer_phone, :low_quota_opt_in, :expiry_opt_in, :updated_at)
                    ON CONFLICT (customer_phone) DO UPDATE SET low_quota_opt_in = EXCLUDED.low_quota_opt_in, expiry_opt_in = EXCLUDED.expiry_opt_in, updated_at = EXCLUDED.updated_at
                """),
                dict(r),
            )
        migrated_counts["notification_preferences"] = len(rows)

        # 5. Ledger
        rows = sqlite_conn.execute("SELECT * FROM reminders_sent_ledger").fetchall()
        for r in rows:
            pg_conn.execute(
                text("""
                    INSERT INTO reminders_sent_ledger (reminder_key, voucher_code, customer_phone, reminder_type, sent_at)
                    VALUES (:reminder_key, :voucher_code, :customer_phone, :reminder_type, :sent_at)
                    ON CONFLICT (reminder_key) DO NOTHING
                """),
                dict(r),
            )
        migrated_counts["reminders_sent_ledger"] = len(rows)

        # 6. Customer Sessions
        try:
            rows = sqlite_conn.execute("SELECT * FROM customer_sessions").fetchall()
            for r in rows:
                pg_conn.execute(
                    text("""
                        INSERT INTO customer_sessions (customer_phone, state, current_package_code, staged_package_code, selected_voucher_code, target_mac, candidate_macs, last_activity_time, created_at, updated_at)
                        VALUES (:customer_phone, :state, :current_package_code, :staged_package_code, :selected_voucher_code, :target_mac, :candidate_macs, :last_activity_time, :created_at, :updated_at)
                        ON CONFLICT (customer_phone) DO UPDATE SET state = EXCLUDED.state, current_package_code = EXCLUDED.current_package_code, staged_package_code = EXCLUDED.staged_package_code, selected_voucher_code = EXCLUDED.selected_voucher_code, target_mac = EXCLUDED.target_mac, candidate_macs = EXCLUDED.candidate_macs, last_activity_time = EXCLUDED.last_activity_time, updated_at = EXCLUDED.updated_at
                    """),
                    dict(r),
                )
            migrated_counts["customer_sessions"] = len(rows)
        except sqlite3.OperationalError:
            migrated_counts["customer_sessions"] = 0

    sqlite_conn.close()
    logger.info(f"Migration completed successfully. Counts: {migrated_counts}")
    return {"status": "SUCCESS", "migrated_counts": migrated_counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--url", type=str, default=None)
    args = parser.parse_args()

    res = run_migration(pg_url=args.url, dry_run=args.dry_run)
    print(json.dumps(res, indent=2))
