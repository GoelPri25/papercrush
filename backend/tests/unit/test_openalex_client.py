from datetime import date

import httpx
import pytest
import respx

from papercrush.ingestion.openalex import (
    OpenAlexClient,
    OpenAlexError,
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
