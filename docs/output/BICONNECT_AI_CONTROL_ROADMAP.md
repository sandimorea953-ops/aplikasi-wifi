# BICONNECT AI NETWORK CONTROLLER — STRATEGIC CONTROL ROADMAP

**Document ID:** BICONNECT-ROADMAP-NET-AI-001  
**Target Hardware:** Starlink User Terminal (Dishy) + Ruijie Reyee RG-EG310GH-P-E  
**System Status:** `AI_NETWORK_OBSERVER_READY — AUTONOMOUS_CONTROL_NOT_AUTHORIZED`  
**Generated At:** 2026-11-09  

---

## 1. VISION & OBJECTIVE

The ultimate goal of the BiConnect AI Network Controller is autonomous, closed-loop bandwidth optimization that maximizes customer Quality of Experience (QoE) across variable satellite backhaul (Starlink) and hotspot access infrastructure (Ruijie RG-EG310GH-P-E).

However, autonomous network control carries high operational risk if deployed prematurely. A systematic, phased roadmap guarantees that every phase is verified with hard evidence before advancing.

```mermaid
flowchart LR
    P1["PHASE 1: Observer & Simulator<br/>(Current Phase)<br/>• Read-Only Telemetry<br/>• Deterministic Detection<br/>• Entitlement Floors<br/>• Dry-Run Simulator"] --> G1{"Gate 1<br/>Telemetry Evidence"}
    G1 --> P2["PHASE 2: Live Hardware Probing<br/>• Starlink gRPC Probe<br/>• ICMP Latency/Jitter Sensor<br/>• SNMP Interface Counters<br/>• Real Telemetry Pipeline"]
    P2 --> G2{"Gate 2<br/>Vendor QoS API"}
    G2 --> P3["PHASE 3: Human-in-the-Loop<br/>• Operator-Advised QoS<br/>• 1-Click Dashboard Approval<br/>• WhatsApp Alert Action<br/>• Audited Single Rollback"]
    P3 --> G3{"Gate 3<br/>Operator Sign-Off"}
    G3 --> P4["PHASE 4: Autonomous Control<br/>• Closed-Loop Auto Shaping<br/>• Bufferbloat Mitigation<br/>• Circuit Breakers<br/>• Fail-Closed Safety"]
```

---

## 2. DETAILED PHASE SPECIFICATIONS

### PHASE 1: AI NETWORK OBSERVER & DRY-RUN SIMULATOR (CURRENT STATE)
- **Status:** **COMPLETE & CERTIFIED**
- **Operating Mode:** `READ_ONLY` & `SIMULATION_ONLY` (Execution locked to `DRY_RUN`)
- **Key Deliverables:**
  - Capability Matrix separating verified read-only endpoints from unsupported vendor operations.
  - Telemetry service with adapters (`RuijieReadMetricAdapter`, `MockTelemetryAdapter`) and strict freshness tracking (<60s FRESH, 60-300s STALE, >300s UNAVAILABLE).
  - AI Congestion Detector with multi-sample sustained thresholds ($K_{up} \ge 3$) and anti-flapping hysteresis ($K_{down} \ge 5$).
  - Safe Policy Engine guaranteeing statutory package speed floors (`8JAM_2GB` $\ge$ 2.0M, `1HARI_5GB` $\ge$ 2.5M, etc.), max 20% step dampening, 300s cooldown, emergency disable switch, and rollback stack.
  - Simulation Engine with 4 synthetic scenarios (`STARLINK_RAIN_FADE`, `PEAK_HOUR_HOTSPOT_SURGE`, `NORMAL_OFF_PEAK`, `SATELLITE_HANDOVER_BLIP`) tagged `SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT`.
  - Admin Dashboard Network AI UI panel with live metrics, recommendations, simulation runner, and safety controls.
- **Verdict:** `AI_NETWORK_OBSERVER_READY — AUTONOMOUS_CONTROL_NOT_AUTHORIZED`

---

### PHASE 2: LIVE HARDWARE TELEMETRY PROBING (NEXT MILESTONE)
- **Objective:** Ingest real, continuous physical network telemetry without relying on synthetic feeds or mock values.
- **Technical Workstreams:**
  1. **Starlink Local gRPC Sidecar:** Deploy a containerized daemon on the gateway LAN querying `192.168.100.1:9200` (`DishGetStatus`) every 5 seconds for live downlink/uplink throughput, pop ping latency, packet loss, and satellite state.
  2. **Active ICMP Latency & Jitter Probe:** Run lightweight periodic ping probes (20 pings/min) from the host to primary DNS/cloud endpoints (e.g. 1.1.1.1, 8.8.8.8) to measure round-trip time and bufferbloat under load.
  3. **SNMP / Local WAN Interface Counters:** Query Ruijie EG310GH-P-E WAN1 interface bytes counter (`IF-MIB::ifInOctets`, `ifOutOctets`) to calculate instantaneous interface utilization.
