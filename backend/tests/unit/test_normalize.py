from papercrush.ingestion.normalize import (
    clean_text,
    normalize_doi,
    normalize_openalex_id,
    normalize_work,
    reconstruct_abstract,
)
from tests.factories import SAMPLE_ABSTRACT, inverted_index, work


def test_reconstructs_abstract_from_inverted_index() -> None:
    assert reconstruct_abstract(inverted_index(SAMPLE_ABSTRACT)) == SAMPLE_ABSTRACT


def test_reconstruct_abstract_handles_missing_and_malformed() -> None:
    assert reconstruct_abstract(None) is None
    assert reconstruct_abstract({}) is None
    assert reconstruct_abstract({"word": "not-a-list"}) is None
    assert reconstruct_abstract({"b": [1], "a": [0], "bad": [-1]}) == "a b"


def test_doi_normalization() -> None:
    assert normalize_doi("https://doi.org/10.1000/ABC.Def") == "10.1000/abc.def"
    assert normalize_doi("doi:10.1/x") == "10.1/x"
    assert normalize_doi("not a doi") is None
    assert normalize_doi(None) is None


def test_openalex_id_normalization() -> None:
    assert normalize_openalex_id("https://openalex.org/W123") == "W123"
    assert normalize_openalex_id("https://openalex.org/A123") is None


def test_clean_text_strips_markup() -> None:
    assert clean_text("<i>Deep</i>  learning &amp; <sup>2</sup>") == "Deep learning & 2"


def test_full_record() -> None:
    paper = normalize_work(
        work(7, referenced_works=["https://openalex.org/W2", "https://openalex.org/W3", "junk"])
    )
    assert paper is not None
    assert paper.openalex_id == "W1007"
    assert paper.doi == "10.9999/synth.7"
    assert paper.source_url == "https://doi.org/10.9999/synth.7"
    assert [a.name for a in paper.authors] == ["Ada Synthetic", "Bo Fixture"]
    assert paper.authors[0].openalex_id == "A1"
    assert paper.venue == "Synthetic Proceedings"
    assert paper.topics == ["Natural Language Processing", "Attention"]
    assert paper.abstract == SAMPLE_ABSTRACT
    assert paper.referenced_work_ids == ["W2", "W3"]


def test_incomplete_record_keeps_missing_fields_missing() -> None:
    paper = normalize_work(
        work(
            2,
            doi=None,
            abstract=None,
            year=None,
            authorships=None,
            primary_location=None,
            primary_topic=None,
            topics=None,
            cited_by_count=None,
        )
    )
    assert paper is not None
    assert paper.doi is None
    assert paper.abstract is None
    assert paper.publication_year is None
    assert paper.authors == []
    assert paper.venue is None
    assert paper.topics == []
    assert paper.cited_by_count == 0
    assert paper.source_url == "https://openalex.org/W1002"


def test_landing_page_used_when_no_doi() -> None:
    paper = normalize_work(work(3, doi=None))
    assert paper is not None and paper.source_url == "https://example.org/synthetic/3"


def test_records_without_title_or_id_are_dropped() -> None:
    assert normalize_work(work(1, title="", display_name=None)) is None
    assert normalize_work(work(1, id=None)) is None


def test_implausible_year_is_dropped() -> None:
    paper = normalize_work(work(1, year=None, publication_year=9999))
    assert paper is not None and paper.publication_year is None


def test_literal_escape_sequences_become_spaces_but_latex_survives() -> None:
    raw = "results here.\\nThe series\\n\\nfollow a walk. lag \\nstructure varies.\\t End"
    assert clean_text(raw) == "results here. The series follow a walk. lag structure varies. End"
    assert (
        clean_text("gradient $\\nabla f$ and $\\theta \\neq 0$")
        == "gradient $\\nabla f$ and $\\theta \\neq 0$"
    )
