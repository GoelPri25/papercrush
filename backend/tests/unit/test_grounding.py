from papercrush.profiles.grounding import (
    ground_output,
    normalize_for_match,
    numbers_supported,
    quote_supported,
)
from papercrush.profiles.schema import LLMClaim, LLMProfileOutput
from tests.factories import SAMPLE_ABSTRACT

SOURCE = normalize_for_match(SAMPLE_ABSTRACT)


def claim(text: str, *quotes: str) -> LLMClaim:
    return LLMClaim(text=text, evidence_quotes=list(quotes))


def test_quote_matching_is_whitespace_case_and_typography_tolerant() -> None:
    assert quote_supported("we   PROPOSE SparseMatch", SOURCE)
    assert quote_supported("“block-sparse attention based on learned routing”", SOURCE)
    assert quote_supported("We propose SparseMatch ... based on learned routing", SOURCE)


def test_paraphrased_or_too_short_quotes_rejected() -> None:
    assert not quote_supported("We introduce SparseMatch", SOURCE)
    assert not quote_supported("SparseMatch", SOURCE)


def test_numbers_must_be_in_evidence() -> None:
    assert numbers_supported("Gains of 4.2 points", ["improves accuracy by 4.2 points"])
    assert not numbers_supported("Gains of 12 points", ["improves accuracy by 4.2 points"])
    assert numbers_supported("Published 2023", [], frozenset({"2023"}))


def test_ground_output_keeps_supported_and_drops_hallucinations() -> None:
    output = LLMProfileOutput(
        about_me=claim(
            "I'm SparseMatch, built for long reads.",
            "We propose SparseMatch, a synthetic attention method",
        ),
        main_contribution=claim("A new attention method.", "this sentence is not in the abstract"),
        method=claim(
            "Block-sparse attention with learned routing.",
            "block-sparse attention based on learned routing",
        ),
        biggest_flex=claim(
            "I beat dense baselines by 15 points!",
            "improves accuracy by 4.2 points over dense baselines",
        ),
        red_flags=[
            claim("English only.", "the method is limited to English text"),
            claim("Uses attention.", "block-sparse attention based on learned routing"),
        ],
    )
    fields, report = ground_output(output, SAMPLE_ABSTRACT, 2023)
    assert fields.about_me is not None
    assert fields.method is not None
    assert fields.main_contribution is None
    assert fields.biggest_flex is None  # invented "15"
    assert [r.text for r in fields.red_flags] == ["English only."]
    reasons = {d["field"]: d["reason"] for d in report.dropped}
    assert reasons == {
        "main_contribution": "no_verbatim_evidence",
        "biggest_flex": "unsupported_number",
        "red_flags[1]": "evidence_not_a_limitation",
    }
    assert report.as_dict()["supported_claim_rate"] == 0.5


def test_partial_quote_support_keeps_only_verified_quotes() -> None:
    output = LLMProfileOutput(
        about_me=claim("Hello.", "We propose SparseMatch", "fabricated quote about results"),
        main_contribution=None,
        method=None,
        biggest_flex=None,
        red_flags=[],
    )
    fields, report = ground_output(output, SAMPLE_ABSTRACT)
    assert fields.about_me is not None
    assert [e.quote for e in fields.about_me.evidence] == ["We propose SparseMatch"]
    assert report.removed_quotes == 1
