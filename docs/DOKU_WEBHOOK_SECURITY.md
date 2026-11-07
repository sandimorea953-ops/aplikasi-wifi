# BICONNECT — DOKU WEBHOOK SECURITY & CRYPTOGRAPHIC SPECIFICATION

**Document Version:** 1.0.0-PROD  
**Author:** Application Security & Cryptographic Integration Engineer  
**Date:** 2026-11-07  
**Workspace:** `C:\Users\CYBORG\BiConnect`  

---

## 1. THREAT MODEL & SECURITY OBJECTIVES

In payment webhook processing, the system must defend against four primary attack vectors:
1. **Webhook Spoofing / Forgery:** Unauthorized parties attempting to send fake payment success notifications.
2. **Replay Attacks:** Re-sending valid, signed payment callbacks to duplicate voucher issuance.
3. **Price Manipulation / Underpayment:** Modifying the payment payload to buy an expensive package (e.g. 190 GB @ Rp200.000) for a lower nominal (e.g. Rp6.000).
4. **Denial of Service (DoS):** Streaming unbounded payloads to exhaust server memory.

---

## 2. CRYPTOGRAPHIC SIGNATURE SPECIFICATIONS

BiConnect enforces two distinct cryptographic verification engines depending on the endpoint protocol:

### 2.1. Non-SNAP Checkout / QRIS Signature Engine (`checkout_signature`)

- **Algorithm:** `HMAC-SHA256`
- **Digest Encoding:** Base64
- **Components:**
  1. `Client-Id`: DOKU Merchant ID
  2. `Request-Id`: Unique UUID
  3. `Request-Timestamp`: ISO8601 UTC string (e.g. `2026-11-07T16:45:00Z`)
  4. `Request-Target`: Mounted endpoint path (e.g. `/api/v1/payments/doku/notify`)
  5. `Digest`: `Base64(SHA256(RawBody))`

#### Verification Formula:
```text
ComponentDigest = Base64(SHA256(RawBody))
StringToSign = "Client-Id:" + ClientId + "\n" +
               "Request-Id:" + RequestId + "\n" +
               "Request-Timestamp:" + Timestamp + "\n" +
               "Request-Target:" + Path + "\n" +
               "Digest:" + ComponentDigest

ExpectedSignature = "HMACSHA256=" + Base64(HMAC-SHA256(SecretKey, StringToSign))
```

#### Code Implementation (`backend/app/integrations/doku/checkout.py`):
```python
def verify_checkout_notification(raw_body: bytes, headers: dict[str, str], target_path: str, client_id: str, secret: SecretStr) -> bool:
    received_sig = headers.get("signature") or headers.get("Signature")
    if not received_sig:
        return False
    expected_sig = checkout_signature(
        client_id=client_id,
        request_id=headers.get("request-id", ""),
        timestamp=headers.get("request-timestamp", ""),
        request_target=target_path,
        body=raw_body,
        secret=secret,
    )
    return hmac.compare_digest(received_sig.strip(), expected_sig.strip())
```

---

### 2.2. Bank Indonesia SNAP Symmetric HMAC-SHA512 Engine (`snap_symmetric_signature`)

- **Algorithm:** `HMAC-SHA512`
- **Standard:** Bank Indonesia SNAP Open Banking Specification
- **Components:**
  1. `HTTPMethod`: Upper case (e.g. `POST`)
  2. `EndpointUrl`: Target path (e.g. `/api/v1/payments/doku/snap-va/notify`)
  3. `AccessToken`: B2B OAuth token (or empty string for direct callbacks)
  4. `MinifiedBodyDigest`: Lowercase hex of SHA256 of minified raw JSON body
  5. `Timestamp`: ISO8601 with offset (e.g. `2026-11-07T12:00:00+07:00`)

#### Verification Formula:
```text
MinifiedJson = json_compact(body)
BodyHashHex = Hex(SHA256(MinifiedJson)).lower()
StringToSign = HTTPMethod + ":" + EndpointUrl + ":" + AccessToken + ":" + BodyHashHex + ":" + Timestamp
ExpectedSignature = Base64(HMAC-SHA512(ClientSecret, StringToSign))
```

#### Timing-Safe Comparison:
`hmac.compare_digest(received_signature, expected_signature)` is strictly required to prevent microsecond side-channel timing attacks.

---

### 2.3. Bank Indonesia SNAP Asymmetric RSA-2048 Engine (`snap_asymmetric_signature`)

- **Algorithm:** `SHA256withRSA` (PKCS#1 v1.5 padding)
- **Key Spec:** RSA-2048
- **Purpose:** Used for mutual authentication on B2B Access Token acquisition (`POST /authorization/v1/access-token/b2b`).
- **Signature Calculation:**
  ```text
  StringToSign = X-CLIENT-KEY + "|" + X-TIMESTAMP
  Signature = Base64(RSA_SIGN_SHA256(PrivateKey, StringToSign))
  ```

---

## 3. DEFENSE-IN-DEPTH CONTROLS

### 3.1. Memory Bounding (`read_bounded_body`)
To prevent HTTP body streaming exhaustion, all webhook endpoints stream body chunks up to a strict cap:
```python
async def read_bounded_body(request: Request, max_bytes: int = 65536) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise HTTPException(413, "Webhook payload exceeds allowed size limit")
    return bytes(body)
```

### 3.2. Strict Exact Nominal Matching
BiConnect never assumes a payment is valid just because the status is `"SUCCESS"`. The nominal paid must match the staged order snapshot down to the Rupiah:
```python
if amount_paid != order.price_idr:
    logger.critical(
        f"SECURITY ALERT: Amount mismatch for order {order_id}! "
        f"Expected Rp{order.price_idr}, received Rp{amount_paid}"
    )
    mismatch_order = order.with_status(OrderStatus.FULFILLMENT_MISMATCH, PaymentStatus.FAILED)
    store.save_order(mismatch_order)
    raise HTTPException(409, "Payment amount mismatch")
```
When a mismatch occurs, the order is locked as `FULFILLMENT_MISMATCH`, preventing any voucher issuance.

### 3.3. Replay Protection & Idempotency
- If DOKU retries a notification for an order that is already `PaymentStatus.PAID`:
  1. The system detects `order.payment_status in (PaymentStatus.PAID, PaymentStatus.SIMULATED_PAID)`.
  2. The system does **not** create a second voucher.
  3. The system returns an immediate `HTTP 200` (`"Already processed"` / SNAP `2002500`).
  4. Database integrity is preserved without duplicate writes.
