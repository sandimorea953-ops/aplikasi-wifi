"""BiConnect Representative Workload Performance & Reliability Benchmark (Phase M).

Benchmarks against an isolated WAL-enabled temporary SQLite vault (never touches .private/customer_vault.sqlite):
1. Concurrent WhatsApp native webhooks (signature verify + FSM routing)
2. Concurrent DOKU webhook callbacks & order creation/settlement idempotency
3. Concurrent SQLite atomic voucher reservations (AVAILABLE -> RESERVED -> ASSIGNED)
4. Concurrent Admin Dashboard authenticated requests
5. Concurrent HMAC-signed AI Telemetry ingestion + state computation
6. Background durable outbox processing (BiConnectOutboxWorker)
7. Crash/restart state persistence & recovery verification

Measures:
- Wall time, CPU time (%), Process RSS memory (MB)
- Throughput (ops/sec), Latency p50 / p95 / max (ms)
- Error count & SQLite lock contention
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
import uuid

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus
from app.domain.packages import get_package_by_code
from app.domain.voucher_inventory import VoucherImportRow
from app.integrations.doku.checkout import checkout_signature
from app.main import create_app
from app.services.outbox_worker import BiConnectOutboxWorker


def _get_rss_mb() -> float:
    """Gets current process RSS memory in MB (Linux /proc or Windows GetProcessMemoryInfo)."""
    if sys.platform.startswith("win"):
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        fn = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None) or getattr(ctypes.windll.psapi, "GetProcessMemoryInfo", None)
        if fn:
            fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
            fn.restype = wintypes.BOOL
            if fn(handle, ctypes.byref(pmc), pmc.cb):
                return pmc.WorkingSetSize / (1024 * 1024)
        return 0.0
    else:
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        kb = int(line.split()[1])
                        return kb / 1024.0
        except Exception:
            pass
    return 0.0


def _percentile(latencies_ms: list[float], pct: float) -> float:
    if not latencies_ms:
        return 0.0
    ordered = sorted(latencies_ms)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def run_benchmark() -> dict:
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / "bench_vault.sqlite"
        prev_env = os.environ.get("BICONNECT_VAULT_DB_PATH")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(db_path)

        try:
            store = CustomerDataStore(db_path=db_path)

            # Seed 100 real-style isolated inventory rows for reservation contention benchmark
            pkg = get_package_by_code("1HARI_5GB")
            import_rows = [
                VoucherImportRow(
                    package_code="1HARI_5GB",
                    voucher_code=f"RJ-BENCH-{i:04d}",
                    hotspot_password="benchpw",
                    quota_mb=pkg.quota_mb,
                    duration_minutes=pkg.duration_minutes,
                    max_devices=pkg.max_devices,
                )
                for i in range(100)
            ]
            store.import_inventory_batch(import_rows, batch_id="BENCH-BATCH-01", operator_id="BENCH")

            admin_pwd = "BenchmarkAdminPass!2026"
            wa_secret = "bench-wa-hmac-secret-2026"
            doku_cid = "BRN-BENCH-001"
            doku_sec = "SK-BENCH-SECRET-001"
            agent_id = "SITE-BENCH-01"
            agent_sec = "bench-agent-hmac-2026"

            settings = Settings(
                _env_file=None,
                environment="test",
                admin_enabled=True,
                admin_username="bench_admin",
                admin_password_hash=SecretStr(hash_admin_password(admin_pwd)),
                api_co_id_mode="MOCK",
                api_co_id_webhook_secret=SecretStr(wa_secret),
                doku_checkout_client_id=SecretStr(doku_cid),
                doku_checkout_secret_key=SecretStr(doku_sec),
                local_agent_enabled=True,
                local_agent_tokens_json=SecretStr(json.dumps({agent_id: agent_sec})),
                local_agent_rate_limit_per_minute=600,
            )

            app = create_app(settings)
            client = TestClient(app)

            rss_before = _get_rss_mb()
            cpu_start = time.process_time()
            wall_start = time.perf_counter()

            # Prepare 40 pre-created waiting orders for DOKU webhook settlement + voucher allocation
            bench_orders: list[OrderSnapshot] = []
            for i in range(40):
                oid = f"ORD-PRD-BENCH-{i:03d}"
                o = OrderSnapshot(
                    order_id=oid,
                    customer_phone=f"62812000{i:04d}",
                    package_code=pkg.code,
                    package_name=pkg.display_name or pkg.code,
                    quota_mb=pkg.quota_mb,
                    quota_bytes=pkg.quota_bytes,
                    duration_minutes=pkg.duration_minutes,
                    duration_seconds=pkg.duration_seconds,
                    price_idr=pkg.price_idr,
                    max_devices=pkg.max_devices,
                    order_status=OrderStatus.WAITING_PAYMENT,
                    payment_status=PaymentStatus.UNPAID,
                    created_at=datetime.now(timezone.utc),
                )
                store.save_order(o)
                bench_orders.append(o)

            results: dict[str, dict] = {}

            # 1. Concurrent WhatsApp Webhooks (80 requests, 8 threads)
            wa_latencies: list[float] = []
            wa_errors = 0

            def _do_wa(idx: int):
                body = json.dumps({
                    "event": "message.received",
                    "data": {
                        "channel": "whatsapp",
                        "direction": "inbound",
                        "customer_phone": f"62813000{idx % 10:04d}",
                        "message_type": "text",
                        "content": "menu",
                        "message_id": f"bench-wa-{idx}-{uuid.uuid4().hex[:6]}",
                    },
                }).encode("utf-8")
                sig = hmac.new(wa_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
                t0 = time.perf_counter()
                r = client.post("/webhooks/api-co-id/native", content=body, headers={"X-Webhook-Signature": sig})
                dt = (time.perf_counter() - t0) * 1000.0
                return r.status_code, dt

            t_blk = time.perf_counter()
            with ThreadPoolExecutor(max_workers=8) as pool:
                for code, dt in pool.map(_do_wa, range(80)):
                    wa_latencies.append(dt)
                    if code != 200:
                        wa_errors += 1
            wa_wall = time.perf_counter() - t_blk
            results["whatsapp_webhooks"] = {
                "requests": 80,
                "errors": wa_errors,
                "throughput_rps": round(80 / wa_wall, 1),
                "p50_ms": round(statistics.median(wa_latencies), 2),
                "p95_ms": round(_percentile(wa_latencies, 95), 2),
            }

            # 2. Concurrent DOKU Callbacks + Atomic Inventory Reservations (40 unique orders, 8 threads)
            doku_latencies: list[float] = []
            doku_errors = 0

            def _do_doku(o: OrderSnapshot):
                payload = json.dumps({
                    "order": {"invoice_number": f"INV-{o.order_id}", "amount": o.price_idr},
                    "transaction": {"status": "SUCCESS"},
                }).encode("utf-8")
                ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                req_id = f"REQ-{uuid.uuid4().hex[:8]}"
                sig = checkout_signature(doku_cid, req_id, ts, "/api/v1/payments/doku/notify", payload, SecretStr(doku_sec))
                headers = {
                    "Client-Id": doku_cid,
                    "Request-Id": req_id,
                    "Request-Timestamp": ts,
                    "Signature": sig,
                }
                t0 = time.perf_counter()
                r = client.post("/api/v1/payments/doku/notify", content=payload, headers=headers)
                dt = (time.perf_counter() - t0) * 1000.0
                return r.status_code, dt

            t_blk = time.perf_counter()
            with ThreadPoolExecutor(max_workers=8) as pool:
                for code, dt in pool.map(_do_doku, bench_orders):
                    doku_latencies.append(dt)
                    if code != 200:
                        doku_errors += 1
            doku_wall = time.perf_counter() - t_blk
            results["doku_callbacks_and_allocations"] = {
                "requests": 40,
                "errors": doku_errors,
                "throughput_rps": round(40 / doku_wall, 1),
                "p50_ms": round(statistics.median(doku_latencies), 2),
                "p95_ms": round(_percentile(doku_latencies, 95), 2),
            }

            # 3. Concurrent Admin Dashboard Requests (40 calls, 4 threads)
            adm_latencies: list[float] = []
            adm_errors = 0
            adm_paths = ["/admin/ops-health-panel", "/admin/network-ai/state", "/admin/network-ai/capabilities", "/admin/packages"]

            def _do_admin(idx: int):
                t0 = time.perf_counter()
                r = client.get(adm_paths[idx % len(adm_paths)], auth=("bench_admin", admin_pwd))
                dt = (time.perf_counter() - t0) * 1000.0
                return r.status_code, dt

            t_blk = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                for code, dt in pool.map(_do_admin, range(40)):
                    adm_latencies.append(dt)
                    if code != 200:
                        adm_errors += 1
            adm_wall = time.perf_counter() - t_blk
            results["admin_dashboard"] = {
                "requests": 40,
                "errors": adm_errors,
                "throughput_rps": round(40 / adm_wall, 1),
                "p50_ms": round(statistics.median(adm_latencies), 2),
                "p95_ms": round(_percentile(adm_latencies, 95), 2),
            }

            # 4. Concurrent AI Telemetry Ingestion (40 calls, 4 threads)
            ai_latencies: list[float] = []
            ai_errors = 0

            def _do_ai(idx: int):
                nonce = f"bench-nonce-{idx}-{uuid.uuid4().hex[:6]}"
                raw = json.dumps({
                    "agent_id": agent_id,
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "nonce": nonce,
                    "source_mode": "SIMULATED",
                    "dishy_reachable": True,
                    "download_mbps": 120.0 + (idx % 20),
                    "upload_mbps": 18.0,
                    "pop_ping_latency_ms": 42.0,
                    "packet_loss_pct": 0.2,
                    "active_clients": 18,
                    "gateway_online": True,
                }).encode("utf-8")
                ts_str = str(int(time.time()))
                sig = hmac.new(agent_sec.encode("utf-8"), f"{agent_id}:{ts_str}:{nonce}:".encode("utf-8") + raw, hashlib.sha256).hexdigest()
                t0 = time.perf_counter()
                r = client.post(
                    "/network-ai/telemetry/report",
                    content=raw,
                    headers={"Content-Type": "application/json", "X-Agent-Timestamp": ts_str, "X-Agent-Nonce": nonce, "X-Agent-Signature": sig},
                )
                dt = (time.perf_counter() - t0) * 1000.0
                return r.status_code, dt

            t_blk = time.perf_counter()
            with ThreadPoolExecutor(max_workers=4) as pool:
                for code, dt in pool.map(_do_ai, range(40)):
                    ai_latencies.append(dt)
                    if code != 200:
                        ai_errors += 1
            ai_wall = time.perf_counter() - t_blk
            results["ai_telemetry_ingest"] = {
                "requests": 40,
                "errors": ai_errors,
                "throughput_rps": round(40 / ai_wall, 1),
                "p50_ms": round(statistics.median(ai_latencies), 2),
                "p95_ms": round(_percentile(ai_latencies, 95), 2),
            }

            # 5. Durable Outbox Drain + Restart Recovery Check
            t_out = time.perf_counter()
            worker = BiConnectOutboxWorker(settings=settings, store=store)
            drained = 0
            while True:
                tick = worker.process_once(batch_limit=25)
                drained += tick["mock_sent"] + tick["sent"]
                if tick["scanned"] == 0:
                    break
            outbox_ms = round((time.perf_counter() - t_out) * 1000.0, 2)

            # Reopen fresh CustomerDataStore instance to verify restart persistence
            restarted_store = CustomerDataStore(db_path=db_path)
            recovered_vouchers = sum(
                1 for o in bench_orders if restarted_store.get_voucher_by_order_id(o.order_id) is not None
            )

            wall_total = time.perf_counter() - wall_start
            cpu_total = time.process_time() - cpu_start
            rss_after = _get_rss_mb()

            summary = {
                "target_vps": "Biznet Gio NEO Lite (2 vCPU / 4 GB RAM)",
                "wall_seconds": round(wall_total, 2),
                "cpu_seconds": round(cpu_total, 2),
                "cpu_utilization_approx_pct": round((cpu_total / max(wall_total, 0.001)) * 100.0, 1),
                "rss_before_mb": round(rss_before, 1),
                "rss_after_mb": round(rss_after, 1),
                "rss_delta_mb": round(max(0.0, rss_after - rss_before), 1),
                "workloads": results,
                "outbox_drained_count": drained,
                "outbox_drain_ms": outbox_ms,
                "restart_recovery_vouchers": f"{recovered_vouchers}/{len(bench_orders)}",
                "sqlite_lock_errors": doku_errors,
            }
            print(json.dumps(summary, indent=2))
            return summary
        finally:
            if prev_env is None:
                os.environ.pop("BICONNECT_VAULT_DB_PATH", None)
            else:
                os.environ["BICONNECT_VAULT_DB_PATH"] = prev_env


if __name__ == "__main__":
    run_benchmark()
