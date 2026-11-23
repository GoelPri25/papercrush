"""Initial ingestion schema: papers, paper_profiles (cache + job queue), search_logs.

Revision ID: 0001
Revises:
Create Date: 2026-11-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "papers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("openalex_id", sa.String(32), nullable=False, unique=True),
        sa.Column("doi", sa.String(255), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("title_key", sa.String(512), nullable=False),
        sa.Column("authors", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("publication_year", sa.Integer(), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("venue", sa.Text(), nullable=True),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("topics", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("open_access_url", sa.Text(), nullable=True),
        sa.Column("is_open_access", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cited_by_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("work_type", sa.String(64), nullable=True),
        sa.Column("language", sa.String(16), nullable=True),
        sa.Column("is_retracted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("metadata_source", sa.String(32), nullable=False, server_default="openalex"),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "retrieved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        *_timestamps(),
    )
    op.create_index("ix_papers_title_key", "papers", ["title_key"])
    op.create_index(
        "uq_papers_doi", "papers", ["doi"], unique=True, postgresql_where=sa.text("doi IS NOT NULL")
    )

    op.create_table(
        "paper_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "paper_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("generator_version", sa.String(32), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("source_basis", sa.String(24), nullable=True),
        sa.Column("provider", sa.String(32), nullable=True),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=True),
        sa.Column("content", postgresql.JSONB(), nullable=True),
        sa.Column("grounding_report", postgresql.JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint(
            "paper_id", "generator_version", "input_hash", name="uq_profile_paper_version_input"
        ),
        sa.CheckConstraint(
            "status IN ('pending','running','ready','insufficient_source','failed','superseded')",
            name="ck_profile_status",
        ),
    )
    op.create_index("ix_paper_profiles_paper_id", "paper_profiles", ["paper_id"])
    op.create_index("ix_profiles_queue", "paper_profiles", ["status", "next_attempt_at"])

    op.create_table(
        "search_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("algorithm_version", sa.String(32), nullable=False),
        sa.Column("served_paper_ids", postgresql.JSONB(), nullable=False),
        sa.Column("source_total", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("search_logs")
    op.drop_index("ix_profiles_queue", table_name="paper_profiles")
    op.drop_index("ix_paper_profiles_paper_id", table_name="paper_profiles")
    op.drop_table("paper_profiles")
    op.drop_index("uq_papers_doi", table_name="papers")
    op.drop_index("ix_papers_title_key", table_name="papers")
    op.drop_table("papers")
