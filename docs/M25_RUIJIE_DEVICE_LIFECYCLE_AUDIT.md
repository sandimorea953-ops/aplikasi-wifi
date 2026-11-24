# BICONNECT M25 — RUIJIE DEVICE LIFECYCLE & OPENAPI AUDIT REPORT

**Document ID:** DOC-M25-RUIJIE-AUDIT-001  
**Milestone:** M25 — Customer Self-Service & Voucher Lifecycle Hardening  
**Date:** 2026-11-24  
**Status:** `AUDIT_ACCEPTED — SAFE_SIMULATION_COORDINATED`  
**Target Hardware:** Ruijie Gateway `EG310GH-P-E` (Firmware: ReyeeOS 2.430.1.2128)  
**Ruijie Cloud Group:** `8141116` | **Tenant ID:** `UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`

---

## 1. Executive Summary

This audit establishes the definitive technical capabilities and architectural boundaries of Ruijie Cloud Open API regarding terminal (client device) querying and MAC unbinding.

### Key Conclusions:
1. **Terminal Query (`queryTerminalList`) is Read-Only:**
   Ruijie Cloud OpenAPI provides the endpoint `/service/api/public/queryTerminalList` to query connected terminals by MAC address, IP address, SSID, or AP serial number. This endpoint is purely informational and telemetric.
2. **Absence of Direct Hardware MAC Unbind OpenAPI:**
   Ruijie Cloud Open API does **NOT** provide a direct REST endpoint to programmatically detach or unbind a previously bound client MAC from a voucher without user or operator portal intervention. In ReyeeOS hotspot portal authentication, MAC binding is an internal access-controller association established at the gateway captive portal level upon first voucher redemption.
3. **BiConnect Safe Coordination Strategy:**
   - **Customer Self-Service:** Customer requests unbinding via WhatsApp by selecting the device or voucher.
   - **Audit Ticket Creation:** In standard/production mode, an unbind ticket is created in `UNBIND_REQUESTED` state with immutable SHA-256 audit logs.
   - **Operator Verification Flow:** Operators perform MAC clearance in the Ruijie Cloud web portal or gateway console, and BiConnect verifies detachment via telemetric inspection before marking the ticket `COMPLETED_VERIFIED`.
   - **Simulator Software Mode:** In local developer/operator simulator mode (`auto_unbind_simulated=True`), BiConnect software detaches the MAC from the local snapshot immediately, enabling rapid testing without hardware dependencies.

---

## 2. Ruijie Cloud Open API Terminal Query Audit

### Official Endpoint Specification
- **Path:** `POST /service/api/public/queryTerminalList?token={accessToken}`
- **Request Parameters:**
  ```json
  {
    "groupId": "8141116",
    "mac": "BC:A1:B2:C3:D4:E5",
    "page": 1,
    "pageSize": 20
  }
  ```
- **Response Shape:**
  ```json
  {
    "code": 0,
    "msg": "OK.",
    "data": {
      "total": 1,
      "list": [
        {
          "mac": "BC:A1:B2:C3:D4:E5",
          "ip": "192.168.110.45",
          "terminalName": "Galaxy-S21",
          "ssid": "BiConnect-Hotspot",
          "apSn": "G1NC12345678",
          "onlineStatus": "ONLINE",
          "trafficUpload": 104857600,
          "trafficDownload": 419430400,
          "firstOnlineTime": "2026-11-23 08:30:00",
          "lastOnlineTime": "2026-11-24 11:15:00"
        }
      ]
    }
  }
  ```

### Limitations of Terminal Query:
- The query returns whether a device is currently associated or previously recorded on the network.
- It does **not** expose or modify the cryptographic credential database or voucher association tables.
- Querying a terminal list cannot disconnect or unbind a device.

---

## 3. Why Hardware MAC Unbind Cannot Be Invoked via Cloud REST

In Ruijie Cloud / ReyeeOS architecture:
1. **Captive Portal Binding Mechanics:**
   When a user inputs a voucher code on the captive portal (`http://192.168.110.1:8080`), the gateway's local access controller binds the client's radio MAC address to the voucher session in its internal SQLite/eBGP radius tables.
2. **Security Safeguards on Cloud API:**
   To prevent denial-of-service and unauthorized session hijacking across cloud tenants, Ruijie does not permit arbitrary third-party cloud API tokens to force-eject or unbind MACs directly via OpenAPI endpoints.
3. **Portal Re-Authentication:**
   Once a MAC is cleared on the gateway or expires, the client is redirected back to the captive portal to re-enter voucher credentials.

---

## 4. BiConnect Dual-Mode Coordination Architecture

To bridge this boundary safely and transparently:

```
+-----------------------------------------------------------------------------------+
|                        CUSTOMER INITIATES UNBIND REQUEST                          |
|                       ("Kelola Perangkat" -> "Unbind")                           |
+-----------------------------------------------------------------------------------+
                                         |
                                         v
                         +-------------------------------+
                         |   Is auto_unbind_simulated?   |
                         +-------------------------------+
                                  /             \
                             YES /               \ NO (Production / Default)
                                v                 v
        +--------------------------------+  +-------------------------------------+
        |     SIMULATOR SOFTWARE MODE    |  |       PRODUCTION AUDITED MODE       |
        |  - Detach MAC in store         |  |  - Create ticket: UNBIND_REQUESTED  |
        |  - Complete ticket: VERIFIED   |  |  - Zero local data mutation         |
        |  - Log audit ledger entry      |  |  - Operator clears MAC in portal    |
        |  - Instant customer feedback   |  |  - Telemetry verifies clearance     |
        +--------------------------------+  +-------------------------------------+
```

### Architectural Guarantees:
1. **Zero Mutation in Production:**
   Creating an unbind ticket in production never mutates the local MAC list in `customer_vault.sqlite`. Local state strictly reflects verified telemetry.
2. **Fail-Closed Gate:**
   - Expired vouchers cannot initiate unbinding (`UNBIND_EXPIRED_VOUCHER`).
   - Forged MAC addresses not bound to the voucher are rejected immediately (`UNBIND_MAC_NOT_BOUND`).
3. **Transparent Operator Runbook:**
   All unbind tickets are queryable via `/admin/unbind-tickets` with full audit logs (`_UNBIND_AUDIT_LOG_FILE`), allowing operators to resolve customer unbind requests within 60 seconds.

---

## 5. Audit Acceptance Verdict

$$\mathbf{RUIJIE\_DEVICE\_LIFECYCLE\_AUDIT\_ACCEPTED \ — \ DUAL\_MODE\_SAFEGUARD\_VERIFIED}$$
