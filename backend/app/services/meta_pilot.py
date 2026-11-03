"""Signed durable informational pilot. No MOCK conversations, orders or vouchers."""
import json,uuid
from datetime import datetime,timedelta,timezone
from sqlalchemy import select,text,update
from fastapi import HTTPException
from app.integrations.whatsapp import valid_meta_signature
from app.integrations.whatsapp.cloud import CloudProblem
from app.integrations.whatsapp.pilot import authorize,digest,encrypt,decrypt,scope,stamp,PilotBlocked
from app.integrations.whatsapp.pilot_store import PilotContact,PilotEvent,PilotOutbox,PilotBudget
from app.services.bot import pilot_information

STOP=('stop','berhenti','unsubscribe','nonaktif')

def identity(config,recipient):return digest(config,':'.join(['recipient',config.meta_app_id,config.meta_waba_id,config.meta_phone_number_id,recipient]))

def parse(config,body,signature):
    authorize(config)
    if not valid_meta_signature(body,signature,config.meta_app_secret.get_secret_value()):raise HTTPException(403,'Invalid Meta signature')
    try:
        payload=json.loads(body)
        if payload['object']!='whatsapp_business_account' or not 1<=len(payload['entry'])<=10:raise ValueError()
        events=[]
        for entry in payload['entry']:
            if entry['id']!=config.meta_waba_id:raise PermissionError()
            if not 1<=len(entry['changes'])<=25:raise ValueError()
            for change in entry['changes']:
                value=change['value']
                if change['field']!='messages' or value['messaging_product']!='whatsapp':raise ValueError()
                if value['metadata']['phone_number_id']!=config.meta_phone_number_id:raise PermissionError()
                for kind,key in [('MESSAGE','messages'),('STATUS','statuses')]:
                    for event in value.get(key,[]):
                        identifier=event['id'];recipient=event['from'] if kind=='MESSAGE' else event['recipient_id']
                        if recipient not in config.meta_test_recipient_allowlist:raise PermissionError()
                        if not isinstance(identifier,str) or not 1<=len(identifier)<=200:raise ValueError()
                        if not isinstance(event['timestamp'],(str,int)) or not str(event['timestamp']).isdigit():raise ValueError()
                        observed=datetime.fromtimestamp(int(event['timestamp']),timezone.utc)
                        if observed>datetime.now(timezone.utc)+timedelta(minutes=5):raise ValueError()
                        item={'id':identifier,'recipient':recipient,'at':observed.isoformat()}
                        if kind=='STATUS':
                            if event['status'] not in ('sent','delivered','read','failed'):raise ValueError()
                            item['status']=event['status']
                        else:
                            for contact in value.get('contacts',[]):
                                if contact.get('wa_id')!=recipient:raise PermissionError()
                            msgtype=event['type']
                            if msgtype=='text':content=event['text']['body']
                            elif msgtype=='button':content=event['button']['payload']
                            elif msgtype=='interactive':
                                variant=event['interactive']['type']
                                if variant not in ('button_reply','list_reply'):raise ValueError()
                                content=event['interactive'][variant]['id']
                            else:content='UNSUPPORTED_MESSAGE_TYPE'
                            if not isinstance(content,str) or not 1<=len(content)<=4096:raise ValueError()
                            item['text']={'MENU':'menu','PACKAGES':'paket','HELP':'bantuan'}.get(content,content)
                        event_id=digest(config,':'.join([kind,config.meta_app_id,config.meta_phone_number_id,identifier,item.get('status','')]))
                        fingerprint=digest(config,json.dumps(event,sort_keys=True,separators=(',',':')))
                        events.append((event_id,kind,fingerprint,item))
        if not 1<=len(events)<=25:raise ValueError()
        return events
    except PermissionError:raise HTTPException(403,'Event outside approved WABA/phone/recipient scope') from None
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError,RecursionError):raise HTTPException(400,'Invalid Meta event') from None

def ingest(session,config,body,signature):
    events=parse(config,body,signature);current_scope=scope(config);at=datetime.now(timezone.utc)
    try:
        if session.bind.dialect.name=='postgresql':session.execute(text("SELECT pg_advisory_xact_lock(hashtext(CAST(current_schema() AS text)||'/meta-pilot-ingest'))"))
        for event_id,kind,fingerprint,value in events:
            old=session.get(PilotEvent,event_id)
            if old:
                if old.fingerprint!=fingerprint:raise HTTPException(409,'Conflicting provider message ID')
                continue
            who=identity(config,value['recipient'])
            if kind=='MESSAGE':
                contact=session.scalar(select(PilotContact).where(PilotContact.identity==who).with_for_update())
                observed=datetime.fromisoformat(value['at'])
                if contact is None:
                    contact=PilotContact(identity=who,recipient_ciphertext=encrypt(config,value['recipient']),last_inbound_at=observed);session.add(contact)
                else:contact.last_inbound_at=max(stamp(contact.last_inbound_at),observed)
                if value['text'].strip().lower() in STOP:
                    contact.opted_out=True
                    session.execute(update(PilotOutbox).where(PilotOutbox.identity==who,PilotOutbox.status.in_(['QUEUED','RETRY_PENDING'])).values(status='CANCELLED',failure='OPTED_OUT'))
            session.add(PilotEvent(id=event_id,scope=current_scope,fingerprint=fingerprint,kind=kind,identity=who,payload_ciphertext=encrypt(config,json.dumps(value))))
            session.flush()
        if session.get(PilotBudget,current_scope) is None:session.add(PilotBudget(scope=current_scope,next_send_at=at))
        session.commit()
    except Exception:session.rollback();raise
    return {'accepted':True,'mode':'PILOT','queued':True,'commerce_enabled':False}

