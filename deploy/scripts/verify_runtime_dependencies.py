"""Read-only check of exact, self-contained pinned runtime requirements."""
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import re
import sys


def verify(requirements, installed_version=version):
    count = 0
    for line in requirements.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        match = re.fullmatch(r'([A-Za-z0-9_.-]+)(?:\[[A-Za-z0-9_,.-]+\])?==([A-Za-z0-9_.+!-]+)', line)
        if not match:
            raise ValueError('Only self-contained exact requirements are accepted')
        name, required = match.groups()
        if installed_version(name) != required:
            raise ValueError(f'Runtime dependency version mismatch: {name}')
        count += 1
    if not count:
        raise ValueError('Requirements are empty')
    return count


if __name__ == '__main__':
    try:
        count = verify(Path(sys.argv[1]).read_text())
    except (ValueError, PackageNotFoundError):
        print('Runtime dependency verification FAILED; shared venv unchanged', file=sys.stderr)
        raise SystemExit(1)
    print(f'Exact runtime dependency verification PASS: {count} distributions')
