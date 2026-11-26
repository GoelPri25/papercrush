"""Postgres-backed job queue for profile generation, built on ``paper_profiles``.

- enqueue: INSERT ... ON CONFLICT DO NOTHING on (paper, generator_version, input_hash),
  so repeated searches never create duplicate work or regenerate cached profiles.
- claim: SELECT ... FOR UPDATE SKIP LOCKED, so several workers never take the same job.
- stale RUNNING jobs (crashed worker) are returned to PENDING after a timeout.
"""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from papercrush.models import AbstractRescue, Paper, PaperProfile
from papercrush.profiles.generator import GenerationResult, compute_input_hash
from papercrush.profiles.schema import (
    GENERATOR_VERSION,
    PROMPT_VERSION,
    PaperSnapshot,
    ProfileStatus,
)


def snapshot(paper: Paper, rescue: AbstractRescue | None = None) -> PaperSnapshot:
    """What a generator sees. With a found ``rescue`` (and no OpenAlex abstract), the
    recovered abstract stands in, marked with where it came from."""
    snap = PaperSnapshot(
        paper_id=str(paper.id),
        title=paper.title,
        abstract=paper.abstract,
        publication_year=paper.publication_year,
        venue=paper.venue,
        work_type=paper.work_type,
        topics=list(paper.topics or []),
        openalex_id=paper.openalex_id,
        referenced_work_ids=list(paper.referenced_work_ids or []),
    )
    if rescue is not None and rescue.status == "found" and rescue.abstract and not paper.abstract:
        snap = snap.model_copy(
            update={
                "abstract": rescue.abstract,
                "abstract_source": rescue.source,
                "abstract_url": rescue.source_url,
            }
        )
    return snap


def save_rescue(session: Session, paper_id: uuid.UUID, result: Any) -> AbstractRescue:
    """Store a ``fulltext.Rescued`` outcome (one row per paper, attempts counted)."""
    row = session.get(AbstractRescue, paper_id)
    if row is None:
        row = AbstractRescue(paper_id=paper_id, attempts=0)
        session.add(row)
    row.status = result.status
    row.abstract = result.abstract
    row.source = result.source
    row.source_url = result.url
    row.page = result.page
    row.report = result.as_dict()
    row.attempts = (row.attempts or 0) + 1
    return row


def needs_rescue(row: AbstractRescue | None, max_attempts: int) -> bool:
    return row is None or (row.status == "retry" and row.attempts < max_attempts)


def requeue_metadata_only(session: Session, max_attempts: int) -> int:
    """Send metadata-only profiles back to the queue when their abstract has not been
    looked for yet, so cards made before the rescue existed get a second chance."""
    tried = select(AbstractRescue.paper_id).where(
        (AbstractRescue.status != "retry") | (AbstractRescue.attempts >= max_attempts)
    )
    result = session.execute(
        update(PaperProfile)
        .where(
            PaperProfile.status == ProfileStatus.INSUFFICIENT_SOURCE.value,
            PaperProfile.generator_version == GENERATOR_VERSION,
            PaperProfile.paper_id.not_in(tried),
        )
        .values(status=ProfileStatus.PENDING.value, attempts=0, next_attempt_at=func.now())
        .returning(PaperProfile.id)
    )
    return len(result.all())


def enqueue_profiles(session: Session, papers: Iterable[Paper], provider: str, model: str) -> int:
    """Queue profiles in the given order: the worker claims oldest first, so the first
    card of a deck is written first (timestamps differ by a microsecond to keep order)."""
    base = datetime.now(UTC)
    rows = [
        {
            "id": uuid.uuid4(),
            "paper_id": p.id,
            "generator_version": GENERATOR_VERSION,
            "input_hash": compute_input_hash(snapshot(p), provider, model),
            "status": ProfileStatus.PENDING.value,
            "attempts": 0,
            "created_at": base + timedelta(microseconds=i),
        }
        for i, p in enumerate(papers)
    ]
    if not rows:
        return 0
    stmt = (
        insert(PaperProfile)
        .values(rows)
        .on_conflict_do_nothing(constraint="uq_profile_paper_version_input")
        .returning(PaperProfile.id)
    )
    return len(session.execute(stmt).all())


def latest_profiles(session: Session, paper_ids: list[uuid.UUID]) -> dict[uuid.UUID, PaperProfile]:
    """Newest profile row of the current generator version for each paper."""
    if not paper_ids:
        return {}
    stmt = (
        select(PaperProfile)
        .where(
            PaperProfile.paper_id.in_(paper_ids),
            PaperProfile.generator_version == GENERATOR_VERSION,
        )
        .ext(distinct_on(PaperProfile.paper_id))
        .order_by(PaperProfile.paper_id, PaperProfile.created_at.desc())
    )
    return {p.paper_id: p for p in session.scalars(stmt)}


