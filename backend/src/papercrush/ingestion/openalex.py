"""Minimal OpenAlex Works client with timeouts, retries, backoff and client-side rate limiting."""

import hashlib
import json
import logging
import random
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, Protocol

import httpx

from papercrush.config import Settings

logger = logging.getLogger(__name__)

SearchMode = Literal["relevance", "latest", "most_cited"]

_SORTS: dict[str, str] = {
    "relevance": "relevance_score:desc",
    "latest": "publication_date:desc",
    "most_cited": "cited_by_count:desc",
}
# Fields needed to show a related paper in a "family tree".
RELATED_FIELDS = "id,doi,display_name,publication_year,cited_by_count"
MAX_IDS_PER_FILTER = 50
TOPIC_FIELDS = "id,display_name,description,keywords,subfield,field,works_count"
SEMANTIC_MAX_RESULTS = 50  # OpenAlex caps search.semantic at 50 results per query
TOPIC_ID = re.compile(r"^T\d{1,9}$")

WORK_FIELDS = ",".join(
    [
        "id",
        "doi",
        "title",
        "display_name",
        "publication_year",
        "publication_date",
        "authorships",
        "primary_location",
        "best_oa_location",
        "open_access",
        "abstract_inverted_index",
        "primary_topic",
        "topics",
        "keywords",
        "cited_by_count",
        "type",
        "language",
        "is_retracted",
        "updated_date",
        "referenced_works",
    ]
)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class OpenAlexError(Exception):
    """Non-retryable OpenAlex failure (bad request, malformed payload)."""


class OpenAlexUnavailable(OpenAlexError):
    """OpenAlex unreachable or still failing after retries."""


class OpenAlexRateLimited(OpenAlexUnavailable):
    """OpenAlex's daily budget is used up (long Retry-After). Retrying now is pointless."""

    def __init__(self, retry_after_s: float) -> None:
        super().__init__(f"OpenAlex rate limit reached; retry in {retry_after_s:.0f}s")
        self.retry_after_s = retry_after_s


class ResponseCache(Protocol):
    """Cache of raw OpenAlex responses. OpenAlex charges per request, so reuse matters."""

    def get(self, key: str) -> dict[str, Any] | None: ...

    def put(self, key: str, path: str, payload: dict[str, Any], ttl_s: int) -> None: ...


MAX_RETRY_WAIT_S = 30.0
CACHE_TTL_S = 24 * 3600


@dataclass(frozen=True)
class OpenAlexPage:
    results: list[dict[str, Any]]
    total: int | None


