"""Durable Persistent Storage for BiConnect WhatsApp Customer Engine.



Provides persistent, atomic storage for:

- Order Snapshots (order_id, customer_phone, package_code, quota, price, status)

- Voucher Allocations (code, order_id, customer_phone, package_code, quota, expires, bound_devices)

- Device Unbind Requests (request_id, customer_phone, voucher_code, mac_address, status, operator_id, verified_at)

- Voucher Rate Limiting Logs (durable sliding window tracking across sessions & worker processes)

- Voucher Concurrency Locks (database-level optimistic concurrency locks with TTL)

- Customer Notification Preferences (opt-in / opt-out for low quota and expiry reminders)

- Reminders Sent Ledger (deduplication for 10% low quota and H-1 reminders)



Survives process restarts, crash-resilient, thread-safe SQLite backend.

"""

from contextlib import contextmanager

from datetime import datetime, timedelta, timezone
from enum import Enum
import hmac

import json
import logging
import os

from pathlib import Path
import secrets

import sqlite3
import sys
import threading

import time

from typing import Any

import uuid



from app.domain.order_snapshot import OrderSnapshot, VoucherSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.domain.voucher_inventory import VoucherInventoryItem, InventoryStatus, ImportResult, compute_code_hash
from app.core.voucher_crypto import (
    encrypt_voucher_code,
    decrypt_voucher_code,
    mask_voucher_code,
    rotate_voucher_ciphertext,
    VoucherKeyring,
    get_default_keyring,
)

logger = logging.getLogger("biconnect.customer_store")


def encrypt_secret(text: str, secret_key: str | None = None) -> str:
    """AES-256-GCM authenticated encryption for at-rest voucher cipher."""
    return encrypt_voucher_code(text)


def decrypt_secret(cipher_text: str, secret_key: str | None = None) -> str:
    """AES-256-GCM authenticated decryption with backward compatibility for legacy XOR."""
    return decrypt_voucher_code(cipher_text, legacy_secret=secret_key)





_DB_PATH = Path(__file__).resolve().parents[3] / ".private" / "customer_vault.sqlite"





class UnbindTicketStatus:

    """Authoritative Lifecycle Status for Device Unbind Tickets.



    Condition Separation:

    - UNBIND_REQUESTED: Customer submitted unbind request; local MAC remains strictly bound.

    - PENDING_OPERATOR: Backward-compatible alias for UNBIND_REQUESTED.

    - UNBIND_PROCESSING: Operator is actively executing unbind via Ruijie Cloud dashboard.

    - PENDING_VERIFICATION: Telemetry check failed (target MAC still active on Ruijie).

    - COMPLETED_VERIFIED: Ruijie telemetry confirms MAC detached; local MAC synchronized.

    - REJECTED: Request rejected due to validation failure, fraud, or operator determination.

    - MOCK_UNBOUND: Test harness legacy status.

    """

    UNBIND_REQUESTED = "UNBIND_REQUESTED"

    PENDING_OPERATOR = "PENDING_OPERATOR"

    UNBIND_PROCESSING = "UNBIND_PROCESSING"

    PENDING_VERIFICATION = "PENDING_VERIFICATION"

    COMPLETED_VERIFIED = "COMPLETED_VERIFIED"
    API_VERIFIED = "API_VERIFIED"
    MANUAL_REVIEWED = "MANUAL_REVIEWED"
    REJECTED = "REJECTED"

    MOCK_UNBOUND = "MOCK_UNBOUND"


class NotificationOutboxStatus(str, Enum):
    """Authoritative notification outbox delivery lifecycle states (Phase 5)."""
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    SENDING = "SENDING"  # Backward-compatible alias for CLAIMED
    SUBMITTED = "SUBMITTED"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    READ = "READ"
    FAILED_RETRYABLE = "FAILED_RETRYABLE"
    FAILED_FINAL = "FAILED_FINAL"
    FAILED = "FAILED"  # Backward-compatible alias for FAILED_FINAL
    UNKNOWN = "UNKNOWN"


VALID_OUTBOX_TRANSITIONS: dict[str, set[str]] = {
    "PENDING": {"CLAIMED", "SENDING", "SUBMITTED", "FAILED", "FAILED_FINAL", "FAILED_RETRYABLE"},
    "CLAIMED": {"SUBMITTED", "SENT", "DELIVERED", "READ", "FAILED_RETRYABLE", "FAILED_FINAL", "FAILED", "PENDING", "UNKNOWN"},
    "SENDING": {"SUBMITTED", "SENT", "DELIVERED", "READ", "FAILED_RETRYABLE", "FAILED_FINAL", "FAILED", "PENDING", "UNKNOWN"},
    "SUBMITTED": {"SENT", "DELIVERED", "READ", "FAILED_RETRYABLE", "FAILED_FINAL", "FAILED", "UNKNOWN"},
    "SENT": {"DELIVERED", "READ", "FAILED_FINAL", "FAILED_RETRYABLE", "UNKNOWN"},
    "DELIVERED": {"READ"},
    "READ": set(),
    "FAILED_RETRYABLE": {"PENDING", "CLAIMED", "SENDING", "FAILED_FINAL", "FAILED"},
    "FAILED_FINAL": set(),
    "FAILED": set(),
    "UNKNOWN": {"SENT", "DELIVERED", "READ", "FAILED_RETRYABLE", "FAILED_FINAL", "FAILED", "PENDING"},
}


