# API.CO.ID interactive contract clarification — operator draft

Status: DRAFT / NOT SENT. No API key, token, signing secret, customer number, WABA ID or device identifier is included. Operator may supply account identifiers privately via an authenticated support channel if requested.

Subject: BiConnect Chat API — native WhatsApp List/Reply Button entitlement and inbound selection contract

Hello API.CO.ID Technical Support,

We operate BiConnect and integrate your Chat API at `https://chat.api.co.id/api/v1/public`. Authenticated read-only checks confirm our configured business sender is Connected. Our existing integration reads inbound messages using the documented phone-number-scoped conversations/messages API. We have not sent native interactive messages during this preparation.

Your Messages documentation describes `POST /api/v1/public/messages/send` with `message_type: interactive`, `whatsapp_phone_number_id`, and list/button payloads. Before a small, separately authorized information-only pilot, please clarify:

1. Does our account/license and connected sender have entitlement for native WhatsApp List Messages and Reply Buttons? Is any separate enablement required?
2. Are those interactive endpoints compatible with the same Chat API Bearer credential, sender identifier and polling integration? We do not assume another product's credentials are interchangeable.
3. Please provide official, sanitized complete JSON examples for inbound list row selection and reply button selection, including the actual envelope, message_type spelling/case, selected ID, timestamp and original outbound context/correlation.
4. Are selected IDs available through polling, webhook, or both? Which precise fields contain the selected ID? Is content merely a display label, or does it preserve a structured selection?
5. What message identifier is stable for cross-channel deduplication? If webhook uses a WhatsApp wamid while polling uses an internal message ID, how can they be safely correlated without guessing?
6. How is the business sender/phone-number scope proven in webhook notifications? The public text example does not show enough metadata to bind multiple business senders safely.
7. Which timestamps describe inbound occurrence versus notification creation? How are out-of-order messages, duplicate notifications, pagination and equal-timestamp boundaries handled?
8. Are there official Postman collections, schemas, support examples and an approved test procedure for our product? Please include send response/error semantics, 24-hour service-window requirements, interactive capability rejection and how to verify accepted/delivered/read status for the returned message ID.

We will restrict any future test to one consenting owner-controlled number, a maximum of eight outbound attempts and twenty minutes. It will allow navigation/package information only, with no purchase, payment, voucher issuance or gateway changes. Ambiguous sends will not be automatically retried. Webhooks remain disabled; changing that would require separate approval.

Please do not send credentials in examples. We can provide necessary account references through your secure support process.

Thank you,
BiConnect operator
[Operator: review and insert the verified support contact/signature before sending]

## Operator checklist

- Review the draft and account/license identity in the provider dashboard.
- Supply account reference only through the provider's authenticated support process, not source/chat logs.
- Request separate polling and webhook examples for list and button responses.
- Do not enable a webhook or send a native message just to collect an example without a new test authorization.
- Record vendor reply date, source URL/ticket, product version, entitlement scope and sanitized evidence location.

## Vendor reply register

| Question | Answer | Evidence/source/date | Verification |
| --- | --- | --- | --- |
| Account entitlement | Not received | — | PENDING_VENDOR |
| Same-product credential compatibility | Not received | — | PENDING_VENDOR |
| List reply polling/webhook JSON | Not received | — | INBOUND_CONTRACT_PENDING |
| Button reply polling/webhook JSON | Not received | — | INBOUND_CONTRACT_PENDING |
| Stable message ID/cross-channel correlation | Not received | — | PENDING_VENDOR |
| Sender scope, timestamps, pagination | Not received | — | PENDING_VENDOR |
| Send failure/window/delivery semantics | Not received | — | PENDING_VENDOR |

No request has been sent automatically.
