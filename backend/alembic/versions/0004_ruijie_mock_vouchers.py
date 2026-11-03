"""Encrypted mock vouchers and mock-only credential delivery outbox."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("mock_hotspot_vouchers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("mock_provisioning_requests.id"), nullable=False),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("password_ciphertext", sa.Text(), nullable=False),
        sa.Column("package_code", sa.String(32), nullable=False),
        sa.Column("user_group_id", sa.Integer(), nullable=False),
        sa.Column("quota_mb", sa.Integer(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("speed_mbps", sa.Integer(), nullable=False),
        sa.Column("max_devices", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("order_id", name="uq_mock_voucher_order"),
        sa.UniqueConstraint("job_id", name="uq_mock_voucher_job"),
        sa.UniqueConstraint("username", name="uq_mock_voucher_username"),
        sa.CheckConstraint("length(password_ciphertext) >= 100", name="ck_mock_voucher_ciphertext"),
        sa.CheckConstraint("speed_mbps = 5 AND max_devices = 1", name="ck_mock_voucher_limits"),
        sa.CheckConstraint("quota_mb > 0 AND duration_minutes > 0", name="ck_mock_voucher_positive"))
    op.create_table("mock_credential_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("voucher_id", sa.Uuid(), sa.ForeignKey("mock_hotspot_vouchers.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("receipt", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("voucher_id", name="uq_mock_delivery_voucher"),
        sa.UniqueConstraint("receipt", name="uq_mock_delivery_receipt"))


def downgrade():
    op.drop_table("mock_credential_deliveries")
    op.drop_table("mock_hotspot_vouchers")
