# BICONNECT — RUIJIE & STARLINK NETWORK CAPABILITY MATRIX

**Document ID:** BICONNECT-CAP-MATRIX-001  
**Target Hardware:** Ruijie Reyee RG-EG310GH-P-E Gateway & Starlink User Terminal (Dishy)  
**Ruijie Cloud Group:** `8141116`  
**System Status:** `AI_NETWORK_OBSERVER_READY — AUTONOMOUS_CONTROL_NOT_AUTHORIZED`  
**Audit Date:** 2026-11-09  

---

## 1. PURPOSE & AUDIT SCOPE

This document provides an objective, evidence-based audit of network telemetry and management capabilities across the Ruijie Cloud Open API and Starlink user terminal. It explicitly distinguishes between:
1. **Verified Read-Only Capabilities:** Documented, tested, and safe endpoints.
2. **Unsupported / Undocumented Vendor Capabilities:** Features that do not exist or are not exposed by the vendor API.
3. **Safety-Blocked Operations:** Capabilities that exist but are strictly forbidden by Phase 1 safety constraints.

---

## 2. COMPREHENSIVE CAPABILITY MATRIX

| Component | Capability / Operation | Protocol / Path | Audit Status | Technical Finding & Operational Impact |
|:---|:---|:---|:---:|:---|
| **Ruijie Open API** | **Device Inventory & Status** | `GET /service/api/maint/devices` | **VERIFIED READ-ONLY** | Returns gateway model (RG-EG310GH-P-E), serial number, local IP, firmware version, and online status. |
| **Ruijie Open API** | **Client Presence (Masked MAC & IP)**| `GET /service/api/open/v1/dev/user/current-user` | **VERIFIED READ-ONLY** | Returns currently connected active client IPs, masked MAC addresses (`AA:**:**:**:BB:CC`), hostnames, and linked AP IDs. |
| **Ruijie Open API** | **User Group Profiles** | `GET /service/api/intl/usergroup/list/{groupId}` | **VERIFIED READ-ONLY** | Reads configured user group profiles and QoS profile templates on Group 8141116. |
| **Ruijie Open API** | **Voucher Metadata Read** | `GET /service/api/open/auth/voucher/getList/{groupId}` | **VERIFIED READ-ONLY** | Reads active voucher records and package metadata. Passwords/secrets are stripped. |
| **Ruijie Open API** | **Real-Time WAN Ingress/Egress (Mbps)** | N/A | **UNSUPPORTED BY VENDOR** | **Vendor limitation:** Ruijie Cloud Open API does not provide instantaneous throughput telemetry. It only provides periodic cumulative flow counters. Must be marked `UNAVAILABLE`. |
| **Ruijie Open API** | **WAN Latency / RTT Measurement** | N/A | **UNSUPPORTED BY VENDOR** | **Vendor limitation:** No ICMP ping or RTT measurement endpoint exists in Cloud Open API. Must be marked `UNAVAILABLE` or sourced from dedicated probe. |
| **Ruijie Open API** | **WAN Packet Loss Percentage** | N/A | **UNSUPPORTED BY VENDOR** | **Vendor limitation:** Packet loss percentage is not tracked or exposed by Ruijie Cloud Open API. Must be marked `UNAVAILABLE`. |
| **Ruijie Open API** | **Dynamic Per-Voucher QoS Rate Shaping** | N/A | **UNSUPPORTED BY VENDOR** | Open API lacks dynamic rate-limit adjustment endpoints for active client sessions without full re-provisioning of group profiles. |
| **Ruijie Open API** | **Live Router Configuration Write** | Various `POST`/`PUT` endpoints | **BLOCKED BY SAFETY POLICY** | Direct configuration writes to Ruijie Cloud or physical hardware are strictly prohibited in Phase 1. |
| **Ruijie Open API** | **Client Force-Kick / Disconnect** | `POST` deauth endpoints | **BLOCKED BY SAFETY POLICY** | Forcible client disconnection is strictly disabled to prevent disruptive customer disconnects. |
| **Starlink Terminal** | **Local gRPC Telemetry (`DishGetStatus`)**| `gRPC 192.168.100.1:9200` | **PENDING HARDWARE EVIDENCE** | Protocol natively exposes downlink/uplink throughput, pop ping latency, packet loss, and obstruction telemetry. Requires direct LAN socket reachability from host. |
| **Starlink Terminal** | **Starlink Cloud Enterprise API** | HTTPS REST | **UNSUPPORTED BY VENDOR** | Requires dedicated Starlink Enterprise credentials; not available on standard Starlink accounts. |
| **Starlink Terminal** | **Live Starlink Settings Mutation** | gRPC / App API | **BLOCKED BY SAFETY POLICY** | Modification of Starlink hardware parameters (e.g. stow, sleep, bypass mode) is strictly forbidden. |
| **Controller Engine**| **AI Congestion Detection** | Deterministic Multi-Sample Engine | **SIMULATED ONLY** | Operates on sliding telemetry windows with sustained thresholds and anti-flapping hysteresis in simulation. |
| **Controller Engine**| **Statutory Entitlement Protection** | Mathematical Floor Constraints | **SIMULATED ONLY** | Strictly enforces statutory speed floors per voucher package (e.g. 1HARI_5GB floor $\ge 2.5\text{ Mbps}$). |
| **Controller Engine**| **Anti-Oscillation Cooldown** | 300-Second Minimum Cycle | **SIMULATED ONLY** | Prevents flapping by enforcing a minimum 300s window between policy updates and max 20% step dampening. |
| **Controller Engine**| **Emergency Disable & Policy Rollback**| Reversion Stack | **SIMULATED ONLY** | Allows instant freezing of policy adjustments and deterministic reversion to previous configuration snapshots. |
| **Controller Engine**| **Autonomous Live Router Enforcement**| N/A | **BLOCKED BY SAFETY POLICY** | Autonomous QoS enforcement on physical routers is **NOT AUTHORIZED** in Phase 1. Mode is locked to `DRY_RUN`. |

