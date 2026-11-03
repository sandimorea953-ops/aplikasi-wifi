"""Test possible webhook update routes on chat.api.co.id."""
import sys
import httpx
sys.path.insert(0, "backend")
from app.core.config import Settings

s = Settings()
api_key = s.api_co_id_api_key.get_secret_value() if s.api_co_id_api_key else None
headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
new_url = "https://pizza-cake-resist-alias.trycloudflare.com/webhooks/api-co-id/native"
payload = {"url": new_url, "id": "cmvxo1zx2t39jjk9geiifegm2"}

routes = [
    ("PUT", "https://chat.api.co.id/api/v1/public/webhooks"),
    ("PATCH", "https://chat.api.co.id/api/v1/public/webhooks"),
    ("POST", "https://chat.api.co.id/api/v1/public/webhooks/update"),
    ("PUT", "https://chat.api.co.id/api/v1/public/webhook"),
    ("POST", "https://chat.api.co.id/api/v1/public/phone-numbers/cmvua5domzxbljk9gl7u598tx/webhook"),
    ("PUT", "https://chat.api.co.id/api/v1/public/phone-numbers/cmvua5domzxbljk9gl7u598tx/webhook"),
    ("PUT", "https://chat.api.co.id/api/v1/public/webhooks/cmvxo1zx2t39jjk9geiifegm2/url"),
    ("PATCH", "https://chat.api.co.id/api/v1/public/webhooks/cmvxo1zx2t39jjk9geiifegm2/url"),
]

with httpx.Client(timeout=10) as client:
    for method, url in routes:
        try:
            r = client.request(method, url, headers=headers, json=payload)
            print(f"{method} {url} -> {r.status_code} {r.text[:100]}")
        except Exception as e:
            print(f"{method} {url} -> EXCEPTION: {e}")

