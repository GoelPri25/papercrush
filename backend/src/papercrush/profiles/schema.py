"""Pydantic models for versioned paper personality profiles (Tinder-style cards).

Three layers:
- ``LLMPersonalityOutput``: what a model is asked to return. Untrusted until grounded.
  Each claim carries a plain ``fact`` (extraction) and a ``persona_text`` (creative
  first-person rewrite) so fact-finding and voice are separated within one call.
- ``PaperPersonality``: what we store (``paper_profiles.content``) and serve, after
  grounding. Reusable across all users.
- Personalised "We're a match if..." text is NOT part of this model; see
  ``papercrush.matching`` (it depends on the user's query and is never cached here).

Bibliographic facts (title, authors, year, venue, links, interests/topics, family tree)
come from OpenAlex, never from the model.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

# Bump GENERATOR_VERSION whenever prompt, schema, grounding rules or fallbacks change.
# It is part of the cache key, so profiles regenerate lazily on next search.
GENERATOR_VERSION = "personality-v3"
PROMPT_VERSION = "personality-prompt-v2"
SCHEMA_VERSION = "2"
ABOUT_ME_MAX_WORDS = 40
MAX_LIST_ITEMS = 3

ABSTRACT_ONLY_DISCLAIMER = (
    "Based on the abstract only, not the full paper. Every claim links to the abstract "
    "text it comes from; read the paper before relying on it."
)
METADATA_ONLY_DISCLAIMER = (
    "No abstract was available from the source, so this profile only reflects "
    "bibliographic metadata. Open the paper to learn what it actually contributes."
)


class ProfileStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    READY = "ready"
    INSUFFICIENT_SOURCE = "insufficient_source"
    FAILED = "failed"
    SUPERSEDED = "superseded"


class SourceCoverage(StrEnum):
    FULL_TEXT = "full_text"  # reserved for M4 full-text ingestion
    ABSTRACT_ONLY = "abstract_only"
    METADATA_ONLY = "metadata_only"


class VerificationStatus(StrEnum):
    VERIFIED = "verified"  # every shown claim has verified evidence or is labelled hypothesis
    PARTIALLY_VERIFIED = "partially_verified"  # some generated claims were dropped/replaced
    METADATA_ONLY = "metadata_only"


class EvidenceSource(StrEnum):
    ABSTRACT = "abstract"
    METADATA = "metadata"
    FULL_TEXT = "full_text"


class ClaimBasis(StrEnum):
    VERIFIED_QUOTE = "verified_quote"  # backed by verbatim source text
    METADATA = "metadata"  # backed by bibliographic metadata
    HYPOTHESIS = "hypothesis"  # explicitly unverified technical hypothesis


class Evidence(BaseModel):
    source: EvidenceSource
    quote: str = Field(min_length=1, max_length=800)


class Claim(BaseModel):
    text: str = Field(min_length=1, max_length=400, description="Persona-voice text shown")
    fact: str | None = Field(default=None, max_length=400, description="Plain extracted fact")
    basis: ClaimBasis
    evidence: list[Evidence] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def _evidence_required(self) -> "Claim":
        if self.basis is not ClaimBasis.HYPOTHESIS and not self.evidence:
            raise ValueError("non-hypothesis claims need at least one evidence reference")
        return self


class GreenFlag(Claim):
    kind: Literal["architectural", "experimental"]


class RedFlag(Claim):
    origin: Literal["author_reported", "ai_inferred"]


class FamilyMember(BaseModel):
    openalex_id: str
    title: str
    year: int | None = None
    url: str
    cited_by_count: int = 0


class FamilyTree(BaseModel):
    """Verified bibliographic relationships from OpenAlex (never model-generated)."""

    status: Literal["available", "none_found", "unavailable"]
    source: Literal["openalex"] = "openalex"
    foundations: list[FamilyMember] = Field(default_factory=list, max_length=5)
    follow_ups: list[FamilyMember] = Field(default_factory=list, max_length=5)


class Fact(BaseModel):
    """One short card fact plus the verbatim abstract quote that supports it."""

    value: str = Field(min_length=1, max_length=120)
    quote: str = Field(min_length=1, max_length=800)


class Headline(BaseModel):
    """The paper's main measured result, for the card's "biggest flex" sticker."""

    number: str = Field(min_length=1, max_length=24)  # exactly as written, e.g. "29.61", "66%"
    metric: str = Field(min_length=1, max_length=60)  # e.g. "Mean Chamfer Distance"
    context: str | None = Field(default=None, max_length=80)  # e.g. "on image-to-CAD"
    better: Literal["higher", "lower"] | None = None
    was: str | None = Field(default=None, max_length=24)  # the previous/baseline value, if given
    quote: str = Field(min_length=1, max_length=800)


class PaperFacts(BaseModel):
    """Scannable fact sheet (LLM-compressed, every item verified against the abstract)."""

    version: str
    tldr: Fact | None = None
    task: Fact | None = None
    method: Fact | None = None
    data: list[Fact] = Field(default_factory=list, max_length=3)
    beats: list[Fact] = Field(default_factory=list, max_length=3)
    also: Fact | None = None
    code: Fact | None = None
    strengths: list[Fact] = Field(default_factory=list, max_length=3)
    headline: Headline | None = None
    # facts-v3: the paper's own strengths and limitations, each with a verbatim quote.
    green_flags: list[Fact] = Field(default_factory=list, max_length=3)
    red_flags: list[Fact] = Field(default_factory=list, max_length=2)


# "disabled": no facts writer configured; "pending": queued for the LLM; then "ready" or
# "unavailable" (too little source, or nothing survived verification).
FactsStatus = Literal["disabled", "pending", "running", "ready", "unavailable"]
# Where the abstract came from. OpenAlex is the default; the others fill a missing one.
AbstractSource = Literal["openalex", "semantic_scholar", "pdf"]


class PaperPersonality(BaseModel):
    schema_version: Literal["2"] = "2"
    paper_id: str
    generator_version: str = GENERATOR_VERSION
    prompt_version: str | None
    provider: str | None
    model: str | None
    generated_at: datetime
    source_coverage: SourceCoverage
    verification_status: VerificationStatus
    disclaimer: str

    about_me: Claim
    biggest_flex: Claim | None = None
    interests: list[str] = Field(default_factory=list, max_length=5)
    looking_for: list[Claim] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    green_flags: list[GreenFlag] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    red_flags: list[RedFlag] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    family_tree: FamilyTree
    facts: PaperFacts | None = None
    facts_status: FactsStatus = "disabled"
    abstract_source: AbstractSource = "openalex"
    # Only set when the abstract was recovered (OpenAlex had none), so the app can show it.
    recovered_abstract: str | None = None
    abstract_url: str | None = None

    @model_validator(mode="after")
    def _about_me_length(self) -> "PaperPersonality":
        if len(self.about_me.text.split()) > ABOUT_ME_MAX_WORDS:
            raise ValueError(f"about_me must be at most {ABOUT_ME_MAX_WORDS} words")
        if self.source_coverage is SourceCoverage.METADATA_ONLY and (
            self.biggest_flex or self.green_flags or self.red_flags
        ):
            raise ValueError("metadata-only profiles cannot carry content claims")
        return self


# ---- Model-facing output schema -------------------------------------------------------


class LLMClaim(BaseModel):
    fact: str = Field(description="Plain, neutral statement of what the abstract says.")
    persona_text: str = Field(
        description="The same fact rewritten in the paper's playful first-person voice. "
        "Must not add any information beyond `fact`."
    )
    evidence_quotes: list[str] = Field(
        description="1-3 exact, verbatim substrings copied from the abstract that support the fact."
    )


class LLMGreenFlag(LLMClaim):
    kind: Literal["architectural", "experimental"] = Field(
        description="architectural = design property; experimental = result the abstract reports"
    )


class LLMRedFlag(LLMClaim):
    origin: Literal["author_reported", "ai_inferred"] = Field(
        description="author_reported = limitation stated in the abstract; ai_inferred = your "
        "own concern about a design choice the abstract describes"
    )


class LLMLookingFor(BaseModel):
    persona_text: str = Field(description="A research problem/application this paper could help.")
    is_hypothesis: bool = Field(
        description="false only if the abstract shows the paper was applied to it"
    )
    evidence_quotes: list[str] = Field(
        description="Verbatim quotes when is_hypothesis is false; may be empty for hypotheses."
    )


class LLMPersonalityOutput(BaseModel):
    about_me: LLMClaim
    biggest_flex: LLMClaim | None
    looking_for: list[LLMLookingFor]
    green_flags: list[LLMGreenFlag]
    red_flags: list[LLMRedFlag]


class PaperSnapshot(BaseModel):
    """The inputs a generator may see. Decoupled from the ORM so it is easy to test."""

    paper_id: str
    openalex_id: str | None = None
    title: str
    abstract: str | None
    publication_year: int | None
    venue: str | None
    work_type: str | None
    topics: list[str]
    referenced_work_ids: list[str] = Field(default_factory=list)
    abstract_source: AbstractSource = "openalex"
    abstract_url: str | None = None
