from papercrush.profiles.grounding import (
    ground_output,
    normalize_for_match,
    numbers_supported,
    quote_supported,
)
from papercrush.profiles.schema import (
    ClaimBasis,
    LLMClaim,
    LLMGreenFlag,
    LLMLookingFor,
    LLMPersonalityOutput,
    LLMRedFlag,
)
from tests.factories import SAMPLE_ABSTRACT

SOURCE = normalize_for_match(SAMPLE_ABSTRACT)


def claim(text: str, *quotes: str, fact: str | None = None) -> LLMClaim:
    return LLMClaim(fact=fact or text, persona_text=text, evidence_quotes=list(quotes))


def output(**kw: object) -> LLMPersonalityOutput:
    base: dict[str, object] = {
        "about_me": claim("I'm SparseMatch.", "We propose SparseMatch"),
        "biggest_flex": None,
        "looking_for": [],
        "green_flags": [],
        "red_flags": [],
    }
    base.update(kw)
    return LLMPersonalityOutput.model_validate(base)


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


def test_invented_metric_in_persona_rewrite_is_dropped() -> None:
    # Fact is faithful, but the creative rewrite inflates the number.
    flex = LLMClaim(
        fact="It improves accuracy by 4.2 points.",
        persona_text="I crush baselines by 15 points!",
        evidence_quotes=["improves accuracy by 4.2 points over dense baselines"],
    )
    fields, report = ground_output(output(biggest_flex=flex), SAMPLE_ABSTRACT)
    assert fields.biggest_flex is None
    assert report.dropped == [{"field": "biggest_flex", "reason": "unsupported_number"}]


def test_about_me_over_40_words_is_dropped() -> None:
    long = " ".join(["word"] * 41)
    fields, report = ground_output(
        output(about_me=claim(long, "We propose SparseMatch")), SAMPLE_ABSTRACT
    )
    assert fields.about_me is None
    assert report.dropped[0]["reason"] == "too_long"


def test_green_flags_distinguish_architecture_from_experiments() -> None:
    green = [
        LLMGreenFlag(
            fact="Uses block-sparse attention.",
            persona_text="I'm built sparse.",
            evidence_quotes=["block-sparse attention based on learned routing"],
            kind="architectural",
        ),
        LLMGreenFlag(  # claims an experiment but quotes a design sentence -> dropped
            fact="Fast.",
            persona_text="I'm fast.",
            evidence_quotes=["block-sparse attention based on learned routing"],
            kind="experimental",
        ),
        LLMGreenFlag(
            fact="Improves accuracy by 4.2 points.",
            persona_text="+4.2 points, no big deal.",
            evidence_quotes=["improves accuracy by 4.2 points over dense baselines"],
            kind="experimental",
        ),
    ]
    fields, report = ground_output(output(green_flags=green), SAMPLE_ABSTRACT)
    assert [g.kind for g in fields.green_flags] == ["architectural", "experimental"]
    assert {
        "field": "green_flags[1]",
        "reason": "experimental_without_reported_result",
    } in report.dropped


def test_red_flags_distinguish_author_reported_from_ai_inferred() -> None:
    red = [
        LLMRedFlag(
            fact="Limited to English.",
            persona_text="I only speak English.",
            evidence_quotes=["the method is limited to English text"],
            origin="author_reported",
        ),
        LLMRedFlag(  # "author_reported" but the quote isn't a limitation -> dropped
            fact="Uses routing.",
            persona_text="Routing is hard.",
            evidence_quotes=["block-sparse attention based on learned routing"],
            origin="author_reported",
        ),
        LLMRedFlag(  # AI-inferred concern tied to a real design sentence -> kept, labelled
            fact="Learned routing may add training complexity.",
            persona_text="My learned routing might be fiddly to train.",
            evidence_quotes=["block-sparse attention based on learned routing"],
            origin="ai_inferred",
        ),
    ]
    fields, report = ground_output(output(red_flags=red), SAMPLE_ABSTRACT)
    assert [r.origin for r in fields.red_flags] == ["author_reported", "ai_inferred"]
    assert {"field": "red_flags[1]", "reason": "evidence_not_a_limitation"} in report.dropped


def test_looking_for_without_evidence_becomes_labelled_hypothesis() -> None:
    items = [
        LLMLookingFor(
            persona_text="Multilingual long documents", is_hypothesis=False, evidence_quotes=[]
        ),
        LLMLookingFor(persona_text="Legal contract review", is_hypothesis=True, evidence_quotes=[]),
        LLMLookingFor(persona_text="Docs over 100k tokens", is_hypothesis=True, evidence_quotes=[]),
    ]
    fields, report = ground_output(output(looking_for=items), SAMPLE_ABSTRACT)
    assert [c.basis for c in fields.looking_for] == [ClaimBasis.HYPOTHESIS, ClaimBasis.HYPOTHESIS]
    assert report.downgraded == [{"field": "looking_for[0]", "reason": "no_verbatim_evidence"}]
    assert {"field": "looking_for[2]", "reason": "unsupported_number"} in report.dropped


def test_partial_quote_support_keeps_only_verified_quotes() -> None:
    fields, report = ground_output(
        output(
            about_me=claim("Hello.", "We propose SparseMatch", "fabricated quote about results")
        ),
        SAMPLE_ABSTRACT,
    )
    assert fields.about_me is not None
    assert [e.quote for e in fields.about_me.evidence] == ["We propose SparseMatch"]
    assert report.removed_quotes == 1
