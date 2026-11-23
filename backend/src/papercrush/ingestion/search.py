"""Search use case: OpenAlex -> normalize -> dedupe -> persist -> enqueue profiles -> respond.

Profile generation is only *enqueued* here; the response never waits on an LLM.
"""

import hashlib
import logging
import time

from sqlalchemy.orm import Session

from papercrush.ingestion.dedupe import dedupe_papers
from papercrush.ingestion.normalize import normalize_work
from papercrush.ingestion.openalex import OpenAlexClient
from papercrush.ingestion.repository import upsert_papers
from papercrush.matching import explain_match
from papercrush.models import SearchLog
from papercrush.profiles.jobs import enqueue_profiles, latest_profiles
from papercrush.schemas import PaperOut, SearchParams, SearchResponse

logger = logging.getLogger(__name__)

ALGORITHM_VERSION = "openalex-passthrough-v1"


class SearchService:
    def __init__(self, openalex: OpenAlexClient, provider: str, model: str) -> None:
        self.openalex = openalex
        self.provider = provider
        self.model = model

    def search(self, session: Session, params: SearchParams) -> SearchResponse:
        started = time.monotonic()
        # Over-fetch so that dropping duplicates/unusable records still fills the deck.
        page = self.openalex.search_works(
            params.q,
            mode=params.mode,
            from_year=params.from_year,
            to_year=params.to_year,
            open_access_only=params.open_access_only,
            per_page=min(params.limit * 2, 100),
        )
        normalized = [n for raw in page.results if (n := normalize_work(raw)) is not None]
        usable = [n for n in normalized if not n.is_retracted]
        deduped = dedupe_papers(usable)
        unique = deduped[: params.limit]

        rows = upsert_papers(session, unique)
        enqueued = enqueue_profiles(session, rows, self.provider, self.model)
        profiles = latest_profiles(session, [r.id for r in rows])

        log = SearchLog(
            query=params.q,
            params=params.model_dump(exclude={"q"}),
            algorithm_version=ALGORITHM_VERSION,
            served_paper_ids=[str(r.id) for r in rows],
            source_total=page.total,
        )
        session.add(log)
        session.commit()

        logger.info(
            "search.completed",
            extra={
                "search_id": str(log.id),
                "query_sha": hashlib.sha256(params.q.encode()).hexdigest()[:12],
                "mode": params.mode,
                "source_results": len(page.results),
                "dropped_invalid": len(page.results) - len(normalized),
                "dropped_retracted": len(normalized) - len(usable),
                "dropped_duplicates": len(usable) - len(deduped),
                "served": len(rows),
                "profiles_enqueued": enqueued,
                "duration_ms": round((time.monotonic() - started) * 1000),
            },
        )
        return SearchResponse(
            search_id=log.id,
            query=params.q,
            mode=params.mode,
            algorithm_version=ALGORITHM_VERSION,
            result_count=len(rows),
            source_total=page.total,
            results=[
                PaperOut.from_row(
                    r,
                    profiles.get(r.id),
                    explain_match(params.q, title=r.title, abstract=r.abstract, topics=r.topics),
                )
                for r in rows
            ],
        )
