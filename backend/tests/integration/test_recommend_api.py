"""Deck endpoint against Postgres+pgvector, with OpenAlex and the embedder mocked."""

import hashlib
import json
import re
from collections.abc import Iterator, Sequence

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from papercrush.api import create_app
from papercrush.config import Settings
from papercrush.db import Database
from papercrush.embeddings import EmbeddingUnavailable, EmbedKind
from papercrush.ingestion.openalex import OpenAlexClient
from papercrush.llm.client import ChatResult, ToolCall
from papercrush.models import DeckLog, PaperEmbedding, PaperProfile
from tests.factories import page, work

pytestmark = pytest.mark.db

BASE = "https://openalex.test"
DIM = 768

TITLES = {
    1: "Sparse attention for long documents",
    2: "Efficient transformers for long document summarization",
    3: "Graph attention networks for citation graphs",
    4: "Protein structure prediction with deep learning",
    5: "Long-range attention benchmarks",
    6: "Message passing on graphs",  # neighbour of a matched graph paper
}


class BagOfWordsEmbedder:
    """Deterministic stand-in for the open embedding model: hashed bag of words."""

    model = "fake-bow"
    dim = DIM

    def __init__(self) -> None:
        self.calls: list[tuple[EmbedKind, int]] = []
        self.down = False

    def embed(self, texts: Sequence[str], kind: EmbedKind) -> list[list[float]]:
        if self.down:
            raise EmbeddingUnavailable("down for the test")
        self.calls.append((kind, len(texts)))
        out = []
        for t in texts:
            v = [0.0] * DIM
            for w in re.findall(r"[a-z]{4,}", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
            out.append(v)
        return out


GRAPH_TOPIC = {
    "id": "https://openalex.org/T10064",
    "display_name": "Graph Neural Network Models",
    "description": "Learning on graph-structured data with message passing.",
    "keywords": [{"display_name": "Graph Networks"}, {"display_name": "Message Passing"}],
    "subfield": {"display_name": "Artificial Intelligence"},
    "field": {"display_name": "Computer Science"},
    "works_count": 1234,
}


def handler(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    path = request.url.path
    if path == "/topics/T10064":
        return httpx.Response(200, json=GRAPH_TOPIC)
    if path == "/topics":
        return httpx.Response(200, json=page(GRAPH_TOPIC, {"id": "bad", "display_name": ""}))
    if "search.semantic" in params:
        assert params["search.semantic"] == "attention for long documents"  # unmodified
        return httpx.Response(200, json=page(*[work(n, title=TITLES[n]) for n in [1, 2, 5, 4]]))
    if "search" in params:  # keyword search on the same words, unmodified
        assert params["search"] == "attention for long documents"
        assert "has_abstract:true" in params["filter"]
        return httpx.Response(200, json=page(*[work(n, title=TITLES[n]) for n in [5, 2]]))
    flt = params["filter"]
    if flt.startswith("topics.id:T10064"):
        recent = "from_publication_date" in flt
        ids = [4] if recent else [3, 4]
        return httpx.Response(200, json=page(*[work(n, title=TITLES[n]) for n in ids]))
    if params.get("select") == "id,related_works":
        assert flt == "openalex_id:W1003"
        return httpx.Response(
            200,
            json=page(
                {
                    "id": "https://openalex.org/W1003",
                    "related_works": ["https://openalex.org/W1006"],
                }
            ),
        )
    assert flt == "openalex_id:W1006"
    return httpx.Response(200, json=page(work(6, title=TITLES[6])))


@pytest.fixture
def embedder() -> BagOfWordsEmbedder:
    return BagOfWordsEmbedder()


@pytest.fixture
def client(database: Database, embedder: BagOfWordsEmbedder) -> Iterator[TestClient]:
    openalex = OpenAlexClient(BASE, sleep=lambda _: None, max_retries=0, requests_per_second=0)
    app = create_app(
        Settings(_env_file=None, database_url="postgresql+psycopg://unused/unused"),
        database=database,
        openalex=openalex,
        embedder=embedder,
        configure_logs=False,
    )
    with TestClient(app) as c:
        yield c


def count(database: Database, model: type) -> int:
    with database.session() as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


@respx.mock
def test_deck_ranks_by_meaning_explains_and_logs(
    client: TestClient, database: Database, embedder: BagOfWordsEmbedder
) -> None:
    respx.get(url__startswith=BASE).mock(side_effect=handler)
    resp = client.post(
        "/v1/recommendations/deck", json={"looking_for": "attention for long documents", "limit": 3}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["algorithm_version"] == "rerank-v2+semantic"
    assert body["embedding_mode"] == "semantic"
    assert body["candidate_count"] == 4
    titles = [r["title"] for r in body["results"]]
    assert len(titles) == 3 and "Protein structure prediction with deep learning" not in titles
    first = body["results"][0]
    assert first["why"]["kind"] == "looking_for"
    assert set(first["why"]["features"]) >= {"intent", "seed", "source", "passed"}
    assert first["match"]["matched_terms"]  # per-card keyword explanation still present
    # The first cards arrive with a profile written inline (no "still being written"),
    # but keep the job's real status so the app still fetches the full one later.
    for card in body["results"]:
        assert card["profile"]["status"] == "pending"
        persona = card["profile"]["personality"]
        assert persona and persona["about_me"]["text"]
        assert persona["family_tree"]["status"] == "unavailable"  # added by the background job

    assert count(database, PaperEmbedding) == 4  # candidates embedded and cached
    assert count(database, PaperProfile) == 3  # profiles queued only for served cards
    with database.session() as s:
        log = s.scalars(select(DeckLog)).one()
        assert log.query == "attention for long documents"
        assert [x["position"] for x in log.served] == [0, 1, 2]
        assert "matched_ids" not in log.context  # no user history stored
        assert log.context["pool_by_source"] == {"intent": 4, "keyword": 2}
        assert set(log.context["call_ms"]) == {"intent", "keyword"}  # no topic lookups
        assert log.context["retrieval_ms"] >= 0
        assert log.context["instant_profiles"] == 3

    docs_before = sum(n for k, n in embedder.calls if k == "document")
    client.post("/v1/recommendations/deck", json={"looking_for": "attention for long documents"})
    assert sum(n for k, n in embedder.calls if k == "document") == docs_before  # cache hit


@respx.mock
def test_matches_add_related_neighbours_and_exclusions_apply(client: TestClient) -> None:
    respx.get(url__startswith=BASE).mock(side_effect=handler)
    # First make the graph paper known (as if served earlier), then match it.
    first = client.post("/v1/recommendations/deck", json={"topic_ids": ["T10064"]})
    assert first.json()["results"][0]["why"]["kind"] == "interest"
    assert "Graph Neural Network Models" in first.json()["results"][0]["why"]["text"]
    resp = client.post(
        "/v1/recommendations/deck",
        json={
            "topic_ids": ["T10064"],
            "matched_ids": ["W1003"],
            "passed_ids": ["W1004"],
        },
    )
    assert resp.status_code == 200, resp.text
    results = resp.json()["results"]
    ids = [r["openalex_id"] for r in results]
    assert "W1003" not in ids and "W1004" not in ids  # matched/passed are not re-served
    neighbour = next(r for r in results if r["openalex_id"] == "W1006")
    assert neighbour["why"]["kind"] == "similar_to_match"
    assert neighbour["why"]["related_openalex_id"] == "W1003"
    assert "Graph attention networks" in neighbour["why"]["text"]


@respx.mock
def test_deck_survives_embedder_and_neighbour_outages(
    client: TestClient, embedder: BagOfWordsEmbedder
) -> None:
    def flaky(request: httpx.Request) -> httpx.Response:
        if "search.semantic" in request.url.params or "search" in request.url.params:
            return handler(request)
        return httpx.Response(503)

    respx.get(f"{BASE}/works").mock(side_effect=flaky)
    embedder.down = True
    resp = client.post(
        "/v1/recommendations/deck",
        json={"looking_for": "attention for long documents", "matched_ids": ["W1003"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["embedding_mode"] == "lexical"
    assert body["algorithm_version"] == "rerank-v2+lexical"
    on_topic = {TITLES[1], TITLES[2], TITLES[5]}  # keyword ranking still finds the right ones
    assert body["results"][0]["title"] in on_topic


@respx.mock
def test_search_outage_is_a_clean_503(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(503))
    resp = client.post("/v1/recommendations/deck", json={"looking_for": "anything at all"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "upstream_unavailable"


@respx.mock
def test_exhausted_openalex_budget_is_explained(client: TestClient) -> None:
    respx.get(f"{BASE}/works").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "7200"})
    )
    resp = client.post("/v1/recommendations/deck", json={"looking_for": "anything at all"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "upstream_rate_limited"
    assert "2 h" in resp.json()["error"]["message"]


@respx.mock
def test_topics_come_from_openalex(client: TestClient) -> None:
    route = respx.get(url__startswith=f"{BASE}/topics").mock(side_effect=handler)
    resp = client.get("/v1/topics", params={"q": "graph"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["results"] == [
        {
            "id": "T10064",
            "name": "Graph Neural Network Models",
            "description": "Learning on graph-structured data with message passing.",
            "keywords": ["Graph Networks", "Message Passing"],
            "subfield": "Artificial Intelligence",
            "field": "Computer Science",
            "works_count": 1234,
        }
    ]
    assert route.calls[0].request.url.params["search"] == "graph"
    client.get("/v1/topics")
    assert route.calls[1].request.url.params["sort"] == "works_count:desc"


class FakeSearchLLM:
    """Plans one extra keyword search, then grades: the protein paper is off-topic."""

    model = "fake-llm"

    def chat(self, messages: list[dict[str, object]], **kw: object) -> ChatResult:
        if kw.get("tools"):
            args = {"query": "long-range transformers"}
            return ChatResult(
                content=None,
                tool_calls=[ToolCall("c1", "keyword_search", args, json.dumps(args))],
                message={"role": "assistant", "content": ""},
                prompt_tokens=50,
            )
        papers = json.loads(str(messages[1]["content"]))["papers"]
        ratings = [{"id": p["id"], "score": 0 if "Protein" in p["title"] else 3} for p in papers]
        return ChatResult(
            content=json.dumps({"ratings": ratings}),
            tool_calls=[],
            message={"role": "assistant", "content": ""},
            prompt_tokens=80,
        )


@respx.mock
def test_search_agent_and_llm_judge_shape_the_deck_and_are_logged(
    database: Database, embedder: BagOfWordsEmbedder
) -> None:
    def with_agent(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("search") == "long-range transformers":
            return httpx.Response(200, json=page(work(7, title="Long-range transformers")))
        return handler(request)

    respx.get(url__startswith=BASE).mock(side_effect=with_agent)
    openalex = OpenAlexClient(BASE, sleep=lambda _: None, max_retries=0, requests_per_second=0)
    app = create_app(
        Settings(_env_file=None, database_url="postgresql+psycopg://unused/unused"),
        database=database,
        openalex=openalex,
        embedder=embedder,
        search_llm=FakeSearchLLM(),
        configure_logs=False,
    )
    with TestClient(app) as c:
        body = c.post(
            "/v1/recommendations/deck", json={"looking_for": "attention for long documents"}
        ).json()
    assert body["algorithm_version"] == "rerank-v2+semantic+search-agent-v1+llm-judge-v1"
    titles = [r["title"] for r in body["results"]]
    assert "Long-range transformers" in titles  # found only by the agent's search
    assert TITLES[4] not in titles  # graded 0 by the judge
    assert all(r["why"]["features"]["llm_relevance"] == 3.0 for r in body["results"])
    with database.session() as s:
        log = s.scalars(select(DeckLog).order_by(DeckLog.created_at.desc())).first()
        assert log is not None
        agent_log, judge_log = log.context["agent"], log.context["judge"]
        assert agent_log["searches"][0]["query"] == "long-range transformers"
        assert judge_log["dropped"] == 1 and judge_log["usage"]["prompt_tokens"] == 80
        assert log.context["pool_by_source"]["agent"] == 1
        assert all(x["llm_relevance"] == 3 for x in log.served)


def test_another_version_of_a_seen_paper_is_not_served_again(database: Database) -> None:
    from papercrush.ingestion.normalize import normalize_work
    from papercrush.ingestion.repository import upsert_papers
    from papercrush.recommend.service import RecommendationService, _Pooled

    seen = normalize_work(work(1))
    assert seen is not None
    with database.session() as s:
        upsert_papers(s, [seen])
        s.commit()
    # The same work under another OpenAlex id: once as a preprint (same title, other DOI)
    # and once with the same DOI; plus an unrelated paper that must survive.
    preprint = normalize_work(
        work(7, title=seen.title, doi="https://doi.org/10.48550/arXiv.2401.00001")
    )
    same_doi = normalize_work(
        work(8, title="Synthetic: A Renamed Record", doi=f"https://doi.org/{seen.doi}")
    )
    other = normalize_work(work(9, title="Synthetic Paper 9: Graph Models for Proteins"))
    pooled = [
        _Pooled(p, {"search"}, 1.0, None, "q")  # type: ignore[arg-type]
        for p in (preprint, same_doi, other)
    ]
    with database.session() as s:
        versions = RecommendationService._seen_versions(s, {seen.openalex_id})
    kept = RecommendationService._merge(pooled, {seen.openalex_id}, versions)
    assert [p.paper.openalex_id for p in kept] == ["W1009"]
