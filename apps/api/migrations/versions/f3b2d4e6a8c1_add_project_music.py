"""add project music

Revision ID: f3b2d4e6a8c1
Revises: e7a1b3d5f9c2
Create Date: 2026-12-20 17:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3b2d4e6a8c1"
down_revision: str | Sequence[str] | None = "e7a1b3d5f9c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("projects", sa.Column("music", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "music")
