"""Official Meta WhatsApp Cloud API Webhook Parser and Event Normalizer.

Parses official WhatsApp Business Account webhook payloads per Graph API v18.0+
specifications:
- Object: whatsapp_business_account
- Entries -> Changes (field: 'messages') -> Value (messages, statuses, contacts)
- Inbound: text, interactive (list_reply, button_reply), quick_reply
- Receipts: sent, delivered, read, failed
- Extracts WAMID, timestamps (UTC), context/reply-to IDs
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MetaWebhookProblem(Exception):
    """Clean error code for webhook parsing issues."""
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class InboundMetaMessage:
    wamid: str
    sender_e164: str
    timestamp: datetime
    kind: Literal['TEXT', 'LIST_REPLY', 'BUTTON_REPLY']
    text: str | None = None
    selected_id: str | None = None
    selected_title: str | None = None
    reply_to_wamid: str | None = None


@dataclass(frozen=True)
class InboundMetaStatus:
    wamid: str
    recipient_e164: str
    status: Literal['sent', 'delivered', 'read', 'failed']
    timestamp: datetime
    error_code: int | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class ParsedMetaWebhookBatch:
    phone_number_id: str
    display_phone_number: str | None
    messages: list[InboundMetaMessage]
    statuses: list[InboundMetaStatus]


def parse_meta_webhook(payload: dict) -> ParsedMetaWebhookBatch:
    """Parse and validate Meta WhatsApp Business webhook payload.
    
    Strictly adheres to Meta Graph API specifications. Rejects malformed
    payloads with MetaWebhookProblem without logging payload contents.
    """
    if not isinstance(payload, dict):
        raise MetaWebhookProblem('INVALID_PAYLOAD_TYPE')

    if payload.get('object') != 'whatsapp_business_account':
        raise MetaWebhookProblem('INVALID_OBJECT_TYPE')

    entries = payload.get('entry')
    if not isinstance(entries, list) or len(entries) == 0:
        raise MetaWebhookProblem('MISSING_OR_EMPTY_ENTRIES')

    extracted_messages: list[InboundMetaMessage] = []
    extracted_statuses: list[InboundMetaStatus] = []
    phone_number_id = ''
    display_phone = None

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get('changes')
        if not isinstance(changes, list):
            continue

        for change in changes:
            if not isinstance(change, dict) or change.get('field') != 'messages':
                continue

            value = change.get('value')
            if not isinstance(value, dict) or value.get('messaging_product') != 'whatsapp':
                continue

            metadata = value.get('metadata')
            if isinstance(metadata, dict):
                phone_number_id = str(metadata.get('phone_number_id') or '')
                display_phone = metadata.get('display_phone_number')

            # 1. Parse Inbound Messages
            messages_list = value.get('messages', [])
            if isinstance(messages_list, list):
                for msg in messages_list:
                    if not isinstance(msg, dict):
                        continue
                    wamid = msg.get('id')
                    sender = msg.get('from')
                    raw_time = msg.get('timestamp')
                    msg_type = msg.get('type')

                    if not isinstance(wamid, str) or not 1 <= len(wamid) <= 256:
                        continue
                    if not isinstance(sender, str) or not re.fullmatch(r'[0-9]{7,15}', sender):
                        continue
                    try:
                        at = datetime.fromtimestamp(int(raw_time), timezone.utc) if raw_time else datetime.now(timezone.utc)
                    except (ValueError, TypeError, OverflowError):
                        at = datetime.now(timezone.utc)

                    reply_to = None
                    context = msg.get('context')
                    if isinstance(context, dict):
                        reply_to = context.get('id')

                    # Case A: Standard Text
                    if msg_type == 'text':
                        text_obj = msg.get('text')
                        if isinstance(text_obj, dict):
                            body = text_obj.get('body', '')
                            if isinstance(body, str) and 1 <= len(body) <= 4096:
                                extracted_messages.append(InboundMetaMessage(
                                    wamid=wamid,
                                    sender_e164=sender,
                                    timestamp=at,
                                    kind='TEXT',
                                    text=body,
                                    reply_to_wamid=reply_to,
                                ))

                    # Case B: Interactive Messages (List Reply / Button Reply)
                    elif msg_type == 'interactive':
                        interactive = msg.get('interactive')
                        if isinstance(interactive, dict):
                            itype = interactive.get('type')
                            if itype == 'list_reply':
                                lr = interactive.get('list_reply', {})
                                sel_id = lr.get('id')
                                sel_title = lr.get('title')
                                if isinstance(sel_id, str):
                                    extracted_messages.append(InboundMetaMessage(
                                        wamid=wamid,
                                        sender_e164=sender,
                                        timestamp=at,
                                        kind='LIST_REPLY',
                                        selected_id=sel_id,
                                        selected_title=sel_title,
                                        reply_to_wamid=reply_to,
                                    ))
                            elif itype == 'button_reply':
                                br = interactive.get('button_reply', {})
                                sel_id = br.get('id')
                                sel_title = br.get('title')
                                if isinstance(sel_id, str):
                                    extracted_messages.append(InboundMetaMessage(
                                        wamid=wamid,
                                        sender_e164=sender,
                                        timestamp=at,
                                        kind='BUTTON_REPLY',
                                        selected_id=sel_id,
                                        selected_title=sel_title,
                                        reply_to_wamid=reply_to,
                                    ))

                    # Case C: Quick Reply Buttons (Template reply)
                    elif msg_type == 'button':
                        btn = msg.get('button', {})
                        payload_val = btn.get('payload') or btn.get('text')
                        if isinstance(payload_val, str):
                            extracted_messages.append(InboundMetaMessage(
                                wamid=wamid,
                                sender_e164=sender,
                                timestamp=at,
                                kind='BUTTON_REPLY',
                                selected_id=payload_val,
                                selected_title=btn.get('text'),
                                reply_to_wamid=reply_to,
                            ))

            # 2. Parse Delivery Status Updates (sent, delivered, read, failed)
            statuses_list = value.get('statuses', [])
            if isinstance(statuses_list, list):
                for st in statuses_list:
                    if not isinstance(st, dict):
                        continue
                    wamid = st.get('id')
                    status_name = st.get('status')
                    recipient = st.get('recipient_id', '')
                    raw_time = st.get('timestamp')

                    if not isinstance(wamid, str) or status_name not in ('sent', 'delivered', 'read', 'failed'):
                        continue
                    try:
                        at = datetime.fromtimestamp(int(raw_time), timezone.utc) if raw_time else datetime.now(timezone.utc)
                    except (ValueError, TypeError, OverflowError):
                        at = datetime.now(timezone.utc)

                    err_code = None
                    err_msg = None
                    errors = st.get('errors')
                    if isinstance(errors, list) and len(errors) > 0 and isinstance(errors[0], dict):
                        err_code = errors[0].get('code')
                        err_msg = errors[0].get('title') or errors[0].get('message')

                    extracted_statuses.append(InboundMetaStatus(
                        wamid=wamid,
                        recipient_e164=recipient,
                        status=status_name,
                        timestamp=at,
                        error_code=err_code,
                        error_message=err_msg,
                    ))

    return ParsedMetaWebhookBatch(
        phone_number_id=phone_number_id,
        display_phone_number=display_phone,
        messages=extracted_messages,
        statuses=extracted_statuses,
    )

