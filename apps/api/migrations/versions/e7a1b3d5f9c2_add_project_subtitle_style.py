"""add project subtitle style

Revision ID: e7a1b3d5f9c2
Revises: d6f0a2c4e8b9
Create Date: 2026-12-20 14:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7a1b3d5f9c2"
down_revision: str | Sequence[str] | None = "d6f0a2c4e8b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("projects", sa.Column("subtitle_style", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "subtitle_style")
