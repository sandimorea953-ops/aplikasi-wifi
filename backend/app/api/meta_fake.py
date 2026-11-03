"""Authenticated official-shaped fake webhook; real receiver remains disabled."""
import hashlib
import hmac
import json
import re
import secrets
from fastapi import APIRouter,Depends,HTTPException,Request
from sqlalchemy import select
import httpx
from app.api.bot import operator,meta_config
from app.api.doku import bounded_body
from app.db.session import get_session
from app.db.models import BotOutbox,BotConversation,MetaInbox,now
from app.services import bot,voucher_purchase
from app.integrations.whatsapp import valid_meta_signature,MockTransport
from app.integrations.whatsapp.cloud import CloudApiOfflineAdapter,CloudProblem

router=APIRouter()


def get_cloud_adapter():
    # Fake response explicitly labelled; no token configuration or socket path.
    return CloudApiOfflineAdapter(httpx.MockTransport(lambda request:httpx.Response(200,json={'messages':[{'id':'fake-'+hashlib.sha256(request.content).hexdigest()}]})))


@router.post('/meta/fake-webhook')
async def receive(request:Request,config=Depends(operator),meta=Depends(meta_config),session=Depends(get_session),adapter=Depends(get_cloud_adapter)):
    voucher_purchase.ensure_mock(config)
    body=await bounded_body(request)
    if not valid_meta_signature(body,request.headers.get('X-Hub-Signature-256',''),config.meta_app_secret.get_secret_value()):raise HTTPException(403,'Signature Meta tidak valid')
    try:
        payload=json.loads(body)
        if payload['object']!='whatsapp_business_account':raise ValueError()
        events=[]
        for entry in payload['entry']:
            for change in entry['changes']:
                value=change['value']
                if change['field']!='messages' or value['messaging_product']!='whatsapp' or value['metadata']['phone_number_id']!='offline-phone':raise ValueError()
                for message in value.get('messages',[]):
                    sender=message['from']
                    if not re.fullmatch(r'test-[A-Za-z0-9_-]{1,50}',sender):raise ValueError()
                    if message['type']=='text':text=message['text']['body']
                    elif message['type']=='button':text=message['button']['payload']
                    else:text=message['interactive'][message['interactive']['type']]['id']
                    if not isinstance(text,str) or not 1<=len(text)<=512 or message['type'] not in ('text','interactive','button'):raise ValueError()
                    text.encode('utf-8')
                    if message['type']=='interactive' and message['interactive']['type'] not in ('button_reply','list_reply'):raise ValueError()
                    events.append(('message',message,sender,text))
                for status in value.get('statuses',[]):
                    if status['status'] not in ('sent','delivered','read','failed'):raise ValueError()
                    events.append(('status',status,None,None))
        if not 1<=len(events)<=25 or any(not isinstance(e[1]['id'],str) or not 1<=len(e[1]['id'])<=150 for e in events):raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError):raise HTTPException(400,'Payload fake Meta tidak valid') from None
    with bot.serialize(session):
        for kind,event,sender,text in events:
            identity=bot.digest(config,'meta-fake:'+sender) if sender else None
            identifier='fake-'+kind+':'+event['id']+(':'+event['status'] if kind=='status' else '')
            fingerprint=hmac.new(config.meta_app_secret.get_secret_value().encode(),json.dumps(event,sort_keys=True).encode(),hashlib.sha256).hexdigest()
            inbox=session.scalar(select(MetaInbox).where(MetaInbox.message_id==identifier))
            if inbox and inbox.fingerprint!=fingerprint:raise HTTPException(409,'Message ID berkonflik')
            if inbox and inbox.status=='MOCK_PROCESSED':continue
            if inbox is None:
                inbox=MetaInbox(message_id=identifier,fingerprint=fingerprint);session.add(inbox);session.commit()
            if kind=='status':
                # Callback is evidence about transport only, never about payment/allocation.
                notice=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_REPLY',BotOutbox.reference==bot.digest(config,event['id'])))
                if not notice:
                    from app.services.notifications import delivery_status
                    if delivery_status(session,config,event['id'],event['status']):
                        inbox.status='MOCK_PROCESSED';session.commit();continue
                    raise HTTPException(404,'Referensi outbound MOCK tidak dikenal')
                target={'sent':'MOCK_SENT','delivered':'MOCK_DELIVERED','read':'MOCK_READ','failed':'MOCK_FAILED'}[event['status']]
                rank={'MOCK_SENT':1,'MOCK_FAILED':2,'MOCK_DELIVERED':3,'MOCK_READ':4}
                if rank[target]>=rank.get(notice.status,0):notice.status=target
            else:
                binding=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_BIND',BotOutbox.reference==identity))
                if binding is None:
                    row=BotConversation(purchase_flow='VOUCHER',token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),label='Fake Meta customer')
                    session.add(row);session.flush()
                    binding=bot.add_outbox(session,config,row,'META_BIND',identity,'MOCK identity binding');binding.status='BOUND';session.commit()
                row=session.get(BotConversation,binding.conversation_id)
                # Authenticated fake channel binding is encrypted, never inferred
                # from a caller phone number or returned as a frontend credential.
                binding.body_ciphertext=bot.encrypt(config,json.dumps({'mode':'MOCK','recipient':sender}))
                session.commit()
                result=bot.message(session,config,row,hashlib.sha256(identifier.encode()).hexdigest(),text,MockTransport())
                send=bot.add_outbox(session,config,row,'META_SEND',hashlib.sha256(identifier.encode()).hexdigest(),json.dumps({'retry_at':0}))
                schedule=json.loads(bot.decrypt(config,send.body_ciphertext))
                if send.status=='MOCK_UNKNOWN':raise HTTPException(409,'Hasil send ambigu; perlu rekonsiliasi, tidak di-retry otomatis')
                if send.attempts>=3:raise HTTPException(409,'Batas retry fake Meta tercapai')
                if schedule['retry_at']>now().timestamp():raise HTTPException(429,'Cooldown fake Meta',headers={'Retry-After':'60'})
                send.attempts+=1;send.status='MOCK_UNKNOWN';session.commit()
                try:provider_id=adapter.send(sender,result['reply'])
                except CloudProblem as error:
                    if error.code=='RATE_LIMITED':
                        send.status='MOCK_FAILED';schedule['retry_at']=now().timestamp()+error.retry_after
                        send.body_ciphertext=bot.encrypt(config,json.dumps(schedule))
                    elif error.code in ('AUTHORIZATION_FAILED','MESSAGE_REJECTED'):send.attempts=3;send.status='MOCK_FAILED'
                    session.commit()
                    raise HTTPException(503,error.code) from None
                send.status='MOCK_SENT'
                notice=bot.add_outbox(session,config,row,'META_REPLY',bot.digest(config,provider_id),'MOCK provider reference only')
                notice.status='MOCK_SENT'
            inbox.status='MOCK_PROCESSED';session.commit()
    return {'mode':'MOCK','accepted':True,'outbound_real_enabled':False}
