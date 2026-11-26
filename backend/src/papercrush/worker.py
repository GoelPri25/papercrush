"""Background worker: drains pending profile jobs. Run with ``python -m papercrush.worker``.

Jobs are claimed in a short transaction, generated with no DB locks held (LLM calls can be
slow), then written back in a second transaction.
"""

import argparse
import logging
import signal
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from papercrush.config import Settings, get_settings
from papercrush.db import Database
from papercrush.ingestion.cache import DbResponseCache
from papercrush.ingestion.fulltext import Rescuer, rescuer_from_settings
from papercrush.ingestion.openalex import client_from_settings
from papercrush.llm.client import OpenAICompatClient, search_llm_from_settings
from papercrush.logging_setup import configure_logging
from papercrush.models import AbstractRescue, Paper, PaperProfile
from papercrush.profiles import jobs
from papercrush.profiles.facts import FactsWriter, RateGate
from papercrush.profiles.family_tree import OpenAlexFamilyTree
from papercrush.profiles.generator import (
    ProfileGenerator,
    compute_input_hash,
    has_usable_abstract,
)
from papercrush.profiles.llm import LLMError, build_llm_client
from papercrush.profiles.schema import PaperSnapshot

logger = logging.getLogger("papercrush.worker")


class Worker:
    def __init__(
        self,
        db: Database,
        generator: ProfileGenerator,
        settings: Settings,
        facts: FactsWriter | None = None,
        rescuer: Rescuer | None = None,
    ) -> None:
        self.db = db
        self.generator = generator
        self.settings = settings
        self.facts = facts
        self.rescuer = rescuer

    def _rescue(self, paper_id: uuid.UUID, snap: PaperSnapshot) -> PaperSnapshot:
        """No usable OpenAlex abstract: look it up (Semantic Scholar, then the PDF) once,
        and use it if found. Never raises; a failed lookup leaves a metadata-only card."""
        if self.rescuer is None or has_usable_abstract(snap):
            return snap
        with self.db.session() as session:
            paper = session.get(Paper, paper_id)
            row = session.get(AbstractRescue, paper_id)
            if paper is None:
                return snap
            if jobs.needs_rescue(row, self.settings.abstract_rescue_max_attempts):
                try:
                    result = self.rescuer.rescue(
                        doi=paper.doi, open_access_url=paper.open_access_url
                    )
                except Exception as exc:  # a bad file or network error must not fail the job
                    logger.warning("rescue.error", extra={"error": type(exc).__name__})
                    return snap
                row = jobs.save_rescue(session, paper_id, result)
                session.commit()
                logger.info(
                    "rescue.done",
                    extra={"paper_id": str(paper_id), **result.as_dict(), "notes": result.notes},
                )
            return jobs.snapshot(paper, row)

    def run_facts_once(self) -> int:
        """Write fact sheets for ready profiles (oldest first). Returns rows handled."""
        if self.facts is None:
            return 0
        with self.db.session() as session:
            rows = jobs.claim_facts(
                session, self.settings.worker_concurrency, self.settings.worker_stale_after_s
            )
            work: list[tuple[uuid.UUID, PaperSnapshot]] = []
            for r in rows:
                paper = session.get(Paper, r.paper_id)
                if paper is not None:
                    rescue = session.get(AbstractRescue, paper.id)
                    work.append((r.id, jobs.snapshot(paper, rescue)))
            session.commit()
        if not work:
            return 0
        facts = self.facts

        def one(item: tuple[uuid.UUID, PaperSnapshot]) -> None:
            row_id, snap = item
            result = facts.write(snap)
            with self.db.session() as session:
                row = session.get(PaperProfile, row_id)
                if row is None:
                    return
                status = jobs.finish_facts(
                    row,
                    result.status,
                    result.facts.model_dump(mode="json") if result.facts else None,
                    result.report,
                    self.settings.profile_facts_max_attempts,
                )
                session.commit()
            logger.info(
                "facts.written",
                extra={"profile_id": str(row_id), "status": status, **result.usage.as_dict()},
            )

        with ThreadPoolExecutor(max_workers=len(work)) as pool:
            list(pool.map(one, work))
        return len(work)

    def run_once(self) -> int:
        """Process up to one batch. Returns the number of jobs handled."""
        with self.db.session() as session:
            requeued = jobs.requeue_stale(session, self.settings.worker_stale_after_s)
            claimed = jobs.claim_jobs(session, self.settings.worker_batch_size)
            claimed_ids = [j.id for j in claimed]
            session.commit()
        if requeued:
            logger.warning("worker.requeued_stale", extra={"count": requeued})
        workers = max(1, min(self.settings.worker_concurrency, len(claimed_ids)))
        if workers == 1:
            for job_id in claimed_ids:
                self._process(job_id)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(self._process, claimed_ids))
        return len(claimed_ids)

    def _process(self, job_id: uuid.UUID) -> None:
        started = time.monotonic()
        with self.db.session() as session:
            job = session.get(PaperProfile, job_id)
            paper = session.get(Paper, job.paper_id) if job else None
            if job is None or paper is None:
                return
            snap = jobs.snapshot(paper)
            current_hash = compute_input_hash(
                snap, self.generator.llm.provider, self.generator.llm.model
            )
            if current_hash != job.input_hash:
                # Paper changed (or provider switched) since enqueue; a newer job covers it.
                jobs.mark_superseded(job)
                session.commit()
                logger.info("profile.superseded", extra={"job_id": str(job_id)})
                return
            paper_id = paper.id

        snap = self._rescue(paper_id, snap)
        try:
            result = self.generator.generate(snap)
        except LLMError as exc:
            self._fail(job_id, str(exc), retryable=exc.retryable)
            return
        except Exception as exc:  # never let one bad job kill the worker
            logger.exception("profile.unexpected_error", extra={"job_id": str(job_id)})
            self._fail(job_id, f"unexpected: {type(exc).__name__}", retryable=True)
            return

        with self.db.session() as session:
            job = session.get(PaperProfile, job_id)
            if job is None:
                return
            jobs.mark_complete(job, result)
            session.commit()
        logger.info(
            "profile.generated",
            extra={
                "job_id": str(job_id),
                "paper_id": snap.paper_id,
                "status": result.status.value,
                "provider": result.provider,
                "supported_claim_rate": result.grounding_report.get("supported_claim_rate"),
                "dropped_claims": len(result.grounding_report.get("dropped_claims", [])),
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )

    def _fail(self, job_id: uuid.UUID, error: str, *, retryable: bool) -> None:
        with self.db.session() as session:
            job = session.get(PaperProfile, job_id)
            if job is None:
                return
            jobs.mark_failed(
                job, error, retryable=retryable, max_attempts=self.settings.worker_max_attempts
            )
            session.commit()
            logger.warning(
                "profile.failed",
                extra={
                    "job_id": str(job_id),
                    "error": error,
                    "attempts": job.attempts,
                    "final": job.status == "failed",
                },
            )

    def _facts_loop(self, stop: threading.Event) -> None:
        # Separate thread: fact sheets are paced for the LLM's free tier (seconds apart),
        # and must never hold up the fast profile jobs that new decks wait on.
        while not stop.is_set():
            try:
                handled = self.run_facts_once()
            except Exception:
                logger.exception("facts.loop_error")
                handled = 0
            if handled == 0:
                stop.wait(self.settings.worker_poll_interval_s)

    def run_forever(self, stop: threading.Event) -> None:
        if self.rescuer is not None:
            with self.db.session() as session:
                n = jobs.requeue_metadata_only(session, self.settings.abstract_rescue_max_attempts)
                session.commit()
            if n:
                logger.info("rescue.requeued_metadata_only", extra={"count": n})
        if self.facts is not None:
            threading.Thread(target=self._facts_loop, args=(stop,), daemon=True).start()
        logger.info(
            "worker.started",
            extra={"provider": self.generator.llm.provider, "model": self.generator.llm.model},
        )
        while not stop.is_set():
            try:
                handled = self.run_once()
            except Exception:
                logger.exception("worker.loop_error")
                handled = 0
            if handled == 0:
                stop.wait(self.settings.worker_poll_interval_s)
        logger.info("worker.stopped")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="PaperCrush profile-generation worker")
    parser.add_argument("--once", action="store_true", help="process one batch and exit")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    db = Database(settings.database_url)
    openalex = client_from_settings(settings, DbResponseCache(db))
    llm = search_llm_from_settings(settings) if settings.profile_facts_model else None
    facts = (
        FactsWriter(
            llm,
            model=settings.profile_facts_model,
            reasoning_effort=settings.profile_facts_reasoning_effort,
            gate=RateGate(settings.profile_facts_per_minute),
            fallback_models=settings.profile_facts_fallback_models,
        )
        if llm
        else None
    )
    generator = ProfileGenerator(
        build_llm_client(settings), OpenAlexFamilyTree(openalex), facts_enabled=facts is not None
    )
    rescuer = rescuer_from_settings(settings)
    worker = Worker(db, generator, settings, facts, rescuer)
    try:
        if args.once:
            worker.run_once()
            return
        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
        worker.run_forever(stop)
    finally:
        if isinstance(llm, OpenAICompatClient):
            llm.close()
        openalex.close()
        if rescuer is not None:
            rescuer.http.close()
        db.dispose()


if __name__ == "__main__":
    main()
