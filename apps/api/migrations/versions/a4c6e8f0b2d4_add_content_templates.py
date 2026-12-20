"""add content templates and project template key

Revision ID: a4c6e8f0b2d4
Revises: f3b2d4e6a8c1
Create Date: 2026-12-20 18:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4c6e8f0b2d4"
down_revision: str | Sequence[str] | None = "f3b2d4e6a8c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "content_templates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("structure", sa.JSON(), nullable=False),
        sa.Column("hook", sa.Text(), nullable=True),
        sa.Column("hint", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.add_column("projects", sa.Column("template_key", sa.String(length=160), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("projects", "template_key")
    op.drop_table("content_templates")
