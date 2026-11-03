"""All-six-package mock demo. No real network, persistent secret or gateway call."""
import gc
import json
from pathlib import Path
import secrets
import sys
import tempfile
import time
import uuid

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import Settings
from app.domain.packages import PACKAGES
from app.integrations.doku.mock import mock_signature
from app.main import create_app


def main():
    with tempfile.TemporaryDirectory(prefix="biconnect-ruijie-mock-") as temporary:
        database_url = "sqlite:///" + str(Path(temporary) / "demo.db")
        engine = create_engine(database_url)
        config = Config(str(BACKEND / "alembic.ini"))
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        engine.dispose(); config.attributes.clear()
        del engine, config, connection
        gc.collect()
        settings = Settings(_env_file=None, environment="test", database_url=database_url,
            order_api_key=secrets.token_urlsafe(32), doku_mock_enabled=True,
            doku_mock_webhook_secret=secrets.token_urlsafe(32), midtrans_enabled=False,
            ruijie_mode="mock", ruijie_production_enabled=False, ruijie_mock_enabled=True,
            ruijie_mock_encryption_key=Fernet.generate_key().decode())
        app = create_app(settings)
        with TestClient(app) as client:
            for index, package in enumerate(PACKAGES):
                headers = {"X-API-Key": settings.order_api_key.get_secret_value(), "Idempotency-Key": f"ruijie-demo-{index}"}
                created = client.post("/orders", headers=headers, json={"whatsapp_number": "081234567890", "package_code": package.code})
                created.raise_for_status()
                order_id = created.json()["id"]
                intent = client.post(f"/doku/mock/orders/{order_id}/intent", headers=headers)
                intent.raise_for_status()
                raw = json.dumps({"simulation": True, "event_id": str(uuid.uuid4()), "order_id": order_id,
                    "reference": intent.json()["reference"], "amount_idr": package.price_idr,
                    "currency": "IDR", "status": "SUCCESS"}, separators=(",", ":")).encode()
                timestamp = str(int(time.time()))
                notification = client.post("/doku/mock/notifications", content=raw, headers={
                    "X-BiConnect-Mock-Timestamp": timestamp,
                    "X-BiConnect-Mock-Signature": mock_signature(raw, timestamp, settings.doku_mock_webhook_secret)})
                notification.raise_for_status()
                url = f"/ruijie/mock/orders/{order_id}"
                voucher = client.post(url + "/voucher", headers=headers)
                voucher.raise_for_status()
                replay = client.post(url + "/voucher", headers=headers)
                replay.raise_for_status()
                assert replay.json() == voucher.json()
                delivery = client.post(url + "/delivery", headers=headers)
                delivery.raise_for_status()
                assert delivery.json()["status"] == "MOCK_DELIVERED"
                print(package.code, "group:", voucher.json()["user_group_id"], "username:", voucher.json()["username"], "delivery: MOCK-NOT-SENT")
        del app, client
        gc.collect()
        print("MOCK ONLY - six simulated vouchers; passwords encrypted, never printed; no real Wi-Fi access or WhatsApp message.")
        print("Temporary database only. Existing PostgreSQL, gateway and production credentials were not used.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Mock demo failed:", type(error).__name__, "- private values omitted.")
        raise SystemExit(1)
