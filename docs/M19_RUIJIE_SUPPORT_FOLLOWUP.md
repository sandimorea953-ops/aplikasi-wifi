# BICONNECT M19 — RUIJIE TECHNICAL SUPPORT FOLLOW-UP

**Ticket Reference:** `CS261024-0020`  
**Vendor:** Ruijie Networks / Ruijie Reyee Cloud Support  
**Support Engineer:** Kyrie  
**Customer / Project:** BiConnect Hotspot (Satuan Brimob Polda Riau)  
**Date:** 2026-11-22  
**Security Classification:** Redacted / Ready for Operator Transmission  

---

> [!IMPORTANT]
> **OPERATOR INSTRUCTIONS:**  
> This message is formatted for manual transmission. **Do not modify the technical specifications or payload examples.** Copy the text in Section 1 below and submit it directly through the Ruijie Cloud Support portal under Ticket `CS261024-0020`.

---

## 1. Formal Follow-up Submission Text (Copy & Paste)

**Subject:** Follow-up on Ticket CS261024-0020: Ruijie Cloud Open API OAuth Token Code 5 & Tenant Mapping Verification

Dear Kyrie and Ruijie Cloud Technical Support Team,

Thank you for your previous clarifications regarding the Open API specification (Ruijie Cloud API Reference Manual V2.0.3), specifically confirming that:
1. `POST /service/api/oauth20/client/access_token` with `Content-Type: application/json` is the correct endpoint.
2. No `?token=` query parameter is required for the initial token exchange.
3. Open API credentials applied for by Account A can only access cloud devices belonging to Account A.

We have conducted exhaustive diagnostic tests following your guidance. However, we continue to receive **Error Code 5** on the initial access token request. Below are the verified details of our environment and request.

---

### A. Network & Device Environment
- **Project Name:** BiConnect
- **Network Group ID:** `8141116`
- **Gateway Model:** Ruijie Reyee `EG310GH-P-E`
- **Firmware Version:** ReyeeOS `2.430.1.2128`
- **Ruijie Cloud Region:** Asia (`cloud-as.ruijienetworks.com`)
- **Account Context:** Satuan Brimob Polda Riau / BiConnect Hotspot

---

### B. Request & Response Evidence
Our client sends the exact documented HTTP POST request:

**HTTP Request:**
```http
POST /service/api/oauth20/client/access_token HTTP/1.1
Host: cloud-as.ruijienetworks.com
Content-Type: application/json
Accept: application/json

{
  "appid": "<OUR_REGISTERED_APP_ID>",
  "secret": "<OUR_REGISTERED_APP_SECRET>"
}
```

**HTTP Response:**
```http
HTTP/1.1 200 OK
Content-Type: application/json;charset=UTF-8

{
  "code": 5,
  "msg": "You do not have permission to perform this operation."
}
```

We have verified that:
- The HTTP method is `POST` (tested against `cloud-as`, `cloud`, and `cloud-eu`).
- The payload is valid UTF-8 JSON.
- No trailing spaces, newline characters, or encoding defects exist in the credentials.

---

### C. Specific Inquiries for Ruijie Support

To resolve this blocker, could you please check your backend registry and confirm:

1. **Application Status & Scope:** Is our registered App ID active, approved, and granted permissions for Open API access in the Asia region?
2. **Tenant & Network Group Mapping:** Is our App ID associated with the tenant containing Network Group ID `8141116` (`BiConnect`)? If our App ID belongs to Account A while Network Group `8141116` belongs to Account B, how can we link or grant authorization between them?
3. **Voucher Management Permissions:** Once OAuth is resolved, please confirm whether our App ID has permission to invoke:
   - `GET /service/api/intl/usergroup/list/8141116` (User Group query)
   - `GET /service/api/open/auth/voucher/getList/8141116` (Voucher list query)
   - `POST /service/api/open/auth/voucher/create/8141116` (Voucher creation)
   - `GET /service/api/open/v1/dev/user/current-user` (Active user/session query)
4. **Device Unbind / Session Kick API:** Is there an official Open API endpoint supported on ReyeeOS gateways to unbind/kick a customer's MAC address without resetting or expiring the customer's remaining quota and validity period?

We look forward to your guidance so we can complete our integration.

Best regards,  
**BiConnect Engineering & Operations Team**  
Batalyon B Pelopor, Riau

---

## 2. Technical Appendix & Security Notes

- **Zero Credential Exposure:** This document contains zero raw App ID secrets or passwords.
- **Operator Execution Gate:** This letter must be manually submitted by the account owner through the Ruijie Cloud Web Portal. No automated API or script will transmit this message.
