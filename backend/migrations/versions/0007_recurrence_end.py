"""Persist the first month excluded from a fixed-expense series."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("expenses", sa.Column("recurrence_end", sa.Date(), nullable=True))
    # Version 0.6.1 marked the occurrence where a series stopped as non-fixed.
    op.execute("""UPDATE expenses AS root SET recurrence_end = (
        SELECT (date_trunc('month', min(child.purchase_date)) + interval '1 month')::date
        FROM expenses AS child WHERE (child.id = root.id OR child.recurrence_root_id = root.id)
        AND child.is_fixed = false AND child.cancelled_at IS NULL
    ) WHERE root.recurrence_root_id IS NULL AND root.is_fixed = true""")


def downgrade():
    op.drop_column("expenses", "recurrence_end")
