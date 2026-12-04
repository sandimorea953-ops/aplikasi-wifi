#!/usr/bin/env python3
"""Install an API.CO.ID diagnostic webhook secret received on stdin.

Run as root. The value is never written to stdout/stderr and is never accepted
as a command-line argument. Existing credentials are never overwritten.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

DESTINATION = Path("/etc/biconnect/api-co-id-capture.secret")


def main() -> int:
    if os.geteuid() != 0:
        print("ERROR: root privileges required", file=sys.stderr)
        return 1
    parent = DESTINATION.parent
    parent_stat = parent.lstat()
    if not parent.is_dir() or parent_stat.st_uid != 0 or parent_stat.st_mode & 0o022:
        print("ERROR: credential directory is not protected", file=sys.stderr)
        return 1
    data = bytearray(sys.stdin.buffer.read(4097))
    if data.endswith(b"\n"):
        data = data[:-1]
    if not 16 <= len(data) <= 4096 or any(byte < 0x20 or byte == 0x7F for byte in data):
        print("ERROR: credential input is invalid", file=sys.stderr)
        return 1
    try:
        data.decode("utf-8", errors="strict")
    except UnicodeError:
        print("ERROR: credential encoding is invalid", file=sys.stderr)
        return 1

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = None
    try:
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
        print("ERROR: credential already exists; refusing overwrite", file=sys.stderr)
        return 2
    except OSError:
        if fd is not None:
            os.close(fd)
        try:
            DESTINATION.unlink()
        except OSError:
            pass
        print("ERROR: credential could not be installed", file=sys.stderr)
        return 1
    finally:
        # Best effort only; Python cannot guarantee erasure of all copies.
        for index in range(len(data)):
            data[index] = 0
    print("CAPTURE_SECRET_INSTALLED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
