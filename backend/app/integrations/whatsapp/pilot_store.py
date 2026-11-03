"""Separate pilot metadata/database. Never maps real senders to MOCK customers."""
import uuid
from datetime import datetime
from sqlalchemy import String,Text,Integer,Boolean,DateTime,ForeignKey,CheckConstraint
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column
from app.db.models import now

class PilotBase(DeclarativeBase):pass

class PilotContact(PilotBase):
    __tablename__='meta_pilot_contacts'
    identity:Mapped[str]=mapped_column(String(64),primary_key=True)
    recipient_ciphertext:Mapped[str]=mapped_column(Text)
    opted_out:Mapped[bool]=mapped_column(Boolean,default=False)
    last_inbound_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class PilotEvent(PilotBase):
    __tablename__='meta_pilot_events'
    id:Mapped[str]=mapped_column(String(64),primary_key=True)
    scope:Mapped[str]=mapped_column(String(64),index=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    kind:Mapped[str]=mapped_column(String(16))
    identity:Mapped[str]=mapped_column(String(64))
    payload_ciphertext:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(24),default='QUEUED',index=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class PilotOutbox(PilotBase):
    __tablename__='meta_pilot_outbox'
    __table_args__=(CheckConstraint('attempts >= 0 AND attempts <= 3',name='ck_pilot_attempts'),)
    id:Mapped[uuid.UUID]=mapped_column(primary_key=True,default=uuid.uuid4)
    event_id:Mapped[str]=mapped_column(ForeignKey('meta_pilot_events.id'),unique=True)
    scope:Mapped[str]=mapped_column(String(64),index=True)
    identity:Mapped[str]=mapped_column(ForeignKey('meta_pilot_contacts.identity'))
    body_ciphertext:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(24),default='QUEUED',index=True)
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    retry_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    provider_hash:Mapped[str|None]=mapped_column(String(64),unique=True)
    provider_ciphertext:Mapped[str|None]=mapped_column(Text)
    failure:Mapped[str|None]=mapped_column(String(48))
    delivered_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True))

class PilotBudget(PilotBase):
    __tablename__='meta_pilot_budget'
    __table_args__=(CheckConstraint('attempts >= 0',name='ck_pilot_budget'),)
    scope:Mapped[str]=mapped_column(String(64),primary_key=True)
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    next_send_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
