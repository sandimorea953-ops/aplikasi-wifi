"""One-command local demo with an isolated temporary database and in-memory keys.

No DOKU or Ruijie network request. No existing database or environment is changed.
"""
import json
import gc
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import uuid

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from alembic import command
from alembic.config import Config
import httpx
from pydantic import SecretStr
from sqlalchemy import create_engine

from app.integrations.doku.mock import mock_signature


def main():
    with tempfile.TemporaryDirectory(prefix="biconnect-doku-mock-") as temporary:
        database_url = "sqlite:///" + str(Path(temporary) / "simulation.db")
        engine = create_engine(database_url)
        config = Config(str(BACKEND / "alembic.ini"))
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        engine.dispose()
        # Alembic/SQLite cursors can retain file handles until cyclic GC on Windows.
        config.attributes.clear()
        del connection, engine, config
        gc.collect()
        api_key = secrets.token_urlsafe(32)
        secret = SecretStr(secrets.token_urlsafe(32))
        environment = os.environ.copy()
        environment.update({"BICONNECT_ENVIRONMENT": "test", "BICONNECT_DATABASE_URL": database_url,
            "BICONNECT_ORDER_API_KEY": api_key, "BICONNECT_DOKU_MOCK_ENABLED": "true",
            "BICONNECT_DOKU_MOCK_WEBHOOK_SECRET": secret.get_secret_value(),
            "BICONNECT_DOKU_MODE": "sandbox", "BICONNECT_MIDTRANS_ENABLED": "false",
            "BICONNECT_DOKU_CHECKOUT_ACCESS_CONFIRMED": "false", "BICONNECT_DOKU_SNAP_ACCESS_CONFIRMED": "false"})
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=BACKEND, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Local server failed to start")
                    try:
                        if client.get("/health").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Local server startup timed out")
                headers = {"X-API-Key": api_key, "Idempotency-Key": "isolated-demo"}
                created = client.post("/orders", headers=headers, json={"whatsapp_number": "081234567890", "package_code": "7HARI_25GB"})
                created.raise_for_status()
                order = created.json()
                url = f"/doku/mock/orders/{order['id']}"
                response = client.post(url + "/intent", headers=headers)
                response.raise_for_status()
                intent = response.json()
                assert intent["simulation"] is True and intent["payment_url"] is None
                assert client.post(url + "/intent", headers=headers).json()["payment_id"] == intent["payment_id"]
                body = json.dumps({"simulation": True, "event_id": str(uuid.uuid4()), "order_id": order["id"],
                    "reference": intent["reference"], "amount_idr": intent["amount_idr"], "currency": "IDR", "status": "SUCCESS"}, separators=(",", ":")).encode()
                timestamp = str(int(time.time()))
                notification_headers = {"X-BiConnect-Mock-Timestamp": timestamp,
                    "X-BiConnect-Mock-Signature": mock_signature(body, timestamp, secret)}
                notification = client.post("/doku/mock/notifications", content=body, headers=notification_headers)
                notification.raise_for_status()
                replay = client.post("/doku/mock/notifications", content=body, headers=notification_headers)
                replay.raise_for_status()
                assert replay.json()["duplicate"] is True
                provision = client.post(url + "/provision", headers=headers)
                provision.raise_for_status()
                again = client.post(url + "/provision", headers=headers)
                again.raise_for_status()
                assert provision.json() == again.json()
                status = client.get("/orders/" + order["id"], headers=headers)
                status.raise_for_status()
                assert status.json()["status"] == "PAID"
                print("SIMULASI LOKAL BERHASIL - BUKAN PEMBAYARAN/QRIS DOKU NYATA")
                print("Paket: 7HARI_25GB, Rp40.000. Order simulasi:", order["id"])
                print("Intent idempotent; webhook replay terdeteksi; status PAID hanya pada database sementara.")
                print("Mock provisioning:", provision.json()["status"], "(tidak ada voucher/akun Ruijie nyata)")
                print("Kunci autentikasi sementara tidak ditampilkan/disimpan. Database aplikasi tetap utuh.")
        finally:
            process.terminate()
            process.wait(timeout=10)
            gc.collect()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Local simulation failed:", type(error).__name__, "- credential values and HTTP bodies omitted.")
        raise SystemExit(1)
