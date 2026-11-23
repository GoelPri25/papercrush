import hashlib
import json
import re
import unicodedata
from datetime import date, datetime

from pydantic import BaseModel, Field


class Author(BaseModel):
    name: str
    openalex_id: str | None = None
    orcid: str | None = None


class NormalizedPaper(BaseModel):
    """Source-agnostic paper metadata after normalization. All fields are copied from the
    source record; nothing here is generated."""

    openalex_id: str
    doi: str | None = None
    title: str
    authors: list[Author] = Field(default_factory=list)
    publication_year: int | None = None
    publication_date: date | None = None
    venue: str | None = None
    abstract: str | None = None
    topics: list[str] = Field(default_factory=list)
    source_url: str
    open_access_url: str | None = None
    is_open_access: bool = False
    cited_by_count: int = 0
    work_type: str | None = None
    language: str | None = None
    is_retracted: bool = False
    source_updated_at: datetime | None = None
    referenced_work_ids: list[str] = Field(default_factory=list)

    @property
    def title_key(self) -> str:
        return make_title_key(self.title)

    def content_hash(self) -> str:
        blob = json.dumps(self.model_dump(mode="json"), sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()


def make_title_key(title: str) -> str:
    """Aggressive normalization used only for duplicate detection."""
    folded = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().casefold()
    return re.sub(r"[^a-z0-9]+", "", folded)[:512]
