"""RF-11 organization viewer/admin roles

Revision ID: f1a2b3c4d5e6
Revises: a6c39182d740
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: str | Sequence[str] | None = "a6c39182d740"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Roles are VARCHAR and existing values remain untouched.
    pass


def downgrade() -> None:
    connection = op.get_bind()
    for table in ('users', 'organization_memberships'):
        count = connection.execute(sa.text(f"SELECT count(*) FROM {table} WHERE role IN ('viewer', 'organization_admin')")).scalar_one()
        if count:
            raise RuntimeError('Cannot downgrade while RF-11 roles are assigned; resolve accounts explicitly first')
