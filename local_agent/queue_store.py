"""Bounded Durable Local Queue for BiConnect Monitoring Agent."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any


class BoundedTelemetryQueue:
    """Thread-safe bounded SQLite queue preserving unsent reports during network loss."""

    def __init__(self, db_path: str | Path, max_items: int = 500):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_items = max(1, max_items)
        self._init_schema()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS telemetry_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nonce TEXT UNIQUE NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

    def enqueue(self, nonce: str, payload: dict[str, Any], created_at: str) -> None:
        payload_str = json.dumps(payload, separators=(",", ":"))
        with self._conn() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO telemetry_queue (nonce, payload_json, created_at) VALUES (?, ?, ?)",
                (nonce, payload_str, created_at),
            )
            count = conn.execute("SELECT COUNT(*) FROM telemetry_queue").fetchone()[0]
            if count > self.max_items:
                excess = count - self.max_items
                conn.execute(
                    "DELETE FROM telemetry_queue WHERE id IN (SELECT id FROM telemetry_queue ORDER BY id ASC LIMIT ?)",
                    (excess,),
                )

    def peek_batch(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, nonce, payload_json, created_at FROM telemetry_queue ORDER BY id ASC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for row in rows:
                out.append({
                    "id": int(row["id"]),
                    "nonce": row["nonce"],
                    "payload": json.loads(row["payload_json"]),
                    "created_at": row["created_at"],
                })
            return out

    def delete_item(self, row_id: int) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM telemetry_queue WHERE id = ?", (row_id,))

    def size(self) -> int:
        with self._conn() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM telemetry_queue").fetchone()[0])
