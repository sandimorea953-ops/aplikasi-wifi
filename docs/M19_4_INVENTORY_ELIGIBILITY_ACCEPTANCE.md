# BICONNECT M19.4 — INVENTORY ELIGIBILITY POLICY ACCEPTANCE

**Status:** ACCEPTED & TESTED  
**Milestone:** M19.4  
**Date:** 2026-11-22  
**Implementation:** `VoucherEligibilityPolicy` (`backend/app/domain/voucher_inventory.py`)  
**Test Suite:** `backend/tests/test_voucher_eligibility_and_quarantine.py` (6 PASS, 0 FAIL)  

---

## 1. Executive Summary: The "Fail-Closed" Core Principle

A fundamental finding of Milestone M19.4 is that:
$$\mathbf{Locally\ AVAILABLE\ \neq\ Safe\ to\ Sell}$$

Even if a voucher record has `status = 'AVAILABLE'` in SQLite, it may have been activated out-of-band via physical hardware testing, administrative portal distribution, or provider state changes.

To eliminate the risk of selling degraded or partially consumed vouchers to customers, BiConnect implements a **fail-closed inventory eligibility policy** (`VoucherEligibilityPolicy`). Every voucher must pass multi-layered eligibility evaluation before allocation or reservation.

---

## 2. Multi-Layered Eligibility Evaluation Pipeline

```mermaid
flowchart TD
    A["Voucher Candidate<br/>(status: AVAILABLE)"] --> B{"1. Local DB Status<br/>Check"}
    B -- "Status != AVAILABLE<br/>or QUARANTINED" --> X["REJECTED:<br/>VOUCHER_QUARANTINED / NOT_AVAILABLE"]
    B -- "Status == AVAILABLE" --> C{"2. Assignment Check<br/>assigned_order_id == None?"}
    C -- "Already Assigned" --> Y["REJECTED:<br/>ALREADY_ASSIGNED_TO_ORDER"]
    C -- "Unassigned" --> D{"3. Package Mapping<br/>Canonical BOT Code?"}
    D -- "Invalid Package" --> Z["REJECTED:<br/>UNRECOGNIZED_PACKAGE_CODE"]
    D -- "Valid Package" --> E{"4. Provider Telemetry<br/>Status == 1 (UNUSED)?"}
    E -- "Status == 2 (IN_USE)" --> W["REJECTED:<br/>CLOUD_ALREADY_IN_USE"]
    E -- "Status == 3 (EXPIRED)" --> V["REJECTED:<br/>CLOUD_ALREADY_EXPIRED"]
    E -- "Status == 1" --> F{"5. Usage Counters<br/>usedQuota == 0 & usedTime == 0?"}
    F -- "usedQuota > 0<br/>or usedTime > 0" --> U["REJECTED:<br/>CLOUD_QUOTA_CONSUMED"]
    F -- "0 Consumed" --> G["APPROVED:<br/>ELIGIBLE FOR SALE"]
```

---

## 3. Evaluation Checkpoint Specifications

| Checkpoint | Validation Target | Rejection Condition | Failure Reason Code |
| :--- | :--- | :--- | :--- |
| **1. Quarantine Check** | `item.status` | `item.status == 'QUARANTINED'` | `VOUCHER_QUARANTINED` |
| **2. Status Invariant** | `item.status` | `item.status != 'AVAILABLE'` | `STATUS_NOT_AVAILABLE_{STATUS}` |
| **3. Customer Isolation** | `item.assigned_order_id`, `item.assigned_phone` | Non-null values or match in active order set | `ALREADY_ASSIGNED_TO_ORDER` |
| **4. Package Fidelity** | `item.package_code` | Not found in `ALL_PACKAGES` | `UNRECOGNIZED_PACKAGE_CODE` |
| **5. Provider State** | Ruijie Cloud `status` | Provider reports `"2"` (`IN_USE`) or `"3"` (`EXPIRED`) | `CLOUD_ALREADY_IN_USE` / `CLOUD_ALREADY_EXPIRED` |
| **6. Provider Counters** | Ruijie Cloud `usedQuota`, `usedTime` | `usedQuota > 0.0 MB` or `usedTime > 0 min` | `CLOUD_QUOTA_CONSUMED` / `CLOUD_TIME_CONSUMED` |

---

## 4. Verification Evidence & Test Results

The policy is tested in `backend/tests/test_voucher_eligibility_and_quarantine.py`:
- `test_01_eligibility_policy_rejects_quarantined_voucher`: Verifies quarantined vouchers are immediately blocked.
- `test_02_eligibility_policy_rejects_cloud_in_use_voucher`: Verifies in-use cloud status rejects voucher with `CLOUD_ALREADY_IN_USE`.
- `test_03_eligibility_policy_rejects_consumed_quota_even_if_status_unused`: Verifies non-zero usage counters reject voucher even if status claims unused.
- `test_04_eligibility_policy_permits_clean_voucher`: Verifies authentic, untouched vouchers pass eligibility.
- `test_05_quarantine_inventory_voucher_transitions_state_with_audit`: Verifies atomic state transition and audit logging.

All tests passed with 100% success.
