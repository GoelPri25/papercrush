from papercrush.matching import explain_match, query_terms
from tests.factories import SAMPLE_ABSTRACT


def test_query_terms_drop_stopwords_and_duplicates() -> None:
    assert query_terms("A method for Sparse attention, sparse ATTENTION in models") == [
        "sparse",
        "attention",
    ]


def test_explanation_quotes_real_abstract_text_and_topics() -> None:
    m = explain_match(
        "sparse attention for long documents",
        title="Synthetic Paper",
        abstract=SAMPLE_ABSTRACT,
        topics=["Attention", "Natural Language Processing"],
    )
    assert m.strength == "strong"
    assert {"sparse", "attention", "long", "documents"} <= set(m.matched_terms)
    sources = [e.source for e in m.evidence]
    assert sources == ["metadata", "abstract"]
    assert m.evidence[1].quote in SAMPLE_ABSTRACT  # verbatim sentence
    assert "Attention" in m.text


def test_no_overlap_is_honest_not_invented() -> None:
    m = explain_match(
        "protein folding", title="Synthetic Paper", abstract=SAMPLE_ABSTRACT, topics=["NLP"]
    )
    assert m.strength == "weak"
    assert m.matched_terms == [] and m.evidence == []
    assert "don't use your exact words" in m.text


def test_works_without_abstract() -> None:
    m = explain_match(
        "sparse attention", title="Sparse Attention Revisited", abstract=None, topics=[]
    )
    assert m.matched_terms == ["sparse", "attention"]
    assert m.evidence[0].quote == "title: Sparse Attention Revisited"


def test_run_on_abstract_sentence_is_cut_but_stays_verbatim() -> None:
    abstract = "Sparse attention " + " ".join(["token"] * 400)  # no sentence breaks
    m = explain_match("sparse attention", title="T", abstract=abstract, topics=[])
    quote = m.evidence[0].quote
    assert len(quote) <= 800 and abstract.startswith(quote)
