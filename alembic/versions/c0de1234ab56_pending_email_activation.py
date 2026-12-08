"""Distinguish pending activation from administrative deactivation.

Revision ID: c0de1234ab56
Revises: ab12cd34ef56
"""
from alembic import op
import sqlalchemy as sa

revision = "c0de1234ab56"
down_revision = "ab12cd34ef56"
branch_labels = None
depends_on = None


def upgrade():
    # Existing inactive accounts are ambiguous; never infer permission to reactivate.
    op.add_column("users", sa.Column("pending_email_activation", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("users", "pending_email_activation")
