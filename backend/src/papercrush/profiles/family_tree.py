"""'My Family Tree': verified bibliographic relationships from OpenAlex.

Foundations = the most-cited works this paper references (from OpenAlex
``referenced_works``). Follow-ups = the most-cited works that cite this paper (OpenAlex
``cites:`` filter). Nothing here is produced by a language model.
"""

import logging
from typing import Any, Protocol

from papercrush.ingestion.normalize import clean_text, normalize_doi, normalize_openalex_id
from papercrush.ingestion.openalex import OpenAlexClient, OpenAlexError
from papercrush.profiles.schema import FamilyMember, FamilyTree

logger = logging.getLogger(__name__)
MAX_MEMBERS = 5


class FamilyTreeSource(Protocol):
    def family_tree(self, openalex_id: str | None, referenced_ids: list[str]) -> FamilyTree: ...


class UnavailableFamilyTree:
    """Used when no bibliographic source is configured (e.g. some tests)."""

    def family_tree(self, openalex_id: str | None, referenced_ids: list[str]) -> FamilyTree:
        return FamilyTree(status="unavailable")


def to_member(raw: dict[str, Any]) -> FamilyMember | None:
    openalex_id = normalize_openalex_id(raw.get("id"))
    title = clean_text(raw.get("display_name"))
    if not openalex_id or not title:
        return None
    doi = normalize_doi(raw.get("doi"))
    year = raw.get("publication_year")
    cited = raw.get("cited_by_count")
    return FamilyMember(
        openalex_id=openalex_id,
        title=title,
        year=year if isinstance(year, int) else None,
        url=f"https://doi.org/{doi}" if doi else f"https://openalex.org/{openalex_id}",
        cited_by_count=cited if isinstance(cited, int) else 0,
    )


class OpenAlexFamilyTree:
    def __init__(self, client: OpenAlexClient) -> None:
        self.client = client

    def family_tree(self, openalex_id: str | None, referenced_ids: list[str]) -> FamilyTree:
        if not openalex_id:
            return FamilyTree(status="unavailable")
        try:
            refs = [m for r in self.client.get_works(referenced_ids) if (m := to_member(r))]
            follow = [
                m
                for r in self.client.citing_works(openalex_id, MAX_MEMBERS)
                if (m := to_member(r)) and m.openalex_id != openalex_id
            ]
        except OpenAlexError as exc:
            logger.warning(
                "family_tree.unavailable", extra={"openalex_id": openalex_id, "error": str(exc)}
            )
            return FamilyTree(status="unavailable")
        refs.sort(key=lambda m: m.cited_by_count, reverse=True)
        foundations, follow_ups = refs[:MAX_MEMBERS], follow[:MAX_MEMBERS]
        status = "available" if foundations or follow_ups else "none_found"
        return FamilyTree(status=status, foundations=foundations, follow_ups=follow_ups)
