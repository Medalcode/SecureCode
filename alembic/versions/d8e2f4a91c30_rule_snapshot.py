"""Preserve the definition used for each evaluation."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "d8e2f4a91c30"
down_revision = "c0de1234ab56"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("evaluation_records", sa.Column("rule_snapshot", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True))


def downgrade() -> None:
    op.drop_column("evaluation_records", "rule_snapshot")
