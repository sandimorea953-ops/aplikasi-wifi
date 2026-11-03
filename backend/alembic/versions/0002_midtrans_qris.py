"""Persistent QRIS reservation and verified payment events; preserve existing rows."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("payments") as batch:
        batch.alter_column("external_transaction_id", existing_type=sa.String(128), nullable=True)
        batch.add_column(sa.Column("merchant_order_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("qr_code_url", sa.Text(), nullable=True))
        batch.create_unique_constraint("uq_payment_merchant_order_id", ["merchant_order_id"])
    op.create_table(
        "payment_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("payment_id", sa.Uuid(), sa.ForeignKey("payments.id"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("verified_status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("payment_id", "fingerprint", name="uq_payment_event"),
    )


def downgrade():
    # Refuse a lossy rollback while reserved payments still lack provider IDs.
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT count(*) FROM payments WHERE external_transaction_id IS NULL")):
        raise RuntimeError("Reconcile reserved payments before downgrade")
    op.drop_table("payment_events")
    with op.batch_alter_table("payments") as batch:
        batch.drop_constraint("uq_payment_merchant_order_id", type_="unique")
        batch.drop_column("qr_code_url")
        batch.drop_column("merchant_order_id")
        batch.alter_column("external_transaction_id", existing_type=sa.String(128), nullable=False)
