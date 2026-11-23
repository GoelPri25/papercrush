"""Paper persistence with cross-batch deduplication (OpenAlex id -> DOI -> title key)."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from papercrush.ingestion.dedupe import MAX_YEAR_GAP, MIN_TITLE_KEY_LEN, dois_conflict
from papercrush.ingestion.domain import NormalizedPaper
from papercrush.models import Paper

logger = logging.getLogger(__name__)


def find_existing(session: Session, paper: NormalizedPaper) -> Paper | None:
    found = session.scalar(select(Paper).where(Paper.openalex_id == paper.openalex_id))
    if found:
        return found
    if paper.doi:
        found = session.scalar(select(Paper).where(Paper.doi == paper.doi))
        if found:
            return found
    if len(paper.title_key) >= MIN_TITLE_KEY_LEN:
        candidates = session.scalars(select(Paper).where(Paper.title_key == paper.title_key)).all()
        for candidate in candidates:
            if dois_conflict(paper.doi, candidate.doi):
                continue
            if (
                candidate.publication_year is None
                or paper.publication_year is None
                or abs(candidate.publication_year - paper.publication_year) <= MAX_YEAR_GAP
            ):
                return candidate
    return None


def _apply(row: Paper, paper: NormalizedPaper, *, is_new: bool) -> None:
    # The canonical OpenAlex id of an existing row is kept stable; other fields refresh.
    if is_new:
        row.openalex_id = paper.openalex_id
    row.doi = paper.doi or row.doi
    row.title = paper.title
    row.title_key = paper.title_key
    row.authors = [a.model_dump() for a in paper.authors] or (row.authors or [])
    row.publication_year = paper.publication_year or row.publication_year
    row.publication_date = paper.publication_date or row.publication_date
    row.venue = paper.venue or row.venue
    # Never drop an abstract we already have because a later record lacks it.
    row.abstract = paper.abstract or row.abstract
    row.topics = paper.topics or (row.topics or [])
    row.source_url = paper.source_url
    row.open_access_url = paper.open_access_url or row.open_access_url
    row.is_open_access = paper.is_open_access
    row.cited_by_count = max(paper.cited_by_count, row.cited_by_count or 0)
    row.work_type = paper.work_type or row.work_type
    row.language = paper.language or row.language
    row.is_retracted = paper.is_retracted
    row.referenced_work_ids = paper.referenced_work_ids or (row.referenced_work_ids or [])
    row.metadata_source = "openalex"
    row.source_updated_at = paper.source_updated_at
    row.retrieved_at = datetime.now(UTC)


def upsert_paper(session: Session, paper: NormalizedPaper) -> Paper:
    existing = find_existing(session, paper)
    if existing is not None:
        _apply(existing, paper, is_new=False)
        try:
            with session.begin_nested():
                session.flush()
        except IntegrityError:
            # DOI now collides with another row; keep the old DOI rather than fail the search.
            session.refresh(existing)
            logger.warning("paper.upsert.doi_conflict", extra={"paper_id": str(existing.id)})
        return existing

    row = Paper(id=uuid.uuid4())
    _apply(row, paper, is_new=True)
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        # Concurrent insert of the same paper by another request: use the winner's row.
        if row in session:
            session.expunge(row)
        winner = find_existing(session, paper)
        if winner is None:
            raise
        return winner
    return row


def upsert_papers(session: Session, papers: list[NormalizedPaper]) -> list[Paper]:
    rows: list[Paper] = []
    seen: set[uuid.UUID] = set()
    for paper in papers:
        row = upsert_paper(session, paper)
        if row.id not in seen:  # two inputs can resolve to one stored paper
            seen.add(row.id)
            rows.append(row)
    return rows
