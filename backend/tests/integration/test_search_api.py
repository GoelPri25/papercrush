from collections.abc import Iterator

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from papercrush.api import create_app
from papercrush.config import Settings
from papercrush.db import Database
from papercrush.ingestion.openalex import OpenAlexClient
from papercrush.models import Paper, PaperProfile, SearchLog
from tests.factories import page, work

pytestmark = pytest.mark.db

BASE = "https://openalex.test"


@pytest.fixture
def client(database: Database) -> Iterator[TestClient]:
    openalex = OpenAlexClient(BASE, sleep=lambda _: None, max_retries=1, requests_per_second=0)
    app = create_app(
        Settings(_env_file=None, database_url="postgresql+psycopg://unused/unused"),
        database=database,
        openalex=openalex,
        configure_logs=False,
    )
    with TestClient(app) as test_client:
        yield test_client


def count(database: Database, model: type) -> int:
    with database.session() as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


@respx.mock
def test_search_persists_dedupes_and_enqueues_without_waiting(
    client: TestClient, database: Database
) -> None:
    dup_doi = work(
        9, doi="https://doi.org/10.9999/SYNTH.1", title="Other record same DOI", cited_by_count=0
    )
    no_abstract = work(2, abstract=None, doi=None)
    retracted = work(3, is_retracted=True)
    untitled = work(4, title="", display_name=None)
    respx.get(f"{BASE}/works").mock(
        return_value=httpx.Response(
            200, json=page(work(1), dup_doi, no_abstract, retracted, untitled, total=500)
        )
    )

    resp = client.get("/v1/papers/search", params={"q": "sparse attention", "limit": 20})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["result_count"] == 2  # duplicate, retracted and untitled records dropped
    assert body["source_total"] == 500
    assert body["algorithm_version"]
    assert [r["openalex_id"] for r in body["results"]] == ["W1001", "W1002"]
    first = body["results"][0]
    assert first["is_mock"] is False
    assert first["provenance"]["source_record_url"] == "https://openalex.org/W1001"
    assert first["source_url"] == "https://doi.org/10.9999/synth.1"
    # Generation was only queued; search did not block on it.
    assert {r["profile"]["status"] for r in body["results"]} == {"pending"}
    assert body["results"][1]["abstract"] is None
    # Personalised match explanation is computed per query, separately from the profile.
    match = first["match"]
    assert match["method"] == "match-keyword-v1"
    assert set(match["matched_terms"]) >= {"sparse", "attention"}
    assert match["evidence"]
    assert "X-Request-ID" in resp.headers

    assert count(database, Paper) == 2
    assert count(database, PaperProfile) == 2
    with database.session() as s:
        log = s.scalars(select(SearchLog)).one()
        assert log.served_paper_ids == [r["id"] for r in body["results"]]


@respx.mock
def test_repeated_search_does_not_duplicate_papers_or_jobs(
    client: TestClient, database: Database
) -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json=page(work(1), work(2))))
    first = client.get("/v1/papers/search", params={"q": "sparse attention"}).json()
    second = client.get("/v1/papers/search", params={"q": "sparse attention"}).json()
    assert [r["id"] for r in first["results"]] == [r["id"] for r in second["results"]]
    assert count(database, Paper) == 2
    assert count(database, PaperProfile) == 2


@respx.mock
def test_cross_search_dedupe_by_doi(client: TestClient, database: Database) -> None:
    respx.get(f"{BASE}/works").mock(
        side_effect=[
            httpx.Response(200, json=page(work(1))),
            # Same DOI under a different OpenAlex id (e.g. merged/split record).
            httpx.Response(200, json=page(work(50, doi="https://doi.org/10.9999/SYNTH.1"))),
        ]
    )
    a = client.get("/v1/papers/search", params={"q": "first query"}).json()
    b = client.get("/v1/papers/search", params={"q": "second query"}).json()
    assert a["results"][0]["id"] == b["results"][0]["id"]
    assert count(database, Paper) == 1


@respx.mock
def test_empty_results(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json=page()))
    body = client.get("/v1/papers/search", params={"q": "nothing matches"}).json()
    assert body["result_count"] == 0 and body["results"] == []


@respx.mock
def test_fewer_than_limit_results(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(
        return_value=httpx.Response(200, json=page(work(1), work(2), work(3)))
    )
    body = client.get("/v1/papers/search", params={"q": "small", "limit": 20}).json()
    assert body["result_count"] == 3


@respx.mock
def test_limit_is_respected_and_overfetch_requested(client: TestClient) -> None:
    route = respx.get(f"{BASE}/works").mock(
        return_value=httpx.Response(200, json=page(*[work(i) for i in range(1, 11)]))
    )
    body = client.get("/v1/papers/search", params={"q": "many", "limit": 4}).json()
    assert body["result_count"] == 4
    assert route.calls.last.request.url.params["per-page"] == "8"


@respx.mock
def test_upstream_outage_returns_503(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(side_effect=httpx.ConnectError("down"))
    resp = client.get("/v1/papers/search", params={"q": "sparse attention"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "upstream_unavailable"


@respx.mock
def test_upstream_bad_request_returns_502(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(400))
    resp = client.get("/v1/papers/search", params={"q": "sparse attention"})
    assert resp.status_code == 502


def test_validation_errors(client: TestClient) -> None:
    assert client.get("/v1/papers/search", params={"q": "x"}).status_code == 422
    assert (
        client.get(
            "/v1/papers/search", params={"q": "ok query", "from_year": 2024, "to_year": 2020}
        ).status_code
        == 422
    )
    assert (
        client.get("/v1/papers/search", params={"q": "ok query", "limit": 500}).status_code == 422
    )


@respx.mock
def test_paper_detail_and_profile_endpoints(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json=page(work(1))))
    paper_id = client.get("/v1/papers/search", params={"q": "sparse"}).json()["results"][0]["id"]
    detail = client.get(f"/v1/papers/{paper_id}")
    assert detail.status_code == 200
    assert detail.json()["authors"][0]["name"] == "Ada Synthetic"
    profile = client.get(f"/v1/papers/{paper_id}/profile").json()
    assert profile["status"] == "pending" and profile["personality"] is None


def test_unknown_paper_404(client: TestClient) -> None:
    assert client.get("/v1/papers/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/v1/papers/not-a-uuid").status_code == 422


def test_health_and_ready(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}


def test_cors_allows_the_expo_web_dev_server_only(client: TestClient) -> None:
    headers = {"Access-Control-Request-Method": "GET"}
    ok = client.options("/healthz", headers={**headers, "Origin": "http://localhost:8082"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:8082"
    bad = client.options("/healthz", headers={**headers, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers
