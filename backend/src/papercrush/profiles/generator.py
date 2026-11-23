"""Versioned, grounded profile generation.

Flow: abstract present? -> LLM structured output -> grounding (drop unsupported claims)
-> PaperProfileCard. Without a usable abstract, no model is called and a metadata-only
card is produced (status ``insufficient_source``).
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from papercrush.profiles.grounding import ground_output, strip_instruction_like_sentences
from papercrush.profiles.llm import LLMError, ProfileLLMClient, split_sentences
from papercrush.profiles.schema import (
    ABSTRACT_ONLY_DISCLAIMER,
    GENERATOR_VERSION,
    METADATA_ONLY_DISCLAIMER,
    PROMPT_VERSION,
    Evidence,
    EvidenceSource,
    GroundedClaim,
    PaperProfileCard,
    PaperSnapshot,
    ProfileStatus,
    SourceBasis,
)

MIN_ABSTRACT_WORDS = 30


def has_usable_abstract(paper: PaperSnapshot) -> bool:
    return bool(paper.abstract) and len((paper.abstract or "").split()) >= MIN_ABSTRACT_WORDS


def compute_input_hash(paper: PaperSnapshot, provider: str, model: str) -> str:
    """Cache key for a profile. Any change in source text, metadata used by the card,
    generator version, or model yields a new key (and therefore a new generation)."""
    blob = json.dumps(
        {
            "generator_version": GENERATOR_VERSION,
            "prompt_version": PROMPT_VERSION,
            "provider": provider,
            "model": model,
            "title": paper.title,
            "abstract": paper.abstract or "",
            "year": paper.publication_year,
            "venue": paper.venue,
            "type": paper.work_type,
            "topics": paper.topics,
        },
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class GenerationResult:
    status: ProfileStatus
    card: PaperProfileCard
    source_basis: SourceBasis
    provider: str | None
    model: str | None
    grounding_report: dict[str, Any]


def build_metadata_only_card(paper: PaperSnapshot) -> PaperProfileCard:
    kind = (paper.work_type or "paper").replace("-", " ")
    parts = ["Hi! I'm a"]
    evidence: list[Evidence] = []
    if paper.publication_year:
        parts.append(str(paper.publication_year))
        evidence.append(
            Evidence(source=EvidenceSource.METADATA, quote=f"year: {paper.publication_year}")
        )
    parts.append(kind)
    if paper.venue:
        parts.append(f"from {paper.venue}")
        evidence.append(Evidence(source=EvidenceSource.METADATA, quote=f"venue: {paper.venue}"))
    if paper.topics:
        parts.append(f"filed under {', '.join(paper.topics[:3])}")
        evidence.append(
            Evidence(source=EvidenceSource.METADATA, quote=f"topics: {', '.join(paper.topics[:3])}")
        )
    if not evidence:
        evidence.append(Evidence(source=EvidenceSource.METADATA, quote=f"title: {paper.title}"))
    text = " ".join(parts) + ". My abstract is shy, so open my source to get to know me."
    return PaperProfileCard(
        source_basis=SourceBasis.METADATA_ONLY,
        disclaimer=METADATA_ONLY_DISCLAIMER,
        about_me=GroundedClaim(text=text, evidence=evidence[:3]),
    )


def _extractive_about_me(abstract: str) -> GroundedClaim:
    first = (split_sentences(abstract) or [abstract])[0]
    return GroundedClaim(
        text=first[:400], evidence=[Evidence(source=EvidenceSource.ABSTRACT, quote=first[:800])]
    )


class ProfileGenerator:
    def __init__(self, llm: ProfileLLMClient) -> None:
        self.llm = llm

    def generate(self, paper: PaperSnapshot) -> GenerationResult:
        """Raises LLMError on model failure; callers decide whether to retry."""
        if not has_usable_abstract(paper):
            return GenerationResult(
                status=ProfileStatus.INSUFFICIENT_SOURCE,
                card=build_metadata_only_card(paper),
                source_basis=SourceBasis.METADATA_ONLY,
                provider=None,
                model=None,
                grounding_report={"notes": ["no_usable_abstract: llm_not_called"]},
            )

        abstract, removed = strip_instruction_like_sentences(paper.abstract or "")
        safe_paper = paper.model_copy(update={"abstract": abstract})
        output = self.llm.generate_profile(safe_paper)
        fields, report = ground_output(output, abstract, paper.publication_year)
        if removed:
            report.notes.append(f"instruction_like_sentences_removed: {removed}")

        about_me = fields.about_me
        if about_me is None:
            report.notes.append("about_me_unsupported: replaced_with_first_abstract_sentence")
            about_me = _extractive_about_me(abstract)

        card = PaperProfileCard(
            source_basis=SourceBasis.ABSTRACT_ONLY,
            disclaimer=ABSTRACT_ONLY_DISCLAIMER,
            about_me=about_me,
            main_contribution=fields.main_contribution,
            method=fields.method,
            biggest_flex=fields.biggest_flex,
            red_flags=fields.red_flags,
        )
        return GenerationResult(
            status=ProfileStatus.READY,
            card=card,
            source_basis=SourceBasis.ABSTRACT_ONLY,
            provider=self.llm.provider,
            model=self.llm.model,
            grounding_report=report.as_dict(),
        )


__all__ = [
    "GenerationResult",
    "LLMError",
    "ProfileGenerator",
    "build_metadata_only_card",
    "compute_input_hash",
    "has_usable_abstract",
]
