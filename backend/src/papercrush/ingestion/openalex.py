"""Minimal OpenAlex Works client with timeouts, retries, backoff and client-side rate limiting."""

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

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
    ) -> None:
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

    def get_works(self, openalex_ids: list[str]) -> list[dict[str, Any]]:
        """Fetch brief records for known OpenAlex work ids (e.g. a paper's references)."""
        ids = [i for i in dict.fromkeys(openalex_ids) if i][:MAX_IDS_PER_FILTER]
        if not ids:
            return []
        params: dict[str, str | int] = {
            "filter": "openalex_id:" + "|".join(ids),
            "per-page": len(ids),
            "select": RELATED_FIELDS,
        }
        return self._page(self._get("/works", params)).results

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


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(max(float(value), 0.0), 30.0)
    except ValueError:
        return None


def client_from_settings(settings: Settings) -> OpenAlexClient:
    return OpenAlexClient(
        settings.openalex_base_url,
        mailto=settings.openalex_mailto,
        api_key=settings.openalex_api_key.get_secret_value() if settings.openalex_api_key else None,
        timeout_s=settings.openalex_timeout_s,
        max_retries=settings.openalex_max_retries,
        requests_per_second=settings.openalex_requests_per_second,
    )
