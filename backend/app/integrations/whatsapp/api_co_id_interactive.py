"""Documented native outbound, fake transport only until separate LIVE approval.

Inbound interactive selection location is NOT documented in public Chat API
examples. Never substitute the Meta envelope or route by a displayed title.
"""
from datetime import datetime,timezone
import httpx
from app.domain.interactive_messages import validate_wire
from .api_co_id import ApiCoIdAdapter,ProviderProblem


class ApiCoIdInteractiveAdapter(ApiCoIdAdapter):
    def send_native(self,recipient,payload,*,last_verified_inbound,capability_verified=False,fallback_text=None):
        self.authorize()  # existing MOCK-only transport boundary; not a LIVE issuer
        if recipient!=self.config.api_co_id_test_recipient.get_secret_value():raise ProviderProblem('RECIPIENT_DENIED')
        if not isinstance(last_verified_inbound,datetime) or last_verified_inbound.tzinfo is None:
            raise ProviderProblem('MESSAGE_WINDOW_UNVERIFIED')
        age=(datetime.now(timezone.utc)-last_verified_inbound).total_seconds()
        if not 0<=age<86400:raise ProviderProblem('MESSAGE_WINDOW_CLOSED_TEMPLATE_REQUIRED')
        wire=validate_wire(payload)
        if not capability_verified:
            if fallback_text is None:raise ProviderProblem('INTERACTIVE_CAPABILITY_UNVERIFIED')
            return self.send(recipient,fallback_text)  # before any interactive POST
        try:
            with httpx.Client(transport=self.transport,timeout=5,follow_redirects=False,trust_env=False) as client:
                response=client.post('https://chat.api.co.id/api/v1/public/messages/send',
                    headers={'Authorization':'Bearer '+self.config.api_co_id_api_key.get_secret_value()},
                    json={'phone_number':recipient,'channel':'whatsapp','message_type':'interactive',
                        'whatsapp_phone_number_id':self.config.api_co_id_phone_number_id,'interactive':wire})
        except httpx.TransportError:raise ProviderProblem('INTERACTIVE_SEND_AMBIGUOUS_NO_RETRY') from None
        if response.status_code!=200:raise ProviderProblem('INTERACTIVE_SEND_HELD_NO_FALLBACK')
        try:
            value=response.json();identifier=value['data']['message_id']
            if value['success'] is not True or not isinstance(identifier,str) or not 1<=len(identifier)<=200:raise ValueError()
            return identifier
        except (ValueError,KeyError,TypeError):raise ProviderProblem('INVALID_PROVIDER_RESPONSE') from None


def normalize_provider_event(payload,*,authenticated=False,source='webhook'):
    if not authenticated:raise ProviderProblem('INBOUND_AUTHENTICATION_REQUIRED')
    try:
        if source=='webhook':
            data=payload['data']
            if payload['event']!='message.received' or data['channel']!='whatsapp' or data['direction']!='inbound':raise ValueError()
            kind=data['message_type'];identifier=data['message_id']
        elif source=='polling':
            data=payload
            if data['direction']!='INBOUND':raise ValueError()
            kind=data['message_type'].lower();identifier=data['id']
        else:raise ValueError()
        if not isinstance(identifier,str) or not 1<=len(identifier)<=200 or not isinstance(kind,str):raise ValueError()
        if kind=='interactive':raise ProviderProblem('INTERACTIVE_INBOUND_CONTRACT_UNVERIFIED')
        if kind!='text':return {'kind':'UNSUPPORTED','message_id':identifier}
        text=data['content']
        if not isinstance(identifier,str) or not 1<=len(identifier)<=200 or not isinstance(text,str) or not 1<=len(text)<=4096:raise ValueError()
        return {'kind':'TEXT','message_id':identifier,'text':text}
    except (KeyError,TypeError,ValueError,AttributeError):raise ProviderProblem('INBOUND_SCHEMA_INVALID') from None
