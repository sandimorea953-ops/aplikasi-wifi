"""Standalone CLI entry point for BiConnect Outbox & Reminder Systemd Worker."""
import logging
import os
import sys

# Ensure backend directory is importable regardless of cwd
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.outbox_worker import run_worker_daemon


def main() -> int:
    logging.basicConfig(
        level=os.getenv("BICONNECT_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    outbox_interval = float(os.getenv("BICONNECT_OUTBOX_POLL_SECONDS", "5.0"))
    reminder_interval = float(os.getenv("BICONNECT_REMINDER_POLL_SECONDS", "60.0"))
    run_worker_daemon(
        outbox_interval_seconds=outbox_interval,
        reminder_interval_seconds=reminder_interval,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
