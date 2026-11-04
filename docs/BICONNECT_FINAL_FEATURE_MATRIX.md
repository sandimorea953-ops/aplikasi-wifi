# BICONNECT — FINAL FUNCTIONAL FEATURE MATRIX

**Version:** 1.0.0-PROD-MATRIX  
**Date:** 2026-11-04  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Baseline Git Commit:** [`3a00408`](file:///c:/Users/CYBORG/BiConnect)  

---

## 1. CUSTOMER WHATSAPP CONVERSATIONAL FLOWS (MENUS 1 TO 8)

| Menu # | Menu Name | Interactive ID | User Intent / Action | Outbound Message Wire Type | Result / FSM State | Status |
|---|---|---|---|---|---|---|
| **1** | **Beli Voucher WiFi** | `menu_buy` | Open package catalog | Interactive List (8 packages) | `CATALOG` state | **VERIFIED** |
| - | *Package Selection* | `pkg_*` | Select specific package | Interactive Reply Buttons | `PACKAGE_DETAIL` state | **VERIFIED** |
| - | *Purchase Initiation* | `btn_buy_now` | Proceed to checkout | Interactive Confirmation | `PURCHASE` state | **VERIFIED** |
| - | *Order Confirmation* | `btn_confirm_buy` | Create order & payment | Payment Link / Simulator | `WAITING_PAYMENT` state | **VERIFIED** |
| **2** | **Cek Kuota & Masa Aktif** | `menu_quota` | View remaining quota | Visual Progress Bar & Buttons | `QUOTA` state | **VERIFIED** |
| **3** | **Kelola Perangkat** | `menu_devices` | Manage bound devices | Masked MACs & Action Buttons | `DEVICES` state | **VERIFIED** |
| - | *Unbind Flow* | `dev_unbind` | Start device replacement | Prompt for voucher code | `UNBIND` state | **VERIFIED** |
| - | *Voucher Submission* | Text Input | Provide bearer voucher | Masked device selection | `UNBIND_CONFIRM` state | **VERIFIED** |
| - | *Unbind Confirmation* | `btn_confirm_unbind` | Confirm detachment | Operator Ticket Ref (`UNB-*`)| `UNBIND_CONFIRMED_REPLY`| **VERIFIED** |
| **4** | **Riwayat Pembelian** | `menu_history` | Review purchase history | Formatted Order List | `HISTORY` state | **VERIFIED** |
| **5** | **Beli Lagi / Perpanjang** | `menu_repurchase` | Repurchase last package | Repurchase Prompt & Buttons | `REPURCHASE` state | **VERIFIED** |
| - | *Repurchase Action* | `btn_repurchase_same`| Re-order same package | Checkout & New Voucher | `PURCHASE` state | **VERIFIED** |
| **6** | **Bantuan Admin** | `menu_support` | Contact CS / Escalation | CS Info & Direct Contact | `SUPPORT` state | **VERIFIED** |
| **7** | **Status Jaringan** | `menu_network` | Check network health | Gateway Telemetry & Latency | `SUPPORT` state | **VERIFIED** |
| **8** | **FAQ & Panduan** | `menu_faq` | Captive portal guidance | Troubleshooting Accordion | `SUPPORT` state | **VERIFIED** |

---

## 2. UNIVERSAL KEYWORDS & CONVERSATIONAL GUARDS

| Keyword / Input | Context | System Response | Next State | Status |
|---|---|---|---|---|
| `halo`, `hi`, `hai`, `p`, `ping`, `tes` | Any State | Welcoming greeting + Main Menu List | `MENU` | **VERIFIED** |
| `menu`, `mulai`, `start` | Any State | Restores Main Menu List | `MENU` | **VERIFIED** |
| `kembali`, `back` | In Submenu | Navigates back one step | Previous State | **VERIFIED** |
| `batal`, `cancel` | In Order / Unbind | Cancels current action politely | `MENU` or `CATALOG` | **VERIFIED** |
| `stop`, `berhenti`, `stop notif` | Any State | Sets opt-out in `notification_preferences` | `STOPPED` | **VERIFIED** |
| `aktifkan notif`, `optin` | Any State | Restores opt-in in `notification_preferences`| `MENU` | **VERIFIED** |
| Numeric inputs (`1` through `8`) | In Menu / Catalog | Selects corresponding menu or package | Target State | **VERIFIED** |
| Unexpected / Unrecognized text | Any State | Helpful contextual guidance hint | Maintained | **VERIFIED** |
| Inactivity (> 15 minutes) | In Unbind | Session expiration notice + safe reset | `MENU` | **VERIFIED** |

---

## 3. ADMINISTRATIVE OPERATIONAL ENDPOINTS

| Endpoint | HTTP Method | Security / Auth | Purpose | Status |
|---|---|---|---|---|
| `/admin/me` | GET | Basic Auth | Admin role & permissions check | **VERIFIED** |
| `/admin/settings` | GET | Basic Auth | Subsystem configuration inspect | **VERIFIED** |
| `/admin/overview` | GET | Basic Auth | Orders, vouchers & ledger stats | **VERIFIED** |
| `/admin/unbind-tickets` | GET | Basic Auth | Query pending/resolved unbind requests | **VERIFIED** |
| `/admin/unbind-tickets/{id}` | GET | Basic Auth | Inspect unbind request audit detail | **VERIFIED** |
| `/admin/unbind-tickets/{id}/start` | POST | Basic Auth | Mark ticket `UNBIND_PROCESSING` | **VERIFIED** |
| `/admin/unbind-tickets/{id}/verify-and-complete` | POST | Basic Auth | Verify via telemetry / manual review | **VERIFIED** |
| `/admin/unbind-tickets/{id}/reject` | POST | Basic Auth | Reject fraudulent unbind attempt | **VERIFIED** |
| `/admin/customer-vault-summary` | GET | Basic Auth | Inspect SQLite vault & scheduler metrics | **VERIFIED** |
| `/admin/ruijie-readiness` | GET | Basic Auth | Audit Ruijie API read-only capabilities | **VERIFIED** |

