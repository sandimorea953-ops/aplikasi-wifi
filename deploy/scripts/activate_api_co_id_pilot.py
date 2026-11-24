#!/usr/bin/env python3
"""Atomic activator for BiConnect WhatsApp Live Pilot (M15.3).

Configures /etc/biconnect/biconnect.env for bounded durable PILOT mode:
- Reads protected API key from /etc/biconnect/api-co-id-api-key
- Reuses existing BICONNECT_API_CO_ID_WEBHOOK_SECRET
- Generates durable queue encryption key if missing
- Enforces single-tester allowlist (62895618314660)
- Enforces 1-hour expiration timestamp
- Backs up configuration to /var/backups/biconnect/config/
- Restarts backend and worker services
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

ENV_FILE = Path("/etc/biconnect/biconnect.env")
KEY_FILE = Path("/etc/biconnect/api-co-id-api-key")
STOP_FILE = Path("/var/lib/biconnect/api-co-id-pilot.stop")
BACKUP_DIR = Path("/var/backups/biconnect/config")

PHONE_NUMBER_ID = "cmvua5domzxbljk9gl7u598tx"
SENDER_E164 = "6285121114667"
DEFAULT_TEST_RECIPIENT = "62895618314660"


DEFAULT_DATABASE_PATH = Path("/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite")


def update_env(original_lines: list[str], updates: dict[str, str]) -> list[str]:
    updated_keys = set()
    result_lines = []
    for line in original_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _ = stripped.split("=", 1)
            k = k.strip()
            if k in updates:
                escaped = updates[k].replace("\\", "\\\\").replace('"', '\\"')
                result_lines.append(f'{k}="{escaped}"\n')
                updated_keys.add(k)
                continue
        result_lines.append(line)

    for k, v in updates.items():
        if k not in updated_keys:
            escaped = v.replace("\\", "\\\\").replace('"', '\\"')
            result_lines.append(f'{k}="{escaped}"\n')

    return result_lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Activate BiConnect M15.3 Durable WhatsApp Live Pilot.")
    parser.add_argument("--approval-ref", required=True, help="Operator approval reference")
    parser.add_argument("--consent-ref", required=True, help="Tester consent reference")
    parser.add_argument("--duration-minutes", type=int, default=15, help="Pilot duration in minutes (max 60)")
    parser.add_argument("--test-recipient", default=DEFAULT_TEST_RECIPIENT, help="Allowed test recipient E.164 digits")
    parser.add_argument("--max-replies", type=int, default=1, help="Maximum replies budget (default 1)")
    parser.add_argument("--database-path", type=Path, default=DEFAULT_DATABASE_PATH, help="Path to pilot SQLite database")
    parser.add_argument("--env-file", type=Path, default=ENV_FILE, help="Path to environment file")
    parser.add_argument("--key-file", type=Path, default=KEY_FILE, help="Path to API key file")
    parser.add_argument("--stop-file", type=Path, default=STOP_FILE, help="Path to emergency stop file")
    parser.add_argument("--backup-dir", type=Path, default=BACKUP_DIR, help="Path to backup directory")
    parser.add_argument("--skip-restart", action="store_true", help="Skip systemctl restart (for test/offline mode)")
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing changes or restarting")

    args = parser.parse_args()

    if not args.dry_run and not args.skip_restart and os.geteuid() != 0:
        print("ERROR: root privileges required to activate production pilot", file=sys.stderr)
        return 1

    if args.duration_minutes < 5 or args.duration_minutes > 60:
        print("ERROR: duration must be between 5 and 60 minutes", file=sys.stderr)
        return 1

    if args.max_replies < 1 or args.max_replies > 30:
        print("ERROR: max-replies must be between 1 and 30", file=sys.stderr)
        return 1

    key_file = args.key_file
    if not key_file.is_file():
        print(f"ERROR: API key file {key_file} not found", file=sys.stderr)
        return 1

    api_key = key_file.read_text(encoding="utf-8").strip()
    if len(api_key) < 16:
        print("ERROR: API key file contains invalid data", file=sys.stderr)
        return 1

    if not args.env_file.is_file():
        print(f"ERROR: env file {args.env_file} not found", file=sys.stderr)
        return 1

    original_text = args.env_file.read_text(encoding="utf-8")
    lines = original_text.splitlines(keepends=True)

    # Check existing queue key or generate new
    queue_key = None
    for line in lines:
        if line.strip().startswith("BICONNECT_API_CO_ID_QUEUE_KEY="):
            v = line.strip().split("=", 1)[1].strip().strip('"').strip("'")
            if v:
                queue_key = v
                break
    if not queue_key:
        queue_key = Fernet.generate_key().decode()

    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(minutes=args.duration_minutes)).isoformat()

    stop_file = args.stop_file
    updates = {
        "BICONNECT_API_CO_ID_MODE": "PILOT",
        "BICONNECT_API_CO_ID_NATIVE_ENABLED": "true",
        "BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE": "PILOT",
        "BICONNECT_API_CO_ID_API_KEY": api_key,
        "BICONNECT_API_CO_ID_PHONE_NUMBER_ID": PHONE_NUMBER_ID,
        "BICONNECT_API_CO_ID_SENDER_E164": SENDER_E164,
        "BICONNECT_API_CO_ID_TEST_RECIPIENT": args.test_recipient,
        "BICONNECT_API_CO_ID_APPROVAL_REFERENCE": args.approval_ref,
        "BICONNECT_API_CO_ID_CONSENT_REFERENCE": args.consent_ref,
        "BICONNECT_API_CO_ID_EXPIRES_AT": expires_at,
        "BICONNECT_API_CO_ID_QUEUE_KEY": queue_key,
        "BICONNECT_API_CO_ID_PILOT_MAX_REPLIES": str(args.max_replies),
        "BICONNECT_API_CO_ID_PILOT_DATABASE_PATH": str(args.database_path),
        "BICONNECT_API_CO_ID_PILOT_STOP_FILE": str(stop_file),
        "BICONNECT_API_CO_ID_OUTBOUND_LIMIT_MODE": "LIMITED_PILOT",
    }

    new_lines = update_env(lines, updates)
    new_content = "".join(new_lines)

    if args.dry_run:
        print("DRY_RUN: Validation passed. Updated keys:")
        for k in sorted(updates.keys()):
            masked_val = "[CONFIGURED]" if "key" in k.lower() or "secret" in k.lower() else updates[k]
            print(f"  {k} = {masked_val}")
        return 0

    # Ensure backup directory exists
    backup_dir = args.backup_dir
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    backup_file = backup_dir / f"biconnect.env.pre-pilot-{stamp}.bak"
    backup_file.write_text(original_text, encoding="utf-8")
    try:
        os.chmod(backup_file, 0o600)
    except OSError:
        pass
    print(f"BACKUP_SAVED: {backup_file}")

    # Remove emergency stop file if present
    if stop_file.exists():
        try:
            stop_file.unlink()
            print("STOP_FILE_REMOVED")
        except OSError:
            pass

    # Atomic write to env file
    fd, temp_path = tempfile.mkstemp(prefix=".biconnect-env-", dir=args.env_file.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new_content)
            f.flush()
            try:
                os.fchmod(f.fileno(), 0o600)
                if os.geteuid() == 0:
                    os.fchown(f.fileno(), 0, 0)
            except (OSError, AttributeError):
                pass
        os.replace(temp_path, args.env_file)
        print("CONFIG_APPLIED: /etc/biconnect/biconnect.env set to PILOT mode")
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)

    # Restart services if not skipped
    if not args.skip_restart:
        subprocess.run(["systemctl", "restart", "biconnect-backend.service", "biconnect-worker.service"], check=True)
        print("SERVICES_RESTARTED: biconnect-backend.service, biconnect-worker.service")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
