"""Small stdlib-only reader for the systemd-provided capture credential."""
from pathlib import Path


def read_capture_secret_file(filename: str) -> str:
    path = Path(filename)
    if path.is_symlink() or not path.is_file():
        raise OSError("credential must be a regular file")
    return path.read_text(encoding="utf-8")
