"""'We're a match if...': personalised, per-query explanations.

Kept separate from the reusable PaperPersonality (which is cached and shared by all
users). This version is deterministic and grounded: it only points at query terms that
actually occur in the paper's title, topics or abstract, quoting the abstract verbatim.
It is cheap enough to compute on every search, so it never blocks on an LLM and is not
stored with the personality.
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel, Field

from papercrush.profiles.llm import split_sentences, truncate_words
from papercrush.profiles.schema import Evidence, EvidenceSource

MATCH_METHOD_VERSION = "match-keyword-v1"
MAX_QUOTE_WORDS = 22
MAX_EVIDENCE_CHARS = 800  # Evidence.quote limit; long run-on "sentences" are cut verbatim


def _verbatim_prefix(text: str, limit: int = MAX_EVIDENCE_CHARS) -> str:
    """A prefix of the source text (still verbatim), cut at a word boundary."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    return cut[: cut.rfind(" ")] if " " in cut else cut


_STOPWORDS = frozenset(
    (  # noqa: SIM905 - one readable string beats a 50-item list literal
        "a an and are as at be by for from how in into is it of on or that the this to "
        "using via vs what when where which with without about over under between based "
        "new paper papers study research approach approaches method methods model models"
    ).split()
)
_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-]+")


class MatchExplanation(BaseModel):
    text: str = Field(max_length=400)
    matched_terms: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list, max_length=2)
    method: str = MATCH_METHOD_VERSION
    strength: str = Field(description="strong | partial | weak (lexical overlap only)")


def query_terms(query: str) -> list[str]:
    terms = [t for t in _TOKEN.findall(query.casefold()) if t not in _STOPWORDS and len(t) > 2]
    return list(dict.fromkeys(terms))


def _stem_hit(term: str, text: str) -> bool:
    stem = term[:-1] if term.endswith("s") and len(term) > 4 else term
    return re.search(rf"\b{re.escape(stem)}", text) is not None


def term_coverage(terms: Sequence[str], text: str) -> float:
    """Share of query terms present in the text (lexical fallback when embeddings are down)."""
    if not terms:
        return 0.0
    lowered = text.casefold()
    return sum(1 for t in terms if _stem_hit(t, lowered)) / len(terms)


def explain_match(
    query: str, *, title: str, abstract: str | None, topics: Sequence[str]
) -> MatchExplanation:
    terms = query_terms(query)
    title_l, topics_l = title.casefold(), [t.casefold() for t in topics]
    sentences = split_sentences(abstract or "")

    topic_hits = [
        t for t, tl in zip(topics, topics_l, strict=True) if any(_stem_hit(q, tl) for q in terms)
    ]
    best_sentence: str | None = None
    best_terms: list[str] = []
    for s in sentences:
        hits = [q for q in terms if _stem_hit(q, s.casefold())]
        if len(hits) > len(best_terms):
            best_sentence, best_terms = s, hits
    title_terms = [q for q in terms if _stem_hit(q, title_l)]
    matched = list(
        dict.fromkeys(
            title_terms
            + best_terms
            + [q for q in terms if any(_stem_hit(q, tl) for tl in topics_l)]
        )
    )

    evidence: list[Evidence] = []
    parts: list[str] = []
    if topic_hits:
        evidence.append(
            Evidence(source=EvidenceSource.METADATA, quote=f"topics: {', '.join(topic_hits[:2])}")
        )
        parts.append(f"I'm literally into {', '.join(topic_hits[:2])}")
    elif title_terms:
        evidence.append(
            Evidence(source=EvidenceSource.METADATA, quote=_verbatim_prefix(f"title: {title}"))
        )
        parts.append(f"my title already says “{', '.join(title_terms[:3])}”")
    if best_sentence:
        evidence.append(
            Evidence(source=EvidenceSource.ABSTRACT, quote=_verbatim_prefix(best_sentence))
        )
        parts.append(f"my abstract says: “{truncate_words(best_sentence, MAX_QUOTE_WORDS)}”")

    coverage = len(matched) / len(terms) if terms else 0.0
    strength = "strong" if coverage >= 0.66 else "partial" if matched else "weak"
    if parts:
        text = (
            "You're after " + ", ".join(matched[:4] or terms[:4]) + " — " + "; ".join(parts) + "."
        )
    else:
        text = (
            "OpenAlex ranked me for your search, but I don't use your exact words. "
            "Peek at my abstract to judge the chemistry yourself."
        )
    return MatchExplanation(
        text=text[:400], matched_terms=matched, evidence=evidence[:2], strength=strength
    )
