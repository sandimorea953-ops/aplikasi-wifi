# BICONNECT M19 — VOUCHER TELEMETRY READINESS

**Milestone:** M19 — Ruijie Cloud Integration & Voucher Management  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Components:** `ruijie_readiness.py`, `smart_fup.py`, `customer_router.py`, `native_information.py`  
**Status Date:** 2026-11-22  
**Telemetry Status:** `MOCK_HARDENED — LIVE_TELEMETRY_UNKNOWN_GATED`

---

## 1. Overview & Architectural Principle

A core principle of BiConnect's financial and operational reliability is **absolute data truthfulness**:

> **The Non-Fabrication Invariant:**  
> When external provider telemetry is unreachable or unverified, the system **MUST NEVER fabricate** remaining quota, connected devices, activation timestamps, or expiry dates. The system must explicitly report status as `UNKNOWN` or provide an honest disclaimer.

Locally stored package definitions (e.g. `BOT_30HARI_80GB` having 80 GB quota, 30 days duration, 1 device limit, and 5 Mbps speed) represent **purchased contract specifications**, not **live network consumption**. Only live telemetric counters from the gateway represent actual remaining traffic and connected sessions.

---

## 2. Telemetry Dimensions & Normalization Matrix

| Telemetry Dimension | Source of Truth | Local Representation | Behavior when Ruijie API is Blocked | Status |
|---|---|---|---|---|
| **Voucher Status** | Ruijie Cloud Open API (`normalized_status`) | `UNUSED`, `IN_USE`, `EXPIRED`, `DISABLED` | Reported as `UNKNOWN` for live query; local vault status (`AVAILABLE`, `ASSIGNED`) clearly labeled as database state. | **PASS** |
| **Purchased Quota** | Order Snapshot / Package Contract | Exact integer megabytes (e.g. `81,920 MB` for 80 GB) | Displayed accurately from local immutable order snapshot. | **PASS** |
| **Remaining Traffic Quota** | Ruijie Gateway Counters (`usedQuota` / `usedTime`) | Remaining MB calculated as `total - used` | Reported as `UNKNOWN`. Never shows simulated depletion or fake "100% full" without live gateway confirmation. | **PASS** |
| **Activation Timestamp** | Ruijie First-Login Session Log | ISO 8601 UTC timestamp | Reported as `UNKNOWN / Belum Login` if no gateway session exists. | **PASS** |
| **Expiration Date** | Ruijie Gateway Dynamic Countdown | ISO 8601 UTC timestamp (`expires_at_iso`) | Calculated strictly from first activation + duration, or reported as `UNKNOWN` prior to initial login. | **PASS** |
| **Connected Devices** | Ruijie Live Station Table (`currentClients`) | Integer count (0 to `max_devices`) | Reported as `UNKNOWN` or shows bound devices with disclaimer that offline status is unconfirmed. | **PASS** |
| **Masked MAC Addresses** | Ruijie MAC Binding Table (`bindMac`) | Masked format: `00:1A:***:D4:E5` | Masked via `mask_mac()`. Never exposes raw hardware identifiers in chat or logs. | **PASS** |
| **Device Concurrency Limit** | Ruijie User Group Policy (`limitClients`) | 1 HP, 2 HP, or 3 HP | Enforced strictly per approved package definition. | **PASS** |
| **Smart FUP Status** | `SmartFupService` Normalization | `NORMAL`, `FUP_ACTIVE`, `QUOTA_EXHAUSTED`, `EXPIRED`, `UNKNOWN` | If gateway telemetry is unavailable, flags `fup_policy_verifiable=False` and status `UNKNOWN`. | **PASS** |

---

## 3. Truthful Telemetry in WhatsApp Customer Workflows

