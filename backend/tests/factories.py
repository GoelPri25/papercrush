"""Builders for SYNTHETIC OpenAlex work records used in tests only.

These are not real papers. Titles are prefixed with "Synthetic" so they can never be
mistaken for real scholarly metadata.
"""

from typing import Any

SAMPLE_ABSTRACT = (
    "We propose SparseMatch, a synthetic attention method for long documents. "
    "Our approach uses block-sparse attention based on learned routing. "
    "On the synthetic benchmark it improves accuracy by 4.2 points over dense baselines. "
    "However, the method is limited to English text and requires 8 GPUs for training. "
    "We release code to support future work on multilingual settings and longer contexts."
)


def inverted_index(text: str) -> dict[str, list[int]]:
    index: dict[str, list[int]] = {}
    for i, word in enumerate(text.split(" ")):
        index.setdefault(word, []).append(i)
    return index


def work(
    n: int = 1,
    *,
    title: str | None = None,
    doi: str | bool | None = True,
    abstract: str | None = SAMPLE_ABSTRACT,
    year: int | None = 2023,
    **overrides: Any,
) -> dict[str, Any]:
    default_title = f"Synthetic Paper {n}: Sparse Attention for Long Documents"
    record: dict[str, Any] = {
        "id": f"https://openalex.org/W{1000 + n}",
        "doi": (f"https://doi.org/10.9999/SYNTH.{n}" if doi is True else doi or None),
        "title": default_title if title is None else title,
        "display_name": default_title if title is None else title,
        "publication_year": year,
        "publication_date": f"{year}-05-01" if year else None,
        "authorships": [
            {"author": {"id": "https://openalex.org/A1", "display_name": "Ada Synthetic"}},
            {"author": {"id": "https://openalex.org/A2", "display_name": "Bo Fixture"}},
        ],
        "primary_location": {
            "landing_page_url": f"https://example.org/synthetic/{n}",
            "source": {"display_name": "Synthetic Proceedings"},
        },
        "best_oa_location": None,
        "open_access": {"is_oa": False, "oa_url": None},
        "abstract_inverted_index": inverted_index(abstract) if abstract else None,
        "primary_topic": {"display_name": "Natural Language Processing"},
        "topics": [{"display_name": "Natural Language Processing"}, {"display_name": "Attention"}],
        "keywords": [],
        "cited_by_count": 10 * n,
        "type": "article",
        "language": "en",
        "is_retracted": False,
        "updated_date": "2026-01-01T00:00:00",
    }
    record.update(overrides)
    return record


def page(*works: dict[str, Any], total: int | None = None) -> dict[str, Any]:
    return {"meta": {"count": total if total is not None else len(works)}, "results": list(works)}
