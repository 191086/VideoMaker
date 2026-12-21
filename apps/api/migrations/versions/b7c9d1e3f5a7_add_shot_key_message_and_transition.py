"""add shot key_message and transition

Revision ID: b7c9d1e3f5a7
Revises: a6b8c0d2e4f6
Create Date: 2026-12-20 01:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c9d1e3f5a7"
down_revision: str | Sequence[str] | None = "a6b8c0d2e4f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # 脚本（PRD §5.2.3）要求每个镜头有「本镜头核心知识点」与「转场方式」。
    op.add_column("shots", sa.Column("key_message", sa.Text(), nullable=True))
    op.add_column("shots", sa.Column("transition", sa.String(length=16), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("shots", "transition")
    op.drop_column("shots", "key_message")
