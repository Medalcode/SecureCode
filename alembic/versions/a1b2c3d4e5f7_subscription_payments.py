"""Add durable subscription payment transactions table for Webpay Sandbox upgrades."""

from alembic import op
import sqlalchemy as sa


revision = "a1b2c3d4e5f7"
down_revision = "d8e2f4a91c30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    expected_columns = {
        "id", "organization_id", "user_id", "from_plan_id", "to_plan_id",
        "amount_clp", "currency", "provider", "environment", "is_sandbox",
        "buy_order", "session_id", "provider_token", "status",
        "authorization_code", "response_code", "provider_status",
        "applied_at", "failure_reason", "created_at", "updated_at",
    }
    if inspector.has_table("subscription_payment_transactions"):
        existing_columns = {c["name"] for c in inspector.get_columns("subscription_payment_transactions")}
        missing = expected_columns - existing_columns
        if missing:
            raise RuntimeError(
                f"Existing subscription_payment_transactions table is missing columns: {sorted(missing)}"
            )
        return

    op.create_table(
        "subscription_payment_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("from_plan_id", sa.String(length=32), nullable=False),
        sa.Column("to_plan_id", sa.String(length=32), nullable=False),
        sa.Column("amount_clp", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="CLP", nullable=False),
        sa.Column("provider", sa.String(length=32), server_default="webpay_plus_sandbox", nullable=False),
        sa.Column("environment", sa.String(length=24), server_default="sandbox", nullable=False),
        sa.Column("is_sandbox", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("buy_order", sa.String(length=32), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("provider_token", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="CREATED", nullable=False),
        sa.Column("authorization_code", sa.String(length=32), nullable=True),
        sa.Column("response_code", sa.Integer(), nullable=True),
        sa.Column("provider_status", sa.String(length=64), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("buy_order", name="uq_sub_payment_buy_order"),
        sa.UniqueConstraint("provider_token", name="uq_sub_payment_provider_token"),
    )
    op.create_index(
        "ix_sub_payment_org_created",
        "subscription_payment_transactions",
        ["organization_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_sub_payment_owner_created",
        "subscription_payment_transactions",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_sub_payment_status",
        "subscription_payment_transactions",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_sub_payment_status", table_name="subscription_payment_transactions")
    op.drop_index("ix_sub_payment_owner_created", table_name="subscription_payment_transactions")
    op.drop_index("ix_sub_payment_org_created", table_name="subscription_payment_transactions")
    op.drop_table("subscription_payment_transactions")
