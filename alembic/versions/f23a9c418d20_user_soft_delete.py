"""Add recoverable user archival without deleting audit records."""
from alembic import op
import sqlalchemy as sa

revision = 'f23a9c418d20'
down_revision = 'd8e2f4a91c30'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'deleted_at')
