import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, Column, Table, Index, CheckConstraint, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, false, true, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column




def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# Offline security coordination metadata. Created only by Alembic revision 0011.
RuijieOfflinePermits = Table('ruijie_offline_permits', Base.metadata,
    Column('id', String(36), primary_key=True), Column('plan_hash', String(64), nullable=False),
    Column('expires_at', DateTime(timezone=True), nullable=False),
    Column('consumed', Boolean, nullable=False, server_default=false()),
    Column('revoked', Boolean, nullable=False, server_default=false()),
    Column('attempts', Integer, nullable=False, server_default='0'),
    Column('max_requests', Integer, nullable=False), Column('requestor', String(32), nullable=False),
    Column('approver', String(32), nullable=False), Column('executor', String(32), nullable=False),
    Column('test_only', Boolean, nullable=False, server_default=true()),
    CheckConstraint('test_only = true', name='ck_ruijie_offline_only'),
    CheckConstraint('max_requests BETWEEN 7 AND 12 AND attempts BETWEEN 0 AND max_requests', name='ck_ruijie_offline_budget'),
    CheckConstraint("requestor = 'fixture-requestor' AND approver = 'fixture-admin' AND executor = 'fixture-operator'", name='ck_ruijie_fixture_roles'))
RuijieOfflineScopeBudget = Table('ruijie_offline_scope_budget', Base.metadata,
    Column('scope', String(64), primary_key=True), Column('window_end', DateTime(timezone=True), nullable=False),
    Column('cooldown_until', DateTime(timezone=True), nullable=False), Column('reserved', Integer, nullable=False),
    Column('capacity', Integer, nullable=False),
    Column('window_seconds', Integer, nullable=False, server_default='60'),
    CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_fixture_scope'),
    CheckConstraint('capacity > 0 AND reserved >= 0 AND reserved <= capacity', name='ck_ruijie_scope_capacity'))