class RateLimiter:
    """Thread-safe minimum-interval limiter (OpenAlex allows ~10 req/s; we stay below)."""

    def __init__(
        self,
        requests_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            wait = self._next_allowed - now
            if wait > 0:
                self._sleep(wait)
                now += wait
            self._next_allowed = now + self._interval


class OpenAlexClient:
    def __init__(
        self,
        base_url: str = "https://api.openalex.org",
        *,
        mailto: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 10.0,
        max_retries: int = 3,
        requests_per_second: float = 5.0,
        http_client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        backoff_base_s: float = 0.5,
        cache: ResponseCache | None = None,
        cache_ttl_s: int = CACHE_TTL_S,
    ) -> None:
        self._cache = cache
        self._cache_ttl_s = cache_ttl_s
        self._base_url = base_url.rstrip("/")
        self._mailto = mailto
        self._api_key = api_key
        self._max_retries = max_retries
        self._sleep = sleep
        self._backoff_base_s = backoff_base_s
        self._limiter = RateLimiter(requests_per_second, sleep=sleep)
        self._http = http_client or httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=min(5.0, timeout_s)),
            headers={"User-Agent": "PaperCrush/0.1 (research discovery prototype)"},
        )

    def close(self) -> None:
        self._http.close()

    def search_works(
        self,
        query: str,
        *,
        mode: SearchMode = "relevance",
        from_year: int | None = None,
        to_year: int | None = None,
        open_access_only: bool = False,
        require_abstract: bool = False,
        per_page: int = 25,
    ) -> OpenAlexPage:
        filters = ["is_retracted:false"]
        if require_abstract:
            filters.append("has_abstract:true")
        if from_year is not None:
            filters.append(f"from_publication_date:{from_year}-01-01")
        if to_year is not None:
            filters.append(f"to_publication_date:{to_year}-12-31")
        elif mode == "latest":
            # Some records carry future (scheduled-issue) dates; don't let them crowd "latest".
            filters.append(f"to_publication_date:{date.today().isoformat()}")
        if open_access_only:
            filters.append("is_oa:true")
        params: dict[str, str | int] = {
            "search": query,
            "filter": ",".join(filters),
            "sort": _SORTS[mode],
            "per-page": max(1, min(per_page, 100)),
            "select": WORK_FIELDS,
        }
        return self._page(self._get("/works", params))

    def semantic_search_works(
        self, text: str, *, per_page: int = SEMANTIC_MAX_RESULTS
    ) -> OpenAlexPage:
        """OpenAlex's embedding search: the user's own words go in as-is, no keyword rewriting."""
        params: dict[str, str | int] = {
            "search.semantic": text[:2000],
            "filter": "is_retracted:false,has_abstract:true",
            "per-page": max(1, min(per_page, SEMANTIC_MAX_RESULTS)),
            "select": WORK_FIELDS,
        }
        return self._page(self._get("/works", params))

    def works_in_topic(
        self, topic_id: str, *, from_year: int | None = None, per_page: int = 25
    ) -> OpenAlexPage:
        """Most-cited works tagged with an OpenAlex topic (a filter, not a text search)."""
        if not TOPIC_ID.match(topic_id):
            raise OpenAlexError(f"Invalid topic id {topic_id!r}")
        filters = [f"topics.id:{topic_id}", "is_retracted:false", "has_abstract:true"]
        if from_year is not None:
            filters.append(f"from_publication_date:{from_year}-01-01")
        params: dict[str, str | int] = {
            "filter": ",".join(filters),
            "sort": "cited_by_count:desc",
            "per-page": max(1, min(per_page, 100)),
            "select": WORK_FIELDS,
        }
        return self._page(self._get("/works", params))

    def search_topics(self, query: str, *, per_page: int = 12) -> list[dict[str, Any]]:
        """OpenAlex's topic taxonomy (~4.5k topics). Empty query = largest topics first."""
        params: dict[str, str | int] = {
            "per-page": max(1, min(per_page, 50)),
            "select": TOPIC_FIELDS,
        }
        if query.strip():
            params["search"] = query.strip()[:100]
        else:
            params["sort"] = "works_count:desc"
        return self._page(self._get("/topics", params)).results

    def get_topic(self, topic_id: str) -> dict[str, Any]:
        if not TOPIC_ID.match(topic_id):
            raise OpenAlexError(f"Invalid topic id {topic_id!r}")
        return self._get(f"/topics/{topic_id}", {"select": TOPIC_FIELDS})

    def get_works(self, openalex_ids: list[str], *, full: bool = False) -> list[dict[str, Any]]:
        """Fetch records for known OpenAlex work ids (brief by default, full for candidates)."""
        ids = [i for i in dict.fromkeys(openalex_ids) if i][:MAX_IDS_PER_FILTER]
        if not ids:
            return []
        params: dict[str, str | int] = {
            "filter": "openalex_id:" + "|".join(ids),
            "per-page": len(ids),
            "select": WORK_FIELDS if full else RELATED_FIELDS,
        }
        return self._page(self._get("/works", params)).results

    def related_work_ids(self, openalex_ids: list[str]) -> dict[str, list[str]]:
        """OpenAlex's own 'related works' for each given work (concept/citation neighbours)."""
        ids = [i for i in dict.fromkeys(openalex_ids) if i][:MAX_IDS_PER_FILTER]
        if not ids:
            return {}
        params: dict[str, str | int] = {
            "filter": "openalex_id:" + "|".join(ids),
            "per-page": len(ids),
            "select": "id,related_works",
        }
        out: dict[str, list[str]] = {}
        for rec in self._page(self._get("/works", params)).results:
            wid = str(rec.get("id") or "").rsplit("/", 1)[-1]
            related = rec.get("related_works") or []
            if wid and isinstance(related, list):
                out[wid] = [str(r).rsplit("/", 1)[-1] for r in related if isinstance(r, str)]
        return out

    def citing_works(self, openalex_id: str, limit: int = 5) -> list[dict[str, Any]]:
        """Most-cited works that cite the given work (verified follow-ups)."""
        params: dict[str, str | int] = {
            "filter": f"cites:{openalex_id},is_retracted:false",
            "sort": "cited_by_count:desc",
            "per-page": max(1, min(limit, 25)),
            "select": RELATED_FIELDS,
        }
        return self._page(self._get("/works", params)).results

    @staticmethod
    def _page(payload: dict[str, Any]) -> OpenAlexPage:
        results = payload.get("results")
        if not isinstance(results, list):
            raise OpenAlexError("OpenAlex response missing 'results' list")
        meta = payload.get("meta") or {}
        total = meta.get("count") if isinstance(meta, dict) else None
        return OpenAlexPage(
            results=[r for r in results if isinstance(r, dict)],
            total=total if isinstance(total, int) else None,
        )

    def _get(self, path: str, params: dict[str, str | int]) -> dict[str, Any]:
        key = hashlib.sha256(json.dumps([path, sorted(params.items())]).encode()).hexdigest()
        if self._cache is not None:
            cached = self._cache.get(key)
            if cached is not None:
                logger.info("openalex.cache.hit", extra={"path": path})
                return cached
        data = self._fetch(path, params)
        if self._cache is not None:
            self._cache.put(key, path, data, self._cache_ttl_s)
        return data

    def _fetch(self, path: str, params: dict[str, str | int]) -> dict[str, Any]:
        query: dict[str, str | int] = dict(params)
        if self._mailto:
            query["mailto"] = self._mailto
        if self._api_key:
            query["api_key"] = self._api_key
        url = f"{self._base_url}{path}"
        last_error: str = "unknown"

        for attempt in range(self._max_retries + 1):
            self._limiter.acquire()
            started = time.monotonic()
            retry_after: float | None = None
            try:
                response = self._http.get(url, params=query)
            except httpx.TimeoutException:
                last_error = "timeout"
            except httpx.TransportError as exc:
                last_error = f"transport_error:{type(exc).__name__}"
            else:
                duration_ms = round((time.monotonic() - started) * 1000)
                if response.status_code == 200:
                    logger.info(
                        "openalex.request.ok",
                        extra={"path": path, "attempt": attempt, "duration_ms": duration_ms},
                    )
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise OpenAlexError("OpenAlex returned invalid JSON") from exc
                    if not isinstance(data, dict):
                        raise OpenAlexError("OpenAlex returned unexpected JSON shape")
                    return data
                if response.status_code not in RETRYABLE_STATUS:
                    logger.warning(
                        "openalex.request.rejected",
                        extra={"path": path, "status_code": response.status_code},
                    )
                    raise OpenAlexError(f"OpenAlex rejected request ({response.status_code})")
                last_error = f"http_{response.status_code}"
                raw_wait = _parse_seconds(response.headers.get("Retry-After"))
                budget_gone = raw_wait is not None and raw_wait > MAX_RETRY_WAIT_S
                if response.status_code == 429 and raw_wait is not None and budget_gone:
                    logger.error(
                        "openalex.rate_limited", extra={"path": path, "retry_after_s": raw_wait}
                    )
                    raise OpenAlexRateLimited(raw_wait)
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))

            if attempt < self._max_retries:
                delay = retry_after if retry_after is not None else self._backoff(attempt)
                logger.warning(
                    "openalex.request.retry",
                    extra={
                        "path": path,
                        "attempt": attempt,
                        "reason": last_error,
                        "delay_s": delay,
                    },
                )
                self._sleep(delay)

        logger.error("openalex.request.failed", extra={"path": path, "reason": last_error})
        raise OpenAlexUnavailable(f"OpenAlex unavailable after retries ({last_error})")

    def _backoff(self, attempt: int) -> float:
        return float(min(self._backoff_base_s * (2**attempt) + random.uniform(0, 0.25), 10.0))


def _parse_seconds(value: str | None) -> float | None:
    try:
        return max(float(value), 0.0) if value else None
    except ValueError:
        return None


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(max(float(value), 0.0), 30.0)
    except ValueError:
        return None


def client_from_settings(settings: Settings, cache: ResponseCache | None = None) -> OpenAlexClient:
    return OpenAlexClient(
        settings.openalex_base_url,
        cache=cache,
        mailto=settings.openalex_mailto,
        api_key=settings.openalex_api_key.get_secret_value() if settings.openalex_api_key else None,
        timeout_s=settings.openalex_timeout_s,
        max_retries=settings.openalex_max_retries,
        requests_per_second=settings.openalex_requests_per_second,
    )
