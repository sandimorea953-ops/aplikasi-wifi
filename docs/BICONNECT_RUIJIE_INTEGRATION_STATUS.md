# BICONNECT — RUIJIE CLOUD NETWORK INTEGRATION STATUS

**Document ID**: `BICONNECT-DOC-RUIJIE-01`  
**Date**: 4 November 2026  
**Auditor**: Ruijie Cloud Network Integration Engineer  
**Status**: READ-ONLY VERIFIED & HARDENED  

---

## 1. HARDWARE & CLOUD TOPOLOGY

- **Target Gateway Hardware**: Ruijie Reyee EG310GH-P-E
- **Ruijie Cloud Host**: `cloud-as.ruijienetworks.com`
- **Authorized Network Scope**:
  - Group ID: `8141116`
  - Group Name: `BiConnect`
  - Timezone: `Asia/Jakarta` (WIB, UTC+7)
- **Official Specification Reference**: *Ruijie Cloud API Reference Manual V2.0.3 (27 May 2026)*

---

## 2. CAPABILITY STATUS BREAKDOWN

| Capability | OpenAPI Endpoint | Classification | Operational Mode | Current Status |
|:---|:---|:---:|:---:|:---:|
| **Gateway Discovery** | `GET /service/api/maint/devices` | READ-ONLY | MOCK / READ-ONLY | **VERIFIED** |
| **Connected Clients** | `GET /service/api/open/v1/dev/user/current-user` | READ-ONLY | MOCK / READ-ONLY | **VERIFIED** |
| **Voucher Metadata** | `GET /service/api/open/auth/voucher/getList/{groupId}` | READ-ONLY | MOCK / READ-ONLY | **VERIFIED** |
| **Tenant Identity** | `GET /service/api/org/account/info` | READ-ONLY | MOCK / READ-ONLY | **VERIFIED** |
| **Network Hierarchy**| `GET /service/api/group/single/tree` | READ-ONLY | MOCK / READ-ONLY | **VERIFIED** |
| **User Group List** | `GET /service/api/intl/usergroup/list/{groupId}` | READ-ONLY | MOCK / READ-ONLY | **VERIFIED** |
| **Automated MAC Unbind** | *Not published in OpenAPI Manual* | MUTATION | **UNSUPPORTED BY VENDOR** | **GATED (Operator Ticket Fallback)** |
| **Account Credentials**| `GET /service/api/open/auth/account/getList/{groupId}` | SENSITIVE | **BLOCKED BY POLICY** | **BLOCKED (Plaintext Password Risk)** |
| **Client History Post**| `POST /logbizagent/logbiz/api/sta/sta_users` | MUTATION | **BLOCKED BY POLICY** | **BLOCKED (Read-Only Channel)** |

---

## 3. PROVISIONING PROFILES AUDIT

| Package Code | Package Description | Ruijie User Group ID | Profile Status |
|:---|:---|:---:|:---:|
| `8JAM_2GB` | 2 GB / 8 Jam / Rp6.000 / 1 HP | `430324` | **PRODUCTION VERIFIED** |
| `1HARI_5GB` | 5 GB / 1 Hari / Rp11.000 / 1 HP | `436676` | **PRODUCTION VERIFIED** |
| `3HARI_12GB` | 12 GB / 3 Hari / Rp22.000 / 1 HP | `484370` | **PRODUCTION VERIFIED** |
| `7HARI_25GB` | 25 GB / 7 Hari / Rp40.000 / 1 HP | `430317` | **PRODUCTION VERIFIED** |
| `14HARI_50GB` | 50 GB / 14 Hari / Rp65.000 / 1 HP | `430316` | **PRODUCTION VERIFIED** |
| `30HARI_80GB` | 80 GB / 30 Hari / Rp100.000 / 1 HP | `430305` | **PRODUCTION VERIFIED** |
| `30HARI_140GB_2HP` | 140 GB / 30 Hari / Rp150.000 / 2 HP | *None* | **MOCK_ONLY (Awaiting Network Admin Creation)** |
| `30HARI_190GB_3HP` | 190 GB / 30 Hari / Rp200.000 / 3 HP | *None* | **MOCK_ONLY (Awaiting Network Admin Creation)** |

---

## 4. MAC UNBIND SAFETY POLICY & OPERATOR RESOLUTION

Because Ruijie Cloud OpenAPI does not expose an unbind endpoint in manual V2.0.3, the system enforces:
```ini
BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false
```
1. Customer requests create a durable ticket with status `UNBIND_REQUESTED`.
2. The bound MAC is **never** removed locally upon request.
3. The network operator performs the unbind manually in the Ruijie Cloud web dashboard.
4. The operator runs `operator_verify_and_complete_unbind(request_id, operator_id, ruijie_telemetry_macs)`.
5. Only once Ruijie telemetry confirms the MAC is detached does the ticket transition to `COMPLETED_VERIFIED` and the local MAC binding detach.
