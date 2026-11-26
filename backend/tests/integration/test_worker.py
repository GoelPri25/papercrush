from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from papercrush.api import create_app
from papercrush.config import Settings
from papercrush.db import Database
from papercrush.ingestion.fulltext import Rescued
from papercrush.ingestion.openalex import OpenAlexClient
from papercrush.models import AbstractRescue, PaperProfile
from papercrush.profiles import jobs
from papercrush.profiles.generator import ProfileGenerator
from papercrush.profiles.llm import ExtractiveProfileClient, LLMError
from papercrush.profiles.schema import LLMPersonalityOutput, PaperSnapshot
from papercrush.worker import Worker
from tests.factories import SAMPLE_ABSTRACT, page, work

pytestmark = pytest.mark.db

BASE = "https://openalex.test"
SETTINGS = Settings(
    _env_file=None, database_url="postgresql+psycopg://unused/unused", worker_max_attempts=2
)


class FlakyLLM(ExtractiveProfileClient):
    def __init__(self, failures: int, retryable: bool = True) -> None:
        self.failures = failures
        self.retryable = retryable
        self.calls = 0

    def generate_profile(self, paper: PaperSnapshot) -> LLMPersonalityOutput:
        self.calls += 1
        if self.calls <= self.failures:
            raise LLMError("boom", retryable=self.retryable)
        return super().generate_profile(paper)


@pytest.fixture
def client(database: Database) -> Iterator[TestClient]:
    openalex = OpenAlexClient(BASE, sleep=lambda _: None, max_retries=0, requests_per_second=0)
    app = create_app(SETTINGS, database=database, openalex=openalex, configure_logs=False)
    with TestClient(app) as c:
        yield c


def seed(client: TestClient, *works: dict[str, Any]) -> list[str]:
    with respx.mock:
        respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json=page(*works)))
        body = client.get("/v1/papers/search", params={"q": "sparse attention"}).json()
    return [r["id"] for r in body["results"]]


def test_worker_generates_grounded_and_fallback_profiles(
    client: TestClient, database: Database
) -> None:
    with_abstract, without = seed(client, work(1), work(2, abstract=None))
    worker = Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS)
    assert worker.run_once() == 2
    assert worker.run_once() == 0  # nothing left; no duplicate generation

    ready = client.get(f"/v1/papers/{with_abstract}/profile").json()
    assert ready["status"] == "ready"
    assert ready["source_basis"] == "abstract_only"
    assert ready["provider"] == "extractive"
    personality = ready["personality"]
    assert personality["about_me"]["evidence"][0]["source"] == "abstract"
    assert personality["source_coverage"] == "abstract_only"
    assert personality["interests"] == ["Natural Language Processing", "Attention"]
    assert personality["model"] == "extractive-v2"

    fallback = client.get(f"/v1/papers/{without}").json()["profile"]
    assert fallback["status"] == "insufficient_source"
    assert fallback["personality"]["source_coverage"] == "metadata_only"
    assert fallback["personality"]["verification_status"] == "metadata_only"
    assert fallback["personality"]["biggest_flex"] is None


def test_search_after_generation_serves_cached_profile_without_new_job(
    client: TestClient, database: Database
) -> None:
    seed(client, work(1))
    Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS).run_once()
    seed(client, work(1))
    with database.session() as s:
        rows = s.scalars(select(PaperProfile)).all()
    assert len(rows) == 1 and rows[0].status == "ready"


def test_changed_abstract_creates_new_version_and_supersedes_stale_job(
    client: TestClient, database: Database
) -> None:
    (paper_id,) = seed(client, work(1))
    seed(client, work(1, abstract="A completely different synthetic abstract. " * 8))
    worker = Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS)
    worker.run_once()
    with database.session() as s:
        statuses = sorted(r.status for r in s.scalars(select(PaperProfile)))
    assert statuses == ["ready", "superseded"]
    assert client.get(f"/v1/papers/{paper_id}/profile").json()["status"] == "ready"


def test_retryable_failure_is_retried_then_succeeds(client: TestClient, database: Database) -> None:
    seed(client, work(1))
    llm = FlakyLLM(failures=1)
    worker = Worker(database, ProfileGenerator(llm), SETTINGS)
    worker.run_once()
    with database.session() as s:
        job = s.scalars(select(PaperProfile)).one()
        assert job.status == "pending" and job.attempts == 1 and job.error == "boom"
        s.execute(update(PaperProfile).values(next_attempt_at=job.created_at))
        s.commit()
    worker.run_once()
    with database.session() as s:
        assert s.scalars(select(PaperProfile)).one().status == "ready"


def test_non_retryable_failure_is_final(client: TestClient, database: Database) -> None:
    seed(client, work(1))
    Worker(database, ProfileGenerator(FlakyLLM(failures=5, retryable=False)), SETTINGS).run_once()
    with database.session() as s:
        job = s.scalars(select(PaperProfile)).one()
    assert job.status == "failed"
    paper_id = str(job.paper_id)
    body = client.get(f"/v1/papers/{paper_id}").json()
    assert body["title"]  # paper still served with factual metadata
    assert body["profile"]["status"] == "failed" and body["profile"]["personality"] is None


