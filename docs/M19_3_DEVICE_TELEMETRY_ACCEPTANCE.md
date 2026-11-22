# BICONNECT M19.3 — DEVICE TELEMETRY & MAC CORRELATION AUDIT

**Status:** AUDITED & VERIFIED (TRUTHFUL UNKNOWN)  
**Milestone:** M19.3  
**Date:** 2026-11-22  
**Specification:** Ruijie Cloud API Reference Manual V2.0.3 Section 3.0 & Section 2.3.3  

---

## 1. Executive Summary

Milestone M19.3 Phase 5 conducted a rigorous technical audit of Ruijie Cloud Open API capabilities regarding device presence, MAC address correlation, and client management.

The technical objective was to determine whether BiConnect can correlate a specific customer voucher to connected physical hardware MAC addresses using official Ruijie Cloud endpoints.

### Core Finding
**Ruijie Cloud Open API V2.0.3 provides NO foreign key, linkage, or cross-reference between voucher records and connected client MAC addresses.**

As a result, BiConnect adheres to strict engineering truthfulness:
1. Provider device correlation is reported as **`UNKNOWN`**.
2. Voucher device bindings are authoritatively tracked and enforced within BiConnect's durable vault (`customer_vault.sqlite`).
3. **ZERO unbind or kick commands are dispatched to Ruijie Cloud**, preventing accidental customer disconnections.

---

## 2. API Contract Analysis: Disconnected Domains

### 2.1 Voucher Domain (Section 2.3.3: `GET /voucher/getList/{groupId}`)

The voucher list endpoint returns information about vouchers, including:
```json
{
  "voucherCode": "88851401",
  "status": "2",
  "limitClients": 1,
  "currentClients": 1,
  "quota": 5120.0,
  "usedQuota": 2176.0,
  "timePeriod": 1440,
  "usedTime": 1400
}
```
**Observation:**  
While `currentClients` reports the scalar count of currently authenticated devices (e.g., `1`), the response **does not include** MAC addresses, IP addresses, client identifiers, or session tokens.

### 2.2 Device Domain (Section 3.0: `GET /service/api/open/v1/dev/user/current-user`)

The active clients endpoint returns a list of connected devices on the gateway:
```json
{
  "code": 0,
  "data": [
    {
      "mac": "88:29:9C:XX:XX:XX",
      "ip": "192.168.110.145",
      "userName": "anonymous",
      "authType": "portal",
      "onlineTime": 3600,
      "upRate": 128,
      "downRate": 2048
    }
  ]
}
```
**Observation:**  
The client data structure contains hardware and network layer fields (`mac`, `ip`, `downRate`), but **contains zero references to `voucherCode`, `voucherId`, or profile ID**. The `userName` field in voucher portal authentication does not reliably hold the voucher code.

### 2.3 Architectural Conclusion
Without an official foreign key linking `voucherCode` to `mac`, attempting to correlate active devices based on timestamps or traffic heuristics would produce false positives, leading to critical customer service errors.

---

## 3. Operational Policy & Guarantees

1. **Truthful Telemetry Contract:**  
   The `VoucherTelemetryData` model explicitly states:
   ```json
   "device_correlation": "UNKNOWN (Voucher-to-MAC association unavailable in Open API V2.0.3)"
   ```
2. **Local Vault Authority:**  
   Device binding enforcement (`max_devices`, MAC binding lists, unbind cooldown periods) is managed strictly within BiConnect's `customer_vault.sqlite` database and `CustomerDataStore`.
3. **No Network Kick / Unbind Dispatched:**  
   Ruijie Cloud V2.0.3 documents no safe unbind endpoint that preserves voucher balance and expiration. BiConnect guarantees zero execution of unbind or client disconnection calls against the live gateway.
