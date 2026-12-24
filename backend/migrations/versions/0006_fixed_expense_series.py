"""Link monthly fixed-expense occurrences to their original expense."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("expenses", sa.Column("recurrence_root_id", sa.String(36), nullable=True))
    op.create_foreign_key("fk_expenses_recurrence_root", "expenses", "expenses", ["recurrence_root_id"], ["id"])
    op.create_index("ix_expenses_recurrence_root_id", "expenses", ["recurrence_root_id"])


def downgrade():
    op.drop_index("ix_expenses_recurrence_root_id", table_name="expenses")
    op.drop_constraint("fk_expenses_recurrence_root", "expenses", type_="foreignkey")
    op.drop_column("expenses", "recurrence_root_id")
