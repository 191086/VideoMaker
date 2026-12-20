"""add metric events

Revision ID: c0e2a4b6d8f0
Revises: b8d2f4a6c0e8
Create Date: 2026-12-20 20:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c0e2a4b6d8f0"
down_revision: str | Sequence[str] | None = "b8d2f4a6c0e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "metric_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), index=True),
        sa.Column("shot_id", sa.String(length=36), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False, index=True),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("metric_events")
