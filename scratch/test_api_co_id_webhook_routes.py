"""Test API.CO.ID Webhooks CRUD capabilities."""
import sys
import httpx
sys.path.insert(0, "backend")
from app.core.config import Settings

s = Settings()
api_key = s.api_co_id_api_key.get_secret_value() if s.api_co_id_api_key else None
headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

active_id = "cmvxo1zx2t39jjk9geiifegm2"
with httpx.Client(timeout=10) as client:
    # Test GET by ID
    r_get = client.get(f"https://chat.api.co.id/api/v1/public/webhooks/{active_id}", headers=headers)
    print("GET /webhooks/{id}:", r_get.status_code, r_get.text)

    # Test OPTIONS /webhooks
    r_opt = client.options("https://chat.api.co.id/api/v1/public/webhooks", headers=headers)
    print("OPTIONS /webhooks:", r_opt.status_code, r_opt.headers.get("allow", "N/A"))

    # Test POST /webhooks with empty or mock body to see validation error or route exists
    r_post = client.post("https://chat.api.co.id/api/v1/public/webhooks", headers=headers, json={})
    print("POST /webhooks:", r_post.status_code, r_post.text)

