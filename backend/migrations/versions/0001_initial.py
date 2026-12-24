"""Create financial tables and default categories."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("categories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("color", sa.String(7), nullable=False),
        sa.Column("icon", sa.String(30), nullable=False))
    op.create_table("cards",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("issuer", sa.String(30), nullable=False),
        sa.Column("last_four", sa.String(4), nullable=False),
        sa.Column("closing_day", sa.Integer, nullable=False),
        sa.Column("due_day", sa.Integer, nullable=False),
        sa.CheckConstraint("closing_day BETWEEN 1 AND 31"),
        sa.CheckConstraint("due_day BETWEEN 1 AND 31"))
    op.create_table("expenses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("description", sa.String(100), nullable=False),
        sa.Column("category_id", sa.String(36), sa.ForeignKey("categories.id"), nullable=False),
        sa.Column("card_id", sa.String(36), sa.ForeignKey("cards.id")),
        sa.Column("purchase_date", sa.Date, nullable=False),
        sa.Column("total_cents", sa.BigInteger, nullable=False),
        sa.Column("installment_count", sa.Integer, nullable=False),
        sa.Column("request_key", sa.String(100), unique=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("total_cents > 0"),
        sa.CheckConstraint("installment_count BETWEEN 1 AND 360"))
    op.create_table("installments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("expense_id", sa.String(36), sa.ForeignKey("expenses.id"), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("paid_cents", sa.BigInteger, nullable=False),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.UniqueConstraint("expense_id", "number"),
        sa.CheckConstraint("amount_cents > 0"),
        sa.CheckConstraint("paid_cents >= 0 AND paid_cents <= amount_cents"))
    op.create_table("payments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("installment_id", sa.String(36), sa.ForeignKey("installments.id"), nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("paid_at", sa.Date, nullable=False),
        sa.Column("request_key", sa.String(100), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_cents > 0"))
    op.create_index("ix_payments_installment_id", "payments", ["installment_id"])
    op.create_table("incomes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("description", sa.String(100), nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("income_date", sa.Date, nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.CheckConstraint("amount_cents > 0"),
        sa.CheckConstraint("type IN ('salary', 'other')"))
    categories = sa.table("categories", sa.column("id", sa.String), sa.column("name", sa.String),
                          sa.column("color", sa.String), sa.column("icon", sa.String))
    op.bulk_insert(categories, [
        {"id": f"00000000-0000-4000-8000-{i:012d}", "name": name, "color": color, "icon": icon}
        for i, (name, color, icon) in enumerate([
            ("Alimentação", "#16856d", "utensils"), ("Moradia", "#5866b3", "home"),
            ("Transporte", "#d69535", "car"), ("Lazer", "#ad6599", "sparkles"),
            ("Outros", "#84928b", "tag"),
        ], 1)
    ])


def downgrade():
    for table in ("incomes", "payments", "installments", "expenses", "cards", "categories"):
        op.drop_table(table)
