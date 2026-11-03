"""Inspect App Secret update without leaking secrets."""
import hashlib
import json
import sys
from pathlib import Path
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings

s = get_settings()
app_id = s.meta_app_id or "987544664403641"
app_secret = s.meta_app_secret.get_secret_value() if s.meta_app_secret else ""
version = s.meta_graph_api_version or "v18.0"

if not app_secret:
    print(json.dumps({"status": "FAILED", "reason": "App Secret is empty"}))
    sys.exit(1)

secret_hash = hashlib.sha256(app_secret.encode("utf-8")).hexdigest()[:8]
is_hex_32 = len(app_secret) == 32 and all(c in "0123456789abcdefABCDEF" for c in app_secret)

print(f"App ID: {app_id}")
print(f"Secret Length: {len(app_secret)}")
print(f"Is 32-char Hex: {is_hex_32}")
print(f"SHA-256 Hash Prefix: {secret_hash}")

# Check with Meta Graph API
app_token = f"{app_id}|{app_secret}"
url = f"https://graph.facebook.com/{version}/{app_id}?access_token={app_token}&fields=id,name"

req = urllib.request.Request(url, headers={"User-Agent": "BiConnect-AppSecret-Validator/2.0"})
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode())
        print(f"HTTP Status: {resp.status}")
        print(f"Meta Confirmed App ID: {data.get('id')}")
        print(f"Meta Confirmed App Name: {data.get('name')}")
        if str(data.get("id")) == str(app_id):
            print("APP_SECRET_VALID: YES")
        else:
            print("APP_SECRET_VALID: NO (App ID mismatch)")
except urllib.error.HTTPError as e:
    err = e.read().decode("utf-8", errors="replace")
    print(f"HTTP Status: {e.code}")
    print(f"Error: {err}")
    print("APP_SECRET_VALID: NO")
except Exception as exc:
    print(f"Error: {exc}")
    print("APP_SECRET_VALID: NO")

