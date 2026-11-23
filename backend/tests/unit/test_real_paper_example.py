"""Regression test on a REAL paper (Attention Is All You Need, metadata from OpenAlex).

The LLM output fixture is hand-written in the exact structure the model must return; it
proves the schema + grounding accept a well-behaved creative rewrite of real evidence.
"""

import json
from pathlib import Path
from typing import Any

from papercrush.profiles.generator import ProfileGenerator
from papercrush.profiles.schema import (
    ClaimBasis,
    LLMPersonalityOutput,
    PaperSnapshot,
    VerificationStatus,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    data.pop("_note", None)
    return data


class FixtureLLM:
    provider = "fixture"
    model = "hand-written-example"

    def generate_profile(self, paper: PaperSnapshot) -> LLMPersonalityOutput:
        return LLMPersonalityOutput.model_validate(load("attention_llm_output.json"))


def snapshot() -> PaperSnapshot:
    paper = load("attention_paper.json")
    return PaperSnapshot(
        paper_id=paper["openalex_id"],
        openalex_id=paper["openalex_id"],
        title=paper["title"],
        abstract=paper["abstract"],
        publication_year=paper["publication_year"],
        venue=paper["venue"],
        work_type="conference-paper",
        topics=paper["topics"],
    )


def test_real_paper_example_is_fully_verified() -> None:
    result = ProfileGenerator(FixtureLLM()).generate(snapshot())
    p = result.personality
    assert result.grounding_report["dropped_claims"] == []
    assert p.verification_status is VerificationStatus.VERIFIED
    assert p.about_me.text.startswith("Hi, I'm the Transformer!")
    assert p.biggest_flex is not None and "28.4" in p.biggest_flex.text
    assert [c.basis for c in p.looking_for] == [
        ClaimBasis.VERIFIED_QUOTE,
        ClaimBasis.VERIFIED_QUOTE,
        ClaimBasis.HYPOTHESIS,
    ]
    assert [g.kind for g in p.green_flags] == ["architectural", "experimental"]
    assert [r.origin for r in p.red_flags] == ["ai_inferred"]
    assert p.interests[:2] == ["Natural Language Processing Techniques", "Topic Modeling"]