RuijieOfflineSecurityAudit = Table('ruijie_offline_security_audit', Base.metadata,
    Column('id', Integer, primary_key=True, autoincrement=True),
    Column('permit_id', String(36), ForeignKey('ruijie_offline_permits.id'), nullable=False),
    Column('timestamp', DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column('actor', String(32), nullable=False), Column('action', String(24), nullable=False),
    Column('outcome', String(12), nullable=False), Column('scope', String(64), nullable=False),
    Column('correlation_id', String(36), nullable=False),
    Column('previous_hash', String(64)), Column('entry_hash', String(64)),
    CheckConstraint("actor IN ('fixture-admin','fixture-operator')", name='ck_ruijie_audit_actor'),
    CheckConstraint("action IN ('REGISTER','CONSUME','ATTEMPT','REVOKE','COOLDOWN')", name='ck_ruijie_audit_action'),
    CheckConstraint("outcome IN ('ALLOW','DENY')", name='ck_ruijie_audit_outcome'),
    CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_audit_scope'))

Index('ix_ruijie_offline_audit_permit', RuijieOfflineSecurityAudit.c.permit_id, RuijieOfflineSecurityAudit.c.id)


RuijieOfflineRefreshLease = Table('ruijie_offline_refresh_lease', Base.metadata,
    Column('scope', String(64), primary_key=True), Column('owner', String(36)),
    Column('fence', BigInteger, nullable=False, server_default='0'),
    Column('lease_until', DateTime(timezone=True), nullable=False),
    Column('cache_until', DateTime(timezone=True), nullable=False),
    Column('mock_generation', Integer, nullable=False, server_default='0'),
    CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_refresh_scope'),
    CheckConstraint('fence >= 0 AND mock_generation >= 0', name='ck_ruijie_refresh_generation'))


class OrderStatus(str, enum.Enum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PAID = "PAID"
    PROVISIONING = "PROVISIONING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    whatsapp_number: Mapped[str] = mapped_column(String(15), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("scope", "idempotency_key", name="uq_order_idempotency"),
        CheckConstraint("price_idr > 0 AND quota_mb > 0 AND duration_minutes > 0", name="ck_order_positive"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    scope: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    package_code: Mapped[str] = mapped_column(String(32))
    price_idr: Mapped[int] = mapped_column(Integer)
    quota_mb: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    user_group_id: Mapped[int | None] = mapped_column(Integer,nullable=True)
    max_devices: Mapped[int] = mapped_column(Integer)
    speed_mbps: Mapped[int] = mapped_column(Integer)
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus, native_enum=False, create_constraint=True, name="order_status"), default=OrderStatus.PENDING_PAYMENT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider", "external_transaction_id", name="uq_payment_external"),
        UniqueConstraint("order_id", "provider", name="uq_payment_order_provider"),
        CheckConstraint("amount_idr > 0", name="ck_payment_amount"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"))
    provider: Mapped[str] = mapped_column(String(32))
    external_transaction_id: Mapped[str | None] = mapped_column(String(128))
    merchant_order_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    qr_code_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    amount_idr: Mapped[int] = mapped_column(Integer)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentEvent(Base):
    """Verified observations only; never persist raw webhook bodies or signatures."""

    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("payment_id", "fingerprint", name="uq_payment_event"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    verified_status: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class HotspotCredential(Base):
    __tablename__ = "hotspot_credentials"
    __table_args__ = (CheckConstraint("length(password_ciphertext) >= 100", name="ck_credential_ciphertext"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), unique=True)
    username: Mapped[str] = mapped_column(String(128), unique=True)
    _password_ciphertext: Mapped[str] = mapped_column("password_ciphertext", Text)
    provisioning_status: Mapped[str] = mapped_column(String(32), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    def set_password(self, password: str, key: str) -> None:
        from app.core.encryption import encrypt_password
        self._password_ciphertext = encrypt_password(password, key)


class DokuMockEvent(Base):
    __tablename__ = "doku_mock_events"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    event_id: Mapped[str] = mapped_column(String(128), unique=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MockProvisioningRequest(Base):
    """Transactional mock outbox. Never consumed by a real gateway."""
    __tablename__ = "mock_provisioning_requests"
    __table_args__ = (CheckConstraint("attempts >= 0", name="ck_mock_provisioning_attempts"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), unique=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), unique=True)
    status: Mapped[str] = mapped_column(String(32), default="MOCK_QUEUED")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    result_reference: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MockHotspotVoucher(Base):
    """Mock-only credential namespace, separate from real HotspotCredential."""
    __tablename__ = "mock_hotspot_vouchers"
    __table_args__ = (
        CheckConstraint("length(password_ciphertext) >= 100", name="ck_mock_voucher_ciphertext"),
        CheckConstraint("speed_mbps = 5 AND max_devices BETWEEN 1 AND 3", name="ck_mock_voucher_limits"),
        CheckConstraint("quota_mb > 0 AND duration_minutes > 0", name="ck_mock_voucher_positive"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id"), unique=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mock_provisioning_requests.id"), unique=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_ciphertext: Mapped[str] = mapped_column(Text)
    package_code: Mapped[str] = mapped_column(String(32))
    user_group_id: Mapped[int | None] = mapped_column(Integer,nullable=True)
    quota_mb: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    speed_mbps: Mapped[int] = mapped_column(Integer)
    max_devices: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MockCredentialDelivery(Base):
    __tablename__ = "mock_credential_deliveries"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    voucher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mock_hotspot_vouchers.id"), unique=True)
    status: Mapped[str] = mapped_column(String(32), default="MOCK_QUEUED")
    receipt: Mapped[str | None] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class BotConversation(Base):
    __tablename__ = 'bot_conversations'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64))
    purchase_flow: Mapped[str] = mapped_column(String(16),default='LEGACY',server_default='LEGACY')
    label: Mapped[str] = mapped_column(String(40))
    state: Mapped[str] = mapped_column(String(32), default='MENU')
    package_code: Mapped[str | None] = mapped_column(String(32))
    username: Mapped[str | None] = mapped_column(String(32))
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    verify_failures: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BotAccount(Base):
    __tablename__ = 'bot_mock_accounts'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'))
    active: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BotOwnership(Base):
    __tablename__ = 'bot_mock_ownership'
    __table_args__ = (UniqueConstraint('conversation_id','account_id',name='uq_bot_ownership'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_mock_accounts.id'))


class BotOrder(Base):
    __tablename__ = 'bot_mock_orders'
    __table_args__ = (UniqueConstraint('conversation_id','sequence',name='uq_bot_order_sequence'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('orders.id'), unique=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_mock_accounts.id'))
    kind: Mapped[str] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String(32), default='ORDER_CREATED')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BotRenewal(Base):
    __tablename__ = 'bot_mock_renewals'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_mock_accounts.id'), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('orders.id'), unique=True)
    voucher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('mock_hotspot_vouchers.id'))
    status: Mapped[str] = mapped_column(String(32), default='WAITING_MOCK')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BotMessage(Base):
    __tablename__ = 'bot_messages'
    __table_args__ = (UniqueConstraint('conversation_id','message_id',name='uq_bot_message'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'), index=True)
    message_id: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))
    checkout_context_ciphertext: Mapped[str | None] = mapped_column(Text)
    body_ciphertext: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default='PROCESSING')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BotOutbox(Base):
    __tablename__ = 'bot_mock_outbox'
    __table_args__ = (UniqueConstraint('kind','reference',name='uq_bot_outbox'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    reference: Mapped[str] = mapped_column(String(80))
    body_ciphertext: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default='MOCK_QUEUED')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MetaInbox(Base):
    __tablename__ = 'meta_disabled_inbox'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    message_id: Mapped[str] = mapped_column(String(200), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default='RECEIVED_DISABLED')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class VoucherSessionMock(Base):
    """Explicit fixture telemetry linked to existing voucher/account; never real gateway state."""
    __tablename__='voucher_session_mock'
    __table_args__=(
        CheckConstraint('quota_total_bytes > 0 AND quota_used_bytes >= 0 AND quota_used_bytes <= quota_total_bytes',name='ck_recovery_quota'),
        CheckConstraint('revision >= 1',name='ck_recovery_revision'),
        CheckConstraint('expires_at > activated_at',name='ck_recovery_expiry'),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_mock_accounts.id'),unique=True)
    voucher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('mock_hotspot_vouchers.id'),unique=True)
    entitlement_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('orders.id'))
    package_code: Mapped[str] = mapped_column(String(32))
    quota_total_bytes: Mapped[int] = mapped_column(BigInteger)
    quota_used_bytes: Mapped[int] = mapped_column(BigInteger)
    activated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    voucher_status: Mapped[str] = mapped_column(String(20),default='ACTIVE')
    session_id: Mapped[str] = mapped_column(String(64))
    device_mac: Mapped[str] = mapped_column(String(17))
    bound_mac: Mapped[str | None] = mapped_column(String(17))
    online: Mapped[bool] = mapped_column(default=True)
    traffic_state: Mapped[str] = mapped_column(String(16))
    last_traffic_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    identity_confirmed: Mapped[bool] = mapped_column(default=True)
    revision: Mapped[int] = mapped_column(Integer,default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class SessionRecoveryRequest(Base):
    __tablename__='session_recovery_requests'
    __table_args__=(UniqueConstraint('account_id','request_key',name='uq_recovery_request'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_mock_accounts.id'),index=True)
    voucher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('mock_hotspot_vouchers.id'))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'))
    request_key: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16))
    result: Mapped[str] = mapped_column(String(40))
    http_status: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer)
    retry_after: Mapped[int] = mapped_column(Integer,default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now,index=True)


class SessionRecoveryAudit(Base):
    """Append-only through application APIs; metadata only, no passwords/MAC or raw input."""
    __tablename__='session_recovery_audit'
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('bot_mock_accounts.id'),index=True)
    voucher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('mock_hotspot_vouchers.id'))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'))
    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('session_recovery_requests.id'))
    action: Mapped[str] = mapped_column(String(16))
    result: Mapped[str] = mapped_column(String(40))
    protected_before: Mapped[str | None] = mapped_column(String(64))
    protected_after: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now,index=True)

class VoucherStockBatch(Base):
    __tablename__='voucher_stock_batches'
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    request_key: Mapped[str] = mapped_column(String(80),unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class VoucherInventory(Base):
    """Unused MOCK codes only. Never import already-issued legacy vouchers as stock."""
    __tablename__='voucher_inventory_mock'
    __table_args__=(
        CheckConstraint("status IN ('AVAILABLE','ALLOCATED','DISABLED')",name='ck_inventory_status'),
        CheckConstraint("(status = 'ALLOCATED' AND allocated_order_id IS NOT NULL AND allocated_at IS NOT NULL) OR (status IN ('AVAILABLE','DISABLED') AND allocated_order_id IS NULL AND allocated_at IS NULL)",name='ck_inventory_allocation'),
        CheckConstraint('length(code_ciphertext) >= 100',name='ck_inventory_ciphertext'),
        CheckConstraint('speed_mbps = 5 AND max_devices BETWEEN 1 AND 3 AND quota_mb > 0 AND duration_minutes > 0',name='ck_inventory_profile'),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('voucher_stock_batches.id'))
    package_code: Mapped[str] = mapped_column(String(32),index=True)
    user_group_id: Mapped[int | None] = mapped_column(Integer,nullable=True)
    quota_mb: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    speed_mbps: Mapped[int] = mapped_column(Integer)
    max_devices: Mapped[int] = mapped_column(Integer)
    code_ciphertext: Mapped[str] = mapped_column(Text)
    code_fingerprint: Mapped[str] = mapped_column(String(64),unique=True)
    status: Mapped[str] = mapped_column(String(16),default='AVAILABLE',index=True)
    allocated_order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('orders.id'),unique=True)
    allocated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class VoucherPurchase(Base):
    __tablename__='voucher_purchases'
    __table_args__=(UniqueConstraint('conversation_id','sequence',name='uq_voucher_purchase_sequence'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'),index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('orders.id'),unique=True)
    inventory_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('voucher_inventory_mock.id'),unique=True)
    stage: Mapped[str] = mapped_column(String(32),default='ORDER_CREATED')
    allocation_source: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class InventoryLedger(Base):
    """Metadata-only immutable application ledger; no historical backfill."""
    __tablename__ = 'inventory_ledger'
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    package_code: Mapped[str] = mapped_column(String(32), index=True)
    inventory_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('voucher_inventory_mock.id'))
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('orders.id'), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('mock_provisioning_requests.id'))
    action: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(32), default='MOCK')
    before_status: Mapped[str | None] = mapped_column(String(16))
    after_status: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(64))
    available_count: Mapped[int | None] = mapped_column(Integer)


