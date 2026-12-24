"""Add account ownership, salary documents and shared expenses."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("app_users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("timezone", sa.String(60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("auth_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("app_users.id"), nullable=False, index=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    for table in ("categories", "cards", "expenses", "payments", "incomes"):
        op.add_column(table, sa.Column("user_id", sa.String(36), nullable=True))
        op.create_foreign_key(f"fk_{table}_user", table, "app_users", ["user_id"], ["id"])
        op.create_index(f"ix_{table}_user_id", table, ["user_id"])
    inspector = sa.inspect(op.get_bind())
    for table, column in (("categories", "name"), ("expenses", "request_key"), ("payments", "request_key")):
        for constraint in inspector.get_unique_constraints(table):
            if constraint["column_names"] == [column]:
                op.drop_constraint(constraint["name"], table, type_="unique")
    op.create_unique_constraint("uq_category_owner_name", "categories", ["user_id", "name"])
    op.create_unique_constraint("uq_expense_owner_key", "expenses", ["user_id", "request_key"])
    op.create_unique_constraint("uq_payment_owner_key", "payments", ["user_id", "request_key"])
    op.add_column("cards", sa.Column("color", sa.String(7), nullable=False, server_default="#166b50"))
    op.add_column("cards", sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.add_column("categories", sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.add_column("incomes", sa.Column("cancelled_at", sa.DateTime(timezone=True)))
    op.add_column("expenses", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("payments", sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True))

    def owned():
        return sa.Column("user_id", sa.String(36), sa.ForeignKey("app_users.id"), nullable=True, index=True)

    op.create_table("salary_history",
        sa.Column("id", sa.String(36), primary_key=True), owned(),
        sa.Column("month", sa.Date, nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("document", sa.LargeBinary),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "month", name="uq_salary_owner_month"),
        sa.CheckConstraint("amount_cents > 0"))
    op.create_table("contacts", sa.Column("id", sa.String(36), primary_key=True), owned(),
                    sa.Column("name", sa.String(60), nullable=False), sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.create_table("shared_expenses",
        sa.Column("id", sa.String(36), primary_key=True), owned(),
        sa.Column("description", sa.String(100), nullable=False),
        sa.Column("expense_date", sa.Date, nullable=False),
        sa.Column("total_cents", sa.BigInteger, nullable=False),
        sa.Column("payer_id", sa.String(36), sa.ForeignKey("contacts.id")),
        sa.Column("expense_id", sa.String(36), sa.ForeignKey("expenses.id"), unique=True),
        sa.Column("mode", sa.String(10), nullable=False), sa.CheckConstraint("total_cents > 0"))
    op.create_table("shares",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("shared_id", sa.String(36), sa.ForeignKey("shared_expenses.id"), nullable=False, index=True),
        sa.Column("contact_id", sa.String(36), sa.ForeignKey("contacts.id")),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False), sa.CheckConstraint("amount_cents > 0"))
    op.create_table("settlements",
        sa.Column("id", sa.String(36), primary_key=True), owned(),
        sa.Column("share_id", sa.String(36), sa.ForeignKey("shares.id"), nullable=False, index=True),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("settled_at", sa.Date, nullable=False), sa.Column("reversed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("amount_cents > 0"))
    op.create_table("audit_events",
        sa.Column("id", sa.String(36), primary_key=True), owned(),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(36), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    raise RuntimeError("Restaure um backup anterior para reverter a migração de contas com segurança.")