---

## 3. SEPARATION OF OBSERVED FACTS VS ASSUMPTIONS

### 3.1 What is Factually Proven & Observable Today
1. **Ruijie Gateway & AP Presence:** We can reliably verify whether the RG-EG310GH-P-E and its connected APs are online via `/service/api/maint/devices`.
2. **Client Count & Masked Identities:** We can query the number of active hotspot clients and their masked MAC addresses via `/service/api/open/v1/dev/user/current-user`.
3. **Package Definitions:** The 8 canonical BiConnect packages, prices, and nominal 5 Mbps speeds are verified and consistent.

### 3.2 What Must NOT Be Assumed
1. **Do NOT assume Ruijie Cloud API provides real-time WAN bandwidth.** The cloud portal displays aggregated graphs in its web UI, but the Open API does not offer a sub-minute instantaneous bandwidth poll endpoint.
2. **Do NOT assume Ruijie Cloud API can measure Starlink satellite latency.** Ping latency to 8.8.8.8 or satellite pop gateways is not measured by the Ruijie cloud controller.
3. **Do NOT assume Starlink Dishy gRPC is reachable from sandboxed cloud containers.** Dishy interface `192.168.100.1:9200` is accessible only from the local physical LAN where the Dishy cable or Starlink router is connected.
4. **Do NOT assume dynamic QoS adjustments can be applied without customer impact.** Re-applying bandwidth limits via Ruijie profile changes can cause transient session resets on the captive portal.

---

## 4. HANDLING MISSING METRICS (FAIL-CLOSED RULES)

In accordance with strict safety engineering guidelines:
- Whenever instantaneous downlink/uplink throughput is missing, it is recorded as `None` and displayed as **`UNAVAILABLE`**.
- Whenever ping latency or packet loss is missing, it is recorded as `None` and displayed as **`UNAVAILABLE`**.
- If telemetry is older than 60 seconds, freshness is downgraded to **`STALE`**.
- If freshness is `UNAVAILABLE` or `STALE`, the AI Congestion Detector enters **`UNKNOWN`** state, sets primary bottleneck to **`TELEMETRY_UNAVAILABLE`**, and strictly **FREEZES** all QoS adjustments.

---

## 5. HARDWARE INTEGRATION RECOMMENDATIONS FOR PHASE 2

To transition from Phase 1 (Simulation) to Phase 2 (Live Hardware Telemetry):
1. **Deploy Local Telemetry Probe:** A lightweight local daemon running on the on-premise gateway host to:
   - Poll Starlink Dishy via local gRPC at `192.168.100.1:9200` every 5 seconds.
   - Run low-overhead ICMP ping probes (20 pings/min) to measure RTT latency and packet loss.
   - Read interface flow counters (`WAN1 rx_bytes / tx_bytes`) via SNMP or local gateway API.
2. **Vendor Approval Checkpoint:** Submit feature request to Ruijie Networks for real-time per-client QoS shaping endpoints on RG-EG310GH-P-E firmware.
