"""add scene version layout and note

Revision ID: f2b8c4d6e1a7
Revises: e5a1f7b3c9d2
Create Date: 2026-12-19 23:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2b8c4d6e1a7"
down_revision: str | Sequence[str] | None = "e5a1f7b3c9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # 版本快要能完整还原一个分镜：layout 是语义编辑的原始槽位，note 是这次修改的说明（AI 指令等）。
    op.add_column("scene_versions", sa.Column("layout", sa.JSON(), nullable=True))
    op.add_column("scene_versions", sa.Column("note", sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("scene_versions", "note")
    op.drop_column("scene_versions", "layout")
