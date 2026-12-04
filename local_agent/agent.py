"""BiConnect Local Monitoring Agent — Outbound Read-Only Telemetry Uploader."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
import signal
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.request
import uuid

from .adapters import BaseProbeAdapter, SimulatedProbeAdapter, StarlinkLocalGrpcAdapter
from .queue_store import BoundedTelemetryQueue

logger = logging.getLogger("biconnect.local_agent")


def build_signed_headers(
    agent_id: str,
    agent_secret: str,
    nonce: str,
    raw_body: bytes,
    timestamp_epoch: float | None = None,
) -> dict[str, str]:
    ts_str = str(int(timestamp_epoch if timestamp_epoch is not None else time.time()))
    signed_payload = f"{agent_id}:{ts_str}:{nonce}:".encode("utf-8") + raw_body
    signature = hmac.new(agent_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Agent-Timestamp": ts_str,
        "X-Agent-Nonce": nonce,
        "X-Agent-Signature": signature,
    }


def _default_http_post(url: str, headers: dict[str, str], body: bytes) -> int:
    if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
        raise ValueError("Refusing insecure non-HTTPS remote telemetry upload URL")
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as err:
        return int(err.code)
    except Exception:
        return 0


class LocalMonitoringAgent:
    """Samples local adapter read-only metrics and pushes signed HTTPS reports with bounded queue retry."""

    def __init__(
        self,
        agent_id: str,
        agent_secret: str,
        ingest_url: str,
        queue: BoundedTelemetryQueue,
        adapter: BaseProbeAdapter,
        post_fn: Callable[[str, dict[str, str], bytes], int] | None = None,
    ):
        self.agent_id = agent_id
        self.agent_secret = agent_secret
        self.ingest_url = ingest_url
        self.queue = queue
        self.adapter = adapter
        self._post_fn = post_fn or _default_http_post
        self._consecutive_failures = 0

    def sample_and_enqueue(self) -> str:
        reading = self.adapter.sample()
        nonce = uuid.uuid4().hex
        payload = {
            "agent_id": self.agent_id,
            "observed_at": reading.observed_at.isoformat(),
            "nonce": nonce,
            "source_mode": reading.source_mode,
            "dishy_reachable": reading.dishy_reachable,
            "download_mbps": reading.download_mbps,
            "upload_mbps": reading.upload_mbps,
            "pop_ping_latency_ms": reading.pop_ping_latency_ms,
            "packet_loss_pct": reading.packet_loss_pct,
            "active_clients": reading.active_clients,
            "gateway_online": reading.gateway_online,
        }
        self.queue.enqueue(nonce=nonce, payload=payload, created_at=reading.observed_at.isoformat())
        return nonce

    def flush_queue(self, batch_size: int = 10) -> dict[str, int]:
        stats = {"uploaded": 0, "dropped_stale": 0, "failed": 0}
        now = datetime.now(timezone.utc)

        for entry in self.queue.peek_batch(limit=batch_size):
            payload = entry["payload"]
            try:
                obs = datetime.fromisoformat(payload["observed_at"])
                if obs.tzinfo is None:
                    obs = obs.replace(tzinfo=timezone.utc)
                age = (now - obs).total_seconds()
            except Exception:
                age = 9999.0

            # Server rejects > 300s stale telemetry; drop aged queued events rather than stalling queue
            if age > 280.0:
                self.queue.delete_item(entry["id"])
                stats["dropped_stale"] += 1
                continue

            raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers = build_signed_headers(
                agent_id=self.agent_id,
                agent_secret=self.agent_secret,
                nonce=entry["nonce"],
                raw_body=raw_body,
            )
            status = self._post_fn(self.ingest_url, headers, raw_body)
            if 200 <= status < 300:
                self.queue.delete_item(entry["id"])
                self._consecutive_failures = 0
                stats["uploaded"] += 1
            elif status in (409, 422):
                # Non-retryable replay or schema rejection: drop item safely
                self.queue.delete_item(entry["id"])
                stats["dropped_stale"] += 1
            else:
                self._consecutive_failures += 1
                stats["failed"] += 1
                break  # Stop batch on connectivity issue; retry with backoff

        return stats

    def next_backoff_delay(self, base_interval: float = 15.0, max_backoff: float = 120.0) -> float:
        if self._consecutive_failures <= 0:
            return base_interval
        return min(max_backoff, base_interval * (2 ** min(4, self._consecutive_failures)))

    def run_loop(self, interval_seconds: float = 15.0, max_cycles: int | None = None) -> None:
        stop = False

        def _sig_handler(_signum, _frame):
            nonlocal stop
            stop = True

        signal.signal(signal.SIGINT, _sig_handler)
        signal.signal(signal.SIGTERM, _sig_handler)

        cycles = 0
        while not stop:
            cycles += 1
            self.sample_and_enqueue()
            res = self.flush_queue()
            logger.info("Agent cycle #%d queue_size=%d result=%s", cycles, self.queue.size(), res)
            if max_cycles is not None and cycles >= max_cycles:
                break
            delay = self.next_backoff_delay(base_interval=interval_seconds)
            deadline = time.monotonic() + delay
            while not stop and time.monotonic() < deadline:
                time.sleep(min(0.5, deadline - time.monotonic()))


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="BiConnect Local Starlink Monitoring Agent")
    parser.add_argument("--agent-id", default=os.getenv("BICONNECT_AGENT_ID", "SITE-PROBE-01"))
    parser.add_argument("--ingest-url", default=os.getenv("BICONNECT_INGEST_URL", "https://api.biconnect.click/network-ai/telemetry/report"))
    parser.add_argument("--queue-db", default=os.getenv("BICONNECT_AGENT_QUEUE_DB", "/var/lib/biconnect-agent/queue.sqlite"))
    parser.add_argument("--mode", choices=["simulated", "hardware"], default=os.getenv("BICONNECT_AGENT_MODE", "simulated"))
    parser.add_argument("--interval", type=float, default=15.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    secret = os.getenv("BICONNECT_AGENT_SECRET", "")
    if not secret:
        logger.error("BICONNECT_AGENT_SECRET must be set before starting Local Monitoring Agent.")
        return 1

    adapter: BaseProbeAdapter = (
        StarlinkLocalGrpcAdapter(enabled=True) if args.mode == "hardware" else SimulatedProbeAdapter()
    )
    queue = BoundedTelemetryQueue(args.queue_db, max_items=500)
    agent = LocalMonitoringAgent(
        agent_id=args.agent_id,
        agent_secret=secret,
        ingest_url=args.ingest_url,
        queue=queue,
        adapter=adapter,
    )
    agent.run_loop(interval_seconds=args.interval, max_cycles=1 if args.once else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
