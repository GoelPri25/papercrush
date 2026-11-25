from typing import Any

import httpx
import pymupdf
import pytest
import respx

from papercrush.ingestion.fulltext import MAX_PDF_BYTES, Rescuer, find_abstract, pdf_pages
from tests.factories import SAMPLE_ABSTRACT

S2 = "https://api.semanticscholar.org/graph/v1/paper"
LONG = SAMPLE_ABSTRACT + " " + SAMPLE_ABSTRACT  # > 40 words


def make_pdf(*pages: str) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=9)
    data: bytes = doc.tobytes()
    doc.close()
    return data


def test_abstract_is_the_text_under_its_heading_until_the_introduction() -> None:
    page = (
        "Synthetic Paper: Sparse Attention\nAda Synthetic, Bo Fixture\n\nAbstract\n"
        + LONG.replace(". ", ".\n")
        + "\n\n1 Introduction\nLong documents are everywhere."
    )
    text, number = find_abstract(["cover page", page])  # type: ignore[misc]
    assert number == 2
    assert text.startswith("We propose SparseMatch") and text.endswith("longer contexts.")
    assert "Introduction" not in text


def test_other_heading_styles_and_hyphenated_line_breaks() -> None:
    page = "ABSTRACT—We propose Sparse-\nMatch, a synthetic method. " + LONG + "\nIndex Terms—x"
    text, _ = find_abstract([page])  # type: ignore[misc]
    assert text.startswith("We propose SparseMatch, a synthetic method.")
    assert "Index Terms" not in text
    assert find_abstract(["No heading here. " + LONG]) is None
    assert find_abstract(["Abstract\nToo short.\n1 Introduction"]) is None


def test_pdf_pages_reads_text_and_rejects_non_pdfs() -> None:
    pages = pdf_pages(make_pdf("Abstract\n" + LONG, "page two", "three", "four"))
    assert len(pages) == 3 and "SparseMatch" in pages[0]
    with pytest.raises(ValueError, match="not_a_pdf"):
        pdf_pages(b"<html>login</html>")


def rescuer() -> Rescuer:
    return Rescuer(httpx.Client(), s2_requests_per_second=0, sleep=lambda _: None)


def s2(**fields: Any) -> httpx.Response:
    return httpx.Response(200, json={"paperId": "abc", "externalIds": {}, **fields})


@respx.mock
def test_semantic_scholar_abstract_is_used_first_without_downloading() -> None:
    respx.get(f"{S2}/DOI:10.1/x").mock(return_value=s2(abstract="Abstract " + LONG))
    out = rescuer().rescue(doi="10.1/x", open_access_url="https://oa.test/x.pdf")
    assert out.status == "found" and out.source == "semantic_scholar"
    assert out.abstract and out.abstract.startswith("We propose SparseMatch")
    assert out.url == "https://www.semanticscholar.org/paper/abc"


@respx.mock
def test_falls_back_to_the_pdf_and_records_the_page() -> None:
    respx.get(f"{S2}/DOI:10.1/x").mock(return_value=s2(abstract=None, externalIds={"ArXiv": "1"}))
    respx.get("https://oa.test/x.pdf").mock(return_value=httpx.Response(403))
    pdf = make_pdf("Title\n\nAbstract\n" + LONG + "\n\n1 Introduction\nText.")
    respx.get("https://arxiv.org/pdf/1").mock(return_value=httpx.Response(200, content=pdf))
    out = rescuer().rescue(doi="10.1/x", open_access_url="https://oa.test/x.pdf")
    assert out.status == "found" and out.source == "pdf" and out.page == 1
    assert out.url == "https://arxiv.org/pdf/1"
    assert "s2: no_abstract" in out.notes and "pdf: 403" in out.notes


@respx.mock
def test_login_pages_and_huge_files_are_not_read() -> None:
    respx.get(f"{S2}/DOI:10.1/x").mock(return_value=httpx.Response(404))
    respx.get("https://oa.test/page").mock(return_value=httpx.Response(200, text="<html>"))
    out = rescuer().rescue(doi="10.1/x", open_access_url="https://oa.test/page")
    assert out.status == "not_found" and out.notes == ["s2: not_found", "pdf: not_a_pdf"]

    big = httpx.Response(200, content=b"%PDF", headers={"content-length": str(MAX_PDF_BYTES + 1)})
    respx.get("https://oa.test/big.pdf").mock(return_value=big)
    with pytest.raises(ValueError, match="too_large"):
        rescuer().download_pdf("https://oa.test/big.pdf")


@respx.mock
def test_a_busy_semantic_scholar_means_try_again_later() -> None:
    respx.get(f"{S2}/DOI:10.1/x").mock(return_value=httpx.Response(429))
    out = rescuer().rescue(doi="10.1/x", open_access_url=None)
    assert out.status == "retry" and out.notes == ["s2: rate_limited"]
    assert rescuer().rescue(doi=None, open_access_url=None).status == "not_found"
