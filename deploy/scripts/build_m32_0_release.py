"""Build and verify the BiConnect M32 release candidate archive (`v0.32.0-rc1`).

Extends `build_m31_6_release.py` helpers cleanly without modifying historical archives
(`v0.31.0-rc1` through `v0.31.6-rc1`), adding M32 inbound bridge & pilot console runtime assets.
"""
from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
VENV_SITE = BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (SCRIPTS_DIR, BACKEND_DIR, VENV_SITE):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.domain.packages import CANONICAL_CATALOG_REGISTRY, CATALOG_APPROVAL_VERSION, get_active_bot_packages  # noqa: E402
from build_m31_6_release import runtime_files, safe_bytes  # noqa: E402


def build_release() -> dict[str, str | int]:
    reasons = runtime_files()
    reasons["backend/scripts/pilot_console.py"] = "M32 local operator pilot observability & emergency stop CLI"
    contents = {name: safe_bytes(name) for name in sorted(reasons) if (ROOT / name).is_file()}
    digest = hashlib.sha256(
        b"".join(name.encode() + hashlib.sha256(data).digest() for name, data in contents.items())
    ).hexdigest()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tag = "v0.32.0-rc1"
    output = ROOT / "backend/test-output/releases" / tag
    output.mkdir(parents=True, exist_ok=True)

    try:
        git_head = os.environ.get("BICONNECT_GIT_HEAD") or subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except Exception:
        git_head = os.environ.get("BICONNECT_GIT_HEAD") or "UNKNOWN"

    try:
        tracked = set(subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0"))
    except Exception:
        tracked = set()

    try:
        workspace_dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    except Exception:
        workspace_dirty = True

    active_pkgs = get_active_bot_packages()
    manifest = {
        "release_tag": tag,
        "milestone": "M32 — COMPLETE END-TO-END SYSTEM, POSTGRESQL ACCEPTANCE & CONTROLLED WHATSAPP LIVE PILOT READINESS",
        "package_approval_version": CATALOG_APPROVAL_VERSION,
        "source_sha256": digest,
        "git_head": git_head,
        "build_timestamp_utc": stamp,
        "workspace_dirty": workspace_dirty,
        "text_normalization": "LF",
        "production_deployment": "PACKAGE_BUILT_DEPLOY_DEFERRED",
        "live_pilot_authorization": "REQUIRES_FRESH_OPERATOR_APPROVAL",
        "canonical_packages": len(active_pkgs),
        "pricing_invariants": {p.code: p.price_idr for p in active_pkgs},
        "included_package_registry": {
            code: {
                "lifecycle_status": rec.lifecycle_status,
                "ruijie_verification_status": rec.ruijie_verification_status,
                "price_idr": rec.package.price_idr,
                "user_group_id": rec.package.user_group_id,
                "replaced_by_code": rec.replaced_by_code,
                "legacy_group_preserved": rec.legacy_group_preserved,
            }
            for code, rec in CANONICAL_CATALOG_REGISTRY.items()
        },
        "required_safety_flags": {
            "BICONNECT_STOP_SALE_ENABLED": "true",
            "BICONNECT_LIVE_WRITES_DISABLED": "true",
            "BICONNECT_DOKU_MODE": "sandbox",
            "BICONNECT_RUIJIE_MODE": "mock",
            "BICONNECT_MAYAR_ENABLED": "false",
            "BICONNECT_AUTO_REPLENISHMENT_ENABLED": "false",
            "BICONNECT_DIRECT_ADAPTER_MODE": "MOCK",
            "BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED": "false",
            "BICONNECT_CATALOG_MODE": "BOT",
        },
        "files": {
            name: {
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "tracked": name in tracked,
                "reason": reasons[name],
            }
            for name, data in contents.items()
        },
    }
    encoded = (json.dumps(manifest, indent=2) + "\n").encode()
    archive_name = f"biconnect-{tag}.tar.gz"
    archive = output / archive_name

    with archive.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped, tarfile.open(
        fileobj=zipped, mode="w"
    ) as tar:
        for name, data in {**contents, "MANIFEST.json": encoded}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))

    tarball_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum_file = output / f"biconnect-{tag}.sha256"
    checksum_file.write_text(f"{tarball_sha256}  {archive_name}\n", encoding="utf-8")

    manifest_file = output / "MANIFEST.json"
    manifest_file.write_bytes(encoded)

    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        assert len({m.name for m in members}) == len(members)
        assert set(m.name for m in members) == set(contents) | {"MANIFEST.json"}

    print("RELEASE CANDIDATE BUILT SUCCESSFULLY:")
    print(f"Tag: {tag}")
    print(f"Archive: {archive} ({archive.stat().st_size} bytes)")
    print(f"Archive SHA-256: {tarball_sha256}")
    print(f"Files included: {len(contents)}")
    return {
        "tag": tag,
        "archive_path": str(archive),
        "archive_bytes": archive.stat().st_size,
        "archive_sha256": tarball_sha256,
        "file_count": len(contents),
        "manifest_path": str(manifest_file),
    }


if __name__ == "__main__":
    print(json.dumps(build_release(), indent=2))
