"""Recover a missing abstract from Semantic Scholar or the paper's open-access PDF.

About 5% of OpenAlex records have no abstract, so their cards are metadata only. Two free
sources can fill some of that gap, tried in order of speed:

1. Semantic Scholar's Graph API (no account; an optional key raises the rate limit):
   its abstract, plus its open-access PDF link and arXiv id.
2. The open-access PDF (OpenAlex link, Semantic Scholar link, or arXiv): downloaded with a
   size cap and timeout, checked to really be a PDF, and the text under its "Abstract"
   heading on the first pages is taken verbatim.

The abstract is found by code, not by an LLM, so it is fast and exact; the card's
fact sheet is then written from it as usual. Downloaded files are untrusted data: only
text is extracted (no scripts, links or forms are followed) and only from the first few
pages, and later steps still treat that text as data, not instructions.
"""

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from papercrush.ingestion.openalex import RateLimiter

logger = logging.getLogger(__name__)

RESCUE_VERSION = "rescue-v1"
S2_URL = "https://api.semanticscholar.org/graph/v1/paper"
S2_FIELDS = "abstract,openAccessPdf,externalIds"
MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_PAGES = 3
MIN_WORDS = 40
MAX_WORDS = 600
USER_AGENT = "PaperCrush/0.1 (research paper discovery; open-access fetch)"

AbstractSource = Literal["semantic_scholar", "pdf"]
RescueStatus = Literal["found", "not_found", "retry"]


@dataclass
class Rescued:
    status: RescueStatus
    abstract: str | None = None
    source: AbstractSource | None = None
    url: str | None = None
    page: int | None = None
    notes: list[str] = field(default_factory=list)
    duration_ms: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": RESCUE_VERSION,
            "status": self.status,
            "source": self.source,
            "url": self.url,
            "page": self.page,
            "notes": self.notes,
            "duration_ms": self.duration_ms,
        }


# ---- Finding the abstract in PDF text ---------------------------------------------------

# "Abstract", "ABSTRACT", "Abstract" + em/en dash, "Abstract.", "Abstract:" at the start of a line.
_ABSTRACT_HEAD = re.compile(
    r"(?im)^[ \t]*a\s?b\s?s\s?t\s?r\s?a\s?c\s?t\b[ \t]*[.:\u2014\u2013-]?[ \t]*"
)
# Where the abstract ends: the next section or front-matter block.
_END = re.compile(
    r"(?im)^[ \t]*(?:"
    r"(?:\d{1,2}|[IVX]{1,4})\.?[ \t]+introduction\b"
    r"|introduction[ \t]*$"
    r"|keywords?\b|key[ \t]?words\b|index[ \t]terms\b|ccs[ \t]concepts\b"
    r"|(?:1|I)\.?[ \t]+[A-Z][A-Za-z ]{2,40}$"
    r")"
)
_ABSTRACT_PREFIX = re.compile(r"^abstract\b[\s.:\u2014\u2013-]*", re.I)
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_WS = re.compile(r"\s+")


def clean_text(raw: str) -> str:
    text = _HYPHEN_BREAK.sub(r"\1\2", raw.replace("\r", ""))
    return _WS.sub(" ", text).strip()


def find_abstract(pages: list[str]) -> tuple[str, int] | None:
    """The text under the "Abstract" heading, verbatim, and its 1-based page."""
    for i, page in enumerate(pages):
        head = _ABSTRACT_HEAD.search(page)
        if not head:
            continue
        rest = page[head.end() :]
        if i + 1 < len(pages):  # an abstract can run onto the next page
            rest += "\n" + pages[i + 1]
        end = _END.search(rest)
        text = clean_text(rest[: end.start()] if end else rest)
        words = text.split()
        if len(words) < MIN_WORDS:
            continue
        if len(words) > MAX_WORDS:  # no end marker found; keep whole sentences only
            cut = " ".join(words[:MAX_WORDS])
            text = cut[: cut.rfind(". ") + 1] if ". " in cut else cut
        return text, i + 1
    return None


def pdf_pages(data: bytes, max_pages: int = MAX_PAGES) -> list[str]:
    """Plain text of the first pages. Raises ValueError for files that aren't PDFs."""
    import pymupdf  # local import: only the worker needs it

    if not data.startswith(b"%PDF"):
        raise ValueError("not_a_pdf")
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return [doc[i].get_text("text") for i in range(min(max_pages, doc.page_count))]


