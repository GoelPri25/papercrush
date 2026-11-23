from datetime import date

import httpx
import pytest
import respx

from papercrush.ingestion.openalex import (
    OpenAlexClient,
    OpenAlexError,
    OpenAlexRateLimited,
    OpenAlexUnavailable,
    RateLimiter,
)
from tests.factories import page, work

BASE = "https://openalex.test"


def make_client(sleeps: list[float] | None = None, **kwargs: object) -> OpenAlexClient:
    record = sleeps if sleeps is not None else []
    return OpenAlexClient(
        BASE,
        sleep=record.append,
        requests_per_second=0,
        **kwargs,  # type: ignore[arg-type]
    )


@respx.mock
def test_search_builds_filters_and_parses() -> None:
    route = respx.get(f"{BASE}/works").mock(
        return_value=httpx.Response(200, json=page(work(1), total=42))
    )
    client = make_client(mailto="team@example.org")
    result = client.search_works(
        "sparse attention", mode="latest", from_year=2020, to_year=2024, open_access_only=True
    )
    assert result.total == 42 and len(result.results) == 1
    params = route.calls.last.request.url.params
    assert params["search"] == "sparse attention"
    assert params["sort"] == "publication_date:desc"
    assert params["filter"] == (
        "is_retracted:false,from_publication_date:2020-01-01,"
        "to_publication_date:2024-12-31,is_oa:true"
    )
    assert params["mailto"] == "team@example.org"
    assert "abstract_inverted_index" in params["select"]


@respx.mock
def test_latest_mode_excludes_future_dated_records() -> None:
    route = respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json=page()))
    make_client().search_works("x y", mode="latest")
    assert (
        f"to_publication_date:{date.today().isoformat()}"
        in route.calls.last.request.url.params["filter"]
    )


@respx.mock
def test_retries_on_429_and_5xx_then_succeeds() -> None:
    respx.get(f"{BASE}/works").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "2"}),
            httpx.Response(503),
            httpx.Response(200, json=page()),
        ]
    )
    sleeps: list[float] = []
    result = make_client(sleeps, max_retries=3).search_works("x y")
    assert result.results == []
    assert sleeps[0] == 2.0  # honours Retry-After
    assert len(sleeps) == 2


@respx.mock
def test_timeouts_exhaust_retries() -> None:
    route = respx.get(f"{BASE}/works").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(OpenAlexUnavailable):
        make_client(max_retries=2).search_works("x y")
    assert route.call_count == 3


@respx.mock
def test_client_errors_are_not_retried() -> None:
    route = respx.get(f"{BASE}/works").mock(return_value=httpx.Response(400, json={"error": "bad"}))
    with pytest.raises(OpenAlexError) as exc:
        make_client(max_retries=3).search_works("x y")
    assert not isinstance(exc.value, OpenAlexUnavailable)
    assert route.call_count == 1


@respx.mock
def test_malformed_payload_is_an_error() -> None:
    respx.get(f"{BASE}/works").mock(return_value=httpx.Response(200, json={"nope": 1}))
    with pytest.raises(OpenAlexError):
        make_client().search_works("x y")


def test_rate_limiter_spaces_requests() -> None:
    now = [100.0]
    sleeps: list[float] = []

    def sleep(s: float) -> None:
        sleeps.append(s)
        now[0] += s

    limiter = RateLimiter(4.0, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        limiter.acquire()
    assert sleeps == [0.25, 0.25]


@respx.mock
def test_related_work_ids_and_full_get_works() -> None:
    route = respx.get("https://openalex.test/works").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W1",
                        "related_works": ["https://openalex.org/W7", 3],
                    }
                ]
            },
        )
    )
    c = OpenAlexClient("https://openalex.test", sleep=lambda _: None, requests_per_second=0)
    assert c.related_work_ids(["W1", "W1", ""]) == {"W1": ["W7"]}
    params = route.calls[0].request.url.params
    assert params["filter"] == "openalex_id:W1" and params["select"] == "id,related_works"
    c.get_works(["W1"], full=True)
    assert "abstract_inverted_index" in route.calls[1].request.url.params["select"]
    assert c.related_work_ids([]) == {}


@respx.mock
def test_exhausted_daily_budget_fails_fast_without_sleeping() -> None:
    sleeps: list[float] = []
    route = respx.get("https://openalex.test/works").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "23036"})
    )
    c = OpenAlexClient("https://openalex.test", sleep=sleeps.append, requests_per_second=0)
    with pytest.raises(OpenAlexRateLimited) as exc:
        c.search_works("graphs")
    assert exc.value.retry_after_s == 23036
    assert route.call_count == 1 and sleeps == []


class MemoryCache:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, object]] = {}

    def get(self, key: str) -> dict[str, object] | None:
        return self.data.get(key)

    def put(self, key: str, path: str, payload: dict[str, object], ttl_s: int) -> None:
        self.data[key] = payload


@respx.mock
def test_identical_requests_are_served_from_cache() -> None:
    route = respx.get("https://openalex.test/works").mock(
        return_value=httpx.Response(200, json=page(work(1)))
    )
    c = OpenAlexClient(
        "https://openalex.test", sleep=lambda _: None, requests_per_second=0, cache=MemoryCache()
    )
    assert c.search_works("graphs").results == c.search_works("graphs").results
    c.search_works("other")
    assert route.call_count == 2


@respx.mock
def test_semantic_search_and_topic_calls_send_no_rewritten_text() -> None:
    route = respx.get(url__startswith="https://openalex.test/").mock(
        return_value=httpx.Response(200, json=page())
    )
    c = OpenAlexClient("https://openalex.test", sleep=lambda _: None, requests_per_second=0)
    text = "I want papers about how transformers handle really long documents"
    c.semantic_search_works(text, per_page=80)
    p = route.calls[0].request.url.params
    assert p["search.semantic"] == text and "search" not in p
    assert p["per-page"] == "50" and "has_abstract:true" in p["filter"]
    c.works_in_topic("T10064", from_year=2024)
    p = route.calls[1].request.url.params
    assert (
        p["filter"].startswith("topics.id:T10064,")
        and "from_publication_date:2024-01-01" in p["filter"]
    )
    assert "search" not in p
    with pytest.raises(OpenAlexError):
        c.works_in_topic("T1,cites:W1")
    with pytest.raises(OpenAlexError):
        c.get_topic("../works")
