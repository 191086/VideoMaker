"""add project description, cover and duration

Revision ID: e5a1f7b3c9d2
Revises: d4e9f1a3c5b8
Create Date: 2026-12-19 22:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5a1f7b3c9d2"
down_revision: str | Sequence[str] | None = "d4e9f1a3c5b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("projects", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("cover_key", sa.String(length=512), nullable=True))
    op.add_column("projects", sa.Column("duration", sa.Float(), nullable=False, server_default="0"))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "duration")
    op.drop_column("projects", "cover_key")
    op.drop_column("projects", "description")
