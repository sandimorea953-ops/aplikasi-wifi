"""Simulate an inbound Meta webhook POST event with real signature and observe end-to-end pipeline."""
import hashlib
import hmac
import json
import sys
import time
import uuid
from pathlib import Path
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings
s = get_settings()

secret = s.meta_app_secret.get_secret_value() if s.meta_app_secret else ""
token = s.meta_access_token.get_secret_value() if s.meta_access_token else ""
phone_id = s.meta_phone_number_id
tester_phone = "62895618314660"

wamid_test = f"wamid.PILOT_INBOUND_{uuid.uuid4().hex[:8]}"

payload = {
    "object": "whatsapp_business_account",
    "entry": [
        {
            "id": phone_id or "1473310042523635",
            "changes": [
                {
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {
                            "display_phone_number": "15556360251",
                            "phone_number_id": phone_id or "1473310042523635"
                        },
                        "contacts": [
                            {
                                "profile": {"name": "BiConnect Tester"},
                                "wa_id": tester_phone
                            }
                        ],
                        "messages": [
                            {
                                "from": tester_phone,
                                "id": wamid_test,
                                "timestamp": str(int(time.time())),
                                "text": {"body": "Halo"},
                                "type": "text"
                            }
                        ]
                    },
                    "field": "messages"
                }
            ]
        }
    ]
}

body_bytes = json.dumps(payload).encode("utf-8")
sig = "sha256=" + hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()

print(f"Generated test payload: {len(body_bytes)} bytes")
print(f"Generated signature: {sig[:18]}... (len={len(sig)})")
print(f"Target recipient: {tester_phone[:3]}***{tester_phone[-4:]}")
print(f"Inbound WAMID: {wamid_test}")

url = "http://127.0.0.1:8792/bot/meta/webhook"
req = urllib.request.Request(
    url,
    data=body_bytes,
    headers={
        "Content-Type": "application/json",
        "X-Hub-Signature-256": sig,
        "User-Agent": "BiConnect-Simulation-Probe/1.0"
    }
)

try:
    with urllib.request.urlopen(req, timeout=15) as resp:
        res_body = resp.read().decode("utf-8")
        print("\n--- WEBHOOK POST RESPONSE ---")
        print(f"Status Code: {resp.status}")
        print(f"Body: {res_body}")
except urllib.error.HTTPError as e:
    err_body = e.read().decode("utf-8", errors="replace")
    print(f"\n--- WEBHOOK ERROR {e.code} ---")
    print(err_body)
except Exception as exc:
    print(f"\n--- REQUEST FAILED: {exc} ---")

