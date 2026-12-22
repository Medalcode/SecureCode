"""Merge RF-11 organization roles head and Webpay billing upgrades head."""

from collections.abc import Sequence

revision: str = "b9c8d7e6f5a4"
down_revision: str | Sequence[str] | None = ("f1a2b3c4d5e6", "a1b2c3d4e5f7")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
