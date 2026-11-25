"""SQLAlchemy ORM models. Schema changes must ship with an Alembic migration."""

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

PROFILE_STATUSES = ("pending", "running", "ready", "insufficient_source", "failed", "superseded")


class Base(DeclarativeBase):
    pass


class Paper(Base):
    """Canonical paper record. Factual fields come only from the metadata source (OpenAlex)."""

    __tablename__ = "papers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    openalex_id: Mapped[str] = mapped_column(String(32), unique=True)
    doi: Mapped[str | None] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(Text)
    title_key: Mapped[str] = mapped_column(String(512), index=True)
    authors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    publication_year: Mapped[int | None] = mapped_column(Integer)
    publication_date: Mapped[date | None] = mapped_column(Date)
    venue: Mapped[str | None] = mapped_column(Text)
    abstract: Mapped[str | None] = mapped_column(Text)
    topics: Mapped[list[str]] = mapped_column(JSONB, default=list)
    source_url: Mapped[str] = mapped_column(Text)
    open_access_url: Mapped[str | None] = mapped_column(Text)
    is_open_access: Mapped[bool] = mapped_column(Boolean, default=False)
    cited_by_count: Mapped[int] = mapped_column(Integer, default=0)
    work_type: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str | None] = mapped_column(String(16))
    is_retracted: Mapped[bool] = mapped_column(Boolean, default=False)
    referenced_work_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    metadata_source: Mapped[str] = mapped_column(String(32), default="openalex")
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        Index("uq_papers_doi", "doi", unique=True, postgresql_where=text("doi IS NOT NULL")),
    )


class PaperProfile(Base):
    """A versioned, cached AI profile for a paper. Doubles as the worker's job queue.

    One row per (paper, generator_version, input_hash): re-running a search never
    enqueues duplicate generation work, and changed inputs produce a new row.
    """

    __tablename__ = "paper_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), index=True
    )
    generator_version: Mapped[str] = mapped_column(String(32))
    input_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    source_basis: Mapped[str | None] = mapped_column(String(24))
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    grounding_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "paper_id", "generator_version", "input_hash", name="uq_profile_paper_version_input"
        ),
        CheckConstraint(
            "status IN ('pending','running','ready','insufficient_source','failed','superseded')",
            name="ck_profile_status",
        ),
        Index("ix_profiles_queue", "status", "next_attempt_at"),
    )


class SearchLog(Base):
    """What was served for a search, for later offline evaluation. Not linked to a user."""

    __tablename__ = "search_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    query: Mapped[str] = mapped_column(Text)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    algorithm_version: Mapped[str] = mapped_column(String(32))
    served_paper_ids: Mapped[list[str]] = mapped_column(JSONB)
    source_total: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


EMBEDDING_DIM = 768  # nomic-embed-text; a different model needs a migration.


class PaperEmbedding(Base):
    """Cached document embedding for a paper (one per paper; replaced when model/text change)."""

    __tablename__ = "paper_embeddings"

    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(64))
    text_hash: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index(
            "ix_paper_embeddings_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class DeckLog(Base):
    """What a recommendation deck served and why, for offline evaluation.

    Holds no user identifier and no swipe history: only counts of the history the app
    sent, plus each served paper's position, score and features.
    """

    __tablename__ = "deck_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    algorithm_version: Mapped[str] = mapped_column(String(64))
    query: Mapped[str | None] = mapped_column(Text)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    candidate_count: Mapped[int] = mapped_column(Integer, default=0)
    served: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OpenAlexCache(Base):
    """Raw OpenAlex responses keyed by request, with an expiry (see ingestion/cache.py)."""

    __tablename__ = "openalex_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    path: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AbstractRescue(Base):
    """An abstract recovered for a paper OpenAlex has none for (see ingestion/fulltext.py).

    Kept apart from ``papers`` so OpenAlex fields stay exactly as OpenAlex sent them, and
    so a lookup that found nothing is not repeated.
    """

    __tablename__ = "abstract_rescues"

    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16))  # found | not_found | retry
    abstract: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(32))  # semantic_scholar | pdf
    source_url: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    report: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