class InternetPackageCatalog(Base):
    """Migration-managed catalog mirror; application catalog remains authoritative."""
    __tablename__='internet_package_catalog'
    code: Mapped[str] = mapped_column(String(32),primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    price_idr: Mapped[int] = mapped_column(Integer)
    quota_mb: Mapped[int] = mapped_column(Integer)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    max_devices: Mapped[int] = mapped_column(Integer)
    speed_mbps: Mapped[int] = mapped_column(Integer)
    user_group_id: Mapped[int | None] = mapped_column(Integer)
    auth_profile_id: Mapped[str | None] = mapped_column(String(128))
    shared_quota: Mapped[bool] = mapped_column(default=False)
    mock_only: Mapped[bool] = mapped_column(default=False)


# Individual identity readiness tables: no seed users or production issuer.
RuijieIndividuals = Table('ruijie_individuals', Base.metadata,
    Column('id', String(36), primary_key=True), Column('username', String(128), unique=True, nullable=False),
    Column('password_hash', String(256), nullable=False), Column('role', String(16), nullable=False),
    Column('tenant', String(128), nullable=False), Column('network', Integer, nullable=False),
    Column('active', Boolean, nullable=False, server_default=true()),
    Column('auth_epoch', Integer, nullable=False, server_default='0'),
    Column('test_only', Boolean, nullable=False, server_default=true()),
    CheckConstraint("role IN ('operator','approver','executor')", name='ck_ruijie_individual_role'),
    CheckConstraint('test_only = true', name='ck_ruijie_individual_offline'))
RuijieIdentitySessions = Table('ruijie_identity_sessions', Base.metadata,
    Column('digest', String(64), primary_key=True),
    Column('subject', String(36), ForeignKey('ruijie_individuals.id'), nullable=False),
    Column('expires_at', DateTime(timezone=True), nullable=False), Column('auth_epoch', Integer, nullable=False),
    Column('revoked', Boolean, nullable=False, server_default=false()))
RuijieIdentityApprovals = Table('ruijie_identity_approvals', Base.metadata,
    Column('id', String(36), primary_key=True),
    Column('request_session', String(64), ForeignKey('ruijie_identity_sessions.digest'), nullable=False),
    Column('approve_session', String(64), ForeignKey('ruijie_identity_sessions.digest')),
    Column('plan_hash', String(64), nullable=False), Column('expires_at', DateTime(timezone=True), nullable=False),
    Column('consumed', Boolean, nullable=False, server_default=false()),
    Column('executor', String(36), ForeignKey('ruijie_individuals.id')))
RuijieIdentityAudit = Table('ruijie_identity_audit', Base.metadata,
    Column('id', Integer, primary_key=True), Column('timestamp', DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column('subject', String(36), ForeignKey('ruijie_individuals.id')), Column('action', String(16), nullable=False),
    Column('outcome', String(8), nullable=False), Column('reference', String(36)),
    CheckConstraint("action IN ('LOGIN','LOGOUT','REQUEST','APPROVE','CONSUME','REVOKE')", name='ck_ruijie_identity_action'),
    CheckConstraint("outcome IN ('ALLOW','DENY')", name='ck_ruijie_identity_outcome'))
RuijieOfflineTokenCache = Table('ruijie_offline_token_cache', Base.metadata,
    Column('scope', String(64), primary_key=True), Column('ciphertext', Text, nullable=False),
    Column('fence', BigInteger, nullable=False), Column('expires_at', DateTime(timezone=True), nullable=False),
    CheckConstraint("scope = 'fixture-tenant:8141116'", name='ck_ruijie_fake_cache_scope'))


class VoucherTelemetryMock(Base):
    __tablename__='voucher_telemetry_mock'
    voucher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('mock_hotspot_vouchers.id'),primary_key=True)
    payload: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer,default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class NotificationPreference(Base):
    __tablename__='notification_preferences_mock'
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('bot_conversations.id'),primary_key=True)
    operational: Mapped[bool] = mapped_column(Boolean,default=False)
    marketing: Mapped[bool] = mapped_column(Boolean,default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class NotificationJob(Base):
    __tablename__='notification_jobs_mock'
    __table_args__=(CheckConstraint('attempts >= 0 AND attempts <= 3',name='ck_notification_attempts'),
        CheckConstraint("status IN ('SCHEDULED','READY','SENDING','SENT','DELIVERED','FAILED','RETRY_PENDING','CANCELLED','EXPIRED')",name='ck_notification_status'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    dedup_key: Mapped[str] = mapped_column(String(64),unique=True)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('bot_conversations.id'),index=True)
    voucher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('mock_hotspot_vouchers.id'))
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24),default='SCHEDULED',index=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),index=True)
    verified_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer,default=0)
    provider_reference: Mapped[str | None] = mapped_column(String(64),unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(String(64))
    choice: Mapped[str | None] = mapped_column(String(16))
    body_ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


class NetworkObservationMock(Base):
    __tablename__='network_observations_mock'
    id: Mapped[uuid.UUID] = mapped_column(Uuid,primary_key=True,default=uuid.uuid4)
    snapshot_key: Mapped[str] = mapped_column(String(64),unique=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),index=True)
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