def test_stale_running_jobs_are_requeued(client: TestClient, database: Database) -> None:
    seed(client, work(1))
    with database.session() as s:
        s.execute(
            update(PaperProfile).values(
                status="running", locked_at=datetime(2000, 1, 1, tzinfo=UTC)
            )
        )
        s.commit()
    assert Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS).run_once() == 1


def test_jobs_are_claimed_in_the_order_they_were_queued(database: Database) -> None:
    from papercrush.models import Paper
    from papercrush.profiles import jobs

    with database.session() as s:
        papers = [
            Paper(
                openalex_id=f"W{900 + i}",
                title=f"Ordered paper {i}",
                title_key=f"ordered paper {i}",
                abstract="We propose a method. It improves accuracy.",
                source_url=f"https://openalex.org/W{900 + i}",
            )
            for i in range(5)
        ]
        s.add_all(papers)
        s.flush()
        order = [papers[i].id for i in (3, 0, 4, 1, 2)]  # deck order, not insert order
        by_id = {p.id: p for p in papers}
        jobs.enqueue_profiles(s, [by_id[i] for i in order], "extractive", "m")
        s.commit()
    with database.session() as s:
        claimed = [j.paper_id for j in jobs.claim_jobs(s, 5)]
        s.rollback()
    assert claimed == order


def test_fact_sheets_are_written_after_profiles_and_retried_on_quota(
    client: TestClient, database: Database
) -> None:
    import json as _json

    from papercrush.llm.client import ChatResult, LLMRateLimited
    from papercrush.profiles.facts import FactsWriter

    class Fake:
        model = "fake-20b"

        def __init__(self) -> None:
            self.outcomes: list[Any] = [
                LLMRateLimited(1.0),
                ChatResult(
                    content=_json.dumps(
                        {
                            "task": {
                                "value": "Long-document attention",
                                "quote": "attention method for long documents",
                            },
                            "beats": [
                                {
                                    "value": "dense baselines",
                                    "quote": "4.2 points over dense baselines",
                                }
                            ],
                        }
                    ),
                    tool_calls=[],
                    message={},
                ),
            ]

        def chat(self, messages: Any, **kw: Any) -> ChatResult:
            out = self.outcomes.pop(0)
            if isinstance(out, Exception):
                raise out
            return out  # type: ignore[no-any-return]

    (paper_id,) = seed(client, work(1))
    facts = FactsWriter(Fake())
    worker = Worker(
        database, ProfileGenerator(ExtractiveProfileClient(), facts_enabled=True), SETTINGS, facts
    )
    assert worker.run_once() == 1
    profile = client.get(f"/v1/papers/{paper_id}/profile").json()
    assert profile["status"] == "ready"
    assert profile["personality"]["facts_status"] == "pending"  # card usable meanwhile

    assert worker.run_facts_once() == 1  # quota hit -> back to pending
    assert client.get(f"/v1/papers/{paper_id}/profile").json()["personality"]["facts_status"] == (
        "pending"
    )
    assert worker.run_facts_once() == 1
    persona = client.get(f"/v1/papers/{paper_id}/profile").json()["personality"]
    assert persona["facts_status"] == "ready"
    assert persona["facts"]["task"]["value"] == "Long-document attention"
    assert [b["value"] for b in persona["facts"]["beats"]] == ["dense baselines"]
    assert worker.run_facts_once() == 0


def test_fact_sheets_serve_the_newest_deck_first_in_card_order(
    client: TestClient, database: Database
) -> None:
    from datetime import timedelta

    from papercrush.profiles import jobs

    ids = seed(client, work(1), work(2), work(3), work(4))
    Worker(
        database, ProfileGenerator(ExtractiveProfileClient(), facts_enabled=True), SETTINGS
    ).run_once()
    by_paper = {pid: i for i, pid in enumerate(ids)}
    old = datetime.now(UTC) - timedelta(minutes=5)
    new = datetime.now(UTC)
    with database.session() as session:
        for row in session.scalars(select(PaperProfile)):
            i = by_paper[str(row.paper_id)]
            # papers 0,1 = an older deck; papers 2,3 = the deck being swiped now
            base = old if i < 2 else new
            row.created_at = base + timedelta(microseconds=i)
        session.commit()
        claimed = jobs.claim_facts(session, 3, SETTINGS.worker_stale_after_s)
        order = [by_paper[str(r.paper_id)] for r in claimed]
        session.rollback()
    assert order == [2, 3, 0]


