"""Convert raw OpenAlex work records into NormalizedPaper.

Defensive by design: OpenAlex records are frequently incomplete (no abstract, no DOI,
no year, empty author list). Missing data stays missing; we never fill it in.
"""

import html
import re
from datetime import UTC, date, datetime
from typing import Any

from papercrush.ingestion.domain import Author, NormalizedPaper

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
# Some OpenAlex abstracts contain escape sequences as literal text ("results.\\nThe"), which
# would show as "\\n" in the app. LaTeX commands that start the same way are kept.
_LITERAL_ESCAPE_RE = re.compile(
    r"\\[nrt](?!abla|eq|u\b|ewline|ot\b|otin|heta|imes|au\b|ext|ilde|ho\b|ight|m\b|o\b)"
)
_DOI_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
MAX_TOPICS = 5
MAX_AUTHORS = 100
MAX_REFERENCES = 500


def clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = _TAG_RE.sub(" ", html.unescape(value))
    text = _LITERAL_ESCAPE_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text or None


def normalize_doi(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    doi = _DOI_RE.sub("", value.strip()).strip().lower()
    return doi if doi.startswith("10.") and "/" in doi else None


def normalize_openalex_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    short = value.rstrip("/").rsplit("/", 1)[-1].upper()
    return short if re.fullmatch(r"W\d+", short) else None


def reconstruct_abstract(inverted_index: Any) -> str | None:
    """OpenAlex stores abstracts as {word: [positions]}; rebuild the plain text."""
    if not isinstance(inverted_index, dict) or not inverted_index:
        return None
    positions: dict[int, str] = {}
    for word, idxs in inverted_index.items():
        if not isinstance(word, str) or not isinstance(idxs, list):
            continue
        for idx in idxs:
            if isinstance(idx, int) and idx >= 0:
                positions[idx] = word
    if not positions:
        return None
    text = " ".join(positions[i] for i in sorted(positions))
    return clean_text(text)


def _valid_year(value: Any) -> int | None:
    if isinstance(value, int) and 1500 <= value <= datetime.now(UTC).year + 1:
        return value
    return None


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _authors(authorships: Any) -> list[Author]:
    authors: list[Author] = []
    if not isinstance(authorships, list):
        return authors
    for entry in authorships[:MAX_AUTHORS]:
        author = _dict(_dict(entry).get("author"))
        name = clean_text(author.get("display_name"))
        if not name:
            continue
        orcid = author.get("orcid")
        authors.append(
            Author(
                name=name,
                openalex_id=normalize_author_id(author.get("id")),
                orcid=orcid if isinstance(orcid, str) else None,
            )
        )
    return authors


def normalize_author_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    short = value.rstrip("/").rsplit("/", 1)[-1].upper()
    return short if re.fullmatch(r"A\d+", short) else None


def _topics(raw: dict[str, Any]) -> list[str]:
    names: list[str] = []
    primary = clean_text(_dict(raw.get("primary_topic")).get("display_name"))
    if primary:
        names.append(primary)
    for key in ("topics", "keywords"):
        items = raw.get(key)
        if isinstance(items, list):
            for item in items:
                name = clean_text(_dict(item).get("display_name"))
                if name:
                    names.append(name)
    seen: set[str] = set()
    unique: list[str] = []
    for name in names:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            unique.append(name)
    return unique[:MAX_TOPICS]


def normalize_work(raw: dict[str, Any]) -> NormalizedPaper | None:
    """Return None for records that can't be shown honestly (no id or no title)."""
    openalex_id = normalize_openalex_id(raw.get("id"))
    title = clean_text(raw.get("title")) or clean_text(raw.get("display_name"))
    if not openalex_id or not title:
        return None

    doi = normalize_doi(raw.get("doi"))
    primary_location = _dict(raw.get("primary_location"))
    best_oa = _dict(raw.get("best_oa_location"))
    open_access = _dict(raw.get("open_access"))
    venue = clean_text(_dict(primary_location.get("source")).get("display_name"))

    landing = primary_location.get("landing_page_url")
    if doi:
        source_url = f"https://doi.org/{doi}"
    elif isinstance(landing, str) and landing.startswith("http"):
        source_url = landing
    else:
        source_url = f"https://openalex.org/{openalex_id}"

    oa_url = open_access.get("oa_url") or best_oa.get("pdf_url") or best_oa.get("landing_page_url")
    cited = raw.get("cited_by_count")
    work_type = raw.get("type")
    language = raw.get("language")

    return NormalizedPaper(
        openalex_id=openalex_id,
        doi=doi,
        title=title,
        authors=_authors(raw.get("authorships")),
        publication_year=_valid_year(raw.get("publication_year")),
        publication_date=_parse_date(raw.get("publication_date")),
        venue=venue,
        abstract=reconstruct_abstract(raw.get("abstract_inverted_index")),
        topics=_topics(raw),
        source_url=source_url,
        open_access_url=oa_url if isinstance(oa_url, str) and oa_url.startswith("http") else None,
        is_open_access=bool(open_access.get("is_oa")),
        cited_by_count=cited if isinstance(cited, int) and cited >= 0 else 0,
        work_type=work_type if isinstance(work_type, str) else None,
        language=language if isinstance(language, str) else None,
        is_retracted=bool(raw.get("is_retracted")),
        source_updated_at=_parse_datetime(raw.get("updated_date")),
        referenced_work_ids=_referenced(raw.get("referenced_works")),
    )


def _referenced(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    ids = (normalize_openalex_id(v) for v in value)
    return list(dict.fromkeys(i for i in ids if i))[:MAX_REFERENCES]
