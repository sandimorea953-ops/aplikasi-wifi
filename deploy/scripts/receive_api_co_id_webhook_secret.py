#!/usr/bin/env python3
"""Install a permanent API.CO.ID webhook secret into the protected env file.

The value is read only from stdin, never accepted as an argument, and never
printed. Existing non-empty values are not overwritten. The caller must not
activate the webhook or restart a service as part of secret installation.
"""
from __future__ import annotations

import os
import stat
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ENV_FILE = Path("/etc/biconnect/biconnect.env")
BACKUP_DIR = Path("/var/backups/biconnect/config")
KEY = "BICONNECT_API_CO_ID_WEBHOOK_SECRET"


def validate_secret(raw: bytes) -> str:
    if not 16 <= len(raw) <= 4096:
        raise ValueError("invalid secret length")
    value = raw.decode("utf-8", errors="strict")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise ValueError("control characters are not allowed")
    return value


def render_env(original: bytes, secret: str) -> bytes:
    text = original.decode("utf-8", errors="strict")
    lines = text.splitlines(keepends=True)
    matches: list[int] = []
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _ = stripped.split("=", 1)
        if name.strip() == KEY:
            matches.append(index)
    if len(matches) > 1:
        raise ValueError("duplicate setting")

    escaped = secret.replace("\\", "\\\\").replace('"', '\\"')
    encoded = f'"{escaped}"'
    if matches:
        index = matches[0]
        line = lines[index]
        stripped = line.lstrip()
        _, existing = stripped.split("=", 1)
        existing = existing.rstrip("\r\n").strip()
        if existing not in ("", "''", '""'):
            raise FileExistsError("refusing to overwrite existing secret")
        prefix = line[: len(line) - len(stripped)]
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        lines[index] = f"{prefix}{KEY}={encoded}{ending}"
        return "".join(lines).encode("utf-8")

    ending = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith(("\n", "\r")):
        text += ending
    return (text + f"{KEY}={encoded}{ending}").encode("utf-8")


def _protected_regular_file(path: Path) -> os.stat_result:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077:
        raise PermissionError("environment file is not protected")
    return info


def _write_new_backup(path: Path, content: bytes) -> Path:
    if BACKUP_DIR.exists():
        info = BACKUP_DIR.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077:
            raise PermissionError("backup directory is not protected")
    else:
        BACKUP_DIR.mkdir(mode=0o700, parents=True)
        os.chown(BACKUP_DIR, 0, 0)
        os.chmod(BACKUP_DIR, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = BACKUP_DIR / f"biconnect.env.webhook-secret-{stamp}-{os.getpid()}.bak"
    fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        view = memoryview(content)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fchown(fd, 0, 0)
        os.fchmod(fd, 0o600)
        os.fsync(fd)
    finally:
        os.close(fd)
    return backup


def install(raw: bytes, *, env_file: Path = ENV_FILE) -> None:
    if os.geteuid() != 0:
        raise PermissionError("root required")
    parent = env_file.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or stat.S_IMODE(parent.st_mode) & 0o022:
        raise PermissionError("environment directory is not protected")
    original_stat = _protected_regular_file(env_file)
    secret = validate_secret(raw)
    original = env_file.read_bytes()
    updated = render_env(original, secret)
    if updated == original:
        raise ValueError("no environment change")

    _write_new_backup(env_file, original)
    fd, temporary = tempfile.mkstemp(prefix=".biconnect-env-", dir=env_file.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(updated)
            stream.flush()
            os.fchown(stream.fileno(), original_stat.st_uid, original_stat.st_gid)
            os.fchmod(stream.fileno(), stat.S_IMODE(original_stat.st_mode))
            os.fsync(stream.fileno())
        os.replace(temporary, env_file)
        dirfd = os.open(env_file.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def main() -> int:
    raw = bytearray(sys.stdin.buffer.read(4097))
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    try:
        install(bytes(raw))
    except Exception:
        print("WEBHOOK_SECRET_INSTALL_FAILED", file=sys.stderr)
        return 1
    finally:
        for index in range(len(raw)):
            raw[index] = 0
    print("WEBHOOK_SECRET_INSTALLED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
