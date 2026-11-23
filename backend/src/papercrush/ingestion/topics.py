"""OpenAlex topics: the user's interests come from this real taxonomy, not a hand-made list."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Topic:
    id: str  # e.g. "T10181"
    name: str
    description: str | None = None
    keywords: list[str] = field(default_factory=list)
    subfield: str | None = None
    field: str | None = None
    works_count: int = 0

    def embedding_text(self) -> str:
        """What an interest 'means' for semantic ranking, built only from OpenAlex's own record."""
        parts = [self.name]
        if self.description:
            parts.append(self.description)
        if self.keywords:
            parts.append("Keywords: " + ", ".join(self.keywords))
        return "\n".join(parts)


def _name(value: Any) -> str | None:
    if isinstance(value, dict):
        name = value.get("display_name")
        return name if isinstance(name, str) and name else None
    return value if isinstance(value, str) and value else None


def parse_topic(raw: dict[str, Any]) -> Topic | None:
    tid = str(raw.get("id") or "").rsplit("/", 1)[-1]
    name = raw.get("display_name")
    if not tid.startswith("T") or not isinstance(name, str) or not name.strip():
        return None
    keywords = [k for k in (_name(x) for x in raw.get("keywords") or []) if k]
    description = raw.get("description")
    works = raw.get("works_count")
    return Topic(
        id=tid,
        name=name.strip(),
        description=description if isinstance(description, str) and description else None,
        keywords=keywords[:10],
        subfield=_name(raw.get("subfield")),
        field=_name(raw.get("field")),
        works_count=works if isinstance(works, int) else 0,
    )
