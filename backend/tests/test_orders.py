import os
import io
import logging
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tempfile
from threading import Barrier
import unittest
import uuid

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.models import Customer, HotspotCredential, Order, Payment
from app.main import create_app


class OrderTests(unittest.TestCase):
    postgres_url = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        if self.postgres_url:
            self.engine = create_engine(self.postgres_url, hide_parameters=True)
            self.addCleanup(self.engine.dispose)
            schema = "test_" + uuid.uuid4().hex
            with self.engine.begin() as connection:
                connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            def cleanup_schema():
                with self.engine.begin() as connection:
                    connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            self.addCleanup(cleanup_schema)
            @event.listens_for(self.engine, "checkout")
            def search_path(connection, record, proxy):
                with connection.cursor() as cursor:
                    cursor.execute(f'SET search_path TO "{schema}"')
                connection.commit()
        else:
            self.engine = create_engine("sqlite:///" + str(Path(self.temp.name) / "test.db"), connect_args={"check_same_thread": False})
            self.addCleanup(self.engine.dispose)
            @event.listens_for(self.engine, "connect")
            def foreign_keys(connection, record):
                connection.execute("PRAGMA foreign_keys=ON")
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with self.engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        self.key = "test-key-" + "a" * 40
        self.settings = Settings(_env_file=None, environment="test", stop_sale_enabled=False, order_api_key=self.key, database_url=None)
        self.client = self.make_client()
        self.payload = {"whatsapp_number": "081234567890", "package_code": "8JAM_2GB"}
        self.headers = {"X-API-Key": self.key, "Idempotency-Key": "order-test-1"}

    def make_client(self):
        app = create_app(self.settings)
        app.state.session_factory = self.factory
        return TestClient(app)

    def post(self, payload=None, headers=None):
        return self.client.post("/orders", json=payload or self.payload, headers=headers or self.headers)

    def test_create_snapshot_and_get(self):
        response = self.post()
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertEqual((data["price_idr"], data["quota_mb"], data["duration_minutes"], data["status"]), (6000, 2048, 480, "PENDING_PAYMENT"))
        result = self.client.get("/orders/" + data["id"], headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()), {"id", "package_code", "price_idr", "quota_mb", "duration_minutes", "status", "created_at"})
        with self.factory() as session:
            self.assertEqual(session.scalar(select(Customer.whatsapp_number)), "6281234567890")

    def test_idempotency_persists_across_apps(self):
        first = self.post().json()
        self.client = self.make_client()
        replay = self.post()
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["id"], first["id"])
        changed = dict(self.payload, package_code="1HARI_5GB")
        self.assertEqual(self.post(changed).status_code, 409)
        equivalent = dict(self.payload, whatsapp_number="+6281234567890")
        self.assertEqual(self.post(equivalent).status_code, 200)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Order)), 1)

    def test_validation_and_no_price_or_status_override(self):
        for field, value in (("package_code", "FAKE"), ("whatsapp_number", "+15551234567"), ("whatsapp_number", "0812"), ("price_idr", 1), ("status", "PAID"), ("customer_id", str(uuid.uuid4()))):
            with self.subTest(field=field, value=value):
                self.assertEqual(self.post(dict(self.payload, **{field: value})).status_code, 422)
        for key in ("", "contains spaces", "x" * 129):
            self.assertEqual(self.post(headers={**self.headers, "Idempotency-Key": key}).status_code, 422)
        self.assertEqual(self.post(headers={"X-API-Key": self.key}).status_code, 422)

    def test_authentication_scope_and_missing_order(self):
        self.assertEqual(self.client.post("/orders", json=self.payload).status_code, 401)
        order_id = self.post().json()["id"]
        self.assertEqual(self.client.get("/orders/" + order_id).status_code, 401)
        self.assertEqual(self.client.patch("/orders/" + order_id, json={"status": "PAID"}, headers=self.headers).status_code, 405)
        self.assertEqual(self.client.get("/orders/" + str(uuid.uuid4()), headers=self.headers).status_code, 404)
        other = create_app(Settings(_env_file=None, environment="test", stop_sale_enabled=False, database_url=None, order_api_key="b" * 40))
        other.state.session_factory = self.factory
        client = TestClient(other)
        headers = {**self.headers, "X-API-Key": "b" * 40}
        self.assertEqual(client.get("/orders/" + order_id, headers=headers).status_code, 404)
        result = client.post("/orders", json=self.payload, headers=headers)
        self.assertEqual(result.status_code, 201)
        self.assertNotEqual(result.json()["id"], order_id)

    def test_credentials_encrypted_and_never_exposed(self):
        order_id = uuid.UUID(self.post().json()["id"])
        key = Fernet.generate_key()
        with self.factory() as session:
            credential = HotspotCredential(order_id=order_id, username="test-user")
            credential.set_password("abc123", key.decode())
            session.add(credential)
            session.commit()
            raw = session.execute(text("SELECT password_ciphertext FROM hotspot_credentials")).scalar_one()
            self.assertNotIn("abc123", raw)
            self.assertEqual(Fernet(key).decrypt(raw.encode()), b"abc123")
        response = self.client.get("/orders/" + str(order_id), headers=self.headers)
        for value in ("abc123", raw, "password", "test-user"):
            self.assertNotIn(value, response.text)

    def test_database_constraints(self):
        order_id = uuid.UUID(self.post().json()["id"])
        def payment():
            return Payment(order_id=order_id, provider="test", external_transaction_id="dummy-1", status="PENDING", amount_idr=6000)
        with self.factory() as session:
            session.add(payment())
            session.commit()
            session.add(payment())
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()
            session.add(HotspotCredential(order_id=order_id, username="plaintext", _password_ciphertext="abc123"))
            with self.assertRaises(IntegrityError):
                session.commit()

            session.rollback()
            first = HotspotCredential(order_id=order_id, username="one")
            first.set_password("abc123", Fernet.generate_key().decode())
            session.add(first)
            session.commit()
            second = HotspotCredential(order_id=order_id, username="two")
            second.set_password("abc123", Fernet.generate_key().decode())
            session.add(second)
            with self.assertRaises(IntegrityError):
                session.commit()

    def test_missing_database_fails_closed(self):
        app = create_app(Settings(_env_file=None, environment="test", stop_sale_enabled=False, order_api_key=self.key, database_url=None))
        client = TestClient(app)
        self.assertEqual(client.get("/health").status_code, 200)
        self.assertEqual(client.post("/orders", json=self.payload, headers=self.headers).status_code, 503)

    def test_failed_order_commit_rolls_back(self):
        self.assertEqual(self.post().status_code, 201)

        class FailingSession(Session):
            def commit(self):
                self.flush()
                raise IntegrityError("injected commit failure", None, Exception("test only"))

        app = create_app(self.settings)
        app.state.session_factory = sessionmaker(self.engine, class_=FailingSession)
        headers = {**self.headers, "Idempotency-Key": "rollback-test"}
        response = TestClient(app).post("/orders", json=self.payload, headers=headers)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("injected", response.text)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Order)), 1)
            self.assertIsNone(session.scalar(select(Order).where(Order.idempotency_key == "rollback-test")))
        self.assertEqual(self.post(headers=headers).status_code, 201)

    def test_api_key_absent_from_responses_and_logs(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger()
        previous_level = logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        try:
            created = self.post()
            self.assertEqual(created.status_code, 201)
            responses = [created,
                self.client.get("/orders/" + created.json()["id"], headers=self.headers),
                self.post(dict(self.payload, package_code="INVALID")),
                self.post(dict(self.payload, package_code="1HARI_5GB")),
                self.post(headers={**self.headers, "X-API-Key": "invalid-secret-key"}),
            ]
            for response in responses:
                self.assertNotIn(self.key, response.text)
                self.assertNotIn("invalid-secret-key", response.text)
            self.assertNotIn(self.key, stream.getvalue())
            self.assertNotIn("invalid-secret-key", stream.getvalue())
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)


@unittest.skipUnless(os.getenv("BICONNECT_TEST_POSTGRES_URL"), "PostgreSQL test URL not configured")
class PostgreSQLOrderTests(OrderTests):
    postgres_url = os.getenv("BICONNECT_TEST_POSTGRES_URL")

    def test_concurrent_idempotency(self):
        barrier = Barrier(4)
        def submit(_):
            with self.make_client() as client:
                barrier.wait(timeout=10)
                return client.post("/orders", json=self.payload, headers=self.headers)
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(submit, range(4)))
        self.assertTrue(all(r.status_code in (200, 201) for r in responses))
        self.assertEqual(sum(r.status_code == 201 for r in responses), 1)
        self.assertEqual(len({r.json()["id"] for r in responses}), 1)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Order)), 1)