def prepare(factory,config):
    expiry=authorize(config);current_scope=scope(config)
    with factory.begin() as session:
        rows=session.scalars(select(PilotEvent).where(PilotEvent.scope==current_scope,PilotEvent.status.in_(['QUEUED','WAITING'])).order_by(PilotEvent.created_at).limit(25).with_for_update(skip_locked=True)).all()
        for event in rows:
            value=json.loads(decrypt(config,event.payload_ciphertext))
            if event.kind=='STATUS':
                job=session.scalar(select(PilotOutbox).where(PilotOutbox.scope==current_scope,PilotOutbox.provider_hash==digest(config,'provider:'+value['id'])).with_for_update())
                if job is None:event.status='WAITING';continue
                if job.identity!=event.identity:raise PilotBlocked('Receipt recipient mismatch')
                target=value['status'].upper();rank={'SENT':1,'FAILED':2,'DELIVERED':3,'READ':4}
                if rank[target]>=rank.get(job.status,0):
                    job.status=target
                    if target in ('DELIVERED','READ'):job.delivered_at=job.delivered_at or datetime.fromisoformat(value['at'])
                event.status='PROCESSED';continue
            contact=session.scalar(select(PilotContact).where(PilotContact.identity==event.identity).with_for_update())
            if contact.opted_out:event.status='IGNORED_OPTOUT';continue
            if session.scalar(select(PilotOutbox.id).where(PilotOutbox.event_id==event.id)) is None:
                window=min(expiry,datetime.fromisoformat(value['at'])+timedelta(hours=24))
                session.add(PilotOutbox(event_id=event.id,scope=current_scope,identity=event.identity,body_ciphertext=encrypt(config,pilot_information(value['text'])),expires_at=window,retry_at=datetime.now(timezone.utc)))
            event.status='PROCESSED'

def send_one(factory,config,adapter):
    authorize(config);at=datetime.now(timezone.utc);current_scope=scope(config)
    # Reserve attempt/budget and commit BEFORE network. SENDING is never reclaimed/retried.
    with factory.begin() as session:
        budget=session.scalar(select(PilotBudget).where(PilotBudget.scope==current_scope).with_for_update())
        if not budget or budget.attempts>=config.meta_pilot_max_replies or stamp(budget.next_send_at)>at:return False
        job=session.scalar(select(PilotOutbox).where(PilotOutbox.scope==current_scope,PilotOutbox.status.in_(['QUEUED','RETRY_PENDING']),PilotOutbox.retry_at<=at).order_by(PilotOutbox.retry_at).limit(1))
        if job is None:return False
        contact=session.scalar(select(PilotContact).where(PilotContact.identity==job.identity).with_for_update())
        job=session.scalar(select(PilotOutbox).where(PilotOutbox.id==job.id).with_for_update())
        if job.status not in ('QUEUED','RETRY_PENDING'):return False
        if contact.opted_out or stamp(job.expires_at)<=at or job.attempts>=3:
            job.status='CANCELLED';job.failure='OPTOUT_EXPIRED_OR_ATTEMPT_LIMIT';return False
        recipient=decrypt(config,contact.recipient_ciphertext);reply=decrypt(config,job.body_ciphertext);job_id=job.id
        if recipient not in config.meta_test_recipient_allowlist:raise PilotBlocked('Recipient revoked')
        job.status='SENDING';job.attempts+=1;budget.attempts+=1;budget.next_send_at=at+timedelta(seconds=5)
    try:
        buttons=[('MENU','Menu'),('PACKAGES','Paket'),('HELP','Bantuan')] if len(reply)<=1024 else None
        provider_id=adapter.send(recipient,reply,buttons)
        result='SENT';failure=None;delay=None
    except CloudProblem as error:
        failure=error.code;delay=error.retry_after
        result='RETRY_PENDING' if error.code=='RATE_LIMITED' else ('FAILED' if error.code in ('AUTHORIZATION_FAILED','MESSAGE_REJECTED','RATE_LIMIT_REVIEW_REQUIRED') else 'UNKNOWN')
    except Exception:result='UNKNOWN';failure='AMBIGUOUS_OR_AUTHORIZATION_CHANGED';delay=None
    # A DB failure here leaves SENDING, which cannot be replayed automatically.
    with factory.begin() as session:
        budget=session.scalar(select(PilotBudget).where(PilotBudget.scope==current_scope).with_for_update())
        job=session.scalar(select(PilotOutbox).where(PilotOutbox.id==job_id).with_for_update())
        job.status=result;job.failure=failure
        if failure=='AUTHORIZATION_FAILED':budget.next_send_at=authorize(config)
        if result=='SENT':job.provider_hash=digest(config,'provider:'+provider_id);job.provider_ciphertext=encrypt(config,provider_id)
        if delay:
            job.retry_at=datetime.now(timezone.utc)+timedelta(seconds=delay);budget.next_send_at=max(stamp(budget.next_send_at),job.retry_at)
    return True
