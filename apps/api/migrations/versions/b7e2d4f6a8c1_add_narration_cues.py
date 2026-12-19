"""add narration cues

Revision ID: b7e2d4f6a8c1
Revises: 38bf1a93692f
Create Date: 2026-12-19 15:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7e2d4f6a8c1"
down_revision: str | Sequence[str] | None = "38bf1a93692f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("shots", sa.Column("narration_cues", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("shots", "narration_cues")
