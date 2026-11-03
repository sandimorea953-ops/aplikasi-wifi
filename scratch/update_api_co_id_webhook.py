"""Update API.CO.ID active webhook to current Cloudflare tunnel URL."""
import sys
import json
import httpx
sys.path.insert(0, "backend")
from app.core.config import Settings

s = Settings()
api_key = s.api_co_id_api_key.get_secret_value() if s.api_co_id_api_key else None
if not api_key:
    print("ERROR: Missing API key")
    sys.exit(1)

headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json"
}

# 1. Read current tunnel URL from status file
status_path = "C:/Users/CYBORG/BiConnect/.private/meta_public_webhook_status.json"
with open(status_path, "r", encoding="utf-8") as f:
    status_data = json.load(f)

public_base = status_data["public_base_url"]
target_url = f"{public_base}/webhooks/api-co-id/native"
print(f"Target Webhook URL: {target_url}")

with httpx.Client(timeout=10) as client:
    # 2. List current webhooks
    r = client.get("https://chat.api.co.id/api/v1/public/webhooks", headers=headers)
    print("List webhooks status:", r.status_code)
    webhooks = r.json().get("data", [])
    for w in webhooks:
        print(f"ID: {w.get('id')}, Name: {w.get('name')}, Active: {w.get('is_active')}, URL: {w.get('url')}")
    
    # 3. Find active webhook cmvxo1zx2t39jjk9geiifegm2
    active_id = "cmvxo1zx2t39jjk9geiifegm2"
    webhook_obj = next((w for w in webhooks if w.get("id") == active_id), None)
    if not webhook_obj:
        print(f"ERROR: Active webhook {active_id} not found!")
        sys.exit(1)
        
    print(f"Current URL for {active_id}: {webhook_obj.get('url')}")
    if webhook_obj.get("url") == target_url:
        print("Webhook URL already matches target URL!")
    else:
        print(f"Updating {active_id} to {target_url}...")
        # Try PUT first, or PATCH if PUT returns 405
        put_payload = {
            "name": webhook_obj.get("name", "BiConnect-Native-Interactive"),
            "url": target_url,
            "events": webhook_obj.get("events", ["message.received"]),
            "channels": webhook_obj.get("channels", ["whatsapp"]),
            "is_active": True
        }
        resp = client.put(f"https://chat.api.co.id/api/v1/public/webhooks/{active_id}", headers=headers, json=put_payload)
        print("PUT response:", resp.status_code, resp.text)
        if resp.status_code != 200:
            print("Trying PATCH...")
            resp = client.patch(f"https://chat.api.co.id/api/v1/public/webhooks/{active_id}", headers=headers, json={"url": target_url})
            print("PATCH response:", resp.status_code, resp.text)

    # 4. Verify after update
    r_verify = client.get("https://chat.api.co.id/api/v1/public/webhooks", headers=headers)
    webhooks_after = r_verify.json().get("data", [])
    active_after = next((w for w in webhooks_after if w.get("id") == active_id), None)
    if active_after:
        print(f"VERIFIED: ID: {active_after.get('id')}, Active: {active_after.get('is_active')}, URL: {active_after.get('url')}")
    else:
        print("Verification failed!")

