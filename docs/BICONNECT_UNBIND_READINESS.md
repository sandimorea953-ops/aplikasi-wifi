# BICONNECT — DEVICE UNBIND OPERATIONAL SPECIFICATION & READINESS

**Version:** 1.0.0-PROD-UNBIND  
**Date:** 2026-11-04  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Security Lead:** Principal Software Architect & Application Security Engineer  
**Baseline Git Commit:** [`3a00408`](file:///c:/Users/CYBORG/BiConnect)  

---

## 1. BEARER TOKEN AUTHENTICATION PARADIGM

To provide a frictionless customer experience, BiConnect implements a **bearer-credential unbind model**:
* **Input Required:** Valid voucher code (e.g. `VC-80GB-ABCD`).
* **Zero Customer Friction:**
  - No customer registration required.
  - No WhatsApp phone number binding check.
  - No SMS/OTP codes or secondary PINs.
* **Security Rationale:** In a captive hotspot network, possession of the voucher code constitutes proof of authorization to manage that voucher's device bindings.

---

## 2. DEFENSE-IN-DEPTH CONTROLS

To protect against voucher code enumeration, brute-force attacks, and race conditions, five layers of defense are enforced:

1. **Durable Sliding-Window Rate Limiter:**
   - Maximum 5 failed voucher attempts per phone number per 15-minute window (900 seconds).
   - Persisted across Uvicorn worker restarts in the `voucher_attempt_logs` database table.
2. **Multi-Worker Optimistic Concurrency Lock:**
   - Table `voucher_concurrency_locks` enforces database-level locks with a 30-second TTL.
   - Prevents race conditions from multiple simultaneous unbind requests on the same voucher.
3. **Session Inactivity Expiration:**
   - Active unbind sessions expire automatically after 15 minutes of inactivity.
4. **Action Token Verification:**
   - Generates a short 6-character cryptographically random action token (`Token Tindakan`) to bind the confirmation step.
5. **Masked MAC Display:**
   - Device MAC addresses are always rendered in masked format (e.g. `AA:BB:***:22:33`), preventing shoulder-surfing and shoulder reconnaissance.

---

## 3. UNBIND TICKET LIFECYCLE & VERIFICATION STATE MACHINE

```mermaid
stateDiagram-v2
    [*] --> UNBIND_REQUESTED: Customer Submits Voucher & Confirms Unbind
    UNBIND_REQUESTED --> UNBIND_PROCESSING: Operator Acknowledges Ticket via Admin Portal
    UNBIND_PROCESSING --> PENDING_VERIFICATION: Telemetry check shows target MAC still active
    PENDING_VERIFICATION --> UNBIND_PROCESSING: Operator re-checks Ruijie Cloud Console
    UNBIND_PROCESSING --> MANUAL_REVIEWED: Operator verifies detachment on Web Dashboard
    UNBIND_PROCESSING --> COMPLETED_VERIFIED: Valid Ruijie telemetry confirms MAC absence
    UNBIND_PROCESSING --> REJECTED: Operator rejects request (Fraud / Mismatch)
    UNBIND_REQUESTED --> REJECTED: Fraud or Invalid Request
```

### Invariant: Zero Premature Local MAC Mutation
* During `UNBIND_REQUESTED`, `PENDING_OPERATOR`, `UNBIND_PROCESSING`, and `PENDING_VERIFICATION`:
  - **Local MAC records are NEVER removed, cleared, or mutated.**
  - Local database strictly mirrors Ruijie authoritative telemetry.
* Local MAC bindings are only decoupled when the ticket achieves verified status (`MANUAL_REVIEWED` or `COMPLETED_VERIFIED`).

