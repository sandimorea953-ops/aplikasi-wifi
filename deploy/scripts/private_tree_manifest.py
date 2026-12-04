#!/usr/bin/env python3
"""Create/compare a metadata and SHA-256 inventory without printing file data."""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import stat
import sys
from pathlib import Path


def xattr_hashes(path: Path) -> dict[str, str]:
    try:
        names = sorted(os.listxattr(path, follow_symlinks=False))
    except OSError as exc:
        if exc.errno in {errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}:
            return {}
        raise
    return {
        name: hashlib.sha256(os.getxattr(path, name, follow_symlinks=False)).hexdigest()
        for name in names
    }


def inventory(root: Path) -> list[dict[str, object]]:
    root = Path(os.path.abspath(root))
    result: list[dict[str, object]] = []

    def walk(directory: Path) -> None:
        for entry in sorted(os.scandir(directory), key=lambda item: item.name):
            path = Path(entry.path)
            relative = path.relative_to(root).as_posix()
            if "\n" in relative or "\r" in relative or relative.startswith("../"):
                raise ValueError("unsupported private filename")
            info = path.lstat()
            common: dict[str, object] = {
                "path": relative,
                "uid": info.st_uid,
                "gid": info.st_gid,
                "mode": stat.S_IMODE(info.st_mode),
                "mtime_ns": info.st_mtime_ns,
                "nlink": info.st_nlink,
                "device": info.st_dev,
                "inode": info.st_ino,
            }
            common["xattrs"] = xattr_hashes(path)
            if stat.S_ISDIR(info.st_mode):
                common["type"] = "directory"
                result.append(common)
                walk(path)
            elif stat.S_ISREG(info.st_mode):
                digest = hashlib.sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                common.update(type="file", size=info.st_size, sha256=digest.hexdigest())
                result.append(common)
            else:
                raise ValueError("private tree contains a symlink or special file")

    root_info = root.lstat()
    if not stat.S_ISDIR(root_info.st_mode):
        raise ValueError("private root must be a real directory")
    result.append({
        "path": ".",
        "type": "directory",
        "uid": root_info.st_uid,
        "gid": root_info.st_gid,
        "mode": stat.S_IMODE(root_info.st_mode),
        "mtime_ns": root_info.st_mtime_ns,
        "nlink": root_info.st_nlink,
        "device": root_info.st_dev,
        "inode": root_info.st_ino,
    })
    result[0]["xattrs"] = xattr_hashes(root)
    walk(root)
    return result


def comparable(items: list[dict[str, object]]) -> list[dict[str, object]]:
    # Inodes and link counts vary across a copy. All content, owner,
    # permission, xattr and timestamp fields must still match.
    return [
        {key: value for key, value in item.items() if key not in {"nlink", "device", "inode"}}
        for item in items
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    write = sub.add_parser("write")
    write.add_argument("root", type=Path)
    write.add_argument("manifest", type=Path)
    compare = sub.add_parser("compare")
    compare.add_argument("expected", type=Path)
    compare.add_argument("actual_root", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "write":
            records = inventory(args.root)
            args.manifest.write_text(
                json.dumps(records, sort_keys=True, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            os.chmod(args.manifest, 0o600)
            print(f"PRIVATE_MANIFEST_WRITTEN entries={len(records)}")
            return 0
        expected = json.loads(args.expected.read_text(encoding="utf-8"))
        actual = inventory(args.actual_root)
        if comparable(expected) != comparable(actual):
            print("PRIVATE_MANIFEST_MISMATCH", file=sys.stderr)
            return 1
        print(f"PRIVATE_MANIFEST_MATCH entries={len(actual)}")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        # Do not include paths or content in errors; the manifest may include
        # private filenames and checksums.
        print(f"PRIVATE_MANIFEST_ERROR {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
