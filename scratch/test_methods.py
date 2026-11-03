"""Test methods on /webhooks/{id}."""
import sys
import httpx
sys.path.insert(0, "backend")
from app.core.config import Settings

s = Settings()
api_key = s.api_co_id_api_key.get_secret_value() if s.api_co_id_api_key else None
headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

active_id = "cmvxo1zx2t39jjk9geiifegm2"
with httpx.Client(timeout=10) as client:
    r_opt = client.options(f"https://chat.api.co.id/api/v1/public/webhooks/{active_id}", headers=headers)
    print("OPTIONS /webhooks/{id}:", r_opt.status_code, r_opt.headers.get("allow", "N/A"), dict(r_opt.headers))

    r_post = client.post(f"https://chat.api.co.id/api/v1/public/webhooks/{active_id}", headers=headers, json={"url": "https://test.com"})
    print("POST /webhooks/{id}:", r_post.status_code, r_post.text)

