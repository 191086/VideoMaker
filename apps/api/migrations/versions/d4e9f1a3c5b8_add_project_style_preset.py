"""add project style preset

Revision ID: d4e9f1a3c5b8
Revises: c3f8a2d4e6b7
Create Date: 2026-12-19 18:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e9f1a3c5b8"
down_revision: str | Sequence[str] | None = "c3f8a2d4e6b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("projects", sa.Column("style_preset", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "style_preset")
