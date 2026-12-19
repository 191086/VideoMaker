"""add shot layout and locked elements

Revision ID: c3f8a2d4e6b7
Revises: b7e2d4f6a8c1
Create Date: 2026-12-19 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3f8a2d4e6b7"
down_revision: str | Sequence[str] | None = "b7e2d4f6a8c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("shots", sa.Column("layout", sa.JSON(), nullable=True))
    op.add_column("shots", sa.Column("locked_elements", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("shots", "locked_elements")
    op.drop_column("shots", "layout")