def requeue_stale(session: Session, stale_after_s: int) -> int:
    cutoff = datetime.now(UTC) - timedelta(seconds=stale_after_s)
    result = session.execute(
        update(PaperProfile)
        .where(PaperProfile.status == ProfileStatus.RUNNING.value, PaperProfile.locked_at < cutoff)
        .values(status=ProfileStatus.PENDING.value, locked_at=None)
        .returning(PaperProfile.id)
    )
    return len(result.all())


def claim_jobs(session: Session, batch_size: int) -> list[PaperProfile]:
    now = datetime.now(UTC)
    jobs = list(
        session.scalars(
            select(PaperProfile)
            .where(
                PaperProfile.status == ProfileStatus.PENDING.value,
                PaperProfile.next_attempt_at <= now,
            )
            .order_by(PaperProfile.created_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    for job in jobs:
        job.status = ProfileStatus.RUNNING.value
        job.locked_at = now
        job.attempts += 1
    return jobs


def mark_complete(job: PaperProfile, result: GenerationResult) -> None:
    job.status = result.status.value
    job.content = result.personality.model_dump(mode="json")
    job.source_basis = result.source_coverage.value
    job.provider = result.provider
    job.model = result.model
    job.prompt_version = None if result.provider is None else PROMPT_VERSION
    job.grounding_report = result.grounding_report
    job.error = None
    job.locked_at = None
    job.completed_at = datetime.now(UTC)


def mark_failed(job: PaperProfile, error: str, *, retryable: bool, max_attempts: int) -> None:
    job.error = error[:2000]
    job.locked_at = None
    if retryable and job.attempts < max_attempts:
        job.status = ProfileStatus.PENDING.value
        job.next_attempt_at = datetime.now(UTC) + timedelta(seconds=30 * 2 ** (job.attempts - 1))
    else:
        job.status = ProfileStatus.FAILED.value
        job.completed_at = datetime.now(UTC)


def mark_superseded(job: PaperProfile) -> None:
    job.status = ProfileStatus.SUPERSEDED.value
    job.locked_at = None
    job.completed_at = datetime.now(UTC)


# ---- fact sheets (second, LLM stage on ready profiles) ----------------------------------
# The state lives in the profile content (``facts_status``), so no new table is needed:
# pending -> running -> ready | unavailable (retries go back to pending).


def _facts_rows(session: Session, state: str, limit: int) -> list[PaperProfile]:
    return list(
        session.scalars(
            select(PaperProfile)
            .where(
                PaperProfile.status == ProfileStatus.READY.value,
                PaperProfile.generator_version == GENERATOR_VERSION,
                PaperProfile.content["facts_status"].astext == state,
            )
            # Cards the app is showing right now first (most recently asked for), then the
            # newest deck, card order within it. A deck's jobs share one enqueue timestamp,
            # a microsecond apart.
            .order_by(
                PaperProfile.content["facts_requested_at"].astext.desc().nulls_last(),
                func.date_trunc("second", PaperProfile.created_at).desc(),
                PaperProfile.created_at,
            )
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )


def request_facts(row: PaperProfile) -> bool:
    """The app is showing this card: make sure its fact sheet gets written, ahead of the
    rest of the queue. Every card then has one (or says why not). Returns True if changed."""
    content = row.content or {}
    if (
        row.status != ProfileStatus.READY.value
        or row.generator_version != GENERATOR_VERSION
        or content.get("facts_status") not in ("disabled", "pending")
    ):
        return False
    row.content = {
        **content,
        "facts_status": "pending",
        "facts_requested_at": datetime.now(UTC).isoformat(),
    }
    return True


def claim_facts(session: Session, batch_size: int, stale_after_s: int) -> list[PaperProfile]:
    """Newest deck first, in card order. Also re-queues fact jobs stuck in "running"."""
    now = datetime.now(UTC)
    for row in _facts_rows(session, "running", 50):
        if row.locked_at is None or row.locked_at < now - timedelta(seconds=stale_after_s):
            row.content = {**(row.content or {}), "facts_status": "pending"}
    session.flush()
    rows = _facts_rows(session, "pending", batch_size)
    for row in rows:
        row.content = {**(row.content or {}), "facts_status": "running"}
        row.locked_at = now
    return rows


def finish_facts(
    row: PaperProfile,
    status: str,
    facts: dict[str, Any] | None,
    report: dict[str, Any],
    max_attempts: int,
) -> str:
    content = dict(row.content or {})
    attempts = int(content.get("facts_attempts", 0))
    # Being told "over quota, try later" says nothing about the paper: it never uses up
    # an attempt, so a card isn't given up on just because the free daily limit ran out.
    if "rate_limited" not in report.get("notes", []):
        attempts += 1
    if status == "retry":
        status = "unavailable" if attempts >= max_attempts else "pending"
    content.update(facts_status=status, facts=facts, facts_attempts=attempts)
    row.content = content
    row.grounding_report = {**(row.grounding_report or {}), "facts": report}
    row.locked_at = None
    return status
