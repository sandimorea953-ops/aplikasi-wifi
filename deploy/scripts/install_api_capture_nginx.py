#!/usr/bin/env python3
"""Install/remove the exact temporary capture location with a protected backup."""
from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

TARGET = Path("/etc/nginx/sites-available/biconnect-api.conf")
BACKUP_DIR = Path("/var/backups/biconnect/nginx")
MARKER = "# Temporary, isolated API.CO.ID contract capture. Remove after fixture collection."
ANCHOR = "    # 5. Meta Cloud API webhook"
LOCATION = f'''{MARKER}
    location = /webhooks/api-co-id/capture {{
        if ($request_method != POST) {{ return 404; }}
        client_max_body_size 64k;
        client_body_timeout 3s;
        limit_req zone=biconnect_webhook_rate burst=2 nodelay;
        limit_conn biconnect_api_conn 2;
        proxy_connect_timeout 1s;
        proxy_send_timeout 4s;
        proxy_read_timeout 4s;
        proxy_pass http://127.0.0.1:8795/capture/api-co-id;
    }}

'''


def atomic_write(path: Path, data: bytes, mode: int, uid: int, gid: int) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".biconnect-capture-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chown(temp_name, uid, gid)
        os.chmod(temp_name, mode)
        os.replace(temp_name, path)
        dirfd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def main_with_action(action: str) -> int:
    if os.geteuid() != 0:
        raise SystemExit("root is required")
    if TARGET.is_symlink() or not TARGET.is_file():
        raise SystemExit("Nginx target is not a regular non-symlink file")
    original = TARGET.read_bytes()
    text = original.decode("utf-8")
    if action == "apply":
        if MARKER in text:
            raise SystemExit("capture route already exists; refusing duplicate mutation")
        if text.count(ANCHOR) != 1:
            raise SystemExit("expected Nginx anchor is missing or ambiguous")
        updated = text.replace(ANCHOR, LOCATION + ANCHOR, 1).encode("utf-8")
    else:
        if text.count(MARKER) != 1:
            raise SystemExit("capture route marker is missing or ambiguous")
        start = text.index(MARKER)
        end = text.find(ANCHOR, start)
        if end < 0:
            raise SystemExit("capture route terminator is missing")
        updated = (text[:start] + text[end:]).encode("utf-8")
    if updated == original:
        print("NGINX_UNCHANGED")
        return 0

    BACKUP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chown(BACKUP_DIR, 0, 0)
    os.chmod(BACKUP_DIR, 0o700)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = BACKUP_DIR / f"biconnect-api.conf.capture-{action}-{timestamp}.bak"
    shutil.copy2(TARGET, backup)
    os.chown(backup, 0, 0)
    os.chmod(backup, 0o600)
    st = TARGET.stat()
    atomic_write(TARGET, updated, stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid)
    check = subprocess.run(["/usr/sbin/nginx", "-t"], capture_output=True, text=True, timeout=15)
    if check.returncode:
        atomic_write(TARGET, original, stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid)
        subprocess.run(["/usr/sbin/nginx", "-t"], capture_output=True, text=True, timeout=15)
        print("NGINX_TEST_FAILED_RESTORED")
        return 1
    print(f"NGINX_CONFIG_CHANGED backup={backup}")
    print("NGINX_TEST=PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("apply", "remove"))
    args = parser.parse_args()
    return main_with_action(args.action)


if __name__ == "__main__":
    raise SystemExit(main())
