"""add project source and brief

Revision ID: c9d0e2f4a6b8
Revises: b7c9d1e3f5a7
Create Date: 2026-12-20 03:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c9d0e2f4a6b8"
down_revision: str | Sequence[str] | None = "b7c9d1e3f5a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # 内容输入（PRD §5.2.1）：原始输入与从中提取的创作要求（含各字段的来源：显式给出 / AI 推断）。
    op.add_column("projects", sa.Column("source_kind", sa.String(length=16), nullable=True))
    op.add_column("projects", sa.Column("source_content", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("brief", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "brief")
    op.drop_column("projects", "source_content")
    op.drop_column("projects", "source_kind")
