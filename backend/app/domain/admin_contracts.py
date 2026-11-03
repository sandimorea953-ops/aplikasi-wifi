import uuid
"""Typed database projections. DATABASE identifies storage, never production evidence."""
from datetime import datetime
from typing import Generic,TypeVar,Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from app.domain.data_contracts import Provenance,DataSource,VerificationStatus,Completeness

class DatabaseRecord(Provenance):
    model_config=ConfigDict(extra='allow',hide_input_in_errors=True)
    source: Literal[DataSource.DATABASE]=DataSource.DATABASE
    verification_status: VerificationStatus=VerificationStatus.UNVERIFIED

class OrderProjection(BaseModel):
    id: uuid.UUID
    created_at: datetime
    package_code: str
    amount_idr: int
    status: str
    providers: list[str]
class PaymentProjection(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    provider: str
    mode: str
    status: str
    raw_status: str
    amount_idr: int
    paid_at: datetime | None
    verified: bool
    verified_event_count: int
    reference: str | None
    external_transaction_id: str | None
class VoucherProjection(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    username: str
    package_code: str
    user_group_id: int | None
    quota_mb: int
    duration_minutes: int
    speed_mbps: int
    max_devices: int
    mode: str
    created_at: datetime
    provisioning_status: str
    delivery_status: str
T=TypeVar('T')
class DatabasePage(DatabaseRecord,Generic[T]):
    items: list[T]
    total: int=Field(ge=0)
    page: int=Field(ge=1)
    page_size: int=Field(ge=1)

    collection_status: Completeness=Completeness.UNKNOWN
    returned_count: int=0
    @model_validator(mode='after')
    def page_evidence(self):
        self.returned_count=len(self.items)
        if len(self.items)>self.page_size or len(self.items)>self.total:raise ValueError('Invalid collection counts')
        self.collection_status=Completeness.COMPLETE if self.page==1 and len(self.items)==self.total else Completeness.PARTIAL
        return self

class ChartPoint(BaseModel):
    date: str
    orders: int
    verified_payments: int
class OverviewResponse(DatabaseRecord):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    total_orders: int
    pending_orders: int
    verified_payments: int
    real_revenue_idr: int
    simulation_revenue_idr: int
    revenue_note: str
    mock_vouchers: int
    production_credential_records: int
    pending_deliveries: int
    chart: list[ChartPoint]
    timezone: str
    generated_at: datetime
class HistoryEvent(BaseModel):
    time: datetime
    label: str
    source: str
class OrderDetailResponse(DatabaseRecord,OrderProjection):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    payments: list[PaymentProjection]
    history: list[HistoryEvent]
    history_note: str
    fulfillment: 'FulfillmentProjection | None' = None

class FulfillmentProjection(BaseModel):
    mode: Literal['MOCK']
    flow: Literal['ACCOUNT','VOUCHER']
    stage: str
    requires_attention: bool
    provisioning_status: str
    delivery_status: str
    renewal_status: str | None

OrderDetailResponse.model_rebuild()
class StockSummary(BaseModel):
    package_code: str
    available: int
    allocated: int
    disabled: int
    expired: int
    invalid: int
    mock_created: int
class LedgerEvent(BaseModel):
    id: uuid.UUID
    created_at: datetime
    package_code: str
    inventory_id: uuid.UUID | None
    order_id: uuid.UUID | None
    job_id: uuid.UUID | None
    action: str
    source: str
    before_status: str | None
    after_status: str | None
    reason: str
    available_count: int | None
    job_status: str | None
    delivery_status: str | None
class InventoryResponse(DatabaseRecord):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    mode: str
    page: int
    page_size: int
    total: int
    items: list[StockSummary]
    events: list[LedgerEvent]
    history_complete: bool
    history_note: str
    collection_scope: Literal['LEDGER_EVENTS']='LEDGER_EVENTS'
    collection_status: Completeness=Completeness.UNKNOWN
    @model_validator(mode='after')
    def ledger_page(self):
        self.collection_status=Completeness.COMPLETE if self.page==1 and len(self.events)==self.total else Completeness.PARTIAL
        return self


class MeResponse(BaseModel):
    role: Literal['administrator']
    read_only: Literal[True]
    data_mode: Literal['operational','demo']
class ProviderSetting(BaseModel):
    name: str
    mode: str
    enabled: bool
class GatewaySetting(BaseModel):
    expected_model: str
    verified: Literal[False]
class SettingsResponse(BaseModel):
    whatsapp: str
    service_area: str
    environment: str
    data_mode: str
    read_only: Literal[True]
    production_payments_supported: Literal[False]
    providers: list[ProviderSetting]
    gateway: GatewaySetting
class JobProjection(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    status: str
    attempts: int
    mode: Literal['MOCK']
    created_at: datetime
class DeliveryProjection(BaseModel):
    id: uuid.UUID
    voucher_id: uuid.UUID
    status: str
    mode: Literal['MOCK']
    created_at: datetime
class RecoveryEvent(BaseModel):
    id: uuid.UUID
    voucher_id: uuid.UUID | None
    actor_id: uuid.UUID
    action: str
    result: str
    accounting_preserved: bool | None
    created_at: datetime
    mode: Literal['MOCK']
class RecoveryResponse(DatabasePage[RecoveryEvent]):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    checklist: dict
    mock_session_count: int
    admin_actions_enabled: Literal[False]
    note: str
class EndpointAudit(BaseModel):
    section: str
    method: str
    path: str
    documentation_status: str
    implementation_status: str
    note: str
class ReadinessProfile(BaseModel):
    package_code: str
    user_group_id: int | None
    auth_profile_id: str | None
    live_status: str
    fixture_status: str
    fixture_mapping_match: bool
    quota_mb: int
    duration_minutes: int
    speed_mbps: int
    max_devices: int
    rate_unit_status: str
    duration_unit_status: str
class ReadinessResponse(Provenance):
    source: Literal[DataSource.MOCK]=DataSource.MOCK
    mode: Literal['MOCK/DRY_RUN']
    read_only_transport: dict = Field(default_factory=dict)
    read_only_capabilities: list[dict] = Field(default_factory=list)
    document: dict[str,str]
    configuration: dict[str,bool]
    flags: dict[str,bool]
    network: dict
    gateway: dict
    profiles: list[ReadinessProfile]
    endpoints: list[EndpointAudit]
    recovery: dict[str,str]
    fixture_result: dict
    local_inventory_scan_limit: int
    local_inventory_scan_complete: bool
    reconciliation: dict
    support_questions: list[str]
    read_only: Literal[True]
    @model_validator(mode='after')
    def fake_only(self):
        if self.flags.get('live_transport_enabled') or self.flags.get('production_create_enabled') or self.fixture_result.get('live_evidence'):raise ValueError('Live evidence not permitted')
        return self
