# BICONNECT AI NETWORK CONTROLLER — ARCHITECTURAL BLUEPRINT (PHASE 1)

**Document ID:** BICONNECT-ARCH-NET-AI-001  
**Version:** 1.0.0 (Phase 1: Read-Only & Simulation-Only)  
**System Status:** `AI_NETWORK_OBSERVER_READY — AUTONOMOUS_CONTROL_NOT_AUTHORIZED`  
**Target Hardware:** Starlink User Terminal (Dishy) + Ruijie Reyee RG-EG310GH-P-E Gateway  
**Workspace:** `C:\Users\CYBORG\BiConnect`  

---

## 1. EXECUTIVE SUMMARY & DESIGN PHILOSOPHY

The BiConnect AI Network Controller is designed to optimize customer Quality of Experience (QoE) across a shared satellite backhaul (Starlink) and hotspot access gateway (Ruijie RG-EG310GH-P-E). 

While the long-term vision is autonomous, closed-loop bandwidth shaping, **Phase 1 strictly enforces a Read-Only and Simulation-Only boundary**. Under no circumstances does the system execute write operations against Ruijie hardware, modify Starlink terminal configuration, or adjust live router QoS queues autonomously.

```text
================================================================================
PHASE 1 BOUNDARY MANDATE:
  READ-ONLY OBSERVATION & DETERMINISTIC SIMULATION ONLY
================================================================================
- Mode is locked to DRY_RUN.
- Provider metrics are never fabricated (missing metrics marked UNAVAILABLE).
- Statutory customer package entitlements are mathematically protected.
- Anti-flapping hysteresis and cooldown timers prevent control oscillation.
================================================================================
```

---

## 2. SYSTEM TOPOLOGY & HARDWARE BOUNDARIES

```mermaid
graph TD
    subgraph WAN_LAYER["WAN Layer (Satellite Backhaul)"]
        SL["Starlink Satellite Constellation"]
        DISHY["Starlink Dishy User Terminal<br/>Local gRPC: 192.168.100.1:9200<br/>Status: Read-Only Telemetry (Pending LAN Access)"]
        SL -.-> DISHY
    end

    subgraph GATEWAY_LAYER["Gateway & Edge Access Layer"]
        GW["Ruijie Reyee RG-EG310GH-P-E<br/>Cloud Group: 8141116<br/>Status: Verified Read-Only Presence"]
        AP["Ruijie Wi-Fi 6 Access Points<br/>SSID: BiConnect-WiFi"]
        DISHY -->|Ethernet WAN| GW
        GW -->|PoE Trunk| AP
    end

    subgraph CLIENT_LAYER["Customer Endpoints"]
        HP1["Hotspot Customer 1 (8JAM_2GB)"]
        HP2["Hotspot Customer 2 (1HARI_5GB)"]
        HP3["Hotspot Customer 3 (30HARI_80GB)"]
        AP -.-> HP1
        AP -.-> HP2
        AP -.-> HP3
    end

    subgraph CONTROLLER_LAYER["BiConnect AI Network Controller (Phase 1)"]
        TELEM["Telemetry Service<br/>(ruijie_read_only + mock)"]
        DETECTOR["AI Congestion Detector<br/>(Deterministic Rules + Hysteresis)"]
        POLICY["Safe Policy Engine<br/>(Entitlement Floors + Step Dampening)"]
        SIMULATOR["Simulation Engine<br/>(Scenario Evaluation: Rain Fade, Peak Hour)"]
        ADMIN["Admin Dashboard UI<br/>(Network AI Observer Panel)"]

        GW -.->|Read-Only Presence API| TELEM
        DISHY -.->|Local Status Probe| TELEM
        TELEM --> DETECTOR
        DETECTOR --> POLICY
        POLICY --> SIMULATOR
        SIMULATOR --> ADMIN
        DETECTOR --> ADMIN
        TELEM --> ADMIN

        style CONTROLLER_LAYER fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    end
```

---

## 3. CORE ARCHITECTURAL MODULES

### 3.1 Network Telemetry Ingestion Service (`telemetry.py`)
- **Metric Points:** Captures `download_mbps`, `upload_mbps`, `latency_ms`, `packet_loss_pct`, `active_clients`, and hardware connectivity flags.
- **Strict Freshness Lifecycle:**
  - $\text{Age} \le 60\text{s}$: `FRESH`
  - $60\text{s} < \text{Age} \le 300\text{s}$: `STALE` (Dynamic control disallowed)
  - $\text{Age} > 300\text{s}$ or missing: `UNAVAILABLE` (Fails closed)
- **Zero Fabrication Principle:** If a vendor metric (such as instantaneous WAN Mbps or RTT ping) is not provided by the hardware feed, it is explicitly left as `None` and tracked in `missing_metrics`. Measurements are **never invented**.

### 3.2 AI Congestion Detector (`detector.py`)
- **Deterministic Rule Engine:** Evaluates sustained network conditions against physical performance envelopes:
  - Downlink Saturation: $> 88\%$ heavy, $> 95\%$ critical saturation.
  - Latency Envelopes: $> 100\text{ms}$ elevated, $> 160\text{ms}$ congested, $> 250\text{ms}$ critical bufferbloat.
  - Packet Loss Envelopes: $> 1.5\%$ elevated, $> 4.0\%$ congested, $> 8.0\%$ critical.
