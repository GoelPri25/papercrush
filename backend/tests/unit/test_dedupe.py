from typing import Any

from papercrush.ingestion.dedupe import dedupe_papers
from papercrush.ingestion.domain import NormalizedPaper
from papercrush.ingestion.normalize import normalize_work
from tests.factories import work


def n(raw: dict[str, Any]) -> NormalizedPaper:
    paper = normalize_work(raw)
    assert paper is not None
    return paper


def test_same_openalex_id_collapses() -> None:
    assert len(dedupe_papers([n(work(1)), n(work(1))])) == 1


def test_same_doi_different_ids_collapses_and_keeps_rank_position() -> None:
    a = n(work(1))
    b = n(work(2, doi="https://doi.org/10.9999/SYNTH.1", title="Something else entirely here"))
    c = n(work(3))
    out = dedupe_papers([a, c, b])
    # The better record (more citations) wins but takes the first occurrence's rank.
    assert [p.openalex_id for p in out] == ["W1002", "W1003"]


def test_preprint_and_published_version_merge_preferring_better_record() -> None:
    title = "Synthetic Paper: Sparse Attention for Long Documents"
    preprint = n(work(1, title=title, doi=None, abstract=None, year=2022, type="preprint"))
    published = n(work(2, title=title.upper(), year=2023))
    out = dedupe_papers([preprint, published])
    assert len(out) == 1
    assert out[0].openalex_id == "W1002"  # has DOI and abstract


def test_same_title_different_dois_are_distinct_works() -> None:
    title = "Synthetic Paper: Sparse Attention for Long Documents"
    a = n(work(1, title=title))
    b = n(work(2, title=title))
    assert len(dedupe_papers([a, b])) == 2


def test_short_generic_titles_do_not_merge() -> None:
    a = n(work(1, title="Introduction", doi=None))
    b = n(work(2, title="Introduction", doi=None))
    assert len(dedupe_papers([a, b])) == 2


def test_same_title_far_apart_years_do_not_merge() -> None:
    title = "Synthetic Paper: Sparse Attention for Long Documents"
    a = n(work(1, title=title, doi=None, year=2001))
    b = n(work(2, title=title, doi=None, year=2020))
    assert len(dedupe_papers([a, b])) == 2


def test_arxiv_preprint_doi_merges_with_published_version() -> None:
    title = "Synthetic Paper: Pre-training Deep Bidirectional Encoders"
    preprint = n(
        work(
            1,
            title=title,
            doi="https://doi.org/10.48550/arXiv.1810.04805",
            year=2018,
            type="preprint",
        )
    )
    published = n(
        work(
            2, title=title, doi="https://doi.org/10.18653/v1/n19-1423", year=2019, cited_by_count=1
        )
    )
    out = dedupe_papers([preprint, published])
    assert [p.openalex_id for p in out] == ["W1002"]  # publisher DOI wins over arXiv DOI


def test_zenodo_versions_of_one_upload_merge() -> None:
    # Zenodo mints a DOI per uploaded version; OpenAlex lists each as its own work.
    title = "Graph Neural Networks For Recommendation Systems: A Review"
    v1 = n(work(1, title=title, doi="https://doi.org/10.5281/zenodo.24099883", year=2026))
    v2 = n(work(2, title=title, doi="https://doi.org/10.5281/zenodo.24099960", year=2026))
    assert len(dedupe_papers([v1, v2])) == 1
