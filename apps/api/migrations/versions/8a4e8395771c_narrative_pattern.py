"""narrative pattern

Revision ID: 8a4e8395771c
Revises: c0e2a4b6d8f0
Create Date: 2026-12-20 21:03:57.060011

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8a4e8395771c'
down_revision: Union[str, Sequence[str], None] = 'c0e2a4b6d8f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("projects", sa.Column("narrative_pattern", sa.String(length=64), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "narrative_pattern")
