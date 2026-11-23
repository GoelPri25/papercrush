"""Cache OpenAlex responses (OpenAlex meters requests per day).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "openalex_cache",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("path", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_openalex_cache_expires_at", "openalex_cache", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_openalex_cache_expires_at", table_name="openalex_cache")
    op.drop_table("openalex_cache")
