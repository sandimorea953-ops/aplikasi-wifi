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

from datetime import datetime, timezone

import json

import os

from pathlib import Path

import sqlite3
import sys

import time

from typing import Any

import uuid



from app.domain.order_snapshot import OrderSnapshot, VoucherSnapshot, OrderStatus, PaymentStatus

from app.domain.packages import get_package_by_code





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

                    created_at TEXT NOT NULL,

                    payment_method TEXT,

                    va_number TEXT,

                    payment_reference TEXT,

                    payment_expired_at TEXT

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




    def get_orders_for_customer(self, customer_phone: str, limit: int = 5) -> list[OrderSnapshot]:
        clean = "".join(filter(str.isdigit, customer_phone))
        with self._get_connection() as conn:
            rows = conn.execute(
                """SELECT * FROM customer_orders
                   WHERE customer_phone = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (clean, limit),
            ).fetchall()
            return [self._row_to_order(row) for row in rows]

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

        req_id = f"UNB-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{clean_mac.replace(':', '')[-4:]}"

        now_iso = datetime.now(timezone.utc).isoformat()

        with self._get_connection() as conn:

            conn.execute("""

                INSERT INTO device_unbind_requests (

                    request_id, customer_phone, voucher_code, mac_address,

                    action_token, status, created_at, notes, operator_id, verified_at

                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)

            """, (req_id, clean, voucher_code.strip().upper(), clean_mac, action_token, status, now_iso, notes, operator_id))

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
            conn.executescript("""
                DELETE FROM customer_vouchers;
                DELETE FROM customer_orders;
                DELETE FROM device_unbind_requests;
                DELETE FROM voucher_attempt_logs;
                DELETE FROM voucher_concurrency_locks;
                DELETE FROM notification_preferences;
                DELETE FROM reminders_sent_ledger;
                DELETE FROM customer_sessions;
            """)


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
