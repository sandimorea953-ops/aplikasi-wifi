#!/usr/bin/env python3
"""Install API.CO.ID API key from stdin as a root-only credential file."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

DESTINATION = Path("/etc/biconnect/api-co-id-api-key")


def main() -> int:
    if os.geteuid() != 0:
        print("ERROR: root privileges required", file=sys.stderr)
        return 1
    parent = DESTINATION.parent
    try:
        parent_stat = parent.lstat()
    except OSError:
        print("ERROR: credential directory unavailable", file=sys.stderr)
        return 1
    if not parent.is_dir() or parent_stat.st_uid != 0 or parent_stat.st_mode & 0o022:
        print("ERROR: credential directory is not protected", file=sys.stderr)
        return 1

    data = bytearray(sys.stdin.buffer.read(4097))
    if data.endswith(b"\n"):
        data = data[:-1]
    try:
        value = data.decode("ascii", errors="strict")
    except UnicodeError:
        value = ""
    if not re.fullmatch(r"[A-Za-z0-9._-]{16,4096}", value):
        print("ERROR: credential input is invalid", file=sys.stderr)
        for index in range(len(data)):
            data[index] = 0
        return 1

    fd = None
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(DESTINATION, flags, 0o600)
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            view = view[written:]
        os.fsync(fd)
        os.fchown(fd, 0, 0)
        os.fchmod(fd, 0o600)
        os.close(fd)
        fd = None
    except FileExistsError:
        print("ERROR: API key file already exists; refusing overwrite", file=sys.stderr)
        return 2
    except OSError:
        if fd is not None:
            os.close(fd)
        try:
            DESTINATION.unlink()
        except OSError:
            pass
        print("ERROR: API key could not be installed", file=sys.stderr)
        return 1
    finally:
        for index in range(len(data)):
            data[index] = 0
    print("API_CO_ID_KEY_INSTALLED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
