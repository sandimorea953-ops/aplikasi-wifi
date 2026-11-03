"""Probe public API.CO.ID webhook endpoint over active Cloudflare tunnel."""
import hashlib
import hmac
import json
import sys
from pathlib import Path
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import Settings

s = Settings()
base_url = "https://pizza-cake-resist-alias.trycloudflare.com"
webhook_url = f"{base_url}/webhooks/api-co-id/native"
secret = s.api_co_id_webhook_secret.get_secret_value() if s.api_co_id_webhook_secret else None

print(f"Target Public Webhook URL: {webhook_url}")
print(f"Signing Secret Present:   {bool(secret)}")

# 1. GET Health Check
req_get = urllib.request.Request(webhook_url)
try:
    with urllib.request.urlopen(req_get, timeout=10) as resp:
        print(f"1. GET Health: HTTP {resp.status} - {resp.read().decode()}")
except Exception as e:
    print(f"1. GET Health Error: {e}")

# 2. POST Missing Signature
try:
    req = urllib.request.Request(webhook_url, data=b"{}", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        print(f"2. POST Missing Sig: HTTP {resp.status} (UNEXPECTED)")
except urllib.error.HTTPError as e:
    print(f"2. POST Missing Sig: HTTP {e.code} (Expected 403: {e.code == 403})")

# 3. POST Invalid Signature
try:
    headers = {"Content-Type": "application/json", "X-Webhook-Signature": "0000000000000000000000000000000000000000000000000000000000000000"}
    req = urllib.request.Request(webhook_url, data=b"{}", headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        print(f"3. POST Invalid Sig: HTTP {resp.status} (UNEXPECTED)")
except urllib.error.HTTPError as e:
    print(f"3. POST Invalid Sig: HTTP {e.code} (Expected 403: {e.code == 403})")

