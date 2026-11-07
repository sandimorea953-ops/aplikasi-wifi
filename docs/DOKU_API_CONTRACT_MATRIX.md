# BICONNECT — DOKU API CONTRACT MATRIX

**Document Version:** 1.0.0-PROD  
**Status:** Approved & Implemented  
**Date:** 2026-11-07  
**Gateway Environment:** DOKU Sandbox (`https://api-sandbox.doku.com`)  
**Target Systems:** WhatsApp API.CO.ID (Port 8792), BiConnect Core Payment Engine, Ruijie Cloud Hotspot  

---

## 1. EXECUTIVE SUMMARY & SCOPE

This document provides the authoritative API contract matrix for BiConnect's integration with the **DOKU Payment Gateway**. BiConnect supports two primary payment protocols:
1. **DOKU Checkout / QRIS (Non-SNAP Core):** Direct URL-based checkout and dynamic QRIS invoice generation signed with HMAC-SHA256.
2. **Bank Indonesia SNAP (Standard Open API Pembayaran):** National open banking standard for B2B OAuth token management and Virtual Account (VA) operations (specifically Bank BRI and Bank BJB) signed with SHA256withRSA and HMAC-SHA512.

---

## 2. ENVIRONMENT BASE URLS

| Environment | Base URL | Usage / Security Constraint |
| :--- | :--- | :--- |
| **Sandbox** | `https://api-sandbox.doku.com` | UAT, operator training, mock testing, active simulator |
| **Production (Live)** | `https://api.doku.com` | Production traffic; requires merchant onboarding & live keys |

---

## 3. FULL API ENDPOINT MATRIX

| # | Flow / Channel | Method | Endpoint Path | Auth / Signature Standard | Direction | Status in BiConnect |
| :- | :--- | :---: | :--- | :--- | :---: | :---: |
| 1 | **Checkout / QRIS Payment** | `POST` | `/checkout/v1/payment` | HMAC-SHA256 (`Client-Id`, `Request-Id`, `Request-Timestamp`, `Signature`) | Outbound | **ACTIVE** |
| 2 | **SNAP B2B OAuth Token** | `POST` | `/authorization/v1/access-token/b2b` | SHA256withRSA Asymmetric (`X-SIGNATURE`, `X-TIMESTAMP`, `X-CLIENT-KEY`) | Outbound | **ACTIVE** |
| 3 | **SNAP BRI VA Create** | `POST` | `/transfer-va/v1/virtual-account-create` | SNAP HMAC-SHA512 (`Authorization: Bearer`, `X-PARTNER-ID`, `X-SIGNATURE`) | Outbound | **ACTIVE** |
| 4 | **SNAP BJB VA Create** | `POST` | `/transfer-va/v1/virtual-account-create` | SNAP HMAC-SHA512 (`Authorization: Bearer`, `X-PARTNER-ID`, `X-SIGNATURE`) | Outbound | **ACTIVE** |
| 5 | **Checkout Webhook Callback** | `POST` | `/api/v1/payments/doku/notify`<br>`/checkout/notifications` | Non-SNAP HMAC-SHA256 verification | Inbound | **ACTIVE** |
| 6 | **SNAP VA Webhook Callback** | `POST` | `/api/v1/payments/doku/snap-va/notify`<br>`/doku/va/notifications` | SNAP HMAC-SHA512 symmetric verification | Inbound | **ACTIVE** |
| 7 | **PayChat WhatsApp Checkout** | `POST` | `/paychat/v1/orders` | DOKU PayChat Bearer Token | Outbound | **DISABLED BY DEFAULT** (`DOKU_PAYCHAT_ENABLED=false`) |

---

## 4. CONTRACT DETAILS BY PROTOCOL

### 4.1. Non-SNAP Checkout / QRIS Contract

#### Outbound Request: Payment URL / Invoice Generation
- **Target URL:** `https://api-sandbox.doku.com/checkout/v1/payment`
- **Headers:**
  ```http
  Client-Id: {DOKU_CHECKOUT_CLIENT_ID}
  Request-Id: REQ-{UUID}
  Request-Timestamp: {ISO8601_UTC_Z}
  Signature: HMACSHA256={computed_signature}
  Content-Type: application/json
  ```
- **Signature Calculation:**
  ```text
  Digest = Base64(SHA256(RawBody))
  StringToSign = "Client-Id:" + Client-Id + "\n" +
                 "Request-Id:" + Request-Id + "\n" +
                 "Request-Timestamp:" + Request-Timestamp + "\n" +
                 "Request-Target:" + Path + "\n" +
                 "Digest:" + Digest
  Signature = "HMACSHA256=" + Base64(HMAC-SHA256(SecretKey, StringToSign))
  ```
- **Request Body (JSON):**
  ```json
  {
    "order": {
      "amount": 22000,
      "invoice_number": "INV-ORD-20261107-12GB",
      "currency": "IDR",
      "callback_url": "https://hotspot.biconnect.id/portal",
      "auto_redirect": true
    },
    "payment": {
      "payment_due_date": 60,
      "payment_method_types": ["QRIS", "VIRTUAL_ACCOUNT_BRI", "VIRTUAL_ACCOUNT_BJB"]
    },
    "customer": {
      "id": "6281299991111",
      "name": "BiConnect Hotspot User",
      "phone": "6281299991111"
    }
  }
  ```

---

### 4.2. Bank Indonesia SNAP B2B Token Contract

