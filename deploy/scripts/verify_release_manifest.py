"""Read-only verification of an extracted code-only release; never starts services."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys


def verify(root, expected_tag=None):
    root = root.resolve()
    manifest = json.loads((root / 'MANIFEST.json').read_text())
    if expected_tag is not None and manifest['release_tag'] != expected_tag:
        raise ValueError('Release tag differs from manifest')
    actual = set()
    for path in root.rglob('*'):
        if path.is_symlink():
            raise ValueError('Bundle contains symlink')
        if path.is_dir():
            continue
        relative = path.relative_to(root).as_posix()
        actual.add(relative)
    if actual != set(manifest['files']) | {'MANIFEST.json'}:
        raise ValueError('Bundle file inventory differs from manifest')
    for relative, info in manifest['files'].items():
        name = PurePosixPath(relative)
        if name.is_absolute() or '..' in name.parts or '\\' in relative:
            raise ValueError('Unsafe manifest path')
        if any(p.startswith('.env') or p in ('.private', '.git', 'node_modules', '__pycache__') for p in name.parts):
            raise ValueError('Forbidden release file')
        path = root / relative
        if not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError('Unsafe file')
        if hashlib.sha256(path.read_bytes()).hexdigest() != info['sha256']:
            raise ValueError('Release checksum mismatch')
    return len(manifest['files'])


if __name__ == '__main__':
    try:
        count = verify(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
    except (ValueError, KeyError, OSError):
        print('Release manifest verification FAILED', file=sys.stderr)
        raise SystemExit(1)
    print(f'Release manifest verification PASS: {count} files')
