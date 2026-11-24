from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from papercrush.api import create_app
from papercrush.config import Settings
from papercrush.db import Database
from papercrush.ingestion.openalex import OpenAlexClient
from papercrush.models import PaperProfile
from papercrush.profiles.generator import ProfileGenerator
from papercrush.profiles.llm import ExtractiveProfileClient, LLMError
from papercrush.profiles.schema import LLMPersonalityOutput, PaperSnapshot
from papercrush.worker import Worker
from tests.factories import page, work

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
