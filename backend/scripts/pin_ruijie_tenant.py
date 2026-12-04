"""Helper tool for operator to securely pin the discovered Ruijie Tenant ID.

Updates .private/ruijie_api.env without touching credentials or customer database.
"""
import os
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BASE_DIR.parent / ".private" / "ruijie_api.env"


def pin_tenant(tenant_id: str):
    tenant_id = tenant_id.strip()
    if not tenant_id:
        print("[ERROR] Tenant ID cannot be empty.")
        sys.exit(1)

    if not ENV_FILE.exists():
        print(f"[ERROR] {ENV_FILE} does not exist. Run setup_ruijie_credentials.py first.")
        sys.exit(1)

    lines = []
    with open(ENV_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()

    found = False
    new_lines = []
    for line in lines:
        if line.strip().startswith("BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID="):
            new_lines.append(f"BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID={tenant_id}\n")
            found = True
        else:
            new_lines.append(line)

    if not found:
        new_lines.append(f"BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID={tenant_id}\n")

    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    print(f"[SUCCESS] Pinned expected tenant ID to: '{tenant_id}' in {ENV_FILE}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        tid = sys.argv[1]
    else:
        tid = input("Enter Ruijie Tenant ID to pin: ")
    pin_tenant(tid)