- **Sustained Observation Window:** Requires a sustained condition across consecutive samples ($K_{up} \ge 3$) before state escalation.
- **Anti-Flapping Hysteresis:** De-escalation back to `HEALTHY` requires $K_{down} \ge 5$ consecutive clean samples. Transient blips (e.g. satellite handover lasting 3 seconds) do not cause policy thrashing.
- **Lightweight Trend Forecasting:** Uses Exponential Moving Average (EMA) and slope estimation over sliding sample windows when $\ge 5$ samples are present; falls back to `INSUFFICIENT_HISTORY` when sample count is low.

```mermaid
stateDiagram-v2
    [*] --> UNKNOWN: Boot / Missing Telemetry
    UNKNOWN --> HEALTHY: Telemetry Fresh & In Envelope
    HEALTHY --> ELEVATED: Sustained Load >= 78% or RTT > 100ms (3 samples)
    ELEVATED --> CONGESTED: Sustained Load >= 88% or RTT > 160ms (3 samples)
    CONGESTED --> CRITICAL: Saturation >= 95% or RTT > 250ms or Outage
    CRITICAL --> CONGESTED: Improvement Observed
    CONGESTED --> ELEVATED: Improvement Observed
    ELEVATED --> HEALTHY: Hysteresis Hold (Requires 5 consecutive clean samples)
    ELEVATED --> UNKNOWN: Telemetry Stale (>60s)
    CONGESTED --> UNKNOWN: Telemetry Stale (>60s)
```

### 3.3 Safe Policy Engine (`policy.py`)
- **Entitlement Protection Floors:** Every voucher package possesses a statutory minimum speed floor that **cannot be breached by any policy recommendation**:
  - `8JAM_2GB` (5 Mbps nominal): statutory floor **2.0 Mbps**.
  - `1HARI_5GB` (5 Mbps nominal): statutory floor **2.5 Mbps**.
  - `3HARI_12GB` (5 Mbps nominal): statutory floor **2.5 Mbps**.
  - `7HARI_25GB` (5 Mbps nominal): statutory floor **3.0 Mbps**.
  - `14HARI_50GB` (5 Mbps nominal): statutory floor **3.0 Mbps**.
  - `30HARI_80GB` (5 Mbps nominal): statutory floor **3.5 Mbps**.
  - Multi-device packages (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`): statutory floor **4.0 Mbps**.
- **Step Dampening:** Rate adjustments are capped to a maximum of 20% ($\Delta \le 0.20 \times \text{limit}$) per adjustment cycle to guarantee gradual rate shaping.
- **Adjustment Cooldown:** Enforces a mandatory 300-second (5-minute) minimum interval between policy changes. Calls within cooldown are rejected with `COOLDOWN_ACTIVE`.
- **Emergency Disable Switch:** Allows instant operator freeze of all adjustments; fails closed to nominal defaults.
- **Deterministic Rollback Stack:** Stores snapshots of active limits, enabling immediate single-click rollback to prior configurations.

### 3.4 Simulation Controller (`simulator.py`)
- Provides four reproducible synthetic stress scenarios:
  1. `STARLINK_RAIN_FADE`: Heavy tropical attenuation (WAN drops to 35M down, 195ms RTT, 5.2% loss).
  2. `PEAK_HOUR_HOTSPOT_SURGE`: 48 concurrent streaming clients saturating WAN at 97%.
  3. `NORMAL_OFF_PEAK`: Clear sky conditions, 8 clients, 38ms RTT, 0.1% loss.
  4. `SATELLITE_HANDOVER_BLIP`: Transient 3-second handoff burst testing hysteresis hold.
- Every simulation output carries the immutable certification:
  `mode_tag: "SIMULATED_PREDICTION_NOT_REAL_IMPROVEMENT"`.

---

## 4. API SPECIFICATION & DATA CONTRACTS

The controller exposes admin routes mounted under `/admin/network-ai` (and `/network-ai` for internal testing):

| Method | Endpoint | Description | Safety Mode |
|:---|:---|:---|:---:|
| `GET` | `/admin/network-ai/capabilities` | Returns audited hardware capability matrix | READ-ONLY |
| `GET` | `/admin/network-ai/telemetry` | Returns current telemetry snapshot & freshness | READ-ONLY |
| `GET` | `/admin/network-ai/state` | Returns controller state, congestion level, recommendations | READ-ONLY |
| `GET` | `/admin/network-ai/scenarios` | Lists available predefined simulation scenarios | READ-ONLY |
| `GET` | `/admin/network-ai/history` | Lists past simulation results and rollback availability | READ-ONLY |
| `POST` | `/admin/network-ai/simulate` | Triggers a dry-run scenario simulation | SIMULATION |
| `POST` | `/admin/network-ai/emergency-switch` | Engages / releases emergency disable freeze switch | MOCK / SAFETY |
| `POST` | `/admin/network-ai/rollback` | Rolls back policy to preceding history snapshot | MOCK / SAFETY |

---

## 5. SECURITY & FAULT TOLERANCE

1. **Principle of Least Privilege:** Phase 1 uses zero write tokens or router credentials.
2. **Fail-Closed Default:** If telemetry timestamps are older than 60 seconds, or if data is missing, the detector immediately enters `UNKNOWN` and rejects all adjustments.
3. **Database Vault Isolation:** The Network AI controller maintains zero dependencies on `.private/customer_vault.sqlite`. Primary customer data is physically isolated from network telemetry.
4. **No Cross-Talk with Business Transactions:** Voucher sales, DOKU webhooks, and WhatsApp bots run on separate asynchronous task loops and are unaffected by network monitoring cycles.
