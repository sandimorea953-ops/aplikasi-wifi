"""Durable Persistent Storage for BiConnect WhatsApp Customer Engine.

Provides persistent, atomic storage for:
- Order Snapshots (order_id, customer_phone, package_code, quota, price, status)
- Voucher Allocations (code, order_id, customer_phone, package_code, quota, expires, bound_devices)
- Device Unbind Requests (request_id, customer_phone, voucher_code, mac_address, status)
- Customer Notification Preferences (opt-in / opt-out for low quota and expiry reminders)
- Reminders Sent Ledger (deduplication for 10% low quota and H-1 reminders)

Survives process restarts, crash-resilient, thread-safe SQLite backend.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.domain.order_snapshot import OrderSnapshot, VoucherSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code


_DB_PATH = Path(__file__).resolve().parents[3] / ".private" / "customer_vault.sqlite"


class CustomerDataStore:
    def __init__(self, db_path: Path = _DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self):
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
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS ix_orders_phone ON customer_orders (customer_phone, created_at DESC);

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
                    notes TEXT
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
            """)

    # -------------------------------------------------------------------------
    # ORDER REPOSITORY
    # -------------------------------------------------------------------------
    def save_order(self, order: OrderSnapshot):
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO customer_orders (
                    order_id, customer_phone, package_code, package_name,
                    quota_mb, quota_bytes, duration_minutes, duration_seconds,
                    price_idr, max_devices, speed_mbps, ruijie_profile_id,
                    payment_status, order_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    payment_status=excluded.payment_status,
                    order_status=excluded.order_status
            """, (
                order.order_id, order.customer_phone, order.package_code, order.package_name,
                order.quota_mb, order.quota_bytes, order.duration_minutes, order.duration_seconds,
                order.price_idr, order.max_devices, order.speed_mbps, order.ruijie_profile_id,
                order.payment_status.value if hasattr(order.payment_status, "value") else str(order.payment_status),
                order.order_status.value if hasattr(order.order_status, "value") else str(order.order_status),
                order.created_at.isoformat(),
            ))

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
                "SELECT * FROM customer_orders WHERE customer_phone = ? ORDER BY created_at DESC LIMIT 1",
                (clean,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_order(row)

    def get_last_successful_order(self, customer_phone: str) -> OrderSnapshot | None:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            row = conn.execute(
                """SELECT * FROM customer_orders
                   WHERE customer_phone = ? AND order_status IN ('PAID', 'FULFILLED')
                   ORDER BY created_at DESC LIMIT 1""",
                (clean,)
            ).fetchone()
            if not row:
                return None
            return self._row_to_order(row)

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
            payment_status=PaymentStatus(row["payment_status"]),
            order_status=OrderStatus(row["order_status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    # -------------------------------------------------------------------------
    # VOUCHER REPOSITORY
    # -------------------------------------------------------------------------
    def save_voucher(self, voucher: VoucherSnapshot, customer_phone: str, order_id: str):
        clean = "".join(filter(str.isdigit, customer_phone))
        bound_json = json.dumps(voucher.bound_devices)
        with self._get_connection() as conn:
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
                voucher.code, order_id, clean, voucher.package_code,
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
        with self._get_connection() as conn:
            row = conn.execute("SELECT bound_devices FROM customer_vouchers WHERE code = ?", (clean_code,)).fetchone()
            if not row:
                return False
            bound = json.loads(row["bound_devices"]) if row["bound_devices"] else []
            if mac_address in bound:
                new_bound = [m for m in bound if m != mac_address]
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

    def get_all_active_vouchers(self) -> list[tuple[str, VoucherSnapshot]]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM customer_vouchers WHERE status = 'ACTIVE' ORDER BY created_at DESC"
            ).fetchall()
            return [(r["customer_phone"], self._row_to_voucher(r)) for r in rows]

    def _row_to_voucher(self, row: sqlite3.Row) -> VoucherSnapshot:
        bound = json.loads(row["bound_devices"]) if row["bound_devices"] else []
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
        )

    # -------------------------------------------------------------------------
    # UNBIND REQUESTS
    # -------------------------------------------------------------------------
    def create_unbind_request(
        self,
        customer_phone: str,
        voucher_code: str,
        mac_address: str,
        action_token: str,
        status: str = "PENDING_ADMIN_VERIFICATION",
        notes: str = "",
    ) -> str:
        clean = "".join(filter(str.isdigit, customer_phone))
        req_id = f"UNB-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{mac_address.replace(':', '')[-4:]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO device_unbind_requests (
                    request_id, customer_phone, voucher_code, mac_address,
                    action_token, status, created_at, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (req_id, clean, voucher_code, mac_address, action_token, status, now_iso, notes))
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

    def clear_all(self):
        """For clean automated test isolation."""
        with self._get_connection() as conn:
            conn.executescript("""
                DELETE FROM customer_vouchers;
                DELETE FROM customer_orders;
                DELETE FROM device_unbind_requests;
                DELETE FROM notification_preferences;
                DELETE FROM reminders_sent_ledger;
            """)


_DEFAULT_STORE: CustomerDataStore | None = None


def get_customer_store() -> CustomerDataStore:
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = CustomerDataStore()
    return _DEFAULT_STORE
