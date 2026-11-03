"""Check API.CO.ID webhook update endpoint."""
import sys
sys.path.insert(0, "backend")
from app.core.config import Settings
import httpx

s = Settings()
api_key = s.api_co_id_api_key.get_secret_value() if s.api_co_id_api_key else None
headers = {"Authorization": f"Bearer {api_key}"}

with httpx.Client(timeout=10) as client:
    r = client.get("https://chat.api.co.id/api/v1/public/webhooks", headers=headers)
    print("GET WEBHOOKS:", r.status_code, r.json())

