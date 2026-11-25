"""Public API schemas (v1). Keep backwards compatible; the mobile app depends on them."""

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from papercrush.matching import MatchExplanation
from papercrush.models import Paper, PaperProfile
from papercrush.profiles.schema import GENERATOR_VERSION, PaperPersonality, ProfileStatus


class SearchParams(BaseModel):
    q: str = Field(min_length=2, max_length=300)
    mode: Literal["relevance", "latest", "most_cited"] = "relevance"
    from_year: int | None = Field(default=None, ge=1900, le=2100)
    to_year: int | None = Field(default=None, ge=1900, le=2100)
    open_access_only: bool = False
    limit: int = Field(default=20, ge=1, le=50)

    @model_validator(mode="after")
    def _years(self) -> "SearchParams":
        self.q = " ".join(self.q.split())
        if self.from_year and self.to_year and self.from_year > self.to_year:
            raise ValueError("from_year must be <= to_year")
        return self


class AuthorOut(BaseModel):
    name: str
    orcid: str | None = None


class Provenance(BaseModel):
    metadata_source: str
    source_record_url: str
    retrieved_at: datetime


class ProfileOut(BaseModel):
    status: ProfileStatus | Literal["not_requested"]
    generator_version: str
    source_basis: str | None = None
    provider: str | None = None
    model: str | None = None
    generated_at: datetime | None = None
    personality: PaperPersonality | None = None

    @classmethod
    def from_row(cls, row: PaperProfile | None) -> "ProfileOut":
        if row is None:
            return cls(status="not_requested", generator_version=GENERATOR_VERSION)
        status = ProfileStatus(row.status)
        has_card = status in (ProfileStatus.READY, ProfileStatus.INSUFFICIENT_SOURCE)
        return cls(
            status=status,
            generator_version=row.generator_version,
            source_basis=row.source_basis,
            provider=row.provider,
            model=row.model,
            generated_at=row.completed_at,
            personality=(
                PaperPersonality.model_validate(row.content) if has_card and row.content else None
            ),
        )


class PaperOut(BaseModel):
    id: uuid.UUID
    openalex_id: str
    doi: str | None
    title: str
    authors: list[AuthorOut]
    publication_year: int | None
    venue: str | None
    abstract: str | None
    topics: list[str]
    source_url: str
    open_access_url: str | None
    is_open_access: bool
    cited_by_count: int
    work_type: str | None
    is_mock: bool = False
    provenance: Provenance
    profile: ProfileOut
    match: MatchExplanation | None = Field(
        default=None, description="Per-query 'We're a match if...' (search results only)"
    )
    why: "RecommendationWhy | None" = Field(
        default=None, description="Why the recommender served this card (decks only)"
    )

    @classmethod
    def from_row(
        cls,
        paper: Paper,
        profile: PaperProfile | None,
        match: MatchExplanation | None = None,
        why: "RecommendationWhy | None" = None,
    ) -> "PaperOut":
        return cls(
            id=paper.id,
            openalex_id=paper.openalex_id,
            doi=paper.doi,
            title=paper.title,
            authors=[AuthorOut(name=a["name"], orcid=a.get("orcid")) for a in paper.authors or []],
            publication_year=paper.publication_year,
            venue=paper.venue,
            abstract=paper.abstract,
            topics=list(paper.topics or []),
            source_url=paper.source_url,
            open_access_url=paper.open_access_url,
            is_open_access=paper.is_open_access,
            cited_by_count=paper.cited_by_count,
            work_type=paper.work_type,
            provenance=Provenance(
                metadata_source=paper.metadata_source,
                source_record_url=f"https://openalex.org/{paper.openalex_id}",
                retrieved_at=paper.retrieved_at,
            ),
            profile=ProfileOut.from_row(profile),
            match=match,
            why=why,
        )


class RecommendationWhy(BaseModel):
    kind: Literal["looking_for", "similar_to_match", "interest", "impact", "recent", "search_rank"]
    text: str
    related_openalex_id: str | None = None
    score: float
    features: dict[str, float]


OPENALEX_ID = r"^W\d{1,12}$"
TOPIC_ID_PATTERN = r"^T\d{1,9}$"


class TopicOut(BaseModel):
    """An OpenAlex topic (https://help.openalex.org/data/topics/). Used as a user interest."""

    id: str
    name: str
    description: str | None
    keywords: list[str]
    subfield: str | None
    field: str | None
    works_count: int


class TopicsResponse(BaseModel):
    query: str
    results: list[TopicOut]


class DeckRequest(BaseModel):
    """Everything the recommender needs comes from the app; the server stores no user history."""

    looking_for: str | None = Field(default=None, max_length=300)
    topic_ids: list[str] = Field(
        default_factory=list, max_length=5, description="OpenAlex topic ids the user picked"
    )
    matched_ids: list[str] = Field(
        default_factory=list, max_length=50, description="OpenAlex ids, most recent last"
    )
    passed_ids: list[str] = Field(default_factory=list, max_length=100)
    exclude_ids: list[str] = Field(default_factory=list, max_length=1000)
    limit: int = Field(default=20, ge=1, le=30)

    @model_validator(mode="after")
    def _clean(self) -> "DeckRequest":
        pattern = re.compile(OPENALEX_ID)
        for name in ("matched_ids", "passed_ids", "exclude_ids"):
            ids = [i.strip().rsplit("/", 1)[-1] for i in getattr(self, name)]
            setattr(self, name, [i for i in dict.fromkeys(ids) if pattern.match(i)])
        tids = [t.strip().rsplit("/", 1)[-1] for t in self.topic_ids]
        self.topic_ids = [t for t in dict.fromkeys(tids) if re.match(TOPIC_ID_PATTERN, t)]
        lf = " ".join((self.looking_for or "").split())
        self.looking_for = lf if len(lf) >= 2 else None
        return self


class DeckResponse(BaseModel):
    deck_id: uuid.UUID
    algorithm_version: str
    query: str | None
    embedding_mode: Literal["semantic", "lexical"]
    candidate_count: int
    result_count: int
    results: list[PaperOut]


class SearchResponse(BaseModel):
    search_id: uuid.UUID
    query: str
    mode: str
    algorithm_version: str
    result_count: int
    source_total: int | None
    results: list[PaperOut]


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


PaperOut.model_rebuild()
