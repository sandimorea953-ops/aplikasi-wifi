"""Official Cloud API message shapes, executable only over httpx.MockTransport.

No socket factory or real token path exists here. API version is a caller-supplied
contract input; supported vendor version/entitlement remains a rollout dependency.
"""
import re
import httpx
from pydantic import SecretStr


class CloudProblem(Exception):
    def __init__(self,code,retry_after=None):
        self.code=code;self.retry_after=retry_after
        super().__init__(code) # Never include response body, URL, headers or token.


class CloudApiOfflineAdapter:
    mode='MOCK'
    def __init__(self,transport,version='v0.0'):
        if type(transport) is not httpx.MockTransport or not re.fullmatch(r'v\d+\.\d+',version):
            raise CloudProblem('LIVE_TRANSPORT_BLOCKED')
        self.transport=transport;self.version=version

    def send(self,recipient,text,buttons=None):
        # Deliberately non-phone fixture identities: cannot target real customers.
        if not re.fullmatch(r'test-[A-Za-z0-9_-]{1,50}',recipient) or not isinstance(text,str) or not 1<=len(text)<=4096:
            raise CloudProblem('INVALID_MOCK_MESSAGE')
        payload={'messaging_product':'whatsapp','recipient_type':'individual','to':recipient,'type':'text','text':{'body':text,'preview_url':False}}
        if buttons:
            if len(buttons)>3 or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) or not 1<=len(title)<=20 for key,title in buttons):raise CloudProblem('INVALID_BUTTONS')
            payload.pop('text');payload.update(type='interactive',interactive={'type':'button','body':{'text':text},'action':{'buttons':[{'type':'reply','reply':{'id':k,'title':v}} for k,v in buttons]}})
        return self._post(payload)

    def send_template(self,recipient,text,buttons=None):
        if not re.fullmatch(r'test-[A-Za-z0-9_-]{1,50}',recipient) or not isinstance(text,str) or not 1<=len(text)<=4096:
            raise CloudProblem('INVALID_MOCK_MESSAGE')
        if buttons and (len(buttons)>2 or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) for key,_ in buttons)):raise CloudProblem('INVALID_BUTTONS')
        components=[{'type':'body','parameters':[{'type':'text','text':text}]}]
        for index,(key,_) in enumerate(buttons or []):
            components.append({'type':'button','sub_type':'quick_reply','index':str(index),'parameters':[{'type':'payload','payload':key}]})
        payload={'messaging_product':'whatsapp','recipient_type':'individual','to':recipient,'type':'template',
            'template':{'name':'mock_biconnect_expiry_offer' if buttons else 'mock_biconnect_expiry_notice','language':{'code':'id'},'components':components}}
        return self._post(payload)

    def _post(self,payload):
        if type(self.transport) is not httpx.MockTransport:raise CloudProblem('LIVE_TRANSPORT_BLOCKED')
        try:
            with httpx.Client(transport=self.transport,timeout=5,follow_redirects=False,trust_env=False) as client:
                response=client.post(f'https://graph.facebook.com/{self.version}/offline-phone/messages',
                    headers={'Authorization':'Bearer offline-fixture-not-a-real-token'},json=payload)
        except (httpx.TimeoutException,httpx.TransportError):
            # POST outcome can be ambiguous: never automatically retry.
            raise CloudProblem('AMBIGUOUS_SEND_NO_AUTOMATIC_RETRY') from None
        if response.status_code==429:
            value=response.headers.get('Retry-After','60')
            delay=min(3600,max(1,int(value))) if value.isdigit() else 60
            raise CloudProblem('RATE_LIMITED',delay)
        if response.status_code in (401,403):raise CloudProblem('AUTHORIZATION_FAILED')
        if response.status_code>=500:raise CloudProblem('AMBIGUOUS_SEND_NO_AUTOMATIC_RETRY')
        if response.status_code!=200:raise CloudProblem('MESSAGE_REJECTED')
        try:
            identifier=response.json()['messages'][0]['id']
            if not isinstance(identifier,str) or not 1<=len(identifier)<=200:raise ValueError()
            return identifier
        except (KeyError,IndexError,TypeError,ValueError):raise CloudProblem('INVALID_PROVIDER_RESPONSE') from None


class FakeCloudVoucherRecipient:
    """Secret consumed only for authorized mock recipient; never logs its body."""
    def __init__(self,adapter,identity):self.adapter=adapter;self.identity=identity;self.sent={}
    def deliver(self,delivery_id,username,password):
        if type(password) is not SecretStr:raise CloudProblem('SECRET_REQUIRED')
        key=str(delivery_id)
        if key not in self.sent:
            self.sent[key]=self.adapter.send(self.identity,'SIMULASI - bukan Wi-Fi aktif. Kode voucher: '+password.get_secret_value()+'. Gunakan portal hotspot hanya dalam jangkauan BiConnect.')
        # Preserve existing mock fulfillment receipt contract, not provider ID.
        return 'MOCK-NOT-SENT-'+delivery_id.hex
