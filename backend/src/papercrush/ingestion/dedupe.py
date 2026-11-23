"""In-batch deduplication of normalized papers.

OpenAlex can return the same work more than once (e.g. a preprint and its published
version, or records sharing a DOI). We merge on DOI, OpenAlex id, and a long
normalized title with nearby publication years, keeping the best-quality record at
the position of its first (highest-ranked) occurrence.
"""

from papercrush.ingestion.domain import NormalizedPaper

MIN_TITLE_KEY_LEN = 25
MAX_YEAR_GAP = 2


def _keys(paper: NormalizedPaper) -> list[str]:
    keys = [f"oa:{paper.openalex_id}"]
    if paper.doi:
        keys.append(f"doi:{paper.doi}")
    if len(paper.title_key) >= MIN_TITLE_KEY_LEN:
        keys.append(f"title:{paper.title_key}")
    return keys


def quality(paper: NormalizedPaper) -> tuple[int, int, int, int, int]:
    """Higher is better: prefer published records with DOI and abstract."""
    return (
        int(paper.doi is not None),
        int(paper.abstract is not None),
        int(paper.work_type != "preprint"),
        len(paper.authors) > 0,
        paper.cited_by_count,
    )


def _years_compatible(a: NormalizedPaper, b: NormalizedPaper) -> bool:
    if a.publication_year is None or b.publication_year is None:
        return True
    return abs(a.publication_year - b.publication_year) <= MAX_YEAR_GAP


def is_duplicate(a: NormalizedPaper, b: NormalizedPaper) -> bool:
    if a.openalex_id == b.openalex_id:
        return True
    if a.doi and b.doi:
        # Two different DOIs are different works even if the titles match.
        return a.doi == b.doi
    return (
        len(a.title_key) >= MIN_TITLE_KEY_LEN
        and a.title_key == b.title_key
        and _years_compatible(a, b)
    )


def dedupe_papers(papers: list[NormalizedPaper]) -> list[NormalizedPaper]:
    kept: list[NormalizedPaper] = []
    index_by_key: dict[str, int] = {}
    for paper in papers:
        match: int | None = None
        for key in _keys(paper):
            idx = index_by_key.get(key)
            if idx is not None and is_duplicate(kept[idx], paper):
                match = idx
                break
        if match is None:
            kept.append(paper)
            match = len(kept) - 1
        elif quality(paper) > quality(kept[match]):
            kept[match] = paper
        for key in _keys(paper):
            index_by_key.setdefault(key, match)
    return kept
