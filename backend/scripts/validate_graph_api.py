"""Validate Phone Number ID and Access Token against official Meta Graph API (Read-Only)."""
import json
import re
import sys
from pathlib import Path
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings

s = get_settings()

phone_id = s.meta_phone_number_id
token = s.meta_access_token.get_secret_value() if s.meta_access_token else None
version = s.meta_graph_api_version or "v18.0"

if not phone_id or not token:
    print(json.dumps({
        "status": "FAILED",
        "error": "Phone Number ID or Access Token missing in configuration"
    }))
    sys.exit(1)

# Masked details for reporting
def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NONE]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"

url = f"https://graph.facebook.com/{version}/{phone_id}"
headers = {
    "Authorization": f"Bearer {token}",
    "User-Agent": "BiConnect-Meta-Validator/1.0",
}

print(f"Calling Meta Graph API (Read-Only Phone Inspection): {version}/{phone_id}")

req = urllib.request.Request(url, headers=headers)
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        # Sanitize data for output
        result = {
            "status": "VALID",
            "http_code": resp.status,
            "phone_number_id": phone_id,
            "display_phone_number": mask_phone(data.get("display_phone_number")),
            "verified_name": data.get("verified_name"),
            "quality_rating": data.get("quality_rating"),
            "code_verification_status": data.get("code_verification_status"),
        }
        print(json.dumps(result, indent=2))
        sys.exit(0)
except urllib.error.HTTPError as e:
    err_body = e.read().decode("utf-8", errors="replace")
    try:
        err_json = json.loads(err_body)
    except Exception:
        err_json = {"raw": err_body}
    result = {
        "status": "INVALID",
        "http_code": e.code,
        "error_type": err_json.get("error", {}).get("type"),
        "error_message": err_json.get("error", {}).get("message"),
        "error_code": err_json.get("error", {}).get("code"),
    }
    print(json.dumps(result, indent=2))
    sys.exit(1)
except Exception as exc:
    print(json.dumps({"status": "NETWORK_ERROR", "error": str(exc)}, indent=2))
    sys.exit(1)

