"""add shot voice style and rate

Revision ID: d6f0a2c4e8b9
Revises: c9d0e2f4a6b8
Create Date: 2026-12-20 13:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d6f0a2c4e8b9"
down_revision: str | Sequence[str] | None = "c9d0e2f4a6b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("shots", sa.Column("voice_style", sa.String(length=32), nullable=True))
    op.add_column("shots", sa.Column("voice_rate", sa.String(length=8), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("shots", "voice_rate")
    op.drop_column("shots", "voice_style")
