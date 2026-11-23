"""Pydantic models for versioned paper "personality" profiles.

Two layers:
- ``LLMProfileOutput``: what a model is asked to return (untrusted until grounded).
- ``PaperProfileCard``: what we store and serve, after every claim has been checked
  against the source text. Factual bibliographic fields (title, authors, year, venue,
  links) are never part of the generated card; they always come from ``papers``.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

# Bump GENERATOR_VERSION whenever the prompt, output schema, grounding rules, or
# fallback logic change: it is part of the cache key, so profiles regenerate lazily.
GENERATOR_VERSION = "profile-gen-v1"
PROMPT_VERSION = "profile-prompt-v1"

ABSTRACT_ONLY_DISCLAIMER = (
    "Generated from the abstract only, not the full paper. Claims are limited to what the "
    "abstract states; check the source before relying on them."
)
METADATA_ONLY_DISCLAIMER = (
    "No abstract was available from the source, so this card only reflects bibliographic "
    "metadata. Open the paper to learn what it actually contributes."
)


class ProfileStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    READY = "ready"
    INSUFFICIENT_SOURCE = "insufficient_source"
    FAILED = "failed"
    SUPERSEDED = "superseded"


class SourceBasis(StrEnum):
    ABSTRACT_ONLY = "abstract_only"
    METADATA_ONLY = "metadata_only"


class EvidenceSource(StrEnum):
    ABSTRACT = "abstract"
    METADATA = "metadata"


class Evidence(BaseModel):
    source: EvidenceSource
    quote: str = Field(min_length=1, max_length=800)


class GroundedClaim(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    evidence: list[Evidence] = Field(min_length=1, max_length=3)


class PaperProfileCard(BaseModel):
    schema_version: Literal["1"] = "1"
    source_basis: SourceBasis
    disclaimer: str
    about_me: GroundedClaim
    main_contribution: GroundedClaim | None = None
    method: GroundedClaim | None = None
    biggest_flex: GroundedClaim | None = None
    red_flags: list[GroundedClaim] = Field(default_factory=list, max_length=3)


# ---- Model-facing output schema -------------------------------------------------------


class LLMClaim(BaseModel):
    text: str = Field(description="One or two short sentences in the card's voice.")
    evidence_quotes: list[str] = Field(
        description="1-3 exact, verbatim substrings copied from the abstract that support the text."
    )


class LLMProfileOutput(BaseModel):
    about_me: LLMClaim
    main_contribution: LLMClaim | None
    method: LLMClaim | None
    biggest_flex: LLMClaim | None
    red_flags: list[LLMClaim]


class PaperSnapshot(BaseModel):
    """The inputs a generator may see. Decoupled from the ORM so it is easy to test."""

    paper_id: str
    title: str
    abstract: str | None
    publication_year: int | None
    venue: str | None
    work_type: str | None
    topics: list[str]
