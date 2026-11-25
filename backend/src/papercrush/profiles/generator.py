"""Versioned, grounded paper personality generation.

Flow: usable abstract? -> LLM structured output (fact + persona text per claim)
-> grounding (drop/downgrade unsupported claims) -> PaperPersonality.
Interests (OpenAlex topic labels) and the family tree (OpenAlex citations) are attached
from bibliographic metadata, never generated. Without a usable abstract no model is
called and a metadata-only personality is produced (status ``insufficient_source``).
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from papercrush.profiles.family_tree import FamilyTreeSource, UnavailableFamilyTree
from papercrush.profiles.grounding import ground_output, strip_instruction_like_sentences
from papercrush.profiles.llm import (
    LLMError,
    ProfileLLMClient,
    split_sentences,
    truncate_words,
)
from papercrush.profiles.schema import (
    ABOUT_ME_MAX_WORDS,
    ABSTRACT_ONLY_DISCLAIMER,
    GENERATOR_VERSION,
    METADATA_ONLY_DISCLAIMER,
    PROMPT_VERSION,
    Claim,
    ClaimBasis,
    Evidence,
    EvidenceSource,
    FamilyTree,
    PaperPersonality,
    PaperSnapshot,
    ProfileStatus,
    SourceCoverage,
    VerificationStatus,
)

MIN_ABSTRACT_WORDS = 30
MAX_INTERESTS = 5


def has_usable_abstract(paper: PaperSnapshot) -> bool:
    return bool(paper.abstract) and len((paper.abstract or "").split()) >= MIN_ABSTRACT_WORDS


def compute_input_hash(paper: PaperSnapshot, provider: str, model: str) -> str:
    """Cache key for a personality. Any change in source text, metadata used by the card,
    generator/prompt version, or model yields a new key (and therefore a new generation)."""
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
    personality: PaperPersonality
    provider: str | None
    model: str | None
    grounding_report: dict[str, Any]

    @property
    def source_coverage(self) -> SourceCoverage:
        return self.personality.source_coverage


def interests_for(paper: PaperSnapshot) -> list[str]:
    """Standardised OpenAlex topic/keyword labels (already de-duplicated by normalize)."""
    return paper.topics[:MAX_INTERESTS]


def metadata_about_me(paper: PaperSnapshot) -> Claim:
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
        parts.append(f"into {', '.join(paper.topics[:2])}")
        evidence.append(
            Evidence(source=EvidenceSource.METADATA, quote=f"topics: {', '.join(paper.topics[:2])}")
        )
    if not evidence:
        evidence.append(Evidence(source=EvidenceSource.METADATA, quote=f"title: {paper.title}"))
    text = " ".join(parts) + ". My abstract is shy, so open my source to get to know me."
    return Claim(
        text=truncate_words(text, ABOUT_ME_MAX_WORDS),
        basis=ClaimBasis.METADATA,
        evidence=evidence[:3],
    )


def _first_sentence_about_me(abstract: str) -> Claim:
    first = (split_sentences(abstract) or [abstract])[0]
    return Claim(
        text=truncate_words(first, ABOUT_ME_MAX_WORDS)[:400],
        fact=first[:400],
        basis=ClaimBasis.VERIFIED_QUOTE,
        evidence=[Evidence(source=EvidenceSource.ABSTRACT, quote=first[:800])],
    )


class ProfileGenerator:
    def __init__(
        self,
        llm: ProfileLLMClient,
        family: FamilyTreeSource | None = None,
        *,
        facts_enabled: bool = False,
    ) -> None:
        self.llm = llm
        self.family = family or UnavailableFamilyTree()
        # When on, ready profiles are queued for the LLM fact sheet (see profiles/facts.py).
        self.facts_enabled = facts_enabled

    def _family_tree(self, paper: PaperSnapshot) -> FamilyTree:
        return self.family.family_tree(paper.openalex_id, paper.referenced_work_ids)

    def generate(self, paper: PaperSnapshot) -> GenerationResult:
        """Raises LLMError on model failure; callers decide whether to retry."""
        now = datetime.now(UTC)
        if not has_usable_abstract(paper):
            personality = PaperPersonality(
                paper_id=paper.paper_id,
                prompt_version=None,
                provider=None,
                model=None,
                generated_at=now,
                source_coverage=SourceCoverage.METADATA_ONLY,
                verification_status=VerificationStatus.METADATA_ONLY,
                disclaimer=METADATA_ONLY_DISCLAIMER,
                about_me=metadata_about_me(paper),
                interests=interests_for(paper),
                family_tree=self._family_tree(paper),
            )
            return GenerationResult(
                status=ProfileStatus.INSUFFICIENT_SOURCE,
                personality=personality,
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
            about_me = _first_sentence_about_me(abstract)

        partial = bool(report.dropped) or fields.about_me is None
        personality = PaperPersonality(
            paper_id=paper.paper_id,
            prompt_version=PROMPT_VERSION,
            provider=self.llm.provider,
            model=self.llm.model,
            generated_at=now,
            source_coverage=SourceCoverage.ABSTRACT_ONLY,
            verification_status=(
                VerificationStatus.PARTIALLY_VERIFIED if partial else VerificationStatus.VERIFIED
            ),
            disclaimer=ABSTRACT_ONLY_DISCLAIMER,
            about_me=about_me,
            biggest_flex=fields.biggest_flex,
            interests=interests_for(paper),
            looking_for=fields.looking_for,
            green_flags=fields.green_flags,
            red_flags=fields.red_flags,
            family_tree=self._family_tree(paper),
            facts_status="pending" if self.facts_enabled else "disabled",
            abstract_source=paper.abstract_source,
            recovered_abstract=abstract if paper.abstract_source != "openalex" else None,
            abstract_url=paper.abstract_url,
        )
        return GenerationResult(
            status=ProfileStatus.READY,
            personality=personality,
            provider=self.llm.provider,
            model=self.llm.model,
            grounding_report=report.as_dict(),
        )


__all__ = [
    "GenerationResult",
    "LLMError",
    "ProfileGenerator",
    "compute_input_hash",
    "has_usable_abstract",
    "metadata_about_me",
]
