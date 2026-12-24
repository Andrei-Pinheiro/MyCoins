"""Record invoice payments and optional receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("invoice_payments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("app_users.id"), nullable=True),
        sa.Column("card_id", sa.String(36), sa.ForeignKey("cards.id"), nullable=False),
        sa.Column("month", sa.Date, nullable=False),
        sa.Column("paid_at", sa.Date, nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("request_key", sa.String(100)),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("receipt", sa.LargeBinary),
        sa.Column("receipt_type", sa.String(30)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "request_key", name="uq_invoice_payment_key"),
        sa.CheckConstraint("amount_cents > 0"))
    op.create_index("ix_invoice_payments_user_id", "invoice_payments", ["user_id"])
    op.create_index("ix_invoice_payments_card_id", "invoice_payments", ["card_id"])
    op.add_column("payments", sa.Column("invoice_payment_id", sa.String(36), nullable=True))
    op.create_foreign_key("fk_payments_invoice_payment", "payments", "invoice_payments",
                          ["invoice_payment_id"], ["id"])


def downgrade():
    raise RuntimeError("Restaure um backup anterior para reverter esta migração com segurança.")
