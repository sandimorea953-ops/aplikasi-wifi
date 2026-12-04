"""
Unit and integration tests for BiConnect AI Network Controller — Phase 1.
Verifies audited capability matrix, fail-closed telemetry handling,
canonical package ceiling enforcement (5.0 Mbps), operational usability guardrails (1.0 Mbps),
hysteresis, cooldown, emergency switch, simulation runner, and local agent report ingestion.
"""

import os
import sys
sys.path.insert(0, os.path.abspath("backend"))

from datetime import datetime, timezone, timedelta
import unittest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.domain.packages import PACKAGES
from app.main import create_app
from app.services.network_controller import (
    CongestionDetector,
    CongestionLevel,
    FreshnessStatus,
    MetricSource,
    NetworkControllerManager,
    NetworkControllerSimulator,
    NetworkMetricPoint,
    NetworkTelemetryService,
    PACKAGE_ENTITLEMENT_FLOORS,
    SafePolicyEngine,
    TelemetrySnapshot,
    get_capability_matrix,
)
from app.services.network_controller.detector import (
    HEURISTIC_MIN_USABLE_MBPS,
    NOMINAL_PACKAGE_CEILING,
)
from app.services.network_controller.models import LocalAgentReport


class TestAiNetworkController(unittest.TestCase):
    """Test suite covering AI Network Controller Phase 1 foundation."""

    def setUp(self):
        NetworkControllerManager.reset_instance()
        self.telemetry = NetworkTelemetryService()
        self.detector = CongestionDetector(sustained_window_size=3, recovery_window_size=5)
        self.policy = SafePolicyEngine(cooldown_seconds=300, max_step_pct=0.20, dry_run=True)
        self.simulator = NetworkControllerSimulator(
            telemetry_service=self.telemetry,
            detector=self.detector,
            policy_engine=self.policy,
        )

    def test_01_capability_matrix_partitions_observed_from_unsupported(self):
        """Verifies capability matrix cleanly separates documented unverified endpoints, external blocks, and safety barriers."""
        matrix = get_capability_matrix()
        self.assertGreater(len(matrix), 5)

        # 0 VERIFIED_LIVE capabilities exist because Ruijie OAuth is blocked by vendor code 5
        live_verified = [c for c in matrix if c.status == "VERIFIED_LIVE"]
        self.assertEqual(len(live_verified), 0)

        # Ruijie endpoints documented in vendor manual but unverified live
        doc_unverified = [c for c in matrix if c.status == "DOCUMENTED_UNVERIFIED"]
        doc_caps = [c.capability for c in doc_unverified]
        self.assertIn("Device Inventory & Health Status", doc_caps)
        self.assertIn("Connected Client Presence (IP & Masked MAC)", doc_caps)
        self.assertIn("User Group Profiles Read", doc_caps)
        self.assertIn("Voucher Metadata Read", doc_caps)

        # Blocked external (Ruijie OAuth code 5)
        blocked_ext = [c for c in matrix if c.status == "BLOCKED_EXTERNAL"]
        blocked_ext_caps = [c.capability for c in blocked_ext]
        self.assertIn("OAuth 2.0 Access Token Acquisition", blocked_ext_caps)

        # Unsupported endpoints must include live WAN Mbps and RTT
        unsupported = [c for c in matrix if c.status == "UNSUPPORTED_BY_VENDOR"]
        unsupported_caps = [c.capability for c in unsupported]
        self.assertIn("Real-Time WAN Bandwidth Ingress/Egress (Mbps)", unsupported_caps)
        self.assertIn("WAN Latency / RTT Measurement", unsupported_caps)
        self.assertIn("WAN Packet Loss Percentage", unsupported_caps)

        # Pending hardware evidence (Starlink local gRPC behind LAN)
        pending = [c for c in matrix if c.status == "PENDING_HARDWARE_EVIDENCE"]
        pending_caps = [c.capability for c in pending]
        self.assertIn("Local gRPC Dishy Status (192.168.100.1:9200)", pending_caps)

        # Autonomous control must be strictly blocked by safety policy
        blocked = [c for c in matrix if c.status == "BLOCKED_BY_SAFETY_POLICY"]
        blocked_caps = [c.capability for c in blocked]
        self.assertIn("Live Router Configuration Write / Hotspot Mutations", blocked_caps)
        self.assertIn("Live Starlink Settings Modification", blocked_caps)
        self.assertIn("Autonomous Live QoS Hardware Enforcement", blocked_caps)

        # Safety engine must be marked SIMULATED_ONLY
        simulated = [c for c in matrix if c.status == "SIMULATED_ONLY"]
        simulated_caps = [c.capability for c in simulated]
        self.assertIn("AI Congestion Detection (Sustained Threshold + Hysteresis)", simulated_caps)
        self.assertIn("Package Rate Ceiling Compliance (Max 5.0 Mbps)", simulated_caps)
        self.assertIn("Operational Usability Guardrail (1.0 Mbps Heuristic Floor)", simulated_caps)

    def test_02_missing_and_stale_telemetry_fails_closed(self):
        """Verifies missing or stale telemetry yields UNKNOWN level and freezes policy changes."""
        now = datetime.now(timezone.utc)

        # Case A: No telemetry at all
        empty_snapshot = self.telemetry.get_snapshot(as_of=now)
        self.assertEqual(empty_snapshot.freshness, FreshnessStatus.UNAVAILABLE)
        self.assertIn("download_mbps", empty_snapshot.missing_metrics)
        self.assertIn("latency_ms", empty_snapshot.missing_metrics)

        analysis = self.detector.analyze(empty_snapshot, [])
        self.assertEqual(analysis.level, CongestionLevel.UNKNOWN)
        self.assertEqual(analysis.primary_bottleneck, "TELEMETRY_UNAVAILABLE")

        # Applying recommendations for UNKNOWN analysis must fail closed
        success, msg, adjustments = self.policy.apply_recommendations(analysis, now=now)
        self.assertFalse(success)
        self.assertIn("REJECTED: Congestion level is UNKNOWN", msg)
        self.assertEqual(len(adjustments), 0)

        # Case B: Stale telemetry (> 60s age)
        stale_time = now - timedelta(seconds=120)
        stale_point = NetworkMetricPoint(
            observed_at=stale_time,
            source=MetricSource.MOCK,
            download_mbps=180.0,
            upload_mbps=20.0,
            latency_ms=175.0,
            packet_loss_pct=3.0,
        )
        self.telemetry.record_metric_point(stale_point)
        stale_snapshot = self.telemetry.get_snapshot(as_of=now)
        self.assertEqual(stale_snapshot.freshness, FreshnessStatus.STALE)

        stale_analysis = self.detector.analyze(stale_snapshot, [stale_point])
        self.assertEqual(stale_analysis.level, CongestionLevel.UNKNOWN)
        self.assertEqual(stale_analysis.primary_bottleneck, "TELEMETRY_UNAVAILABLE")

    def test_03_deterministic_congestion_detection_sustained_threshold(self):
        """Verifies multi-sample sustained threshold detection for elevated and congested states."""
        now = datetime.now(timezone.utc)

        # Inject 3 consecutive congested samples (latency 175ms, packet loss 4.2%)
        points = []
        for i in range(3):
            pt = NetworkMetricPoint(
                observed_at=now - timedelta(seconds=(3 - i) * 10),
                source=MetricSource.MOCK,
                active_clients=25,
                download_mbps=185.0,  # 92.5% of 200M
                upload_mbps=22.0,
                latency_ms=175.0,
                packet_loss_pct=4.2,
                dishy_connected=True,
                gateway_connected=True,
            )
            points.append(pt)
            self.telemetry.record_metric_point(pt)

        snapshot = self.telemetry.get_snapshot(as_of=now)
        analysis = self.detector.analyze(snapshot, points)

        self.assertEqual(analysis.level, CongestionLevel.CONGESTED)
        self.assertIn(analysis.primary_bottleneck, ("WAN_DOWNLINK", "HIGH_LATENCY", "PACKET_LOSS"))
        self.assertGreaterEqual(len(analysis.reasons), 2)
        self.assertEqual(len(analysis.recommendations), len(PACKAGES))

        # Check that recommendations advise SHAPE_DOWN
        shape_down_recs = [r for r in analysis.recommendations if r.action == "SHAPE_DOWN"]
        self.assertGreater(len(shape_down_recs), 0)

    def test_04_ceiling_and_heuristic_floor_enforcement(self):
        """Verifies recommendations never breach canonical ceiling (5.0 Mbps) or operational guardrail (1.0 Mbps)."""
        now = datetime.now(timezone.utc)

        # Inject severe CRITICAL congestion (latency 290ms, packet loss 9.5%)
        points = []
        for i in range(3):
            pt = NetworkMetricPoint(
                observed_at=now - timedelta(seconds=(3 - i) * 10),
                source=MetricSource.MOCK,
                active_clients=55,
                download_mbps=198.0,  # 99% capacity
                upload_mbps=24.5,
                latency_ms=290.0,
                packet_loss_pct=9.5,
                dishy_connected=True,
                gateway_connected=True,
            )
            points.append(pt)
            self.telemetry.record_metric_point(pt)

        snapshot = self.telemetry.get_snapshot(as_of=now)
        analysis = self.detector.analyze(snapshot, points)
        self.assertEqual(analysis.level, CongestionLevel.CRITICAL)

        # Verify each recommendation honors canonical ceiling and heuristic guardrail
        for rec in analysis.recommendations:
            self.assertEqual(rec.nominal_ceiling_mbps, NOMINAL_PACKAGE_CEILING)
            self.assertEqual(rec.heuristic_min_usable_mbps, HEURISTIC_MIN_USABLE_MBPS)
            self.assertLessEqual(rec.recommended_limit_mbps, NOMINAL_PACKAGE_CEILING)
            self.assertGreaterEqual(rec.recommended_limit_mbps, HEURISTIC_MIN_USABLE_MBPS)

        # Apply recommendations via policy engine
        success, msg, adjustments = self.policy.apply_recommendations(analysis, now=now)
        self.assertTrue(success)

        # Verify active policy limits in policy engine
        state = self.policy.get_state(as_of=now)
        for pkg, limit in state.active_policies.items():
            self.assertLessEqual(limit, NOMINAL_PACKAGE_CEILING, f"Package {pkg} exceeded nominal ceiling of 5.0 Mbps!")
            self.assertGreaterEqual(limit, HEURISTIC_MIN_USABLE_MBPS, f"Package {pkg} breached operational floor of 1.0 Mbps!")

    def test_05_hysteresis_prevents_rapid_control_flapping(self):
        """Verifies hysteresis filter prevents oscillation between CONGESTED and HEALTHY."""
        now = datetime.now(timezone.utc)

        # 1. First establish CONGESTED state
        congested_points = []
        for i in range(3):
            pt = NetworkMetricPoint(
                observed_at=now - timedelta(seconds=(5 - i) * 10),
                source=MetricSource.MOCK,
                active_clients=20,
                download_mbps=180.0,
                upload_mbps=22.0,
                latency_ms=170.0,
                packet_loss_pct=4.2,
                dishy_connected=True,
                gateway_connected=True,
            )
            congested_points.append(pt)

        snap1 = TelemetrySnapshot(
            observed_at=now,
            fetched_at=now,
            freshness=FreshnessStatus.FRESH,
            current_metrics=congested_points[-1],
        )
        analysis1 = self.detector.analyze(snap1, congested_points)
        self.assertEqual(analysis1.level, CongestionLevel.CONGESTED)

        # 2. Inject a SINGLE healthy sample (transient blip / sudden lull)
        healthy_pt = NetworkMetricPoint(
            observed_at=now,
            source=MetricSource.MOCK,
            active_clients=5,
            download_mbps=30.0,
            upload_mbps=5.0,
            latency_ms=38.0,
            packet_loss_pct=0.0,
            dishy_connected=True,
            gateway_connected=True,
        )
        snap2 = TelemetrySnapshot(
            observed_at=now,
            fetched_at=now,
            freshness=FreshnessStatus.FRESH,
            current_metrics=healthy_pt,
        )

        # Hysteresis must hold at ELEVATED, NOT immediately flap to HEALTHY
        analysis2 = self.detector.analyze(snap2, [healthy_pt])
        self.assertEqual(analysis2.level, CongestionLevel.ELEVATED)
        self.assertTrue(any("Hysteresis active" in r for r in analysis2.reasons))

    def test_06_cooldown_and_step_dampening_enforced(self):
        """Verifies minimum 300s cooldown interval and maximum 20% step dampening."""
        t0 = datetime.now(timezone.utc)

        # Create valid elevated analysis
        analysis = self.detector.analyze(
            TelemetrySnapshot(
                observed_at=t0,
                fetched_at=t0,
                freshness=FreshnessStatus.FRESH,
                current_metrics=NetworkMetricPoint(
                    observed_at=t0,
                    source=MetricSource.MOCK,
                    download_mbps=170.0,
                    upload_mbps=18.0,
                    latency_ms=110.0,
                    packet_loss_pct=1.8,
                    dishy_connected=True,
                    gateway_connected=True,
                ),
            ),
            [NetworkMetricPoint(observed_at=t0, source=MetricSource.MOCK, download_mbps=170.0, latency_ms=110.0, packet_loss_pct=1.8, dishy_connected=True, gateway_connected=True)],
        )

        # First adjustment succeeds
        success1, msg1, adj1 = self.policy.apply_recommendations(analysis, now=t0)
        self.assertTrue(success1)
        self.assertGreater(len(adj1), 0)

        # Verify step dampening: 5.0 nominal * 20% max step = max 1.0 Mbps drop -> limit cannot be lower than 4.0
        for a in adj1:
            self.assertGreaterEqual(a.new_limit_mbps, 4.0)

        # Immediate follow-up adjustment at t0 + 60s must be REJECTED by cooldown
        t1 = t0 + timedelta(seconds=60)
        success2, msg2, adj2 = self.policy.apply_recommendations(analysis, now=t1)
        self.assertFalse(success2)
        self.assertIn("REJECTED: Cooldown active", msg2)
        self.assertEqual(len(adj2), 0)

        # Adjustment after cooldown expires (t0 + 301s) is allowed
        t2 = t0 + timedelta(seconds=301)
        self.assertEqual(self.policy.get_remaining_cooldown(t2), 0)

    def test_07_emergency_disable_freezes_all_adjustments(self):
        """Verifies emergency disable switch immediately blocks adjustments."""
        now = datetime.now(timezone.utc)
        self.policy.set_emergency_disabled(True)
        state = self.policy.get_state(as_of=now)
        self.assertTrue(state.emergency_disabled)
        self.assertFalse(state.can_adjust)
        self.assertIn("EMERGENCY_DISABLE_ACTIVE", state.cannot_adjust_reason)

        analysis = self.detector.analyze(
            TelemetrySnapshot(
                observed_at=now,
                fetched_at=now,
                freshness=FreshnessStatus.FRESH,
                current_metrics=NetworkMetricPoint(observed_at=now, source=MetricSource.MOCK, download_mbps=195.0, latency_ms=190.0, packet_loss_pct=5.0, dishy_connected=True, gateway_connected=True),
            ),
            [NetworkMetricPoint(observed_at=now, source=MetricSource.MOCK, download_mbps=195.0, latency_ms=190.0, packet_loss_pct=5.0, dishy_connected=True, gateway_connected=True)],
        )

        success, msg, adj = self.policy.apply_recommendations(analysis, now=now)
        self.assertFalse(success)
        self.assertIn("Emergency disable switch is active", msg)
        self.assertEqual(len(adj), 0)

    def test_08_policy_rollback_restores_preceding_baseline(self):
        """Verifies rollback restores prior policy snapshot from stack."""
        t0 = datetime.now(timezone.utc)
        initial_limits = dict(self.policy._current_limits)

        # Apply an adjustment
        analysis = self.detector.analyze(
            TelemetrySnapshot(
                observed_at=t0,
                fetched_at=t0,
                freshness=FreshnessStatus.FRESH,
                current_metrics=NetworkMetricPoint(observed_at=t0, source=MetricSource.MOCK, download_mbps=190.0, latency_ms=180.0, packet_loss_pct=5.0, dishy_connected=True, gateway_connected=True),
            ),
            [NetworkMetricPoint(observed_at=t0, source=MetricSource.MOCK, download_mbps=190.0, latency_ms=180.0, packet_loss_pct=5.0, dishy_connected=True, gateway_connected=True)],
        )
        self.policy.apply_recommendations(analysis, force_ignore_cooldown=True, now=t0)
        modified_limits = dict(self.policy._current_limits)
        self.assertNotEqual(initial_limits, modified_limits)

        # Execute rollback
        success, msg, restored = self.policy.rollback()
        self.assertTrue(success)
        self.assertIn("SUCCESS: Rolled back", msg)
        self.assertEqual(restored, initial_limits)

    def test_09_simulation_scenarios_and_prediction_tag(self):
        """Verifies simulation scenarios execute cleanly and tag output as SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT."""
        scenarios = self.simulator.get_available_scenarios()
        self.assertGreaterEqual(len(scenarios), 4)

        # Run Starlink Rain Fade scenario
        result = self.simulator.run_simulation("STARLINK_RAIN_FADE")
        self.assertEqual(result.scenario_id, "STARLINK_RAIN_FADE")
        self.assertEqual(result.mode_tag, "SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT")
        self.assertIn("Tropical Rain Fade", result.summary)
        self.assertIn("before_metrics", result.model_dump())
        self.assertIn("after_metrics", result.model_dump())

        # Verify simulation history records the run
        history = self.simulator.get_simulation_history()
        self.assertGreaterEqual(len(history), 1)
        self.assertEqual(history[-1].simulation_id, result.simulation_id)

    def test_10_fastapi_admin_controls_require_auth_and_work(self):
        """Verifies admin-only controls reject unauthenticated access and return valid contracts."""
        import hashlib, hmac, json
        from pydantic import SecretStr
        from app.core.admin_auth import hash_admin_password

        pwd = "StrongTestAdminPassword!2026"
        pwd_hash = hash_admin_password(pwd)
        settings = Settings(
            _env_file=None,
            environment="test",
            admin_enabled=True,
            admin_username="ops_admin",
            admin_password_hash=SecretStr(pwd_hash),
        )
        app = create_app(settings)
        client = TestClient(app)

        # Public root must NOT expose unauthenticated AI admin controls
        self.assertEqual(client.get("/network-ai/capabilities").status_code, 404)
        self.assertEqual(client.post("/network-ai/simulate", json={"scenario_id": "NORMAL_OFF_PEAK", "confirmed": True}).status_code, 404)
        self.assertEqual(client.post("/network-ai/emergency-switch", json={"emergency_disabled": True, "confirmed": True}).status_code, 404)

        # Unauthenticated admin route rejected with 401
        self.assertEqual(client.get("/admin/network-ai/capabilities").status_code, 401)
        self.assertEqual(client.post("/admin/network-ai/emergency-switch", json={"emergency_disabled": True, "confirmed": True}).status_code, 401)

        auth = ("ops_admin", pwd)

        # 1. Capabilities
        resp = client.get("/admin/network-ai/capabilities", auth=auth)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "MOCK")
        self.assertEqual(data["source"], "DATABASE")
        self.assertGreater(data["total"], 0)

        # 2. Telemetry
        resp = client.get("/admin/network-ai/telemetry", auth=auth)
        self.assertEqual(resp.status_code, 200)
        telem = resp.json()
        self.assertEqual(telem["mode"], "MOCK")
        self.assertIn("snapshot", telem)

        # 3. State
        resp = client.get("/admin/network-ai/state", auth=auth)
        self.assertEqual(resp.status_code, 200)
        state = resp.json()
        self.assertEqual(state["mode"], "MOCK")
        self.assertIn("controller_state", state)
        self.assertIn("congestion_analysis", state)
        self.assertIn("recommendations", state)

        # 4. Scenarios
        resp = client.get("/admin/network-ai/scenarios", auth=auth)
        self.assertEqual(resp.status_code, 200)
        scenarios = resp.json()
        self.assertGreaterEqual(len(scenarios["items"]), 4)

        # 5. Simulate
        resp = client.post("/admin/network-ai/simulate", auth=auth, json={"scenario_id": "NORMAL_OFF_PEAK", "confirmed": True})
        self.assertEqual(resp.status_code, 200)
        sim = resp.json()
        self.assertEqual(sim["result"]["mode_tag"], "SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT")

        # 6. Emergency Switch
        resp = client.post("/admin/network-ai/emergency-switch", auth=auth, json={"emergency_disabled": True, "confirmed": True})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["emergency_disabled"])

        # 7. Release Emergency Switch
        resp = client.post("/admin/network-ai/emergency-switch", auth=auth, json={"emergency_disabled": False, "confirmed": True})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["emergency_disabled"])

    def test_11_hardened_local_agent_report_ingestion(self):
        """Verifies HMAC credentials, replay protection, timestamp bounds, rate limits, and source classification."""
        import hashlib, hmac, json, time
        from pydantic import SecretStr
        from app.api.network_controller import reset_telemetry_ingest_security
        from app.core.admin_auth import hash_admin_password

        reset_telemetry_ingest_security()
        pwd = "StrongTestAdminPassword!2026"
        agent_id = "SITE-BALI-PROBE-01"
        agent_secret = "super-secret-probe-hmac-key-2026"

        # Disabled by default -> fail closed 503
        disabled_app = create_app(Settings(_env_file=None, environment="test", local_agent_enabled=False))
        disabled_client = TestClient(disabled_app)
        self.assertEqual(disabled_client.post("/network-ai/telemetry/report", json={"agent_id": agent_id, "observed_at": datetime.now(timezone.utc).isoformat()}).status_code, 503)

        settings = Settings(
            _env_file=None,
            environment="test",
            admin_enabled=True,
            admin_username="ops_admin",
            admin_password_hash=SecretStr(hash_admin_password(pwd)),
            local_agent_enabled=True,
            local_agent_tokens_json=SecretStr(json.dumps({agent_id: agent_secret})),
            local_agent_rate_limit_per_minute=3,
        )
        app = create_app(settings)
        client = TestClient(app)

        now = datetime.now(timezone.utc)
        report_payload = {
            "agent_id": agent_id,
            "observed_at": now.isoformat(),
            "nonce": "nonce-unique-0001",
            "source_mode": "SIMULATED",
            "dishy_reachable": True,
            "download_mbps": 115.5,
            "upload_mbps": 18.2,
            "pop_ping_latency_ms": 44.0,
            "packet_loss_pct": 0.4,
            "active_clients": 19,
            "gateway_online": True,
        }
        raw_body = json.dumps(report_payload).encode("utf-8")

        # 1. Missing auth rejected (401)
        self.assertEqual(client.post("/network-ai/telemetry/report", content=raw_body).status_code, 401)

        # 2. Valid HMAC-signed report succeeds and classifies SIMULATED -> MOCK
        ts_str = str(int(time.time()))
        nonce = "nonce-unique-0001"
        sig_payload = f"{agent_id}:{ts_str}:{nonce}:".encode("utf-8") + raw_body
        sig = hmac.new(agent_secret.encode("utf-8"), sig_payload, hashlib.sha256).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-Agent-Timestamp": ts_str,
            "X-Agent-Nonce": nonce,
            "X-Agent-Signature": sig,
        }
        resp = client.post("/network-ai/telemetry/report", content=raw_body, headers=headers)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "INGESTED")
        self.assertEqual(data["source_classification"], "SIMULATED")
        self.assertEqual(data["freshness"], "FRESH")

        # 3. Duplicate nonce replay rejected (409)
        replay_resp = client.post("/network-ai/telemetry/report", content=raw_body, headers=headers)
        self.assertEqual(replay_resp.status_code, 409)

        # 4. Stale timestamp rejected (422)
        stale_payload = dict(report_payload, observed_at=(now - timedelta(seconds=500)).isoformat(), nonce="nonce-unique-0002")
        stale_raw = json.dumps(stale_payload).encode("utf-8")
        stale_sig = hmac.new(agent_secret.encode("utf-8"), f"{agent_id}:{ts_str}:nonce-unique-0002:".encode("utf-8") + stale_raw, hashlib.sha256).hexdigest()
        stale_resp = client.post(
            "/network-ai/telemetry/report",
            content=stale_raw,
            headers={"Content-Type": "application/json", "X-Agent-Timestamp": ts_str, "X-Agent-Nonce": "nonce-unique-0002", "X-Agent-Signature": stale_sig},
        )
        self.assertEqual(stale_resp.status_code, 422)

        # 5. Rate limit enforced on 4th request (limit=3/min) -> 429
        rate_resp = client.post("/network-ai/telemetry/report", content=raw_body, headers=headers)
        self.assertEqual(rate_resp.status_code, 429)

        # 6. Admin telemetry reflects SIMULATED tag cleanly
        telem_resp = client.get("/admin/network-ai/telemetry", auth=("ops_admin", pwd))
        self.assertEqual(telem_resp.status_code, 200)
        snapshot = telem_resp.json()["snapshot"]
        self.assertEqual(snapshot["current_metrics"]["source"], "MOCK")
        self.assertEqual(snapshot["current_metrics"]["reported_by"], f"SIMULATED:{agent_id}")
        self.assertEqual(snapshot["current_metrics"]["download_mbps"], 115.5)


if __name__ == "__main__":
    unittest.main()