#### Outbound Request: B2B Access Token
- **Target URL:** `https://api-sandbox.doku.com/authorization/v1/access-token/b2b`
- **Method:** `POST`
- **Headers:**
  ```http
  X-CLIENT-KEY: {DOKU_SNAP_CLIENT_ID}
  X-TIMESTAMP: 2026-11-07T12:00:00+07:00
  X-SIGNATURE: {Base64(RSA2048_SHA256(StringToSign))}
  Content-Type: application/json
  ```
- **Asymmetric String to Sign:**
  ```text
  StringToSign = {X-CLIENT-KEY} + "|" + {X-TIMESTAMP}
  ```
- **Request Body (JSON):**
  ```json
  {
    "grantType": "client_credentials",
    "additionalInfo": {}
  }
  ```
- **Response Contract (JSON):**
  ```json
  {
    "responseCode": "2007300",
    "responseMessage": "Successful",
    "accessToken": "eyJhbGciOi...",
    "tokenType": "Bearer",
    "expiresIn": "900",
    "additionalInfo": {}
  }
  ```

---

### 4.3. Bank Indonesia SNAP Virtual Account (BRI & BJB) Contract

#### Channel Specifications
- **Bank BRI (BRIVA):**
  - Minimum nominal: **Rp10.000**
  - Partner Service ID prefix: `999`
  - VA Length: 13 digits (`999` + 10-digit customer mobile suffix)
  - Payment Instructions: BRImo, ATM BRI, Agen BRILink
- **Bank BJB (bjb VA):**
  - Minimum nominal: **Rp10.000**
  - Partner Service ID prefix: `888`
  - VA Length: 13 digits (`888` + 10-digit customer mobile suffix)
  - Payment Instructions: bjb DIGI, ATM BJB, Virtual Account Other Banks

#### SNAP Symmetric Signature Calculation
```text
MinifiedBody = json_compact(body)
Digest = Hex(SHA256(MinifiedBody)).lower()
StringToSign = HTTP_METHOD + ":" + PATH + ":" + ACCESS_TOKEN + ":" + Digest + ":" + X-TIMESTAMP
X-SIGNATURE = Base64(HMAC-SHA512(DOKU_SNAP_CLIENT_SECRET, StringToSign))
```

#### Outbound Request Body: Virtual Account Creation
```json
{
  "partnerServiceId": "999",
  "customerNo": "81299991111",
  "virtualAccountNo": "99981299991111",
  "virtualAccountName": "BiConnect Hotspot",
  "trxId": "ORD-20261107-12GB",
  "totalAmount": {
    "value": "22000.00",
    "currency": "IDR"
  },
  "billingType": "c",
  "expiredDate": "2026-11-08T12:00:00+07:00",
  "additionalInfo": {
    "channel": "VIRTUAL_ACCOUNT_BRI"
  }
}
```

---

### 4.4. Inbound Webhook Contracts

#### A. Checkout / QRIS Notification Webhook
- **Path:** `POST /api/v1/payments/doku/notify` (or `/checkout/notifications`)
- **Headers Sent by DOKU:**
  - `Client-Id`: DOKU Merchant ID
  - `Request-Id`: Unique notification UUID
  - `Request-Timestamp`: ISO8601 UTC timestamp
  - `Signature`: `HMACSHA256={computed_hash}`
- **Payload Schema:**
  ```json
  {
    "order": {
      "invoice_number": "INV-ORD-20261107-12GB",
      "amount": 22000
    },
    "transaction": {
      "status": "SUCCESS",
      "date": "2026-11-07T12:05:00Z"
    }
  }
  ```
- **BiConnect Success Response:**
  ```json
  {
    "status": "SUCCESS",
    "order_id": "ORD-20261107-12GB",
    "message": "Payment verified and voucher fulfilled"
  }
  ```

#### B. SNAP Virtual Account Notification Webhook
- **Path:** `POST /api/v1/payments/doku/snap-va/notify` (or `/doku/va/notifications`)
- **Headers Sent by DOKU:**
  - `X-PARTNER-ID`: SNAP Partner ID
  - `X-TIMESTAMP`: ISO8601 timestamp
  - `X-SIGNATURE`: Symmetric HMAC-SHA512 signature
- **Payload Schema:**
  ```json
  {
    "partnerServiceId": "999",
    "customerNo": "81299991111",
    "virtualAccountNo": "99981299991111",
    "virtualAccountName": "BiConnect Hotspot",
    "trxId": "ORD-20261107-12GB",
    "paidAmount": {
      "value": "22000.00",
      "currency": "IDR"
    },
    "paymentFlagStatus": "00"
  }
  ```
- **BiConnect Success Response (SNAP Standard):**
  ```json
  {
    "responseCode": "2002500",
    "responseMessage": "Successful",
    "virtualAccountData": {
      "partnerServiceId": "999",
      "customerNo": "81299991111",
      "virtualAccountNo": "99981299991111",
      "trxId": "ORD-20261107-12GB"
    }
  }
  ```

---

## 5. STANDARD SNAP ERROR CODES REFERENCE

| Code | HTTP Status | Meaning | BiConnect Behavior |
| :--- | :---: | :--- | :--- |
| `2002500` | 200 | Successful VA Payment | Order marked `PAID`, voucher allocated |
| `4002500` | 400 | Bad Request / Malformed JSON | Reject callback with descriptive error |
| `4012500` | 401 | Unauthorized / Invalid Token | Reject token renewal |
| `4032500` | 403 | Invalid Signature | Security alert logged; zero state mutation |
| `4042500` | 404 | Order / TrxId Not Found | Reject notification; prevent ghost payments |
| `4092500` | 409 | Nominal / Currency Mismatch | Order flagged `FULFILLMENT_MISMATCH`; hold fulfillment |
