"""Evidence and provenance are independent of transport success and payment status."""
from datetime import datetime,timezone
from enum import Enum
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator

class DataSource(str,Enum):
    MOCK='MOCK'
    DATABASE='DATABASE'
    RUIJIE_READ_ONLY='RUIJIE_READ_ONLY'
class VerificationStatus(str,Enum):
    VERIFIED='VERIFIED'
    UNVERIFIED='UNVERIFIED'
    ASSOCIATION_UNVERIFIED='ASSOCIATION_UNVERIFIED'
    UNKNOWN='UNKNOWN'
class Completeness(str,Enum):
    COMPLETE='COMPLETE'
    PARTIAL='PARTIAL'
    UNKNOWN='UNKNOWN'
class Freshness(str,Enum):
    FRESH='FRESH'
    STALE='STALE'
    UNKNOWN='UNKNOWN'

def utcnow():return datetime.now(timezone.utc)
def freshness(observed,fetched,ttl=120):
    if observed is None:return Freshness.UNKNOWN
    age=(fetched-observed).total_seconds()
    return Freshness.UNKNOWN if age < -5 else Freshness.STALE if age>ttl else Freshness.FRESH

class Provenance(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    source: DataSource
    verification_status: VerificationStatus=VerificationStatus.UNKNOWN
    evidence: str | None=None
    observed_at: datetime | None=None
    fetched_at: datetime=Field(default_factory=utcnow)
    freshness_status: Freshness=Freshness.UNKNOWN
    tenant_id: str | None=None
    network_id: int | None=None
    @field_validator('observed_at','fetched_at')
    @classmethod
    def aware(cls,value):
        if value is not None and value.tzinfo is None:raise ValueError('Timezone required')
        return value.astimezone(timezone.utc) if value else None
    @model_validator(mode='after')
    def evidence_required(self):
        if self.verification_status==VerificationStatus.VERIFIED and not self.evidence:raise ValueError('Verification evidence required')
        self.freshness_status=freshness(self.observed_at,self.fetched_at)
        return self

class Pagination(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    start: int=Field(ge=0,strict=True)
    page_size: int=Field(ge=1,strict=True)
    returned_count: int=Field(ge=0,strict=True)
    total_count: int | None=Field(default=None,ge=0,strict=True)
    completeness: Completeness=Completeness.UNKNOWN
    @model_validator(mode='after')
    def normalize(self):
        if self.returned_count>self.page_size:raise ValueError('Page larger than requested')
        if self.total_count is None:self.completeness=Completeness.UNKNOWN
        elif self.returned_count>self.total_count:raise ValueError('Inconsistent total')
        else:self.completeness=Completeness.COMPLETE if self.start==0 and self.returned_count==self.total_count else Completeness.PARTIAL
        return self
