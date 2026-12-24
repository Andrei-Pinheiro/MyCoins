"""Store an optional card limit."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cards", sa.Column("limit_cents", sa.BigInteger(), nullable=True))


def downgrade():
    op.drop_column("cards", "limit_cents")