- **Safety Boundary:** Phase 2 remains strictly **READ-ONLY**. Zero configuration changes or router writes are permitted.
- **Gate 1 Exit Criteria:**
  - Continuous 7-day live telemetry stream recorded without gaps.
  - Zero false-positive congestion alerts during off-peak hours.
  - Latency spikes during tropical rainfall accurately captured and correlated with Starlink SNR drops.

---

### PHASE 3: OPERATOR-ADVISED HUMAN-IN-THE-LOOP QOS OPTIMIZATION
- **Objective:** Introduce operator-supervised bandwidth shaping where the AI advises and human operators authorize changes.
- **Technical Workstreams:**
  1. **Dashboard Recommendation Cards:** The AI displays structured recommendations (e.g. *"Starlink rain fade detected. Recommend shaping guest pool to 3.5 Mbps for 15 minutes. All customer package statutory floors preserved."*).
  2. **One-Click Operator Approval:** Operator clicks "Apply Recommendation" on the dashboard or confirms via WhatsApp Admin Command (`ADMIN_QOS_APPLY [REC_ID]`).
  3. **Controlled Actuation:** System interacts with Ruijie router via verified local CLI / API commands to adjust rate limits.
  4. **Single-Click Emergency Rollback:** If customers report degraded service, operator clicks "Rollback QoS" to restore nominal 5.0 Mbps defaults in $< 2$ seconds.
- **Gate 2 Exit Criteria:**
  - 50 consecutive operator-approved trial runs executed without hotspot session crashes.
  - 100% adherence to package statutory entitlement floors.
  - Measured latency reduction of at least 25% during congestion events.

---

### PHASE 4: FULLY AUTONOMOUS CLOSED-LOOP QOS CONTROL (FUTURE GOAL)
- **Objective:** Fully autonomous bandwidth optimization responding dynamically to Starlink backhaul variations in real time.
- **Technical Workstreams:**
  1. **Real-Time Bufferbloat Mitigation:** Automated CAKE / FQ-CoDel queue adjustment tracking dynamic Starlink capacity changes.
  2. **Fair-Share Multi-Tenant Allocation:** Dynamically distributes available satellite downlink across active hotspot users while strictly respecting priority tiers and data quotas.
  3. **Automated Circuit Breaker:** Autonomous control automatically disengages and falls back to fail-safe nominal settings if any of the following occur:
     - Telemetry stream interrupted for $> 15$ seconds.
     - Unexpected captive portal deauthentication rate $> 3\%$.
     - Discrepancy between predicted and measured network behavior.
- **Gate 3 Exit Criteria:**
  - Formal vendor engineering sign-off from Ruijie Networks on API concurrency limits.
  - Written executive authorization from the system operator.
  - Comprehensive fault-injection chaos testing passed with zero safety violations.

---

## 3. STRICT GO / NO-GO GOVERNANCE MATRIX

| Transition Gate | Required Pre-conditions | Authority Required | Status |
|:---|:---|:---:|:---:|
| **Phase 1 $\rightarrow$ Phase 2** | Local Starlink gRPC LAN reachability verified; SNMP probe deployed | Lead Network Engineer | **READY FOR PLANNING** |
| **Phase 2 $\rightarrow$ Phase 3** | 7-day telemetry integrity validated; vendor QoS API verified | Lead Network Engineer + QA Lead | **PENDING PHASE 2** |
| **Phase 3 $\rightarrow$ Phase 4** | 50 supervised trials passed; zero captive portal resets; automated circuit breaker certified | System Operator + Principal Architect | **LOCKED (NOT AUTHORIZED)** |

---

## 4. FINAL VERDICT & AUTHORIZATION STATUS

```text
================================================================================
OFFICIAL PHASE 1 VERDICT:
  AI_NETWORK_OBSERVER_READY — AUTONOMOUS_CONTROL_NOT_AUTHORIZED
================================================================================
The BiConnect AI Network Controller is officially certified as an Operational
Observer and Simulation Engine. Autonomous control remains strictly locked.
================================================================================
```