def test_asking_for_a_missing_profile_queues_one(client: TestClient, database: Database) -> None:
    (paper_id,) = seed(client, work(1))
    with database.session() as session:  # e.g. only an old-version profile existed
        session.execute(delete(PaperProfile))
        session.commit()
    assert client.get(f"/v1/papers/{paper_id}/profile").json()["status"] == "pending"
    assert client.get(f"/v1/papers/{paper_id}/profile").json()["status"] == "pending"  # no dupes
    worker = Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS)
    assert worker.run_once() == 1
    assert client.get(f"/v1/papers/{paper_id}")
    assert client.get(f"/v1/papers/{paper_id}/profile").json()["status"] == "ready"


class FakeRescuer:
    def __init__(self, result: Rescued) -> None:
        self.result = result
        self.calls = 0

    def rescue(self, *, doi: str | None, open_access_url: str | None) -> Rescued:
        self.calls += 1
        return self.result


def test_a_missing_abstract_is_recovered_once_and_used_for_the_card(
    client: TestClient, database: Database
) -> None:
    [pid] = seed(client, work(2, abstract=None))
    found = Rescued("found", SAMPLE_ABSTRACT, "pdf", "https://arxiv.org/pdf/1", page=1)
    rescuer = FakeRescuer(found)
    gen = ProfileGenerator(ExtractiveProfileClient(), facts_enabled=True)
    worker = Worker(database, gen, SETTINGS, rescuer=rescuer)  # type: ignore[arg-type]
    assert worker.run_once() == 1

    profile = client.get(f"/v1/papers/{pid}/profile").json()
    assert profile["status"] == "ready"
    p = profile["personality"]
    assert p["source_coverage"] == "abstract_only"
    assert p["abstract_source"] == "pdf" and p["abstract_url"] == "https://arxiv.org/pdf/1"
    assert p["recovered_abstract"] == SAMPLE_ABSTRACT
    assert p["facts_status"] == "pending"  # the fact sheet is written from it next
    # OpenAlex's own field is untouched; the recovered text lives in its own table.
    assert client.get(f"/v1/papers/{pid}").json()["abstract"] is None

    # Old metadata-only cards are re-queued once; a paper already looked up is not.
    with database.session() as s:
        assert jobs.requeue_metadata_only(s, 3) == 0
        s.commit()
    assert rescuer.calls == 1


def test_metadata_only_cards_from_before_get_one_rescue_attempt(
    client: TestClient, database: Database
) -> None:
    [pid] = seed(client, work(2, abstract=None))
    Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS).run_once()
    assert client.get(f"/v1/papers/{pid}/profile").json()["status"] == "insufficient_source"

    nothing = FakeRescuer(Rescued("not_found", notes=["s2: not_found"]))
    worker = Worker(
        database,
        ProfileGenerator(ExtractiveProfileClient()),
        SETTINGS,
        rescuer=nothing,  # type: ignore[arg-type]
    )
    with database.session() as s:
        assert jobs.requeue_metadata_only(s, 3) == 1
        s.commit()
    assert worker.run_once() == 1
    assert client.get(f"/v1/papers/{pid}/profile").json()["status"] == "insufficient_source"
    with database.session() as s:
        assert jobs.requeue_metadata_only(s, 3) == 0  # not found: don't ask again
        row = s.scalars(select(AbstractRescue)).one()
        assert row.status == "not_found" and row.report["notes"] == ["s2: not_found"]


def test_a_card_the_app_asks_about_gets_its_fact_sheet_first(
    client: TestClient, database: Database
) -> None:
    ids = seed(client, work(1), work(2, title="Second paper"))
    Worker(database, ProfileGenerator(ExtractiveProfileClient()), SETTINGS).run_once()
    with database.session() as s:  # one card already queued, one never queued
        rows = {str(r.paper_id): r for r in s.scalars(select(PaperProfile))}
        rows[ids[0]].content = {**(rows[ids[0]].content or {}), "facts_status": "pending"}
        assert (rows[ids[1]].content or {})["facts_status"] == "disabled"
        s.commit()
    client.app.state.facts_enabled = True  # type: ignore[attr-defined]
    p = client.get(f"/v1/papers/{ids[1]}/profile").json()
    assert p["personality"]["facts_status"] == "pending"
    with database.session() as s:
        first = jobs.claim_facts(s, 1, 300)
        assert [str(r.paper_id) for r in first] == [ids[1]]  # the card on screen goes first
        s.rollback()
    client.app.state.facts_enabled = False  # type: ignore[attr-defined]
    client.get(f"/v1/papers/{ids[0]}/profile")  # nothing to write with: left as is


def test_running_out_of_llm_quota_never_gives_up_on_a_fact_sheet() -> None:
    row = PaperProfile(content={"facts_status": "running", "facts_attempts": 2})
    for _ in range(5):
        status = jobs.finish_facts(row, "retry", None, {"notes": ["rate_limited"]}, 3)
        assert status == "pending"
    assert jobs.finish_facts(row, "retry", None, {"notes": ["invalid_json"]}, 3) == "unavailable"
