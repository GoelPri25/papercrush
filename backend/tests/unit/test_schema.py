from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from papercrush.profiles.schema import (
    Claim,
    ClaimBasis,
    FamilyTree,
    LLMPersonalityOutput,
    PaperPersonality,
    SourceCoverage,
    VerificationStatus,
)

EVIDENCE = [{"source": "abstract", "quote": "we propose a method"}]


def personality(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "paper_id": "p1",
        "prompt_version": "v",
        "provider": "extractive",
        "model": "m",
        "generated_at": datetime.now(UTC),
        "source_coverage": "abstract_only",
        "verification_status": "verified",
        "disclaimer": "abstract only",
        "about_me": {
            "text": "Hi, I propose a method.",
            "basis": "verified_quote",
            "evidence": EVIDENCE,
        },
        "family_tree": {"status": "unavailable"},
    }
    data.update(overrides)
    return data


def test_valid_personality_round_trips() -> None:
    p = PaperPersonality.model_validate(personality())
    assert p.schema_version == "2"
    assert p.source_coverage is SourceCoverage.ABSTRACT_ONLY
    assert p.verification_status is VerificationStatus.VERIFIED
    assert PaperPersonality.model_validate_json(p.model_dump_json()) == p


def test_claims_need_evidence_unless_hypothesis() -> None:
    with pytest.raises(ValidationError):
        Claim(text="x", basis=ClaimBasis.VERIFIED_QUOTE, evidence=[])
    assert Claim(text="maybe robotics?", basis=ClaimBasis.HYPOTHESIS).evidence == []


def test_about_me_word_limit() -> None:
    long_text = " ".join(["word"] * 41)
    with pytest.raises(ValidationError, match="40 words"):
        PaperPersonality.model_validate(
            personality(
                about_me={"text": long_text, "basis": "verified_quote", "evidence": EVIDENCE}
            )
        )


def test_list_limits() -> None:
    flag = {"text": "x", "basis": "verified_quote", "evidence": EVIDENCE, "origin": "ai_inferred"}
    with pytest.raises(ValidationError):
        PaperPersonality.model_validate(personality(red_flags=[flag] * 4))
    with pytest.raises(ValidationError):
        PaperPersonality.model_validate(personality(interests=["a", "b", "c", "d", "e", "f"]))


def test_metadata_only_profiles_cannot_carry_content_claims() -> None:
    flex = {"text": "x", "basis": "verified_quote", "evidence": EVIDENCE}
    with pytest.raises(ValidationError, match="metadata-only"):
        PaperPersonality.model_validate(
            personality(source_coverage="metadata_only", biggest_flex=flex)
        )


def test_invalid_enums_rejected() -> None:
    with pytest.raises(ValidationError):
        PaperPersonality.model_validate(personality(source_coverage="full_paper_vibes"))
    with pytest.raises(ValidationError):
        FamilyTree.model_validate({"status": "invented"})


def test_llm_output_requires_all_keys() -> None:
    with pytest.raises(ValidationError):
        LLMPersonalityOutput.model_validate({"about_me": {"fact": "f", "persona_text": "p"}})
