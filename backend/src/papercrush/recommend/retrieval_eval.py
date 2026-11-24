"""Metrics for the candidate-generation stage (used by scripts/evaluate_retrieval.py).

The ranker can only order what retrieval finds, so retrieval is measured on its own:
  * per-source size and *unique* contribution (what would be lost without that source)
  * Jaccard overlap between sources
  * abstract coverage (no abstract => no real profile)
  * on-topic-ness: mean cosine between the query and the candidates, per source
  * recall against human labels, when a labels file is given

Labels are pooled judgements: a person marks candidates (and may add known-relevant
papers that retrieval missed) as relevant. Recall is only as good as those labels, and
papers nobody judged count as not relevant; we report how many labels each query has.
"""

import csv
import statistics
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

TRUTHY = {"1", "y", "yes", "true", "relevant"}


@dataclass
class PoolItem:
    openalex_id: str
    title: str
    publication_year: int | None
    has_abstract: bool
    sources: set[str]
    similarity: float | None = None  # cosine(query, paper); None without embeddings


@dataclass
class SourceStats:
    count: int
    unique: int
    abstract_rate: float
    mean_similarity: float | None


@dataclass
class QueryReport:
    query: str
    pool_size: int
    abstract_rate: float
    mean_similarity: float | None
    by_source: dict[str, SourceStats]
    overlap: dict[str, float]  # "a&b" -> Jaccard
    duration_ms: int
    labelled: int = 0
    recall: float | None = None
    recall_by_source: dict[str, float] = field(default_factory=dict)


def _mean(xs: Iterable[float | None]) -> float | None:
    vals = [x for x in xs if x is not None]
    return statistics.fmean(vals) if vals else None


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def recall(found: set[str], relevant: set[str]) -> float | None:
    return len(found & relevant) / len(relevant) if relevant else None


def report(
    query: str, pool: list[PoolItem], duration_ms: int, relevant: set[str] | None = None
) -> QueryReport:
    sources = sorted({s for p in pool for s in p.sources})
    ids_by_source = {s: {p.openalex_id for p in pool if s in p.sources} for s in sources}
    by_source = {}
    for s in sources:
        items = [p for p in pool if s in p.sources]
        by_source[s] = SourceStats(
            count=len(items),
            unique=sum(1 for p in items if p.sources == {s}),
            abstract_rate=sum(p.has_abstract for p in items) / len(items),
            mean_similarity=_mean(p.similarity for p in items),
        )
    overlap = {
        f"{a}&{b}": jaccard(ids_by_source[a], ids_by_source[b])
        for i, a in enumerate(sources)
        for b in sources[i + 1 :]
    }
    rel = relevant or set()
    return QueryReport(
        query=query,
        pool_size=len(pool),
        abstract_rate=sum(p.has_abstract for p in pool) / len(pool) if pool else 0.0,
        mean_similarity=_mean(p.similarity for p in pool),
        by_source=by_source,
        overlap=overlap,
        duration_ms=duration_ms,
        labelled=len(rel),
        recall=recall({p.openalex_id for p in pool}, rel),
        recall_by_source={
            s: r for s, ids in ids_by_source.items() if (r := recall(ids, rel)) is not None
        },
    )


LABEL_COLUMNS = [
    "query",
    "openalex_id",
    "title",
    "publication_year",
    "sources",
    "similarity",
    "relevant",
]


def write_label_sheet(path: Path, pools: Mapping[str, list[PoolItem]]) -> int:
    """CSV for a person to fill in the `relevant` column (1/0). Returns rows written."""
    rows = 0
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LABEL_COLUMNS)
        w.writeheader()
        for query, pool in pools.items():
            for p in sorted(pool, key=lambda p: -(p.similarity or 0.0)):
                w.writerow(
                    {
                        "query": query,
                        "openalex_id": p.openalex_id,
                        "title": p.title,
                        "publication_year": p.publication_year or "",
                        "sources": "+".join(sorted(p.sources)),
                        "similarity": f"{p.similarity:.3f}" if p.similarity is not None else "",
                        "relevant": "",
                    }
                )
                rows += 1
    return rows


def read_labels(path: Path) -> dict[str, set[str]]:
    """query -> relevant OpenAlex ids. Blank `relevant` cells are unjudged and skipped."""
    out: dict[str, set[str]] = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            query = (row.get("query") or "").strip()
            wid = (row.get("openalex_id") or "").strip().rsplit("/", 1)[-1]
            if query and wid and (row.get("relevant") or "").strip().lower() in TRUTHY:
                out.setdefault(query, set()).add(wid)
    return out