# ---- Fetching ---------------------------------------------------------------------------


class RateLimited(Exception):
    pass


class Rescuer:
    def __init__(
        self,
        http: httpx.Client | None = None,
        *,
        s2_api_key: str | None = None,
        s2_requests_per_second: float = 1.0,
        timeout_s: float = 10.0,
        s2_retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.http = http or httpx.Client(
            timeout=timeout_s, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        self.s2_headers = {"x-api-key": s2_api_key} if s2_api_key else {}
        self.s2_limiter = RateLimiter(s2_requests_per_second, sleep=sleep)
        self.s2_retries = s2_retries
        self._sleep = sleep

    def semantic_scholar(self, doi: str) -> dict[str, Any] | None:
        """Semantic Scholar's record for a DOI, None if unknown. Raises RateLimited."""
        for attempt in range(self.s2_retries):
            self.s2_limiter.acquire()
            r = self.http.get(
                f"{S2_URL}/DOI:{doi}", params={"fields": S2_FIELDS}, headers=self.s2_headers
            )
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                self._sleep(1.5 * 2**attempt)  # the anonymous pool is shared; back off
                continue
            r.raise_for_status()
            data: dict[str, Any] = r.json()
            return data
        raise RateLimited()

    def download_pdf(self, url: str) -> bytes:
        """At most MAX_PDF_BYTES of a real PDF. Raises ValueError/httpx errors otherwise."""
        with self.http.stream("GET", url) as r:
            r.raise_for_status()
            size = int(r.headers.get("content-length") or 0)
            if size > MAX_PDF_BYTES:
                raise ValueError("too_large")
            buf = bytearray()
            for chunk in r.iter_bytes():
                if not buf and not chunk.startswith(b"%PDF"[: len(chunk)]):
                    raise ValueError("not_a_pdf")
                buf += chunk
                if len(buf) > MAX_PDF_BYTES:
                    raise ValueError("too_large")
        return bytes(buf)

    def rescue(self, *, doi: str | None, open_access_url: str | None) -> Rescued:
        started = time.monotonic()
        out = self._rescue(doi, open_access_url)
        out.duration_ms = round((time.monotonic() - started) * 1000)
        return out

    def _rescue(self, doi: str | None, open_access_url: str | None) -> Rescued:
        notes: list[str] = []
        urls: list[str] = [open_access_url] if open_access_url else []
        limited = False
        if doi:
            try:
                s2 = self.semantic_scholar(doi)
            except RateLimited:
                s2, limited = None, True
                notes.append("s2: rate_limited")
            except httpx.HTTPError as exc:
                s2 = None
                notes.append(f"s2: {type(exc).__name__}")
            if s2:
                text = _ABSTRACT_PREFIX.sub("", clean_text(s2.get("abstract") or ""))
                if len(text.split()) >= MIN_WORDS:
                    return Rescued(
                        "found",
                        text,
                        "semantic_scholar",
                        f"https://www.semanticscholar.org/paper/{s2.get('paperId', '')}",
                        notes=notes,
                    )
                notes.append("s2: no_abstract")
                pdf = (s2.get("openAccessPdf") or {}).get("url")
                arxiv = (s2.get("externalIds") or {}).get("ArXiv")
                urls += [u for u in (pdf, arxiv and f"https://arxiv.org/pdf/{arxiv}") if u]
            elif not limited:
                notes.append("s2: not_found")
        for url in dict.fromkeys(urls):
            try:
                pages = pdf_pages(self.download_pdf(url))
            except (ValueError, httpx.HTTPError, RuntimeError) as exc:
                code = getattr(getattr(exc, "response", None), "status_code", None)
                notes.append(f"pdf: {code or str(exc)[:40] or type(exc).__name__}")
                continue
            found = find_abstract(pages)
            if found:
                return Rescued("found", found[0], "pdf", url, found[1], notes)
            notes.append("pdf: no_abstract_heading")
        # Nothing found; if Semantic Scholar was only busy, it is worth asking again later.
        return Rescued("retry" if limited else "not_found", notes=notes)


def rescuer_from_settings(settings: Any) -> Rescuer | None:
    if not settings.abstract_rescue_enabled:
        return None
    key = settings.semantic_scholar_api_key
    return Rescuer(
        s2_api_key=key.get_secret_value() if key else None,
        s2_requests_per_second=settings.semantic_scholar_requests_per_second,
        timeout_s=settings.abstract_rescue_timeout_s,
    )
