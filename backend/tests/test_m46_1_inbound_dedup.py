from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import multiprocessing
from pathlib import Path
import json
import os
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.direct_adapter_webhook import clear_direct_adapter_bridge_caches
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import BOT_PACKAGE_BY_CODE
from app.integrations.whatsapp.direct_adapter_client import DirectAdapterClient
from app.main import create_app


def _claim_in_separate_process(
    db_path: str,
    barrier: multiprocessing.synchronize.Barrier,
    results: multiprocessing.queues.Queue,
    index: int,
) -> None:
    store = CustomerDataStore(Path(db_path))
    barrier.wait(timeout=15)
    status, _ = store.claim_direct_adapter_inbound(
        "m48-process-concurrent-001",
        "6285899221961",
        "shared-process-payload",
        f"process-claim-{index}",
    )
    results.put(status)


class DirectAdapterInboundReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="biconnect_m46_1_inbound_")
        self.db_path = Path(self.temp_dir.name) / "isolated.sqlite"
        self.api_key = "m46-1-test-adapter-key-0123456789"
        self.hmac_secret = "a" * 64
        self.settings = Settings(
            _env_file=None,
            environment="test",
            database_url=None,
            vault_db_path=str(self.db_path),
            direct_adapter_enabled=True,
            direct_adapter_api_key=SecretStr(self.api_key),
            direct_adapter_hmac_secret=SecretStr(self.hmac_secret),
            stop_sale_enabled=True,
            live_writes_disabled=True,
            doku_mode="sandbox",
            ruijie_mode="mock",
            baileys_live_outbound_authorized=False,
        )
        self.store = CustomerDataStore(self.db_path)
        clear_direct_adapter_bridge_caches()

    def tearDown(self) -> None:
        clear_direct_adapter_bridge_caches()
        self.temp_dir.cleanup()

    def test_completed_response_replays_after_app_and_store_restart(self) -> None:
        body = json.dumps(
            {
                "message_id": "m46-1-replay-001",
                "sender": "6285899221961",
                "text": "Halo",
                "timestamp": "2026-12-03T03:00:00Z",
                "transport_mode": "MOCK",
            },
            separators=(",", ":"),
        ).encode()
        signing_client = DirectAdapterClient(settings=self.settings)

        with patch.dict(
            os.environ,
            {
                "BICONNECT_ENVIRONMENT": "test",
                "BICONNECT_VAULT_DB_PATH": str(self.db_path),
            },
        ):
            client = TestClient(create_app(self.settings))
            first = client.post(
                "/webhooks/direct-adapter/inbound",
                content=body,
                headers=signing_client._sign_headers(body),
            )
            self.assertEqual(first.status_code, 200)
            first_response = first.json()
            self.assertEqual(first_response["reply_phase"], "MENU_REPLY")

            clear_direct_adapter_bridge_caches()
            restarted_store = CustomerDataStore(self.db_path)
            restarted_client = TestClient(create_app(self.settings))
            with patch("app.api.direct_adapter_webhook.get_customer_store", return_value=restarted_store):
                replay = restarted_client.post(
                    "/webhooks/direct-adapter/inbound",
                    content=body,
                    headers=signing_client._sign_headers(body),
                )
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(replay.headers.get("X-Direct-Adapter-Replay"), "true")
            self.assertEqual(replay.json(), first_response)
            with restarted_store._get_connection() as conn:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM direct_adapter_inbound_events").fetchone()[0],
                    1,
                )
            conflicting_body = json.dumps(
                {
                    "message_id": "m46-1-replay-001",
                    "sender": "6285899221961",
                    "text": "Katalog",
                    "timestamp": "2026-12-03T03:00:00Z",
                    "transport_mode": "MOCK",
                },
                separators=(",", ":"),
            ).encode()
            conflict = restarted_client.post(
                "/webhooks/direct-adapter/inbound",
                content=conflicting_body,
                headers=signing_client._sign_headers(conflicting_body),
            )
            self.assertEqual(conflict.status_code, 409)

    def test_event_id_conflicts_and_processing_claim_is_atomic(self) -> None:
        initial = self.store.claim_direct_adapter_inbound(
            "m46-1-conflict-001", "6285899221961", "hash-one", "claim-one"
        )
        self.assertEqual(initial, ("CLAIMED", None))
        conflict = self.store.claim_direct_adapter_inbound(
            "m46-1-conflict-001", "6285899221961", "hash-two", "claim-two"
        )
        self.assertEqual(conflict, ("CONFLICT", None))

        barrier = Barrier(2)

        def claim_concurrently(index: int) -> str:
            barrier.wait()
            status, _ = self.store.claim_direct_adapter_inbound(
                "m46-1-concurrent-001", "6285899221961", "shared-hash", f"claim-{index}"
            )
            return status

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(claim_concurrently, (1, 2)))
        self.assertCountEqual(results, ["CLAIMED", "IN_PROGRESS"])

    def test_processing_claim_is_atomic_across_processes(self) -> None:
        context = multiprocessing.get_context("spawn")
        barrier = context.Barrier(2)
        results = context.Queue()
        processes = [
            context.Process(
                target=_claim_in_separate_process,
                args=(str(self.db_path), barrier, results, index),
            )
            for index in range(2)
        ]
        for process in processes:
            process.start()

        statuses = [results.get(timeout=30) for _ in processes]
        for process in processes:
            process.join(timeout=30)
            self.assertEqual(process.exitcode, 0)

        self.assertCountEqual(statuses, ["CLAIMED", "IN_PROGRESS"])

    def test_ambiguous_processing_fails_closed_and_expired_rows_are_pruned(self) -> None:
        self.assertEqual(
            self.store.claim_direct_adapter_inbound(
                "m46-1-ambiguous-001",
                "6285899221961",
                "ambiguous-hash",
                "ambiguous-claim",
                processing_lease_seconds=1,
            )[0],
            "CLAIMED",
        )
        with self.store._get_connection() as conn:
            conn.execute(
                """
                UPDATE direct_adapter_inbound_events
                SET updated_epoch = 0
                WHERE message_id = ?
                """,
                ("m46-1-ambiguous-001",),
            )
        ambiguous = self.store.claim_direct_adapter_inbound(
            "m46-1-ambiguous-001",
            "6285899221961",
            "ambiguous-hash",
            "retry-claim",
            processing_lease_seconds=1,
        )
        self.assertEqual(ambiguous, ("AMBIGUOUS", None))

        self.assertEqual(
            self.store.claim_direct_adapter_inbound(
                "m46-1-retention-001",
                "6285899221961",
                "retention-hash",
                "retention-claim",
                retention_seconds=1,
            )[0],
            "CLAIMED",
        )
        with self.store._get_connection() as conn:
            conn.execute(
                "UPDATE direct_adapter_inbound_events SET expires_epoch = 0 WHERE message_id = ?",
                ("m46-1-retention-001",),
            )
        self.assertEqual(
            self.store.claim_direct_adapter_inbound(
                "m46-1-retention-001",
                "6285899221961",
                "retention-hash",
                "retention-claim-reused",
            )[0],
            "CLAIMED",
        )

    def test_public_catalog_matches_canonical_bot_package_prices_and_terms(self) -> None:
        catalog_path = Path(__file__).resolve().parents[2] / "public-web" / "src" / "features" / "packages" / "catalog.json"
        public_packages = {
            entry["code"]: entry
            for entry in json.loads(catalog_path.read_text(encoding="utf-8"))
        }
        self.assertEqual(set(public_packages), set(BOT_PACKAGE_BY_CODE))
        for code, package in BOT_PACKAGE_BY_CODE.items():
            public = public_packages[code]
            self.assertEqual(public["price_idr"], package.price_idr, code)
            self.assertEqual(public["quota_mb"], package.quota_mb, code)
            self.assertEqual(public["duration_minutes"], package.duration_minutes, code)
            self.assertEqual(public["max_devices"], package.max_devices, code)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr, 35000)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_2AKUN_150GB"].price_idr, 150000)


if __name__ == "__main__":
    unittest.main()