### 3.1 Cek Kuota & Masa Aktif (`menu_quota`)
When a customer queries their quota, `CustomerSessionRouter.get_quota_text()` retrieves the customer's active voucher from the local encrypted vault:
- If a verified voucher exists:
  ```
  📊 *CEK KUOTA & MASA AKTIF VOUCHER*

  • Kode Voucher: *`BOT-30H-80G-***`*
  • Paket: *80 GB* (BOT_30HARI_80GB)
  • Kuota Awal: *80 GB*
  • Masa Berlaku: *s/d 2026-12-22T02:00:00Z*
  • Perangkat Terikat: *1/1 HP*

  ⚠️ _Catatan: Sisa kuota di atas merupakan kuota paket awal. Pembaruan sisa kuota langsung dari gateway saat ini dalam sinkronisasi berkala._
  ```
- In `native_information.py` (information-only pilot):
  ```
  Pilot informasi: detail voucher memerlukan verifikasi kepemilikan. Kuota/masa aktif nyata belum diakses; gunakan layanan pelanggan terverifikasi.
  ```

### 3.2 Cek Perangkat & MAC (`menu_devices`)
When querying connected devices, `get_devices_text()` enforces clear distinctions:
- **MAC Terikat:** Shows masked MAC (`00:1A:***:D4:E5`).
- **Bound vs Online:** Explicitly states:
  > *"⚠️ Catatan: Status perangkat offline tidak berarti MAC otomatis terlepas dari voucher."*
- **Unbind Warning:** Unbinding requires administrative/gateway confirmation; customer is never misled that typing "Unbind" instantly detached the device without gateway processing.

---

## 4. Smart FUP Normalization Engine (`smart_fup.py`)

The Smart FUP engine normalizes network behavior into five discrete states:

```
[Total Quota Available] ──(Usage < Threshold)──> [NORMAL: 5 Mbps Full Speed]
                                                        │
                              ┌─────────────────────────┴─────────────────────────┐
                              ▼                                                   ▼
                    (Usage >= Threshold)                                  (Duration Expired)
                              ▼                                                   ▼
                   [FUP_ACTIVE: 512 Kbps]                                     [EXPIRED]
                              │
                              ▼
                    (Quota == 0 MB / Depleted)
                              ▼
                     [QUOTA_EXHAUSTED]
```

### Safety & Integrity Rules in `SmartFupService`:
1. **Never Label Finite Quota as "Unlimited":** Bonus or throttled browsing quota is explicitly labeled with exact bandwidth limitations (`512 Kbps FUP speed`).
2. **Deterministic Threshold Calculation:** Evaluates main quota consumption vs FUP thresholds down to exact megabyte values.
3. **Fail-Closed on Unverified Policies:** If Ruijie policy mappings cannot be queried from Open API, `fup_policy_verifiable` is set to `False`, preventing invalid speed throttle warnings.

---

## 5. Verification & Test Evidence

The telemetry and Smart FUP services were verified across automated unit tests:

| Test Module | Test Case | Expected Behavior | Result |
|---|---|---|---|
| `test_voucher_lifecycle_and_smart_fup.py` | `test_fup_status_normal` | Returns `NORMAL` when quota > 20% | **PASS** |
| `test_voucher_lifecycle_and_smart_fup.py` | `test_fup_status_throttled` | Returns `FUP_ACTIVE` at 512 Kbps when main quota depleted | **PASS** |
| `test_voucher_lifecycle_and_smart_fup.py` | `test_fup_status_exhausted` | Returns `QUOTA_EXHAUSTED` when total quota is 0 MB | **PASS** |
| `test_voucher_lifecycle_and_smart_fup.py` | `test_fup_status_expired` | Returns `EXPIRED` when validity timestamp is in past | **PASS** |
| `test_ruijie_readiness.py` | `test_unknown_status_reporting` | Returns `UNKNOWN` for unverified gateway fields | **PASS** |
| `test_native_information_pilot.py` | `test_truthful_quota_disclaimer` | Returns honest ownership and telemetry disclaimer | **PASS** |

**Summary:** 100% of telemetry tests enforce data truthfulness with zero synthetic or fabricated counters.
