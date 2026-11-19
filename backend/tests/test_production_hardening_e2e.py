"""End-to-End Verification Suite for BiConnect Production Hardening (Phases B-I)."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import SecretStr

# Ensure repo root and backend are importable
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings
from app.core.voucher_crypto import VoucherCryptoError, derive_environment_key
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.domain.voucher_inventory import preflight_ruijie_export
from app.main import create_app
from app.services.outbox_worker import BiConnectOutboxWorker, format_outbox_message
from app.services.reminder_service import ReminderSchedulerWorker
from app.services.voucher_fulfillment import VoucherFulfillmentService
from local_agent.adapters import SimulatedProbeAdapter, StarlinkLocalGrpcAdapter
from local_agent.agent import LocalMonitoringAgent, build_signed_headers
from local_agent.queue_store import BoundedTelemetryQueue


class ProductionHardeningE2ETests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.vault_path = Path(self.temp_dir.name) / "hardened_vault.sqlite"
        self.prev_vault_env = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        self.store = CustomerDataStore(db_path=self.vault_path)

    def tearDown(self):
        if self.prev_vault_env is None:
            os.environ.pop("BICONNECT_VAULT_DB_PATH", None)
        else:
            os.environ["BICONNECT_VAULT_DB_PATH"] = self.prev_vault_env

    def test_01_sqlite_wal_mode_and_busy_timeout_configured(self):
        with self.store._get_connection() as conn:
            journal = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            busy = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
        self.assertEqual(journal.lower(), "wal")
        self.assertGreaterEqual(busy, 1000)

    def test_02_settings_production_readiness_fails_closed_without_secrets(self):
        incomplete = Settings(_env_file=None, environment="production")
        ok, issues = incomplete.validate_production_readiness()
        self.assertFalse(ok)
        self.assertTrue(any("Admin credentials" in i for i in issues))
        self.assertTrue(any("BICONNECT_VOUCHER_ENCRYPTION_KEY" in i for i in issues))

        complete = Settings(
            _env_file=None,
            environment="production",
            admin_enabled=True,
            admin_username="ops_admin",
            admin_password_hash=SecretStr(hash_admin_password("StrongPass123!")),
            voucher_encryption_key=SecretStr("prod-strong-secret-key-at-least-32-chars!!"),
            api_co_id_native_enabled=True,
            api_co_id_webhook_secret=SecretStr("webhook-hmac-secret-123456"),
            doku_checkout_enabled=True,
            doku_checkout_client_id=SecretStr("BRN-1234"),
            doku_checkout_secret_key=SecretStr("SK-1234"),
            local_agent_enabled=False,
        )
        ok2, issues2 = complete.validate_production_readiness()
        self.assertTrue(ok2, f"Unexpected issues: {issues2}")

    def test_03_readiness_probe_and_no_reminder_pii_leak(self):
        settings = Settings(_env_file=None, environment="test")
        app = create_app(settings)
        client = TestClient(app)

        # /ready responds cleanly without exposing secrets
        r_ready = client.get("/ready")
        self.assertEqual(r_ready.status_code, 200)
        body = r_ready.json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["checks"]["vault_sqlite"], "ok")
        self.assertEqual(body["checks"]["ai_controller_mode"], "DRY_RUN")

        # ReminderSchedulerWorker status never includes voucher_code or raw phone inside details
        worker = ReminderSchedulerWorker.get_instance()
        worker.last_cycle_summary = {
            "total_scanned": 2,
            "low_quota_triggered": 1,
            "details": [{"voucher_code": "SECRET-CODE-LEAK", "phone": "6281234567890"}],
        }
        status = worker.get_status()
        self.assertNotIn("details", status["last_cycle_summary"])

        wh_health = client.get("/webhooks/api-co-id/native")
        self.assertEqual(wh_health.status_code, 200)
        self.assertNotIn("SECRET-CODE-LEAK", wh_health.text)
        self.assertNotIn("6281234567890", wh_health.text)

    def test_04_api_co_id_live_mode_dispatches_instead_of_mock_fallback(self):
        from app.api.api_co_id_webhook import process_api_co_id_webhook, reset_webhook_state
        reset_webhook_state()

        secret = "live-hmac-secret-test-999999"
        settings = Settings(
            _env_file=None,
            environment="test",
            api_co_id_mode="LIVE",
            api_co_id_outbound_limit_mode="UNLIMITED",
            api_co_id_api_key=SecretStr("jwt-test-token"),
            api_co_id_webhook_secret=SecretStr(secret),
            api_co_id_phone_number_id="phone-id-001",
            api_co_id_sender_e164=SecretStr("6285121114667"),
            api_co_id_test_recipient=SecretStr("6281111111111"),  # Different number; LIVE must NOT block real customers!
        )

        payload = {
            "event": "message.received",
            "data": {
                "channel": "whatsapp",
                "direction": "inbound",
                "customer_phone": "6289876543210",
                "message_type": "text",
                "content": "halo",
                "message_id": "mid-live-01",
            },
        }
        raw_body = json.dumps(payload).encode("utf-8")
        sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

        # Keep the real transport exclusion guard, with a temporary registry.
        from app.integrations.whatsapp.channel_registry import sender_lease
        with patch("app.api.api_co_id_webhook.sender_lease",
                   side_effect=lambda sender, **kwargs: sender_lease(
                       sender, path=self.vault_path.parent / "sender_registry.sqlite", **kwargs)), \
             patch("app.api.api_co_id_webhook._post_with_retry") as mock_post:
            mock_post.return_value.status_code = 200
            mock_post.return_value.json.return_value = {"success": True, "data": {"message_id": "out-1"}}
            res = process_api_co_id_webhook(raw_body=raw_body, signature_header=sig, settings=settings)

        self.assertEqual(res["outbound_status"], "SENT_INTERACTIVE")
        self.assertGreaterEqual(mock_post.call_count, 1)

    def test_05_outbox_worker_atomic_claim_retry_and_masking(self):
        settings = Settings(_env_file=None, environment="test", api_co_id_mode="LIVE")
        self.store.enqueue_notification(
            customer_phone="6281234567890",
            notification_type="VOUCHER_ISSUED",
            payload={
                "order_id": "ORD-PRD-OUTBOX-01",
                "voucher_code": "RJ-SECRET-9988",
                "hotspot_password": "secretpw",
                "package_code": "1HARI_5GB",
                "quota_mb": 5120,
                "duration_minutes": 1440,
                "mode": "RUIJIE_READ_ONLY",
            },
        )

        # 1. Simulate transient dispatch failure -> stays PENDING with retry_count=1
        fail_worker = BiConnectOutboxWorker(
            settings=settings,
            store=self.store,
            sender_fn=lambda _phone, _text: (False, "HTTP_503"),
            max_retries=3,
        )
        res1 = fail_worker.process_once()
        self.assertEqual(res1["retried"], 1)
        self.assertEqual(self.store.get_outbox_stats().get("PENDING"), 1)

        # 2. Successful dispatch marks SENT and never leaks voucher_code or phone to logs
        sent_messages = []
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        outbox_logger = logging.getLogger("biconnect.outbox_worker")
        outbox_logger.addHandler(handler)
        outbox_logger.setLevel(logging.INFO)
        try:
            ok_worker = BiConnectOutboxWorker(
                settings=settings,
                store=self.store,
                sender_fn=lambda phone, text: (sent_messages.append((phone, text)) or True, None),
            )
            res2 = ok_worker.process_once()
            self.assertEqual(res2["sent"], 1)
            self.assertEqual(self.store.get_outbox_stats().get("SENT"), 1)
            self.assertEqual(len(sent_messages), 1)
            self.assertIn("RJ-SECRET-9988", sent_messages[0][1])

            logs_text = stream.getvalue()
            self.assertNotIn("RJ-SECRET-9988", logs_text)
            self.assertNotIn("6281234567890", logs_text)
            self.assertNotIn("secretpw", logs_text)
        finally:
            outbox_logger.removeHandler(handler)

    def test_06_fulfillment_masks_logs_and_production_refund_requires_verification(self):
        pkg = get_package_by_code("1HARI_5GB")
        order = OrderSnapshot(
            order_id="ORD-SBX-MASK-01",
            customer_phone="6281999888777",
            package_code=pkg.code,
            package_name=pkg.display_name or pkg.code,
            quota_mb=pkg.quota_mb,
            quota_bytes=pkg.quota_bytes,
            duration_minutes=pkg.duration_minutes,
            duration_seconds=pkg.duration_seconds,
            price_idr=pkg.price_idr,
            max_devices=pkg.max_devices,
            order_status=OrderStatus.WAITING_PAYMENT,
            payment_status=PaymentStatus.PAID,
            created_at=datetime.now(timezone.utc),
        )
        self.store.save_order(order)

        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        ff_logger = logging.getLogger("biconnect.voucher_fulfillment")
        ff_logger.addHandler(handler)
        ff_logger.setLevel(logging.INFO)
        try:
            svc = VoucherFulfillmentService(settings=Settings(_env_file=None, environment="test"), store=self.store)
            voucher, _ = svc.fulfill_order(order)
            # Re-run for idempotency log
            svc.fulfill_order(order)
            logs_text = stream.getvalue()
            self.assertNotIn(voucher.code, logs_text)
            self.assertNotIn("6281999888777", logs_text)
        finally:
            ff_logger.removeHandler(handler)

        # Production refund gate requires verifier_id or REFUND_VERIFIED stage
        prod_svc = VoucherFulfillmentService(
            settings=Settings(_env_file=None, environment="production"),
            store=self.store,
        )
        with self.assertRaises(ValueError) as ctx:
            prod_svc.confirm_order_refund(
                order_id="ORD-SBX-MASK-01",
                operator_id="FINANCE_01",
                refund_reference="DOKU-REF-12345678",
                proof_data="SETTLED:BANK_TRANSFER_12345678",
            )
        self.assertIn("Production refund confirmation requires", str(ctx.exception))

    def test_07_tsv_json_csv_preflight_validation(self):
        future_exp = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        past_exp = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

        tsv_content = (
            "Voucher Code\tPackage Code\tPassword\tStatus\tExpires At\n"
            f"RJ-TSV-OK01\t1HARI_5GB\tpwd01\tUNUSED\t{future_exp}\n"
            f"RJ-TSV-USED\t1HARI_5GB\tpwd02\tUSED\t{future_exp}\n"
            f"RJ-TSV-EXP1\t1HARI_5GB\tpwd03\tUNUSED\t{past_exp}\n"
            f"RJ-TSV-MULT\t30HARI_140GB_2HP\tpwd04\tUNUSED\t{future_exp}\n"
            f"RJ-TSV-UNKN\tPKG_UNKNOWN_99\tpwd05\tUNUSED\t{future_exp}\n"
        )
        res = preflight_ruijie_export(tsv_content, fmt="tsv")
        self.assertEqual(res["format"], "tsv")
        self.assertEqual(res["ready_count"], 2)  # M16.2: Both 1HARI_5GB and 30HARI_140GB_2HP are approved
        self.assertEqual(res["rejected_count"], 3)  # USED, EXPIRED, and UNKNOWN are rejected
        joined_errs = "\n".join(res["errors"])
        # Ensure plaintext codes are masked in errors
        self.assertNotIn("RJ-TSV-USED", joined_errs)
        self.assertNotIn("RJ-TSV-EXP1", joined_errs)
        self.assertNotIn("RJ-TSV-UNKN", joined_errs)

    def test_08_admin_ops_health_panel_requires_auth_and_works(self):
        pwd = "StrongOpsAdminPassword2026!"
        settings = Settings(
            _env_file=None,
            environment="test",
            admin_enabled=True,
            admin_username="biconnect_ops",
            admin_password_hash=SecretStr(hash_admin_password(pwd)),
        )
        app = create_app(settings)
        client = TestClient(app)

        self.assertEqual(client.get("/admin/ops-health-panel").status_code, 401)
        resp = client.get("/admin/ops-health-panel", auth=("biconnect_ops", pwd))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["read_only"])
        self.assertEqual(data["doku_status"]["mode"], "sandbox")
        self.assertFalse(data["doku_status"]["production_enabled"])
        self.assertIn("incident_alerts", data)
        self.assertIn("refunds", data)
        self.assertIn("audit_logs", data)

    def test_09_local_agent_bounded_queue_hmac_to_backend_e2e(self):
        agent_id = "SITE-PROBE-TEST-01"
        agent_secret = "local-probe-shared-hmac-secret-2026"
        queue_db = Path(self.temp_dir.name) / "agent_queue.sqlite"

        # Verify hardware adapter fails closed safely without fabricating telemetry
        hw_adapter = StarlinkLocalGrpcAdapter(enabled=False)
        hw_reading = hw_adapter.sample()
        self.assertFalse(hw_reading.dishy_reachable)
        self.assertIsNone(hw_reading.download_mbps)

        # Configure backend test app with local agent ingest enabled
        from app.api.network_controller import reset_telemetry_ingest_security
        reset_telemetry_ingest_security()
        settings = Settings(
            _env_file=None,
            environment="test",
            local_agent_enabled=True,
            local_agent_tokens_json=SecretStr(json.dumps({agent_id: agent_secret})),
        )
        app = create_app(settings)
        client = TestClient(app)

        queue = BoundedTelemetryQueue(queue_db, max_items=3)
        agent = LocalMonitoringAgent(
            agent_id=agent_id,
            agent_secret=agent_secret,
            ingest_url="https://api.biconnect.click/network-ai/telemetry/report",
            queue=queue,
            adapter=SimulatedProbeAdapter(download_mbps=92.4, latency_ms=39.0),
            post_fn=lambda url, headers, raw_body: client.post("/network-ai/telemetry/report", content=raw_body, headers=headers).status_code,
        )

        # Simulate offline window: enqueue 5 items into bounded queue (max_items=3)
        for _ in range(5):
            agent.sample_and_enqueue()
        self.assertEqual(queue.size(), 3)

        # Recover network and flush bounded queue directly into FastAPI backend
        flush_res = agent.flush_queue(batch_size=10)
        self.assertEqual(flush_res["uploaded"], 3)
        self.assertEqual(flush_res["failed"], 0)
        self.assertEqual(queue.size(), 0)

    def test_10_stop_sale_kill_switch_blocks_new_orders_preserving_existing(self):
        from app.services.customer_router import CustomerSessionRouter

        order_key = "test-order-api-key-minimum-32-chars-ok"
        settings = Settings(
            _env_file=None,
            environment="test",
            stop_sale_enabled=True,
            order_api_key=SecretStr(order_key),
        )
        app = create_app(settings)
        client = TestClient(app)

        # 1. REST POST /orders blocked with 503 when stop_sale_enabled=True
        r = client.post(
            "/orders",
            json={"whatsapp_number": "081234567890", "package_code": "1HARI_5GB"},
            headers={"X-API-Key": order_key, "Idempotency-Key": "stop-sale-idem-1"},
        )
        self.assertEqual(r.status_code, 503)
        self.assertIn("stop-sale", r.json()["detail"].lower())

        # 2. WhatsApp CustomerSessionRouter blocks purchase progression cleanly when stop_sale_enabled=True
        router = CustomerSessionRouter(recipient="6281234567890", store=self.store, settings=settings)
        router.process(selected_id="pkg_1hari_5gb")
        reply, phase, _ = router.process(text="beli")
        self.assertEqual(phase, "STOP_SALE_BLOCKED")
        self.assertIn("STOP-SALE", reply)

        # 3. Existing customer support/history menu remains accessible during stop-sale
        hist_reply, _, _ = router.process(text="riwayat")
        self.assertNotIn("STOP-SALE AKTIF", hist_reply)


if __name__ == "__main__":
    unittest.main()