class CustomerDataStore:

    def __init__(self, db_path: Path | str | None = None):
        if db_path is not None:
            self.db_path = Path(db_path)
        else:
            env_path = os.getenv("BICONNECT_VAULT_DB_PATH")
            if env_path:
                self.db_path = Path(env_path)
            elif "unittest" in sys.modules or "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
                self.db_path = Path(__file__).resolve().parents[2] / "tests" / "test_isolated_vault.sqlite"
            else:
                self.db_path = _DB_PATH

        is_test_env = (
            "unittest" in sys.modules
            or "pytest" in sys.modules
            or os.getenv("PYTEST_CURRENT_TEST")
            or os.getenv("BICONNECT_TEST_MODE")
            or os.getenv("ENVIRONMENT") == "test"
            or os.getenv("BICONNECT_ENVIRONMENT") == "test"
        )
        if is_test_env and self.db_path.name == "customer_vault.sqlite" and not os.getenv("ALLOW_PRIMARY_VAULT_IN_TEST"):
            raise RuntimeError(
                f"CRITICAL SAFETY GUARD VIOLATION: Automated tests are strictly prohibited from targeting "
                f"primary customer_vault.sqlite ({self.db_path})! Test suites MUST use an isolated temporary database."
            )

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.busy_timeout_ms = max(1000, min(60000, int(os.getenv("BICONNECT_SQLITE_BUSY_TIMEOUT_MS", "10000"))))
        self.wal_enabled = os.getenv("BICONNECT_SQLITE_WAL_ENABLED", "true").lower() == "true"
        explicit_secret = (
            os.getenv("BICONNECT_VOUCHER_ENCRYPTION_KEY")
            or os.getenv("BICONNECT_VAULT_SECRET")
            or ""
        ).strip()
        env_name = os.getenv("BICONNECT_ENVIRONMENT", "development").strip().lower()
        insecure_defaults = {
            "biconnect_vault_salt_2026",
            "biconnect-default-master-secret-2026",
        }
        if env_name not in ("development", "test"):
            if not explicit_secret or explicit_secret in insecure_defaults or len(explicit_secret) < 16:
                raise RuntimeError(
                    "SECURITY_ERROR: Non-development environments require an explicit non-default "
                    "BICONNECT_VOUCHER_ENCRYPTION_KEY or BICONNECT_VAULT_SECRET (>= 16 chars)."
                )
        self.store_secret = explicit_secret or "biconnect_vault_salt_2026"
        self._init_schema()



    @contextmanager

    def _get_connection(self):

        conn = sqlite3.connect(self.db_path, timeout=self.busy_timeout_ms / 1000.0)

        conn.row_factory = sqlite3.Row

        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms};")

        try:

            with conn:

                yield conn

        finally:

            conn.close()



    def _init_schema(self):
        # Never mutate local baseline repository vault file unless running explicit production environment
        is_baseline_repo_vault = False
        try:
            is_baseline_repo_vault = self.db_path.resolve() == _DB_PATH.resolve()
        except Exception:
            is_baseline_repo_vault = self.db_path.name == "customer_vault.sqlite"

        production_schema = os.getenv("BICONNECT_ENVIRONMENT", "").lower() == "production"
        if is_baseline_repo_vault and self.db_path.exists() and not production_schema:
            return

        def add_column(conn, table, column, declaration="TEXT"):
            # Serialize normal startup through SQLite; tolerate only a real concurrent
            # duplicate-column race, never silently hide disk/permission/schema errors.
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                try:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
                except sqlite3.OperationalError:
                    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
                    if column not in columns:
                        raise

        with self._get_connection() as conn:
            if self.wal_enabled:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")

        with self._get_connection() as conn:

            conn.executescript("""

                CREATE TABLE IF NOT EXISTS customer_orders (

                    order_id TEXT PRIMARY KEY,

                    customer_phone TEXT NOT NULL,

                    package_code TEXT NOT NULL,

                    package_name TEXT NOT NULL,

                    quota_mb INTEGER NOT NULL,

                    quota_bytes INTEGER NOT NULL,

                    duration_minutes INTEGER NOT NULL,

                    duration_seconds INTEGER NOT NULL,

                    price_idr INTEGER NOT NULL,

                    max_devices INTEGER NOT NULL,

                    speed_mbps INTEGER NOT NULL,

                    ruijie_profile_id TEXT,

                    payment_status TEXT NOT NULL,

                    order_status TEXT NOT NULL,

                    created_at TEXT NOT NULL,

                    payment_method TEXT,

                    va_number TEXT,

                    payment_reference TEXT,

                    payment_expired_at TEXT

                );



                CREATE INDEX IF NOT EXISTS ix_orders_phone ON customer_orders (customer_phone, created_at DESC);
            """)

            add_column(conn, "customer_orders", "payment_method")
            add_column(conn, "customer_orders", "va_number")
            add_column(conn, "customer_orders", "payment_reference")
            add_column(conn, "customer_orders", "payment_expired_at")
            add_column(conn, "customer_orders", "payment_url")

            conn.executescript("""



                CREATE TABLE IF NOT EXISTS customer_vouchers (

                    code TEXT PRIMARY KEY,

                    order_id TEXT NOT NULL,

                    customer_phone TEXT NOT NULL,

                    package_code TEXT NOT NULL,

                    quota_mb INTEGER NOT NULL,

                    quota_bytes INTEGER NOT NULL,

                    duration_minutes INTEGER NOT NULL,

                    duration_seconds INTEGER NOT NULL,

                    max_devices INTEGER NOT NULL,

                    expires_at_iso TEXT NOT NULL,

                    quota_remaining_mb INTEGER NOT NULL,

                    bound_devices TEXT NOT NULL,

                    status TEXT NOT NULL,

                    created_at TEXT NOT NULL,

                    FOREIGN KEY (order_id) REFERENCES customer_orders(order_id)

                );



                CREATE INDEX IF NOT EXISTS ix_vouchers_phone ON customer_vouchers (customer_phone, created_at DESC);



                CREATE TABLE IF NOT EXISTS device_unbind_requests (

                    request_id TEXT PRIMARY KEY,

                    customer_phone TEXT NOT NULL,

                    voucher_code TEXT NOT NULL,

                    mac_address TEXT NOT NULL,

                    action_token TEXT NOT NULL,

                    status TEXT NOT NULL,

                    created_at TEXT NOT NULL,

                    resolved_at TEXT,

                    notes TEXT,

                    operator_id TEXT,

                    verified_at TEXT

                );



                CREATE INDEX IF NOT EXISTS ix_unbind_requests_phone ON device_unbind_requests (customer_phone, created_at DESC);

                CREATE INDEX IF NOT EXISTS ix_unbind_requests_status ON device_unbind_requests (status, created_at DESC);



                CREATE TABLE IF NOT EXISTS voucher_attempt_logs (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    phone TEXT NOT NULL,

                    voucher_code TEXT NOT NULL,

                    attempt_time REAL NOT NULL,

                    success INTEGER NOT NULL

                );

                CREATE INDEX IF NOT EXISTS ix_voucher_attempts ON voucher_attempt_logs (phone, attempt_time DESC);



                CREATE TABLE IF NOT EXISTS voucher_concurrency_locks (

                    voucher_code TEXT PRIMARY KEY,

                    locked_by TEXT NOT NULL,

                    locked_at REAL NOT NULL,

                    expires_at REAL NOT NULL

                );



                CREATE TABLE IF NOT EXISTS notification_preferences (

                    customer_phone TEXT PRIMARY KEY,

                    low_quota_opt_in INTEGER NOT NULL DEFAULT 1,

                    expiry_opt_in INTEGER NOT NULL DEFAULT 1,

                    updated_at TEXT NOT NULL

                );



                CREATE TABLE IF NOT EXISTS reminders_sent_ledger (

                    reminder_key TEXT PRIMARY KEY,

                    voucher_code TEXT NOT NULL,

                    customer_phone TEXT NOT NULL,

                    reminder_type TEXT NOT NULL,

                    sent_at TEXT NOT NULL

                );

                CREATE TABLE IF NOT EXISTS customer_sessions (
                    customer_phone TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    current_package_code TEXT,
                    staged_package_code TEXT,
                    selected_voucher_code TEXT,
                    target_mac TEXT,
                    candidate_macs TEXT,
                    last_activity_time REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS voucher_renewal_queue (
                    queue_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL UNIQUE,
                    customer_phone TEXT NOT NULL,
                    package_code TEXT NOT NULL,
                    voucher_code TEXT NOT NULL,
                    status TEXT NOT NULL,
                    queued_at TEXT NOT NULL,
                    activated_at TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_renewal_phone ON voucher_renewal_queue (customer_phone, queued_at DESC);

                CREATE TABLE IF NOT EXISTS notification_outbox (
                    outbox_id TEXT PRIMARY KEY,
                    customer_phone TEXT NOT NULL,
                    notification_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    sent_at TEXT,
                    last_error TEXT,
                    next_attempt_at TEXT,
                    locked_at TEXT,
                    idempotent_key TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_outbox_status ON notification_outbox (status, created_at ASC);
                CREATE INDEX IF NOT EXISTS ix_outbox_phone ON notification_outbox (customer_phone, created_at DESC);

                CREATE TABLE IF NOT EXISTS real_voucher_inventory (
                    inventory_id TEXT PRIMARY KEY,
                    package_code TEXT NOT NULL,
                    voucher_code TEXT NOT NULL UNIQUE,
                    hotspot_password TEXT,
                    code_ciphertext TEXT NOT NULL,
                    code_hash TEXT NOT NULL UNIQUE,
                    quota_mb INTEGER NOT NULL,
                    duration_minutes INTEGER NOT NULL,
                    max_devices INTEGER NOT NULL,
                    user_group_id INTEGER,
                    profile_id TEXT,
                    status TEXT NOT NULL,
                    assigned_order_id TEXT,
                    assigned_phone TEXT,
                    reserved_at TEXT,
                    assigned_at TEXT,
                    source_batch_id TEXT,
                    created_at TEXT NOT NULL,
                    notes TEXT,
                    FOREIGN KEY (assigned_order_id) REFERENCES customer_orders(order_id)
                );
                CREATE INDEX IF NOT EXISTS ix_inventory_pkg_status ON real_voucher_inventory (package_code, status);
                CREATE INDEX IF NOT EXISTS ix_inventory_order ON real_voucher_inventory (assigned_order_id);

                CREATE TABLE IF NOT EXISTS inventory_audit_ledger (
                    ledger_id TEXT PRIMARY KEY,
                    inventory_id TEXT NOT NULL,
                    package_code TEXT NOT NULL,
                    action TEXT NOT NULL,
                    before_status TEXT,
                    after_status TEXT NOT NULL,
                    order_id TEXT,
                    operator_id TEXT,
                    reason TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_ledger_pkg ON inventory_audit_ledger (package_code, created_at DESC);

                CREATE TABLE IF NOT EXISTS refund_audit_ledger (
                    refund_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    customer_phone TEXT NOT NULL,
                    amount_idr INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    before_status TEXT,
                    after_status TEXT NOT NULL,
                    operator_id TEXT,
                    gateway_reference TEXT,
                    reason TEXT,
                    proof_data TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (order_id) REFERENCES customer_orders(order_id)
                );
                CREATE INDEX IF NOT EXISTS ix_refund_order ON refund_audit_ledger (order_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS inbound_wamid_dedup (
                    wamid TEXT PRIMARY KEY,
                    customer_phone TEXT,
                    created_epoch REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_wamid_dedup_created ON inbound_wamid_dedup (created_epoch);

                CREATE TABLE IF NOT EXISTS direct_adapter_inbound_events (
                    message_id TEXT PRIMARY KEY,
                    customer_phone TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('PROCESSING', 'COMPLETED', 'AMBIGUOUS')),
                    claim_token TEXT,
                    created_epoch REAL NOT NULL,
                    updated_epoch REAL NOT NULL,
                    expires_epoch REAL NOT NULL,
                    response_json TEXT,
                    error_code TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_direct_adapter_inbound_expiry
                    ON direct_adapter_inbound_events (expires_epoch);

                CREATE TABLE IF NOT EXISTS worker_heartbeats (
                    worker_name TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    last_tick_epoch REAL NOT NULL,
                    last_tick_at TEXT NOT NULL,
                    last_stats_json TEXT,
                    wa_mode TEXT,
                    consecutive_errors INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT
                );

            """)



            # Gracefully apply schema migration if table pre-existed
            unbind_cols = {row["name"] for row in conn.execute("PRAGMA table_info(device_unbind_requests)").fetchall()}
            for col in ("operator_id", "verified_at"):
                if col not in unbind_cols:
                    conn.execute(f"ALTER TABLE device_unbind_requests ADD COLUMN {col} TEXT")

            order_cols = {row["name"] for row in conn.execute("PRAGMA table_info(customer_orders)").fetchall()}
            for col in ("payment_method", "va_number", "payment_reference", "payment_expired_at"):
                if col not in order_cols:
                    conn.execute(f"ALTER TABLE customer_orders ADD COLUMN {col} TEXT")

            add_column(conn, "customer_vouchers", "hotspot_password")
            for col in ("next_attempt_at", "locked_at", "idempotent_key"):
                add_column(conn, "notification_outbox", col)
            conn.execute("CREATE INDEX IF NOT EXISTS ix_outbox_idempotent ON notification_outbox (idempotent_key)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS order_retrieval_tokens (
                    order_id TEXT PRIMARY KEY,
                    retrieval_token TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS ix_retrieval_tokens_token ON order_retrieval_tokens (retrieval_token)")




    # -------------------------------------------------------------------------

    # ORDER REPOSITORY

    # -------------------------------------------------------------------------

    def save_order(self, order: OrderSnapshot):
        with self._get_connection() as conn:
            self._save_order_with_connection(conn, order)

    def create_order_if_unpaid_for_customer_package(
        self,
        order: OrderSnapshot,
    ) -> tuple[OrderSnapshot, bool]:
        clean_phone = "".join(filter(str.isdigit, order.customer_phone))
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT * FROM customer_orders
                   WHERE customer_phone = ? AND package_code = ?
                     AND payment_status IN ('UNPAID', 'WAITING_CONFIRMATION')
                     AND order_status = 'WAITING_PAYMENT'
                   ORDER BY created_at DESC, rowid DESC LIMIT 1""",
                (clean_phone, order.package_code),
            ).fetchone()
            if row:
                return self._row_to_order(row), False
            self._save_order_with_connection(conn, order)
        return order, True

    def _save_order_with_connection(self, conn: sqlite3.Connection, order: OrderSnapshot) -> None:
        cursor = conn.execute("PRAGMA table_info(customer_orders);")
        columns = [c[1] for c in cursor.fetchall()]
        has_payment_url = "payment_url" in columns

        if has_payment_url:
            conn.execute("""
                    INSERT INTO customer_orders (
                        order_id, customer_phone, package_code, package_name,
                        quota_mb, quota_bytes, duration_minutes, duration_seconds,
                        price_idr, max_devices, speed_mbps, ruijie_profile_id,
                        payment_status, order_status, created_at,
                        payment_method, va_number, payment_reference, payment_expired_at, payment_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(order_id) DO UPDATE SET
                        payment_status=excluded.payment_status,
                        order_status=excluded.order_status,
                        payment_method=coalesce(excluded.payment_method, customer_orders.payment_method),
                        va_number=coalesce(excluded.va_number, customer_orders.va_number),
                        payment_reference=coalesce(excluded.payment_reference, customer_orders.payment_reference),
                        payment_expired_at=coalesce(excluded.payment_expired_at, customer_orders.payment_expired_at),
                        payment_url=coalesce(excluded.payment_url, customer_orders.payment_url)
                """, (
                    order.order_id, order.customer_phone, order.package_code, order.package_name,
                    order.quota_mb, order.quota_bytes, order.duration_minutes, order.duration_seconds,
                    order.price_idr, order.max_devices, order.speed_mbps, order.ruijie_profile_id,
                    order.payment_status.value if hasattr(order.payment_status, "value") else str(order.payment_status),
                    order.order_status.value if hasattr(order.order_status, "value") else str(order.order_status),
                    order.created_at.isoformat(),
                    order.payment_method,
                    order.va_number,
                    order.payment_reference,
                    order.payment_expired_at,
                    getattr(order, "payment_url", None),
                ))
        else:
            conn.execute("""
                    INSERT INTO customer_orders (
                        order_id, customer_phone, package_code, package_name,
                        quota_mb, quota_bytes, duration_minutes, duration_seconds,
                        price_idr, max_devices, speed_mbps, ruijie_profile_id,
                        payment_status, order_status, created_at,
                        payment_method, va_number, payment_reference, payment_expired_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(order_id) DO UPDATE SET
                        payment_status=excluded.payment_status,
                        order_status=excluded.order_status,
                        payment_method=coalesce(excluded.payment_method, customer_orders.payment_method),
                        va_number=coalesce(excluded.va_number, customer_orders.va_number),
                        payment_reference=coalesce(excluded.payment_reference, customer_orders.payment_reference),
                        payment_expired_at=coalesce(excluded.payment_expired_at, customer_orders.payment_expired_at)
                """, (
                    order.order_id, order.customer_phone, order.package_code, order.package_name,
                    order.quota_mb, order.quota_bytes, order.duration_minutes, order.duration_seconds,
                    order.price_idr, order.max_devices, order.speed_mbps, order.ruijie_profile_id,
                    order.payment_status.value if hasattr(order.payment_status, "value") else str(order.payment_status),
                    order.order_status.value if hasattr(order.order_status, "value") else str(order.order_status),
                    order.created_at.isoformat(),
                    order.payment_method,
                    order.va_number,
                    order.payment_reference,
                    order.payment_expired_at,
                ))

        is_cancelled_or_expired = (
            order.order_status == OrderStatus.CANCELLED
            or getattr(order.payment_status, "value", str(order.payment_status)) in ("EXPIRED", "FAILED")
        )
        is_verified_paid = (
            order.order_status in (OrderStatus.PAID, OrderStatus.FULFILLED)
            or getattr(order.payment_status, "value", str(order.payment_status)) in ("PAID", "SUCCESS", "SETTLED")
        )
        if is_cancelled_or_expired and not is_verified_paid:
            try:
                res_row = conn.execute(
                    "SELECT inventory_id, package_code FROM real_voucher_inventory WHERE assigned_order_id = ? AND status = 'RESERVED'",
                    (order.order_id,)
                ).fetchone()
                if res_row:
                    now_iso = datetime.now(timezone.utc).isoformat()
                    conn.execute(
                        "UPDATE real_voucher_inventory SET status = 'AVAILABLE', assigned_order_id = NULL, assigned_phone = NULL, reserved_at = NULL WHERE inventory_id = ?",
                        (res_row["inventory_id"],)
                    )
                    ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                    conn.execute("""
                            INSERT INTO inventory_audit_ledger (
                                ledger_id, inventory_id, package_code, action,
                                before_status, after_status, order_id, reason, created_at
                            ) VALUES (?, ?, ?, 'RELEASE', 'RESERVED', 'AVAILABLE', ?, ?, ?)
                        """, (ledger_id, res_row["inventory_id"], res_row["package_code"], order.order_id, f"ORDER_{order.order_status.value}", now_iso))
            except sqlite3.OperationalError:
                pass

    def release_reservation_for_order(self, order_id: str, reason: str = "ORDER_CANCELLED_OR_EXPIRED") -> bool:
        """Releases any active RESERVED inventory voucher for an order back to AVAILABLE."""
        try:
            with self._get_connection() as conn:
                # Invariant: Never release reservation if order is verified paid or fulfilled
                order_row = conn.execute(
                    "SELECT order_status, payment_status FROM customer_orders WHERE order_id = ?",
                    (order_id,)
                ).fetchone()
                if order_row:
                    order_status = str(order_row["order_status"] or "").upper()
                    payment_status = str(order_row["payment_status"] or "").upper()
                    if order_status in ("PAID", "FULFILLED", "ACTIVE", "COMPLETED") or payment_status in ("PAID", "SUCCESS", "SETTLED"):
                        logger.warning(
                            f"Refusing to release reservation for order {order_id}: order is verified PAID/FULFILLED (order_status={order_status}, payment_status={payment_status})"
                        )
                        return False

                res_row = conn.execute(
                    "SELECT inventory_id, package_code FROM real_voucher_inventory WHERE assigned_order_id = ? AND status = 'RESERVED'",
                    (order_id,)
                ).fetchone()
                if not res_row:
                    return False
                now_iso = datetime.now(timezone.utc).isoformat()
                res = conn.execute(
                    "UPDATE real_voucher_inventory SET status = 'AVAILABLE', assigned_order_id = NULL, assigned_phone = NULL, reserved_at = NULL WHERE inventory_id = ? AND status = 'RESERVED'",
                    (res_row["inventory_id"],)
                )
                if res.rowcount > 0:
                    ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                    conn.execute("""
                        INSERT INTO inventory_audit_ledger (
                            ledger_id, inventory_id, package_code, action,
                            before_status, after_status, order_id, reason, created_at
                        ) VALUES (?, ?, ?, 'RELEASE', 'RESERVED', 'AVAILABLE', ?, ?, ?)
                    """, (ledger_id, res_row["inventory_id"], res_row["package_code"], order_id, reason, now_iso))
                    return True
                return False
        except sqlite3.OperationalError:
            return False

    def get_order(self, order_id: str) -> OrderSnapshot | None:

        with self._get_connection() as conn:

            row = conn.execute("SELECT * FROM customer_orders WHERE order_id = ?", (order_id,)).fetchone()

            if not row:

                return None

            return self._row_to_order(row)



    def get_latest_order_for_customer(self, customer_phone: str) -> OrderSnapshot | None:

        clean = "".join(filter(str.isdigit, customer_phone))

        with self._get_connection() as conn:

            row = conn.execute(

                "SELECT * FROM customer_orders WHERE customer_phone = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",

                (clean,)

            ).fetchone()

            if not row:

                return None

            return self._row_to_order(row)

    def create_order_retrieval_token(self, order_id: str, ttl_seconds: int = 86400) -> tuple[str, str]:
        """Generates and persists a cryptographically secure retrieval token for an order.
        
        Returns: (retrieval_token, expires_at_iso)
        """
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()
        created_at = now.isoformat()
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO order_retrieval_tokens (order_id, retrieval_token, expires_at, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    retrieval_token=excluded.retrieval_token,
                    expires_at=excluded.expires_at,
                    created_at=excluded.created_at
            """, (order_id, token, expires_at, created_at))
        return token, expires_at

    def validate_order_retrieval_token(self, order_id: str, token: str | None) -> tuple[bool, str]:
        """Validates a retrieval token against the order's stored token.
        
        Returns: (is_valid, reason)
        """
        if not token or not str(token).strip():
            return False, "TOKEN_MISSING"
        with self._get_connection() as conn:
            row = conn.execute("""
                SELECT retrieval_token, expires_at FROM order_retrieval_tokens
                WHERE order_id = ?
            """, (order_id,)).fetchone()
            if not row:
                return False, "TOKEN_NOT_FOUND"
            expected_token = row["retrieval_token"]
            expires_at_str = row["expires_at"]
            if not hmac.compare_digest(str(token).strip(), str(expected_token)):
                return False, "TOKEN_MISMATCH"
            try:
                exp_dt = datetime.fromisoformat(expires_at_str)
                if datetime.now(timezone.utc) > exp_dt:
                    return False, "TOKEN_EXPIRED"
            except Exception:
                return False, "INVALID_EXPIRATION"
            return True, "VALID"

    def get_order_by_retrieval_token(self, token: str | None) -> tuple[OrderSnapshot | None, str]:
        """Finds an order by its retrieval token with expiration validation."""
        if not token or not str(token).strip():
            return None, "TOKEN_MISSING"
        with self._get_connection() as conn:
            row = conn.execute("""
                SELECT order_id, expires_at FROM order_retrieval_tokens
                WHERE retrieval_token = ?
            """, (str(token).strip(),)).fetchone()
            if not row:
                return None, "TOKEN_NOT_FOUND"
            expires_at_str = row["expires_at"]
            try:
                exp_dt = datetime.fromisoformat(expires_at_str)
                if datetime.now(timezone.utc) > exp_dt:
                    return None, "TOKEN_EXPIRED"
            except Exception:
                return None, "INVALID_EXPIRATION"
            order = self.get_order(row["order_id"])
            return order, "VALID"

    def get_last_successful_order(self, customer_phone: str) -> OrderSnapshot | None:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            row = conn.execute(
                """SELECT * FROM customer_orders
                   WHERE customer_phone = ? AND order_status IN ('PAID', 'FULFILLED')
                   ORDER BY created_at DESC, rowid DESC LIMIT 1""",
                (clean,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_order(row)




    def get_orders_for_customer(self, customer_phone: str, limit: int = 5) -> list[OrderSnapshot]:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            rows = conn.execute(
                """SELECT * FROM customer_orders
                   WHERE customer_phone = ?
                   ORDER BY created_at DESC, rowid DESC LIMIT ?""",
                (clean, limit),
            ).fetchall()
            return [self._row_to_order(row) for row in rows]

    def get_unpaid_order_for_customer_package(
        self,
        customer_phone: str,
        package_code: str,
    ) -> OrderSnapshot | None:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            row = conn.execute(
                """SELECT * FROM customer_orders
                   WHERE customer_phone = ? AND package_code = ?
                     AND payment_status = 'UNPAID' AND order_status = 'WAITING_PAYMENT'
                   ORDER BY created_at DESC, rowid DESC LIMIT 1""",
                (clean, package_code),
            ).fetchone()
            return self._row_to_order(row) if row else None

    def _row_to_order(self, row: sqlite3.Row) -> OrderSnapshot:

        return OrderSnapshot(

            order_id=row["order_id"],

            customer_phone=row["customer_phone"],

            package_code=row["package_code"],

            package_name=row["package_name"],

            quota_mb=row["quota_mb"],

            quota_bytes=row["quota_bytes"],

            duration_minutes=row["duration_minutes"],

            duration_seconds=row["duration_seconds"],

            price_idr=row["price_idr"],

            max_devices=row["max_devices"],

            speed_mbps=row["speed_mbps"],

            ruijie_profile_id=row["ruijie_profile_id"],

            payment_status=PaymentStatus(row["payment_status"]) if row["payment_status"] in PaymentStatus._value2member_map_ else PaymentStatus.PENDING,

            order_status=OrderStatus(row["order_status"]) if row["order_status"] in OrderStatus._value2member_map_ else OrderStatus.PENDING_PAYMENT,

            created_at=datetime.fromisoformat(row["created_at"]),

            payment_method=row["payment_method"] if "payment_method" in row.keys() else None,

            va_number=row["va_number"] if "va_number" in row.keys() else None,

            payment_reference=row["payment_reference"] if "payment_reference" in row.keys() else None,

            payment_expired_at=row["payment_expired_at"] if "payment_expired_at" in row.keys() else None,

            payment_url=row["payment_url"] if "payment_url" in row.keys() else None,

        )



    # -------------------------------------------------------------------------

    # VOUCHER REPOSITORY

    # -------------------------------------------------------------------------

    def save_voucher(self, voucher: VoucherSnapshot, customer_phone: str, order_id: str):

        clean = "".join(filter(str.isdigit, customer_phone))

        bound_json = json.dumps(voucher.bound_devices)

        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(customer_vouchers)").fetchall()}
            if "hotspot_password" in cols:
                conn.execute("""
                    INSERT INTO customer_vouchers (
                        code, order_id, customer_phone, package_code,
                        quota_mb, quota_bytes, duration_minutes, duration_seconds,
                        max_devices, expires_at_iso, quota_remaining_mb, bound_devices,
                        status, created_at, hotspot_password
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(code) DO UPDATE SET
                        quota_remaining_mb=excluded.quota_remaining_mb,
                        bound_devices=excluded.bound_devices,
                        status=excluded.status,
                        expires_at_iso=excluded.expires_at_iso,
                        hotspot_password=coalesce(excluded.hotspot_password, customer_vouchers.hotspot_password)
                """, (
                    voucher.code.strip().upper(), order_id, clean, voucher.package_code,
                    voucher.quota_mb, voucher.quota_bytes, voucher.duration_minutes, voucher.duration_seconds,
                    voucher.max_devices, voucher.expires_at_iso, voucher.quota_remaining_mb, bound_json,
                    voucher.status, voucher.created_at.isoformat(), getattr(voucher, "hotspot_password", "")
                ))
            else:
                conn.execute("""
                    INSERT INTO customer_vouchers (
                        code, order_id, customer_phone, package_code,
                        quota_mb, quota_bytes, duration_minutes, duration_seconds,
                        max_devices, expires_at_iso, quota_remaining_mb, bound_devices,
                        status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(code) DO UPDATE SET
                        quota_remaining_mb=excluded.quota_remaining_mb,
                        bound_devices=excluded.bound_devices,
                        status=excluded.status
                """, (
                    voucher.code.strip().upper(), order_id, clean, voucher.package_code,
                    voucher.quota_mb, voucher.quota_bytes, voucher.duration_minutes, voucher.duration_seconds,
                    voucher.max_devices, voucher.expires_at_iso, voucher.quota_remaining_mb, bound_json,
                    voucher.status, voucher.created_at.isoformat(),
                ))



    def get_voucher(self, code: str) -> VoucherSnapshot | None:

        with self._get_connection() as conn:

            row = conn.execute("SELECT * FROM customer_vouchers WHERE code = ?", (code.strip().upper(),)).fetchone()

            if not row:

                return None

            return self._row_to_voucher(row)



    def remove_bound_mac_from_voucher(self, voucher_code: str, mac_address: str) -> bool:

        clean_code = voucher_code.strip().upper()

        clean_mac = mac_address.strip().upper()

        with self._get_connection() as conn:

            row = conn.execute("SELECT bound_devices FROM customer_vouchers WHERE code = ?", (clean_code,)).fetchone()

            if not row:

                return False

            bound = json.loads(row["bound_devices"]) if row["bound_devices"] else []

            if any(m.strip().upper() == clean_mac for m in bound):

                new_bound = [m for m in bound if m.strip().upper() != clean_mac]

                conn.execute(

                    "UPDATE customer_vouchers SET bound_devices = ? WHERE code = ?",

                    (json.dumps(new_bound), clean_code),

                )

                return True

            return False



    def get_voucher_by_order_id(self, order_id: str) -> VoucherSnapshot | None:

        with self._get_connection() as conn:

            row = conn.execute("SELECT * FROM customer_vouchers WHERE order_id = ?", (order_id,)).fetchone()

            if not row:

                return None

            return self._row_to_voucher(row)



    def get_active_vouchers_for_customer(self, customer_phone: str) -> list[VoucherSnapshot]:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM customer_vouchers WHERE customer_phone = ? AND status = 'ACTIVE' ORDER BY created_at DESC",
                (clean,)
            ).fetchall()
            return [self._row_to_voucher(r) for r in rows]

    def get_all_vouchers_for_customer(self, customer_phone: str) -> list[VoucherSnapshot]:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM customer_vouchers
                WHERE customer_phone = ?
                ORDER BY
                    CASE
                        WHEN status = 'ACTIVE' THEN 0
                        WHEN status = 'QUEUED' THEN 1
                        ELSE 2
                    END,
                    created_at DESC
                """,
                (clean,)
            ).fetchall()
            return [self._row_to_voucher(r) for r in rows]

    def get_voucher_by_code_and_phone(self, voucher_code: str, customer_phone: str) -> VoucherSnapshot | None:
        clean = "".join(filter(str.isdigit, customer_phone))
        clean_code = voucher_code.strip().upper()
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM customer_vouchers WHERE code = ? AND customer_phone = ?",
                (clean_code, clean)
            ).fetchone()
            if not row:
                return None
            return self._row_to_voucher(row)



    def get_all_active_vouchers(self) -> list[tuple[str, VoucherSnapshot]]:

        with self._get_connection() as conn:

            rows = conn.execute(

                "SELECT * FROM customer_vouchers WHERE status = 'ACTIVE' ORDER BY created_at DESC"

            ).fetchall()

            return [(r["customer_phone"], self._row_to_voucher(r)) for r in rows]



    def _row_to_voucher(self, row: sqlite3.Row) -> VoucherSnapshot:
        bound = json.loads(row["bound_devices"]) if row["bound_devices"] else []
        pw = row["hotspot_password"] if "hotspot_password" in row.keys() and row["hotspot_password"] else ""
        oid = row["order_id"] if "order_id" in row.keys() and row["order_id"] else None
        return VoucherSnapshot(
            code=row["code"],
            package_code=row["package_code"],
            quota_mb=row["quota_mb"],
            quota_bytes=row["quota_bytes"],
            duration_minutes=row["duration_minutes"],
            duration_seconds=row["duration_seconds"],
            max_devices=row["max_devices"],
            expires_at_iso=row["expires_at_iso"],
            quota_remaining_mb=row["quota_remaining_mb"],
            bound_devices=bound,
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
            hotspot_password=pw,
            order_id=oid,
        )



    # -------------------------------------------------------------------------

    # UNBIND REQUESTS & OPERATOR LIFECYCLE

    # -------------------------------------------------------------------------

    def create_unbind_request(

        self,

        customer_phone: str,

        voucher_code: str,

        mac_address: str,

        action_token: str,

        status: str = UnbindTicketStatus.UNBIND_REQUESTED,

        notes: str = "",

        operator_id: str | None = None,

    ) -> str:

        clean = "".join(filter(str.isdigit, customer_phone))

        clean_mac = mac_address.strip().upper()

        clean_voucher = voucher_code.strip().upper()

        now_iso = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:

            existing_open = conn.execute(

                """

                SELECT request_id FROM device_unbind_requests

                WHERE voucher_code = ? AND mac_address = ?

                  AND status IN ('UNBIND_REQUESTED', 'UNBIND_PROCESSING', 'PENDING_VERIFICATION')

                ORDER BY created_at DESC LIMIT 1

                """,

                (clean_voucher, clean_mac),

            ).fetchone()

            if existing_open:

                return existing_open["request_id"]

            base_req_id = f"UNB-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{clean_mac.replace(':', '')[-4:]}"

            req_id = base_req_id

            collision = conn.execute(

                "SELECT 1 FROM device_unbind_requests WHERE request_id = ?",

                (req_id,),

            ).fetchone()

            if collision:

                req_id = f"{base_req_id}-{uuid.uuid4().hex[:4].upper()}"

            conn.execute("""

                INSERT INTO device_unbind_requests (

                    request_id, customer_phone, voucher_code, mac_address,

                    action_token, status, created_at, notes, operator_id, verified_at

                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)

            """, (req_id, clean, clean_voucher, clean_mac, action_token, status, now_iso, notes, operator_id))

        return req_id



    def resolve_unbind_request(self, request_id: str, new_status: str, notes: str = ""):

        now_iso = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:

            conn.execute("""

                UPDATE device_unbind_requests

                SET status = ?, resolved_at = ?, notes = notes || ' | ' || ?

                WHERE request_id = ?

            """, (new_status, now_iso, notes, request_id))



    def get_unbind_requests(self, customer_phone: str) -> list[dict]:

        clean = "".join(filter(str.isdigit, customer_phone))

        with self._get_connection() as conn:

            rows = conn.execute(

                "SELECT * FROM device_unbind_requests WHERE customer_phone = ? ORDER BY created_at DESC",

                (clean,)

            ).fetchall()

            return [dict(r) for r in rows]



    def get_unbind_request_by_id(self, request_id: str) -> dict | None:

        with self._get_connection() as conn:

            row = conn.execute("SELECT * FROM device_unbind_requests WHERE request_id = ?", (request_id,)).fetchone()

            return dict(row) if row else None



    def get_unbind_requests_by_status(self, status: str | None = None) -> list[dict]:

        with self._get_connection() as conn:

            if status:

                rows = conn.execute(

                    "SELECT * FROM device_unbind_requests WHERE status = ? ORDER BY created_at DESC",

                    (status,)

                ).fetchall()

            else:

                rows = conn.execute("SELECT * FROM device_unbind_requests ORDER BY created_at DESC").fetchall()

            return [dict(r) for r in rows]



    def operator_start_processing_unbind(self, request_id: str, operator_id: str, notes: str = "") -> dict:

        """Transitions ticket to UNBIND_PROCESSING and attaches operator identifier."""

        req = self.get_unbind_request_by_id(request_id)

        if not req:

            raise ValueError(f"Permintaan unbind {request_id} tidak ditemukan.")

        with self._get_connection() as conn:

            existing_notes = req["notes"] or ""

            proc_note = f"Processing started by {operator_id}"

            if notes:

                proc_note += f": {notes}"

            combined_notes = f"{existing_notes} | {proc_note}" if existing_notes else proc_note

            conn.execute("""

                UPDATE device_unbind_requests

                SET status = ?, operator_id = ?, notes = ?

                WHERE request_id = ?

            """, (UnbindTicketStatus.UNBIND_PROCESSING, operator_id, combined_notes, request_id))

        return self.get_unbind_request_by_id(request_id)



    def operator_verify_and_complete_unbind(
        self,
        request_id: str,
        operator_id: str,
        ruijie_telemetry_macs: list[str] | None = None,
        notes: str = "",
        verification_mode: str = "AUTO",
        telemetry_voucher_code: str | None = None,
        telemetry_timestamp: float | None = None,
    ) -> tuple[bool, str, dict]:
        """Verifies target MAC against authoritative Ruijie Cloud telemetry.

        Distinguishes between:
        - API_VERIFIED: Requires non-empty, non-stale telemetry proving voucher & MAC detached.
        - MANUAL_REVIEWED: Operator manually detached in Ruijie Web Dashboard.
        - AUTO: Backward-compatible completion mode for automated testing harnesses.

        If target MAC is still reported by Ruijie telemetry:
        - Maintains PENDING_VERIFICATION status.
        - Does NOT mutate local MAC data.
        - Returns (False, error_message, request_dict).
        """
        req = self.get_unbind_request_by_id(request_id)
        if not req:
            raise ValueError(f"Permintaan unbind {request_id} tidak ditemukan.")

        target_mac = req["mac_address"].strip().upper()
        norm_ruijie_macs = [m.strip().upper() for m in (ruijie_telemetry_macs or [])]
        now_iso = datetime.now(timezone.utc).isoformat()
        existing_notes = req["notes"] or ""

        # Validate telemetry freshness if timestamp provided
        if telemetry_timestamp is not None:
            if time.time() - float(telemetry_timestamp) > 300.0:
                fail_msg = "Data telemetri kedaluwarsa (>300 detik). Harap ambil telemetri terbaru dari Ruijie Cloud."
                return (False, fail_msg, req)

        # Validate voucher correlation if provided
        if telemetry_voucher_code is not None:
            if req["voucher_code"].strip().upper() != telemetry_voucher_code.strip().upper():
                fail_msg = f"Telemetri voucher tidak cocok: target {req['voucher_code']} vs {telemetry_voucher_code}."
                return (False, fail_msg, req)

        # In strict API_VERIFIED mode, empty telemetry cannot be accepted as proof
        if verification_mode == "API_VERIFIED" and not ruijie_telemetry_macs:
            fail_msg = "Mode API_VERIFIED memerlukan data telemetri non-kosong dari Ruijie Cloud. Jika verifikasi dilakukan manual via web console Ruijie, gunakan mode 'MANUAL_REVIEWED'."
            return (False, fail_msg, req)

        # Ruijie Cloud is the authoritative Source of Truth
        if target_mac in norm_ruijie_macs:
            fail_msg = f"Target MAC {target_mac} masih aktif pada Ruijie Cloud. Status diubah ke PENDING_VERIFICATION."
            new_note = f"Telemetry verification FAILED: {target_mac} still bound on Ruijie Cloud"
            if notes:
                new_note += f" ({notes})"
            combined_notes = f"{existing_notes} | {new_note}" if existing_notes else new_note
            with self._get_connection() as conn:
                conn.execute("""
                    UPDATE device_unbind_requests
                    SET status = ?, operator_id = ?, notes = ?
                    WHERE request_id = ?
                """, (UnbindTicketStatus.PENDING_VERIFICATION, operator_id, combined_notes, request_id))
            updated = self.get_unbind_request_by_id(request_id)
            return (False, fail_msg, updated)

        # Determine authoritative completion status
        if verification_mode == "MANUAL_REVIEWED":
            final_status = UnbindTicketStatus.MANUAL_REVIEWED
            succ_msg = f"Verifikasi manual selesai: Operator {operator_id} mengonfirmasi MAC {target_mac} telah dilepas via Ruijie Web Console. Status MANUAL_REVIEWED."
            new_note = f"Manually reviewed & detached in Ruijie Web Dashboard by {operator_id}"
        elif verification_mode == "API_VERIFIED":
            final_status = UnbindTicketStatus.COMPLETED_VERIFIED
            succ_msg = f"Verifikasi API berhasil: MAC {target_mac} terbukti absen dari telemetri Ruijie Cloud. Status COMPLETED_VERIFIED (API_VERIFIED)."
            new_note = f"Telemetry verified detached via Ruijie API by {operator_id}"
        else:
            final_status = UnbindTicketStatus.COMPLETED_VERIFIED
            succ_msg = f"Verifikasi berhasil: MAC {target_mac} telah terlepas dari Ruijie Cloud. Status COMPLETED_VERIFIED."
            new_note = f"Telemetry verified detached by {operator_id}"

        if notes:
            new_note += f" ({notes})"
        combined_notes = f"{existing_notes} | {new_note}" if existing_notes else new_note
        with self._get_connection() as conn:
            conn.execute("""
                UPDATE device_unbind_requests
                SET status = ?, operator_id = ?, resolved_at = ?, verified_at = ?, notes = ?
                WHERE request_id = ?
            """, (final_status, operator_id, now_iso, now_iso, combined_notes, request_id))

        # Synchronize local vault with verified Ruijie status
        self.remove_bound_mac_from_voucher(req["voucher_code"], req["mac_address"])
        updated = self.get_unbind_request_by_id(request_id)
        return (True, succ_msg, updated)

    def operator_reject_unbind(self, request_id: str, operator_id: str, reason: str = "") -> dict:

        req = self.get_unbind_request_by_id(request_id)

        if not req:

            raise ValueError(f"Permintaan unbind {request_id} tidak ditemukan.")

        now_iso = datetime.now(timezone.utc).isoformat()

        existing_notes = req["notes"] or ""

        reject_note = f"Rejected by {operator_id}: {reason}" if reason else f"Rejected by {operator_id}"

        combined_notes = f"{existing_notes} | {reject_note}" if existing_notes else reject_note

        with self._get_connection() as conn:

            conn.execute("""

                UPDATE device_unbind_requests

                SET status = ?, operator_id = ?, resolved_at = ?, notes = ?

                WHERE request_id = ?

            """, (UnbindTicketStatus.REJECTED, operator_id, now_iso, combined_notes, request_id))

        return self.get_unbind_request_by_id(request_id)



    # -------------------------------------------------------------------------

    # DURABLE CROSS-PROCESS RATE LIMITING (SLIDING WINDOW)

    # -------------------------------------------------------------------------

    def is_voucher_rate_limited(self, phone: str, max_attempts: int = 5, window_seconds: float = 900.0) -> bool:

        clean = "".join(filter(str.isdigit, phone))

        cutoff = time.time() - window_seconds

        with self._get_connection() as conn:

            row = conn.execute(

                "SELECT COUNT(*) as cnt FROM voucher_attempt_logs WHERE phone = ? AND success = 0 AND attempt_time >= ?",

                (clean, cutoff),

            ).fetchone()

            return (row["cnt"] if row else 0) >= max_attempts



    def record_voucher_failed_attempt(

        self, phone: str, voucher_code: str = "", max_attempts: int = 5, window_seconds: float = 900.0

    ) -> int:

        clean = "".join(filter(str.isdigit, phone))

        now = time.time()

        cutoff = now - window_seconds

        with self._get_connection() as conn:

            conn.execute(

                "INSERT INTO voucher_attempt_logs (phone, voucher_code, attempt_time, success) VALUES (?, ?, ?, 0)",

                (clean, voucher_code.strip().upper(), now),

            )

            row = conn.execute(

                "SELECT COUNT(*) as cnt FROM voucher_attempt_logs WHERE phone = ? AND success = 0 AND attempt_time >= ?",

                (clean, cutoff),

            ).fetchone()

            cnt = row["cnt"] if row else 0

            return max(0, max_attempts - cnt)



    def reset_voucher_attempts(self, phone: str):

        clean = "".join(filter(str.isdigit, phone))

        with self._get_connection() as conn:

            conn.execute("DELETE FROM voucher_attempt_logs WHERE phone = ?", (clean,))



    # -------------------------------------------------------------------------

    # MULTI-WORKER DATABASE CONCURRENCY LOCK WITH TTL

    # -------------------------------------------------------------------------

    @contextmanager

    def acquire_voucher_concurrency_lock(self, voucher_code: str, lock_id: str | None = None, ttl_seconds: float = 30.0):

        clean = (voucher_code or "").strip().upper()

        worker_id = lock_id or f"worker-{os.getpid()}-{uuid.uuid4().hex[:6]}"

        now = time.time()

        expires_at = now + ttl_seconds

        acquired = False



        with self._get_connection() as conn:

            # Purge expired locks

            conn.execute("DELETE FROM voucher_concurrency_locks WHERE voucher_code = ? AND expires_at < ?", (clean, now))

            try:

                conn.execute(

                    "INSERT INTO voucher_concurrency_locks (voucher_code, locked_by, locked_at, expires_at) VALUES (?, ?, ?, ?)",

                    (clean, worker_id, now, expires_at),

                )

                acquired = True

            except sqlite3.IntegrityError:

                acquired = False



        try:

            yield acquired

        finally:

            if acquired:

                with self._get_connection() as conn:

                    conn.execute(

                        "DELETE FROM voucher_concurrency_locks WHERE voucher_code = ? AND locked_by = ?",

                        (clean, worker_id),

                    )



    # -------------------------------------------------------------------------

    # NOTIFICATION PREFERENCES & REMINDERS LEDGER

    # -------------------------------------------------------------------------

    def set_notification_preference(self, customer_phone: str, opt_in: bool):

        clean = "".join(filter(str.isdigit, customer_phone))

        now_iso = datetime.now(timezone.utc).isoformat()

        val = 1 if opt_in else 0

        with self._get_connection() as conn:

            conn.execute("""

                INSERT INTO notification_preferences (customer_phone, low_quota_opt_in, expiry_opt_in, updated_at)

                VALUES (?, ?, ?, ?)

                ON CONFLICT(customer_phone) DO UPDATE SET

                    low_quota_opt_in=excluded.low_quota_opt_in,

                    expiry_opt_in=excluded.expiry_opt_in,

                    updated_at=excluded.updated_at

            """, (clean, val, val, now_iso))



    def is_notification_opted_in(self, customer_phone: str) -> bool:

        clean = "".join(filter(str.isdigit, customer_phone))

        with self._get_connection() as conn:

            row = conn.execute(

                "SELECT low_quota_opt_in FROM notification_preferences WHERE customer_phone = ?",

                (clean,)

            ).fetchone()

            if not row:

                return True  # Default is opt-in for transactional WiFi service reminders

            return bool(row["low_quota_opt_in"])



    def record_reminder_sent(self, reminder_key: str, voucher_code: str, customer_phone: str, reminder_type: str) -> bool:

        clean = "".join(filter(str.isdigit, customer_phone))

        now_iso = datetime.now(timezone.utc).isoformat()

        try:

            with self._get_connection() as conn:

                conn.execute("""

                    INSERT INTO reminders_sent_ledger (reminder_key, voucher_code, customer_phone, reminder_type, sent_at)

                    VALUES (?, ?, ?, ?, ?)

                """, (reminder_key, voucher_code, clean, reminder_type, now_iso))

            return True

        except sqlite3.IntegrityError:

            return False  # Already sent, duplicate suppressed!



    def is_reminder_already_sent(self, reminder_key: str) -> bool:

        with self._get_connection() as conn:

            row = conn.execute("SELECT 1 FROM reminders_sent_ledger WHERE reminder_key = ?", (reminder_key,)).fetchone()

            return row is not None



    # -------------------------------------------------------------------------
    # RENEWAL QUEUE REPOSITORY
    # -------------------------------------------------------------------------
    def queue_voucher_renewal(
        self,
        queue_id: str,
        order_id: str,
        customer_phone: str,
        package_code: str,
        voucher_code: str,
    ) -> None:
        clean = "".join(filter(str.isdigit, customer_phone))
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO voucher_renewal_queue (
                    queue_id, order_id, customer_phone, package_code, voucher_code, status, queued_at
                ) VALUES (?, ?, ?, ?, ?, 'QUEUED', ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    voucher_code=excluded.voucher_code,
                    status=excluded.status
            """, (queue_id, order_id, clean, package_code, voucher_code.strip().upper(), now_iso))

    def get_queued_renewals(self, customer_phone: str) -> list[dict[str, Any]]:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            rows = conn.execute("""
                SELECT * FROM voucher_renewal_queue
                WHERE customer_phone = ? AND status = 'QUEUED'
                ORDER BY queued_at ASC
            """, (clean,)).fetchall()
            return [dict(r) for r in rows]

    def activate_queued_renewal(self, queue_id: str) -> bool:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            res = conn.execute("""
                UPDATE voucher_renewal_queue
                SET status = 'ACTIVATED', activated_at = ?
                WHERE queue_id = ? AND status = 'QUEUED'
            """, (now_iso, queue_id))
            return res.rowcount > 0

    @staticmethod
    def _is_voucher_expired(expires_at_iso: str, now_utc: datetime | None = None) -> bool:
        now_ref = now_utc or datetime.now(timezone.utc)
        try:
            if "WIB" in expires_at_iso:
                clean_str = expires_at_iso.replace(" WIB", "").strip()
                wib_dt = datetime.strptime(clean_str, "%d-%m-%Y %H:%M")
                exp_dt = wib_dt.replace(tzinfo=timezone(timedelta(hours=7)))
            else:
                exp_dt = datetime.fromisoformat(expires_at_iso)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            return exp_dt <= now_ref
        except Exception:
            return False

    def activate_next_queued_renewal(
        self,
        customer_phone: str,
        now_utc: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Promotes the oldest queued renewal if no live un-expired active voucher exists."""
        clean = "".join(filter(str.isdigit, customer_phone))
        now_ref = now_utc or datetime.now(timezone.utc)
        now_iso = now_ref.isoformat()
        with self._get_connection() as conn:
            active_rows = conn.execute(
                "SELECT code, expires_at_iso, quota_remaining_mb FROM customer_vouchers WHERE customer_phone = ? AND status = 'ACTIVE'",
                (clean,),
            ).fetchall()
            has_live_active = False
            for r in active_rows:
                if int(r["quota_remaining_mb"] or 0) <= 0 or self._is_voucher_expired(r["expires_at_iso"], now_utc=now_ref):
                    conn.execute(
                        "UPDATE customer_vouchers SET status = 'EXPIRED' WHERE code = ?",
                        (r["code"],),
                    )
                else:
                    has_live_active = True

            if has_live_active:
                return None

            q_row = conn.execute("""
                SELECT * FROM voucher_renewal_queue
                WHERE customer_phone = ? AND status = 'QUEUED'
                ORDER BY queued_at ASC
                LIMIT 1
            """, (clean,)).fetchone()
            if not q_row:
                return None

            v_row = conn.execute(
                "SELECT duration_minutes FROM customer_vouchers WHERE code = ?",
                (q_row["voucher_code"],),
            ).fetchone()
            duration_mins = int(v_row["duration_minutes"]) if v_row else 480
            wib_tz = timezone(timedelta(hours=7))
            new_exp_iso = (now_ref.astimezone(wib_tz) + timedelta(minutes=duration_mins)).strftime("%d-%m-%Y %H:%M WIB")

            conn.execute("""
                UPDATE voucher_renewal_queue
                SET status = 'ACTIVATED', activated_at = ?
                WHERE queue_id = ? AND status = 'QUEUED'
            """, (now_iso, q_row["queue_id"]))
            conn.execute("""
                UPDATE customer_vouchers
                SET status = 'ACTIVE', expires_at_iso = ?
                WHERE code = ?
            """, (new_exp_iso, q_row["voucher_code"]))

        outbox_id = self.enqueue_notification(
            customer_phone=clean,
            notification_type="RENEWAL_ACTIVATED",
            payload={
                "order_id": q_row["order_id"],
                "queue_id": q_row["queue_id"],
                "voucher_code": q_row["voucher_code"],
                "package_code": q_row["package_code"],
                "expires_at_iso": new_exp_iso,
                "message": (
                    f"Voucher perpanjangan Anda ({q_row['package_code']}) telah AKTIF!\n"
                    f"Kode Voucher: `{q_row['voucher_code']}`\n"
                    f"Masa berlaku hingga: {new_exp_iso}"
                ),
            },
        )
        return {
            "queue_id": q_row["queue_id"],
            "order_id": q_row["order_id"],
            "voucher_code": q_row["voucher_code"],
            "expires_at_iso": new_exp_iso,
            "outbox_id": outbox_id,
        }

    def process_due_renewal_activations(self, now_utc: datetime | None = None) -> int:
        with self._get_connection() as conn:
            phones = [
                r["customer_phone"]
                for r in conn.execute("SELECT DISTINCT customer_phone FROM voucher_renewal_queue WHERE status = 'QUEUED'").fetchall()
            ]
        activated = 0
        for phone in phones:
            if self.activate_next_queued_renewal(phone, now_utc=now_utc):
                activated += 1
        return activated

    @contextmanager
    def acquire_order_concurrency_lock(self, order_id: str, timeout_seconds: float = 5.0, ttl_seconds: float = 30.0):
        """Blocking database-backed critical section lock keyed by order_id."""
        lock_key = f"ORDER_LOCK:{(order_id or '').strip()}"
        worker_id = f"ord-{os.getpid()}-{threading.get_ident()}-{uuid.uuid4().hex[:6]}"
        deadline = time.monotonic() + timeout_seconds
        acquired = False
        try:
            while True:
                now = time.time()
                expires_at = now + ttl_seconds
                try:
                    with self._get_connection() as conn:
                        conn.execute(
                            "DELETE FROM voucher_concurrency_locks WHERE voucher_code = ? AND expires_at < ?",
                            (lock_key, now),
                        )
                        conn.execute(
                            "INSERT INTO voucher_concurrency_locks (voucher_code, locked_by, locked_at, expires_at) VALUES (?, ?, ?, ?)",
                            (lock_key, worker_id, now, expires_at),
                        )
                        acquired = True
                        break
                except sqlite3.IntegrityError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Could not acquire concurrency lock for order {order_id}")
                    time.sleep(0.02)
            yield acquired
        finally:
            if acquired:
                try:
                    with self._get_connection() as conn:
                        conn.execute(
                            "DELETE FROM voucher_concurrency_locks WHERE voucher_code = ? AND locked_by = ?",
                            (lock_key, worker_id),
                        )
                except Exception:
                    pass

    # -------------------------------------------------------------------------
    # NOTIFICATION OUTBOX REPOSITORY
    # -------------------------------------------------------------------------
    def enqueue_notification(
        self,
        customer_phone: str,
        notification_type: str,
        payload: dict[str, Any],
    ) -> str:
        clean = "".join(filter(str.isdigit, customer_phone))
        now_iso = datetime.now(timezone.utc).isoformat()
        payload_str = json.dumps(payload)
        order_ref = payload.get("order_id") if isinstance(payload, dict) else None
        idempotent_key = f"{order_ref}:{notification_type}" if order_ref else None

        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            if idempotent_key and "idempotent_key" in cols:
                existing = conn.execute(
                    """
                    SELECT outbox_id FROM notification_outbox
                    WHERE idempotent_key = ? AND status != 'FAILED'
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (idempotent_key,),
                ).fetchone()
                if existing:
                    return existing["outbox_id"]

            outbox_id = f"NOX-{uuid.uuid4().hex[:12].upper()}"
            if "idempotent_key" in cols:
                conn.execute("""
                    INSERT INTO notification_outbox (
                        outbox_id, customer_phone, notification_type, payload_json, status, retry_count, created_at, idempotent_key
                    ) VALUES (?, ?, ?, ?, 'PENDING', 0, ?, ?)
                """, (outbox_id, clean, notification_type, payload_str, now_iso, idempotent_key))
            else:
                conn.execute("""
                    INSERT INTO notification_outbox (
                        outbox_id, customer_phone, notification_type, payload_json, status, retry_count, created_at
                    ) VALUES (?, ?, ?, ?, 'PENDING', 0, ?)
                """, (outbox_id, clean, notification_type, payload_str, now_iso))
        return outbox_id

    def get_pending_notifications(self, limit: int = 50, now_utc: datetime | None = None) -> list[dict[str, Any]]:
        now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            if "next_attempt_at" in cols:
                rows = conn.execute("""
                    SELECT * FROM notification_outbox
                    WHERE status = 'PENDING' AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
                    ORDER BY created_at ASC
                    LIMIT ?
                """, (now_iso, limit)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT * FROM notification_outbox
                    WHERE status = 'PENDING'
                    ORDER BY created_at ASC
                    LIMIT ?
                """, (limit,)).fetchall()
            results = []
            for r in rows:
                d = dict(r)
                try:
                    d["payload"] = json.loads(d.get("payload_json", "{}"))
                except Exception:
                    d["payload"] = {}
                results.append(d)
            return results

    def mark_notification_sent(self, outbox_id: str) -> bool:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            if "locked_at" in cols:
                res = conn.execute("""
                    UPDATE notification_outbox
                    SET status = 'SENT', sent_at = ?, locked_at = NULL
                    WHERE outbox_id = ?
                """, (now_iso, outbox_id))
            else:
                res = conn.execute("""
                    UPDATE notification_outbox
                    SET status = 'SENT', sent_at = ?
                    WHERE outbox_id = ?
                """, (now_iso, outbox_id))
            return res.rowcount > 0

    def mark_notification_failed(self, outbox_id: str, error: str) -> bool:
        with self._get_connection() as conn:
            res = conn.execute("""
                UPDATE notification_outbox
                SET status = 'FAILED', retry_count = retry_count + 1, last_error = ?
                WHERE outbox_id = ?
            """, (error[:500], outbox_id))
            return res.rowcount > 0

    def claim_pending_notification(self, outbox_id: str) -> bool:
        """Atomically transitions PENDING -> SENDING to prevent duplicate dispatch."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            if "locked_at" in cols:
                res = conn.execute("""
                    UPDATE notification_outbox
                    SET status = 'SENDING', locked_at = ?
                    WHERE outbox_id = ? AND status = 'PENDING'
                """, (now_iso, outbox_id))
            else:
                res = conn.execute("""
                    UPDATE notification_outbox
                    SET status = 'SENDING'
                    WHERE outbox_id = ? AND status = 'PENDING'
                """, (outbox_id,))
            return res.rowcount > 0

    def schedule_notification_retry(
        self,
        outbox_id: str,
        error: str,
        max_retries: int = 5,
        backoff_seconds: float | None = None,
    ) -> str:
        """Increments retry_count, sets exponential backoff next_attempt_at, or marks FAILED."""
        backoff_schedule = (0.0, 15.0, 60.0, 300.0, 900.0)
        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            row = conn.execute(
                "SELECT retry_count FROM notification_outbox WHERE outbox_id = ?",
                (outbox_id,),
            ).fetchone()
            current_retries = int(row["retry_count"]) if row else 0
            next_retries = current_retries + 1
            new_status = "FAILED" if next_retries >= max_retries else "PENDING"
            delay = backoff_schedule[min(current_retries, len(backoff_schedule) - 1)] if backoff_seconds is None else max(0.0, float(backoff_seconds))
            next_attempt_iso = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat() if new_status == "PENDING" else None
            if "next_attempt_at" in cols and "locked_at" in cols:
                conn.execute("""
                    UPDATE notification_outbox
                    SET status = ?, retry_count = ?, last_error = ?, next_attempt_at = ?, locked_at = NULL
                    WHERE outbox_id = ?
                """, (new_status, next_retries, error[:500], next_attempt_iso, outbox_id))
            else:
                conn.execute("""
                    UPDATE notification_outbox
                    SET status = ?, retry_count = ?, last_error = ?
                    WHERE outbox_id = ?
                """, (new_status, next_retries, error[:500], outbox_id))
            return new_status

    def get_notification_by_id(self, outbox_id: str) -> dict[str, Any] | None:
        """Retrieves an outbox entry by its ID."""
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM notification_outbox WHERE outbox_id = ?", (outbox_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["payload"] = json.loads(d.get("payload_json", "{}"))
            except Exception:
                d["payload"] = {}
            return d

    def update_notification_status(
        self,
        outbox_id: str,
        new_status: str | NotificationOutboxStatus,
        error: str | None = None,
        provider_msg_id: str | None = None,
    ) -> bool:
        """Transitions outbox notification status enforcing valid state transitions (Phase 5)."""
        target_status = getattr(new_status, "value", str(new_status)).upper()
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            row = conn.execute("SELECT status, retry_count FROM notification_outbox WHERE outbox_id = ?", (outbox_id,)).fetchone()
            if not row:
                return False
            curr = str(row["status"]).upper()
            allowed = VALID_OUTBOX_TRANSITIONS.get(curr, set())
            if target_status != curr and target_status not in allowed:
                raise ValueError(f"Invalid outbox transition from {curr} to {target_status}")

            cols = {r["name"] for r in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            extra_updates = []
            params = [target_status]

            if target_status in ("SENT", "DELIVERED", "READ"):
                extra_updates.append("sent_at = COALESCE(sent_at, ?)")
                params.append(now_iso)
            if error:
                extra_updates.append("last_error = ?")
                params.append(error[:500])
            if target_status in ("FAILED_RETRYABLE", "FAILED", "FAILED_FINAL"):
                extra_updates.append("retry_count = retry_count + 1")
            if "locked_at" in cols and target_status in ("SENT", "DELIVERED", "READ", "FAILED", "FAILED_FINAL", "PENDING"):
                extra_updates.append("locked_at = NULL")

            update_clause = ", ".join(["status = ?"] + extra_updates)
            params.append(outbox_id)
            res = conn.execute(f"UPDATE notification_outbox SET {update_clause} WHERE outbox_id = ?", params)
            return res.rowcount > 0

    def mark_notification_delivered(self, outbox_id: str) -> bool:
        """Marks notification as DELIVERED to recipient handset."""
        return self.update_notification_status(outbox_id, NotificationOutboxStatus.DELIVERED)

    def mark_notification_read(self, outbox_id: str) -> bool:
        """Marks notification as READ by recipient."""
        return self.update_notification_status(outbox_id, NotificationOutboxStatus.READ)

    def recover_stale_sending_notifications(
        self,
        stale_after_seconds: float = 300.0,
        now_utc: datetime | None = None,
    ) -> int:
        """Recovers notifications left in SENDING or CLAIMED due to worker crash back to PENDING or FAILED."""
        now_ref = now_utc or datetime.now(timezone.utc)
        cutoff_iso = (now_ref - timedelta(seconds=stale_after_seconds)).isoformat()
        with self._get_connection() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(notification_outbox)").fetchall()}
            if "locked_at" in cols:
                rows = conn.execute("""
                    SELECT outbox_id, retry_count, last_error FROM notification_outbox
                    WHERE status IN ('SENDING', 'CLAIMED') AND COALESCE(locked_at, created_at) <= ?
                """, (cutoff_iso,)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT outbox_id, retry_count, last_error FROM notification_outbox
                    WHERE status IN ('SENDING', 'CLAIMED') AND created_at <= ?
                """, (cutoff_iso,)).fetchall()

            recovered = 0
            for r in rows:
                next_retries = int(r["retry_count"] or 0) + 1
                new_status = "FAILED" if next_retries >= 5 else "PENDING"
                err_note = f"{r['last_error'] or ''}|RECOVERED_STALE_SENDING".strip("|")[:500]
                if "locked_at" in cols:
                    conn.execute("""
                        UPDATE notification_outbox
                        SET status = ?, retry_count = ?, last_error = ?, locked_at = NULL, next_attempt_at = NULL
                        WHERE outbox_id = ? AND status IN ('SENDING', 'CLAIMED')
                    """, (new_status, next_retries, err_note, r["outbox_id"]))
                else:
                    conn.execute("""
                        UPDATE notification_outbox
                        SET status = ?, retry_count = ?, last_error = ?
                        WHERE outbox_id = ? AND status IN ('SENDING', 'CLAIMED')
                    """, (new_status, next_retries, err_note, r["outbox_id"]))
                recovered += 1
            return recovered

    def release_stale_reserved_inventory(
        self,
        ttl_seconds: float = 1800.0,
        now_utc: datetime | None = None,
    ) -> int:
        """Releases expired RESERVED inventory vouchers back to AVAILABLE and records audit trail.
        Strict invariant: Orders that are verified PAID or FULFILLED are NEVER released."""
        now_ref = now_utc or datetime.now(timezone.utc)
        cutoff_iso = (now_ref - timedelta(seconds=ttl_seconds)).isoformat()
        now_iso = now_ref.isoformat()
        with self._get_connection() as conn:
            stale_rows = conn.execute("""
                SELECT i.inventory_id, i.package_code, i.assigned_order_id
                FROM real_voucher_inventory i
                LEFT JOIN customer_orders o ON i.assigned_order_id = o.order_id
                WHERE i.status = 'RESERVED' AND i.reserved_at IS NOT NULL AND i.reserved_at <= ?
                  AND (o.order_status IS NULL OR o.order_status NOT IN ('PAID', 'FULFILLED', 'ACTIVE', 'COMPLETED'))
                  AND (o.payment_status IS NULL OR o.payment_status NOT IN ('PAID', 'SUCCESS', 'SETTLED'))
            """, (cutoff_iso,)).fetchall()
            released = 0
            for row in stale_rows:
                res = conn.execute("""
                    UPDATE real_voucher_inventory
                    SET status = 'AVAILABLE', assigned_order_id = NULL, assigned_phone = NULL, reserved_at = NULL
                    WHERE inventory_id = ? AND status = 'RESERVED'
                """, (row["inventory_id"],))
                if res.rowcount > 0:
                    ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                    conn.execute("""
                        INSERT INTO inventory_audit_ledger (
                            ledger_id, inventory_id, package_code, action,
                            before_status, after_status, order_id, reason, created_at
                        ) VALUES (?, ?, ?, 'RELEASE_STALE', 'RESERVED', 'AVAILABLE', ?, 'RESERVATION_TTL_EXPIRED', ?)
                    """, (ledger_id, row["inventory_id"], row["package_code"], row["assigned_order_id"], now_iso))
                    released += 1
            return released

    def release_stale_reservations(self, ttl_seconds: float = 900.0, now_ref: datetime | None = None) -> int:
        """Alias for release_stale_reserved_inventory."""
        return self.release_stale_reserved_inventory(ttl_seconds=ttl_seconds, now_utc=now_ref)

    def mark_notification_mock_sent(self, outbox_id: str) -> bool:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            res = conn.execute("""
                UPDATE notification_outbox
                SET status = 'MOCK_SENT', sent_at = ?
                WHERE outbox_id = ?
            """, (now_iso, outbox_id))
            return res.rowcount > 0

    def get_outbox_stats(self) -> dict[str, int]:
        with self._get_connection() as conn:
            rows = conn.execute("""
                SELECT status, COUNT(*) as cnt
                FROM notification_outbox
                GROUP BY status
            """).fetchall()
            return {row["status"]: int(row["cnt"]) for row in rows}

    # -------------------------------------------------------------------------
    # DURABLE WHATSAPP DEDUP, SESSION RECOVERY & WORKER HEARTBEAT (M15.1)
    # -------------------------------------------------------------------------
    def record_inbound_wamid_if_new(
        self,
        wamid: str,
        customer_phone: str = "",
        ttl_seconds: float = 86400.0,
    ) -> bool:
        """Atomically persists inbound WAMID and returns True if already processed within TTL."""
        if not wamid:
            return False
        now_epoch = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_phone = "".join(filter(str.isdigit, customer_phone or ""))
        cutoff = now_epoch - float(ttl_seconds)
        with self._get_connection() as conn:
            conn.execute("DELETE FROM inbound_wamid_dedup WHERE created_epoch < ?", (cutoff,))
            row = conn.execute(
                "SELECT created_epoch FROM inbound_wamid_dedup WHERE wamid = ?",
                (wamid,),
            ).fetchone()
            if row is not None and float(row["created_epoch"]) >= cutoff:
                return True
            conn.execute(
                """
                INSERT INTO inbound_wamid_dedup (wamid, customer_phone, created_epoch, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(wamid) DO UPDATE SET
                    customer_phone = excluded.customer_phone,
                    created_epoch = excluded.created_epoch,
                    created_at = excluded.created_at
                """,
                (wamid, clean_phone, now_epoch, now_iso),
            )
            return False

    def claim_direct_adapter_inbound(
        self,
        message_id: str,
        customer_phone: str,
        payload_hash: str,
        claim_token: str,
        *,
        retention_seconds: float = 30 * 86400.0,
        processing_lease_seconds: float = 300.0,
    ) -> tuple[str, dict[str, Any] | None]:
        """Atomically claim an event or return its persisted replay/conflict state."""
        now_epoch = time.time()
        clean_phone = "".join(filter(str.isdigit, customer_phone or ""))
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "DELETE FROM direct_adapter_inbound_events WHERE expires_epoch < ?",
                (now_epoch,),
            )
            row = conn.execute(
                "SELECT * FROM direct_adapter_inbound_events WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            if row is None:
                conn.execute(
                    """
                    INSERT INTO direct_adapter_inbound_events (
                        message_id, customer_phone, payload_hash, status, claim_token,
                        created_epoch, updated_epoch, expires_epoch
                    ) VALUES (?, ?, ?, 'PROCESSING', ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        clean_phone,
                        payload_hash,
                        claim_token,
                        now_epoch,
                        now_epoch,
                        now_epoch + max(1.0, retention_seconds),
                    ),
                )
                return "CLAIMED", None

            if row["customer_phone"] != clean_phone or row["payload_hash"] != payload_hash:
                return "CONFLICT", None
            if row["status"] == "COMPLETED":
                try:
                    response = json.loads(row["response_json"] or "")
                except (TypeError, json.JSONDecodeError):
                    conn.execute(
                        """
                        UPDATE direct_adapter_inbound_events
                        SET status = 'AMBIGUOUS', claim_token = NULL,
                            updated_epoch = ?, error_code = 'CACHED_RESPONSE_INVALID'
                        WHERE message_id = ?
                        """,
                        (now_epoch, message_id),
                    )
                    return "AMBIGUOUS", None
                if not isinstance(response, dict):
                    conn.execute(
                        """
                        UPDATE direct_adapter_inbound_events
                        SET status = 'AMBIGUOUS', claim_token = NULL,
                            updated_epoch = ?, error_code = 'CACHED_RESPONSE_INVALID'
                        WHERE message_id = ?
                        """,
                        (now_epoch, message_id),
                    )
                    return "AMBIGUOUS", None
                return "REPLAY", response
            if row["status"] == "AMBIGUOUS":
                return "AMBIGUOUS", None
            if now_epoch - float(row["updated_epoch"]) > max(1.0, processing_lease_seconds):
                conn.execute(
                    """
                    UPDATE direct_adapter_inbound_events
                    SET status = 'AMBIGUOUS', claim_token = NULL,
                        updated_epoch = ?, error_code = 'PROCESSING_LEASE_EXPIRED'
                    WHERE message_id = ? AND status = 'PROCESSING'
                    """,
                    (now_epoch, message_id),
                )
                return "AMBIGUOUS", None
            return "IN_PROGRESS", None

    def complete_direct_adapter_inbound(
        self,
        message_id: str,
        payload_hash: str,
        claim_token: str,
        response: dict[str, Any],
        *,
        retention_seconds: float = 30 * 86400.0,
    ) -> bool:
        """Persist the exact response only for the process that owns the claim."""
        now_epoch = time.time()
        response_json = json.dumps(response, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute(
                """
                UPDATE direct_adapter_inbound_events
                SET status = 'COMPLETED', claim_token = NULL, updated_epoch = ?,
                    expires_epoch = ?, response_json = ?, error_code = NULL
                WHERE message_id = ? AND payload_hash = ?
                  AND claim_token = ? AND status = 'PROCESSING'
                """,
                (
                    now_epoch,
                    now_epoch + max(1.0, retention_seconds),
                    response_json,
                    message_id,
                    payload_hash,
                    claim_token,
                ),
            )
            return result.rowcount == 1

    def mark_direct_adapter_inbound_ambiguous(
        self,
        message_id: str,
        payload_hash: str,
        claim_token: str,
        error_code: str,
    ) -> bool:
        """Fail closed when processing exits without a durable response."""
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            result = conn.execute(
                """
                UPDATE direct_adapter_inbound_events
                SET status = 'AMBIGUOUS', claim_token = NULL,
                    updated_epoch = ?, error_code = ?
                WHERE message_id = ? AND payload_hash = ?
                  AND claim_token = ? AND status = 'PROCESSING'
                """,
                (
                    time.time(),
                    error_code[:120],
                    message_id,
                    payload_hash,
                    claim_token,
                ),
            )
            return result.rowcount == 1

    def clear_webhook_runtime_for_test(self) -> None:
        """Clears durable webhook dedup and session rows strictly in non-production test vaults."""
        env = os.getenv("BICONNECT_ENVIRONMENT", "").lower() or os.getenv("ENVIRONMENT", "").lower()
        if env == "production":
            return
        if self.db_path.name == "customer_vault.sqlite" and not os.getenv("ALLOW_VAULT_RESET_FOR_TESTS"):
            return
        with self._get_connection() as conn:
            conn.execute("DELETE FROM inbound_wamid_dedup")
            conn.execute("DELETE FROM direct_adapter_inbound_events")
            conn.execute("DELETE FROM customer_sessions")

    def save_customer_session(
        self,
        customer_phone: str,
        state: str,
        current_package_code: str | None = None,
        current_order_id: str | None = None,
        pending_unbind_voucher: str | None = None,
        pending_unbind_mac: str | None = None,
        last_unbind_req_id: str | None = None,
        last_unbind_voucher: str | None = None,
        last_activity_time: float | None = None,
    ) -> None:
        """Persists WhatsApp FSM state and context so restarts recover seamlessly."""
        clean_phone = "".join(filter(str.isdigit, customer_phone or ""))
        if not clean_phone:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        activity = float(last_activity_time if last_activity_time is not None else time.time())
        meta = json.dumps(
            {
                "last_unbind_req_id": last_unbind_req_id,
                "last_unbind_voucher": last_unbind_voucher,
            }
        )
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO customer_sessions (
                    customer_phone, state, current_package_code, staged_package_code,
                    selected_voucher_code, target_mac, candidate_macs,
                    last_activity_time, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(customer_phone) DO UPDATE SET
                    state = excluded.state,
                    current_package_code = excluded.current_package_code,
                    staged_package_code = excluded.staged_package_code,
                    selected_voucher_code = excluded.selected_voucher_code,
                    target_mac = excluded.target_mac,
                    candidate_macs = excluded.candidate_macs,
                    last_activity_time = excluded.last_activity_time,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_phone,
                    state,
                    current_package_code,
                    current_order_id,
                    pending_unbind_voucher,
                    pending_unbind_mac,
                    meta,
                    activity,
                    now_iso,
                    now_iso,
                ),
            )

    def load_customer_session(
        self,
        customer_phone: str,
        max_idle_seconds: float = 86400.0,
    ) -> dict[str, Any] | None:
        """Loads persisted WhatsApp FSM session state if still within idle TTL."""
        clean_phone = "".join(filter(str.isdigit, customer_phone or ""))
        if not clean_phone:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM customer_sessions WHERE customer_phone = ?",
                (clean_phone,),
            ).fetchone()
            if row is None:
                return None
            last_act = float(row["last_activity_time"] or 0.0)
            if max_idle_seconds > 0 and (time.time() - last_act) > max_idle_seconds:
                return None
            extra: dict[str, Any] = {}
            raw_meta = row["candidate_macs"]
            if raw_meta:
                try:
                    parsed = json.loads(raw_meta)
                    if isinstance(parsed, dict):
                        extra = parsed
                except Exception:
                    extra = {}
            return {
                "customer_phone": row["customer_phone"],
                "state": row["state"],
                "current_package_code": row["current_package_code"],
                "current_order_id": row["staged_package_code"],
                "pending_unbind_voucher": row["selected_voucher_code"],
                "pending_unbind_mac": row["target_mac"],
                "last_unbind_req_id": extra.get("last_unbind_req_id"),
                "last_unbind_voucher": extra.get("last_unbind_voucher"),
                "last_activity_time": last_act,
                "updated_at": row["updated_at"],
            }

    def record_worker_heartbeat(
        self,
        worker_name: str = "outbox_worker",
        status: str = "OK",
        stats: dict[str, Any] | None = None,
        wa_mode: str | None = None,
        consecutive_errors: int = 0,
        last_error: str | None = None,
    ) -> None:
        now_epoch = time.time()
        now_iso = datetime.now(timezone.utc).isoformat()
        stats_json = json.dumps(stats or {})
        err_safe = str(last_error)[:500] if last_error else None
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO worker_heartbeats (
                    worker_name, status, last_tick_epoch, last_tick_at,
                    last_stats_json, wa_mode, consecutive_errors, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(worker_name) DO UPDATE SET
                    status = excluded.status,
                    last_tick_epoch = excluded.last_tick_epoch,
                    last_tick_at = excluded.last_tick_at,
                    last_stats_json = excluded.last_stats_json,
                    wa_mode = excluded.wa_mode,
                    consecutive_errors = excluded.consecutive_errors,
                    last_error = excluded.last_error
                """,
                (
                    worker_name,
                    status,
                    now_epoch,
                    now_iso,
                    stats_json,
                    wa_mode,
                    int(consecutive_errors),
                    err_safe,
                ),
            )

    def get_worker_heartbeat(self, worker_name: str = "outbox_worker") -> dict[str, Any] | None:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM worker_heartbeats WHERE worker_name = ?",
                (worker_name,),
            ).fetchone()
            if row is None:
                return None
            now_epoch = time.time()
            age_seconds = max(0.0, round(now_epoch - float(row["last_tick_epoch"] or now_epoch), 2))
            stats: dict[str, Any] = {}
            try:
                stats = json.loads(row["last_stats_json"] or "{}")
            except Exception:
                stats = {}
            return {
                "worker_name": row["worker_name"],
                "status": row["status"],
                "last_tick_at": row["last_tick_at"],
                "age_seconds": age_seconds,
                "wa_mode": row["wa_mode"],
                "consecutive_errors": int(row["consecutive_errors"] or 0),
                "last_error": row["last_error"],
                "last_stats": stats,
            }

    # -------------------------------------------------------------------------
    # REAL VOUCHER INVENTORY REPOSITORY
    # -------------------------------------------------------------------------
    def import_inventory_batch(
        self,
        items: list[Any],
        batch_id: str | None = None,
        operator_id: str = "SYSTEM",
    ) -> ImportResult:
        actual_batch_id = batch_id or f"BATCH-{uuid.uuid4().hex[:8].upper()}"
        result = ImportResult(
            batch_id=actual_batch_id,
            total_submitted=len(items),
            imported_count=0,
            duplicate_count=0,
            invalid_count=0,
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            for raw_item in items:
                try:
                    if hasattr(raw_item, "code_hash"):
                        item = raw_item
                    else:
                        vcode = getattr(raw_item, "voucher_code", None) or (raw_item.get("voucher_code") if isinstance(raw_item, dict) else None)
                        pcode = getattr(raw_item, "package_code", None) or (raw_item.get("package_code") if isinstance(raw_item, dict) else None)
                        hp_pw = getattr(raw_item, "hotspot_password", None) or (raw_item.get("hotspot_password") if isinstance(raw_item, dict) else "") or ""
                        pkg = get_package_by_code(pcode)
                        q_mb = getattr(raw_item, "quota_mb", None) or (pkg.quota_mb if pkg else 0)
                        dur_m = getattr(raw_item, "duration_minutes", None) or (pkg.duration_minutes if pkg else 0)
                        max_d = getattr(raw_item, "max_devices", None) or (pkg.max_devices if pkg else 1)
                        ug_id = getattr(raw_item, "user_group_id", None) or (pkg.user_group_id if pkg else None)
                        prof_id = getattr(raw_item, "profile_id", None) or (pkg.auth_profile_id if pkg else None)
                        notes = getattr(raw_item, "notes", None) or (raw_item.get("notes") if isinstance(raw_item, dict) else None)

                        inv_id = f"INV-{uuid.uuid4().hex[:12].upper()}"
                        code_h = compute_code_hash(self.store_secret, vcode)
                        code_c = encrypt_secret(vcode, self.store_secret)
                        item = VoucherInventoryItem(
                            inventory_id=inv_id,
                            package_code=pcode,
                            voucher_code=vcode,
                            hotspot_password=hp_pw,
                            code_ciphertext=code_c,
                            code_hash=code_h,
                            quota_mb=q_mb,
                            duration_minutes=dur_m,
                            max_devices=max_d,
                            user_group_id=ug_id,
                            profile_id=prof_id,
                            status=InventoryStatus.AVAILABLE,
                            source_batch_id=actual_batch_id,
                            created_at=now_iso,
                            notes=notes,
                        )

                    conn.execute("""
                        INSERT INTO real_voucher_inventory (
                            inventory_id, package_code, voucher_code, hotspot_password,
                            code_ciphertext, code_hash, quota_mb, duration_minutes,
                            max_devices, user_group_id, profile_id, status,
                            source_batch_id, created_at, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        item.inventory_id, item.package_code, item.voucher_code.strip(),
                        item.hotspot_password, item.code_ciphertext, item.code_hash,
                        item.quota_mb, item.duration_minutes, item.max_devices,
                        item.user_group_id, item.profile_id, item.status.value if hasattr(item.status, "value") else str(item.status),
                        actual_batch_id, now_iso, item.notes
                    ))
                    # Record audit ledger
                    ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                    conn.execute("""
                        INSERT INTO inventory_audit_ledger (
                            ledger_id, inventory_id, package_code, action,
                            before_status, after_status, operator_id, reason, created_at
                        ) VALUES (?, ?, ?, 'IMPORT', NULL, 'AVAILABLE', ?, 'BATCH_IMPORT', ?)
                    """, (ledger_id, item.inventory_id, item.package_code, operator_id, now_iso))
                    result.imported_count += 1
                    result.items.append(item)
                except sqlite3.IntegrityError as err:
                    raw_code = getattr(raw_item, "voucher_code", str(raw_item))
                    v_str = mask_voucher_code(raw_code)
                    if "UNIQUE constraint failed" in str(err):
                        result.duplicate_count += 1
                        result.errors.append(f"Voucher code {v_str} already exists in inventory")
                    else:
                        result.invalid_count += 1
                        result.errors.append(f"Integrity error for {v_str}: {err}")
                except Exception as err:
                    raw_code = getattr(raw_item, "voucher_code", str(raw_item))
                    v_str = mask_voucher_code(raw_code)
                    result.invalid_count += 1
                    result.errors.append(f"Failed to import {v_str}: {err}")

        return result

    def get_available_inventory_count(self, package_code: str) -> int:
        clean_code = package_code.strip().upper()
        try:
            with self._get_connection() as conn:
                row = conn.execute("""
                    SELECT COUNT(*) as count FROM real_voucher_inventory
                    WHERE package_code = ? AND status = 'AVAILABLE'
                """, (clean_code,)).fetchone()
                return row["count"] if row else 0
        except sqlite3.OperationalError:
            return 0

    def get_inventory_summary(self) -> dict[str, dict[str, int]]:
        from app.domain.packages import ALL_PACKAGES
        summary = {p.code: {"AVAILABLE": 0, "RESERVED": 0, "ASSIGNED": 0, "INVALID": 0, "QUARANTINED": 0} for p in ALL_PACKAGES}
        try:
            with self._get_connection() as conn:
                rows = conn.execute("""
                    SELECT package_code, status, COUNT(*) as count
                    FROM real_voucher_inventory
                    GROUP BY package_code, status
                """).fetchall()
                for r in rows:
                    code = r["package_code"]
                    stat = r["status"]
                    cnt = r["count"]
                    if code not in summary:
                        summary[code] = {"AVAILABLE": 0, "RESERVED": 0, "ASSIGNED": 0, "INVALID": 0, "QUARANTINED": 0}
                    summary[code][stat] = cnt
        except sqlite3.OperationalError:
            pass
        return summary

    def quarantine_inventory_voucher(
        self,
        inventory_id: str,
        reason: str = "CLOUD_ALREADY_IN_USE",
        operator_id: str = "SYSTEM_AUDIT",
    ) -> bool:
        """Quarantines an inventory voucher with audit ledger entry (Fail-closed safety)."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT status, package_code FROM real_voucher_inventory WHERE inventory_id = ?",
                (inventory_id,),
            ).fetchone()
            if not row:
                return False
            before_status = row["status"]
            pkg_code = row["package_code"]
            res = conn.execute("""
                UPDATE real_voucher_inventory
                SET status = 'QUARANTINED'
                WHERE inventory_id = ?
            """, (inventory_id,))
            if res.rowcount > 0:
                ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                conn.execute("""
                    INSERT INTO inventory_audit_ledger (
                        ledger_id, inventory_id, package_code, action,
                        before_status, after_status, reason, operator_id, created_at
                    ) VALUES (?, ?, ?, 'QUARANTINE', ?, 'QUARANTINED', ?, ?, ?)
                """, (ledger_id, inventory_id, pkg_code, before_status, reason, operator_id, now_iso))
                return True
            return False

    def reserve_inventory_voucher(
        self,
        package_code: str,
        order_id: str,
        phone: str,
    ) -> VoucherInventoryItem | None:
        clean_code = package_code.strip().upper()
        clean_phone = "".join(filter(str.isdigit, phone))
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:
            # Race-safe atomic acquisition loop
            for _ in range(10):
                row = conn.execute("""
                    SELECT inventory_id FROM real_voucher_inventory
                    WHERE package_code = ? AND status = 'AVAILABLE'
                    ORDER BY created_at ASC
                    LIMIT 1
                """, (clean_code,)).fetchone()
                if not row:
                    return None

                inv_id = row["inventory_id"]
                res = conn.execute("""
                    UPDATE real_voucher_inventory
                    SET status = 'RESERVED', assigned_order_id = ?, assigned_phone = ?, reserved_at = ?
                    WHERE inventory_id = ? AND status = 'AVAILABLE'
                """, (order_id, clean_phone, now_iso, inv_id))
                if res.rowcount > 0:
                    ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                    conn.execute("""
                        INSERT INTO inventory_audit_ledger (
                            ledger_id, inventory_id, package_code, action,
                            before_status, after_status, order_id, reason, created_at
                        ) VALUES (?, ?, ?, 'RESERVE', 'AVAILABLE', 'RESERVED', ?, 'PAYMENT_PENDING', ?)
                    """, (ledger_id, inv_id, clean_code, order_id, now_iso))

                    updated_row = conn.execute("SELECT * FROM real_voucher_inventory WHERE inventory_id = ?", (inv_id,)).fetchone()
                    return self._row_to_inventory_item(updated_row)

            return None

    def assign_reserved_voucher(
        self,
        inventory_id: str,
        order_id: str,
        phone: str,
    ) -> VoucherInventoryItem | None:
        clean_phone = "".join(filter(str.isdigit, phone))
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            res = conn.execute("""
                UPDATE real_voucher_inventory
                SET status = 'ASSIGNED', assigned_order_id = ?, assigned_phone = ?, assigned_at = ?
                WHERE inventory_id = ? AND status IN ('RESERVED', 'AVAILABLE')
            """, (order_id, clean_phone, now_iso, inventory_id))
            if res.rowcount == 0:
                return None

            item_row = conn.execute("SELECT * FROM real_voucher_inventory WHERE inventory_id = ?", (inventory_id,)).fetchone()
            ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
            conn.execute("""
                INSERT INTO inventory_audit_ledger (
                    ledger_id, inventory_id, package_code, action,
                    before_status, after_status, order_id, reason, created_at
                ) VALUES (?, ?, ?, 'ASSIGN', 'RESERVED', 'ASSIGNED', ?, 'PAYMENT_FULFILLED', ?)
            """, (ledger_id, inventory_id, item_row["package_code"], order_id, now_iso))

            return self._row_to_inventory_item(item_row)

    def release_reserved_voucher(self, inventory_id: str, reason: str = "TIMEOUT_OR_ROLLBACK") -> bool:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            item_row = conn.execute("SELECT * FROM real_voucher_inventory WHERE inventory_id = ?", (inventory_id,)).fetchone()
            if not item_row or item_row["status"] != "RESERVED":
                return False

            res = conn.execute("""
                UPDATE real_voucher_inventory
                SET status = 'AVAILABLE', assigned_order_id = NULL, assigned_phone = NULL, reserved_at = NULL
                WHERE inventory_id = ? AND status = 'RESERVED'
            """, (inventory_id,))
            if res.rowcount > 0:
                ledger_id = f"LED-{uuid.uuid4().hex[:12].upper()}"
                conn.execute("""
                    INSERT INTO inventory_audit_ledger (
                        ledger_id, inventory_id, package_code, action,
                        before_status, after_status, order_id, reason, created_at
                    ) VALUES (?, ?, ?, 'RELEASE', 'RESERVED', 'AVAILABLE', ?, ?, ?)
                """, (ledger_id, inventory_id, item_row["package_code"], item_row["assigned_order_id"], reason, now_iso))
                return True
            return False

    def get_inventory_item(self, inventory_id: str) -> VoucherInventoryItem | None:
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM real_voucher_inventory WHERE inventory_id = ?", (inventory_id,)).fetchone()
            return self._row_to_inventory_item(row) if row else None

    def get_inventory_by_order_id(self, order_id: str) -> VoucherInventoryItem | None:
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM real_voucher_inventory WHERE assigned_order_id = ?", (order_id,)).fetchone()
            return self._row_to_inventory_item(row) if row else None

    def get_reserved_voucher_for_order(self, order_id: str) -> VoucherInventoryItem | None:
        """Returns the active RESERVED inventory voucher for an order, if any."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM real_voucher_inventory WHERE assigned_order_id = ? AND status = 'RESERVED'",
                (order_id,)
            ).fetchone()
            return self._row_to_inventory_item(row) if row else None

    def _row_to_inventory_item(self, row: sqlite3.Row) -> VoucherInventoryItem:
        return VoucherInventoryItem(
            inventory_id=row["inventory_id"],
            package_code=row["package_code"],
            voucher_code=row["voucher_code"],
            hotspot_password=row["hotspot_password"] or "",
            code_ciphertext=row["code_ciphertext"],
            code_hash=row["code_hash"],
            quota_mb=row["quota_mb"],
            duration_minutes=row["duration_minutes"],
            max_devices=row["max_devices"],
            user_group_id=row["user_group_id"],
            profile_id=row["profile_id"],
            status=InventoryStatus(row["status"]),
            assigned_order_id=row["assigned_order_id"],
            assigned_phone=row["assigned_phone"],
            reserved_at=row["reserved_at"],
            assigned_at=row["assigned_at"],
            source_batch_id=row["source_batch_id"],
            created_at=row["created_at"],
            notes=row["notes"],
        )

    def clear_all(self):
        """For clean automated test isolation with production safety guard."""
        env = os.getenv("BICONNECT_ENVIRONMENT", "").lower() or os.getenv("ENVIRONMENT", "").lower()
        if env in ("production", "prod", "pilot"):
            raise RuntimeError(
                f"CRITICAL SAFETY GUARD: clear_all() is strictly prohibited in {env} environment!"
            )
        if self.db_path.name == "customer_vault.sqlite" and not os.getenv("ALLOW_VAULT_RESET_FOR_TESTS"):
            raise RuntimeError(
                "CRITICAL SAFETY GUARD: clear_all() on primary customer_vault.sqlite is blocked to prevent data loss! "
                "Use an isolated test database for test runs."
            )

        with self._get_connection() as conn:
            existing_tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            target_tables = [
                "customer_vouchers", "customer_orders", "device_unbind_requests",
                "voucher_attempt_logs", "voucher_concurrency_locks", "notification_preferences",
                "reminders_sent_ledger", "customer_sessions", "real_voucher_inventory",
                "inventory_audit_ledger", "notification_outbox", "voucher_renewal_queue",
                "refund_audit_ledger", "inbound_wamid_dedup", "worker_heartbeats"
            ]
            for tbl in target_tables:
                if tbl in existing_tables:
                    conn.execute(f"DELETE FROM {tbl};")

    def record_refund_audit(
        self,
        refund_id: str,
        order_id: str,
        customer_phone: str,
        amount_idr: int,
        action: str,
        before_status: str,
        after_status: str,
        operator_id: str = "SYSTEM",
        gateway_reference: str | None = None,
        reason: str | None = None,
        proof_data: str | None = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_phone = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO refund_audit_ledger (
                    refund_id, order_id, customer_phone, amount_idr,
                    action, before_status, after_status, operator_id,
                    gateway_reference, reason, proof_data, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                refund_id, order_id, clean_phone, amount_idr,
                action, before_status, after_status, operator_id,
                gateway_reference, reason, proof_data, now_iso
            ))

    def get_refund_history(self, order_id: str) -> list[dict[str, Any]]:
        with self._get_connection() as conn:
            rows = conn.execute("""
                SELECT * FROM refund_audit_ledger
                WHERE order_id = ?
                ORDER BY created_at ASC
            """, (order_id,)).fetchall()
            return [dict(r) for r in rows]

    def rotate_all_inventory_ciphers(
        self,
        new_key_id: str,
        new_key: bytes,
        old_keyring: VoucherKeyring | None = None,
        operator_id: str = "SYSTEM_ADMIN",
    ) -> dict[str, int]:
        """Rotates all inventory vouchers to a new AES-256-GCM encryption key."""
        old_kr = old_keyring or get_default_keyring()
        new_kr = VoucherKeyring(primary_key_id=new_key_id, primary_key=new_key)
        now_iso = datetime.now(timezone.utc).isoformat()

        rotated_count = 0
        error_count = 0

        with self._get_connection() as conn:
            rows = conn.execute("SELECT inventory_id, code_ciphertext, package_code FROM real_voucher_inventory").fetchall()
            for r in rows:
                inv_id = r["inventory_id"]
                old_ct = r["code_ciphertext"]
                try:
                    new_ct = rotate_voucher_ciphertext(old_ct, old_keyring=old_kr, new_keyring=new_kr, new_key_id=new_key_id)
                    conn.execute("UPDATE real_voucher_inventory SET code_ciphertext = ? WHERE inventory_id = ?", (new_ct, inv_id))
                    ledger_id = f"LED-ROT-{uuid.uuid4().hex[:8].upper()}"
                    conn.execute("""
                        INSERT INTO inventory_audit_ledger (
                            ledger_id, inventory_id, package_code, action,
                            before_status, after_status, operator_id, reason, created_at
                        ) VALUES (?, ?, ?, 'KEY_ROTATION', NULL, 'ENCRYPTED_V2', ?, ?, ?)
                    """, (ledger_id, inv_id, r["package_code"], operator_id, f"Rotated to {new_key_id}", now_iso))
                    rotated_count += 1
                except Exception:
                    error_count += 1

        return {"rotated_count": rotated_count, "error_count": error_count}


_DEFAULT_STORE: CustomerDataStore | None = None


def get_customer_store(db_path: Path | str | None = None) -> CustomerDataStore:
    global _DEFAULT_STORE
    env_path = os.getenv("BICONNECT_VAULT_DB_PATH")
    if db_path:
        target = Path(db_path)
    elif env_path:
        target = Path(env_path)
    elif "unittest" in sys.modules or "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        target = Path(__file__).resolve().parents[2] / "tests" / "test_isolated_vault.sqlite"
    else:
        target = _DB_PATH

    if _DEFAULT_STORE is None or _DEFAULT_STORE.db_path != target:
        _DEFAULT_STORE = CustomerDataStore(target)
    return _DEFAULT_STORE
