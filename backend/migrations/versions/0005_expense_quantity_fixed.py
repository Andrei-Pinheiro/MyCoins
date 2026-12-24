"""Add grouped purchase quantity and recurring-expense classification."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("expenses", sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("expenses", sa.Column("unit_amount_cents", sa.BigInteger(), nullable=True))
    op.add_column("expenses", sa.Column("is_fixed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE expenses SET unit_amount_cents = total_cents WHERE unit_amount_cents IS NULL")
    op.alter_column("expenses", "unit_amount_cents", existing_type=sa.BigInteger(), nullable=False)
    op.create_check_constraint("ck_expenses_quantity_range", "expenses", "quantity BETWEEN 1 AND 1000")
    op.create_check_constraint("ck_expenses_unit_total", "expenses", "unit_amount_cents > 0 AND total_cents = unit_amount_cents * quantity")


def downgrade():
    op.drop_constraint("ck_expenses_unit_total", "expenses", type_="check")
    op.drop_constraint("ck_expenses_quantity_range", "expenses", type_="check")
    op.drop_column("expenses", "is_fixed")
    op.drop_column("expenses", "unit_amount_cents")
    op.drop_column("expenses", "quantity")
