"""Pure, deterministic reranking of deck candidates.

score = weighted sum of normalised features (see ``WEIGHTS``), then greedy MMR picks a
diverse deck. Every served card carries its feature values and a human-readable reason,
so decks can be explained to users and evaluated offline. No I/O happens here.
"""

import math
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date

from papercrush.embeddings import cosine
from papercrush.matching import query_terms, term_coverage

RANKER_VERSION = "rerank-v2"  # v2: keyword source, neighbours judged against the query

# Hand-set starting weights. They are versioned with RANKER_VERSION and are meant to be
# re-fit from logged swipes once there is enough data (see docs/RECOMMENDATIONS.md).
WEIGHTS: dict[str, float] = {
    "intent": 0.40,  # meaning-level similarity to what the user is looking for
    "seed": 0.20,  # similarity to papers the user matched
    "source": 0.15,  # OpenAlex's own relevance rank
    "abstract": 0.08,  # has an abstract -> can get a real profile
    "impact": 0.10,  # citations per year since publication
    "recency": 0.07,
    "passed": -0.10,  # similarity to passed papers (a skip, so a light touch)
}
MMR_LAMBDA = 0.7  # 1.0 = pure relevance; lower = more diverse decks
RECENCY_HALF_LIFE_YEARS = 8.0
IMPACT_SATURATION = 500.0  # citations/year at which impact saturates
SEED_REASON_MIN = 0.9
_TOKEN = re.compile(r"[a-z0-9]{3,}")


@dataclass
class Candidate:
    key: str  # openalex id
    title: str
    abstract: str | None
    topics: list[str]
    publication_year: int | None
    cited_by_count: int
    sources: set[str] = field(default_factory=set)  # intent | interest | neighbor
    source_rank: float = 0.0  # 1.0 = top of an OpenAlex result list
    neighbor_of: str | None = None  # seed key whose related works produced this candidate
    embedding: list[float] | None = None
    query: str | None = None  # text that surfaced it: looking-for text or topic description
    query_label: str | None = None  # short name for that query (the topic name)


@dataclass
class Seed:
    key: str
    title: str
    topics: list[str]
    embedding: list[float] | None = None


@dataclass
class RankContext:
    intent_text: str  # looking-for text, or the interest queries when browsing
    intent_is_user_text: bool
    intent_embedding: list[float] | None = None
    # One embedding per search query (each chosen interest when browsing), so every
    # interest is judged against its own query instead of one blended vector.
    query_embeddings: dict[str, list[float]] = field(default_factory=dict)
    seeds: list[Seed] = field(default_factory=list)
    passed: list[Seed] = field(default_factory=list)
    this_year: int = field(default_factory=lambda: date.today().year)


@dataclass
class Reason:
    kind: str  # looking_for | similar_to_match | interest | impact | recent | search_rank
    text: str
    related_key: str | None = None


@dataclass
class Ranked:
    candidate: Candidate
    score: float
    features: dict[str, float]
    reason: Reason


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.casefold()))


def _lexical_sim(a: Candidate | Seed, b: Candidate | Seed) -> float:
    ta = _tokens(a.title + " " + " ".join(a.topics))
    tb = _tokens(b.title + " " + " ".join(b.topics))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _sim(a: Candidate | Seed, b: Candidate | Seed) -> float:
    if a.embedding is not None and b.embedding is not None:
        return cosine(a.embedding, b.embedding)
    return _lexical_sim(a, b)


def _minmax(values: list[float]) -> list[float]:
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return [1.0 if hi > 0 else 0.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def _intent(c: Candidate, ctx: RankContext) -> float:
    if c.embedding is not None:
        if c.query is not None and c.query in ctx.query_embeddings:
            return cosine(ctx.query_embeddings[c.query], c.embedding)
        vectors = list(ctx.query_embeddings.values()) or (
            [ctx.intent_embedding] if ctx.intent_embedding is not None else []
        )
        if vectors:
            return max(cosine(v, c.embedding) for v in vectors)
    terms = query_terms(c.query or ctx.intent_text)
    return term_coverage(terms, f"{c.title} {' '.join(c.topics)} {c.abstract or ''}")


def _raw_features(c: Candidate, ctx: RankContext) -> dict[str, float]:
    intent = _intent(c, ctx)
    seed = max((_sim(c, s) for s in ctx.seeds), default=0.0)
    passed = max((_sim(c, s) for s in ctx.passed), default=0.0)
    age = max(1, ctx.this_year - (c.publication_year or ctx.this_year) + 1)
    recency = 0.5 ** ((age - 1) / RECENCY_HALF_LIFE_YEARS)
    impact = min(1.0, math.log1p(c.cited_by_count / age) / math.log1p(IMPACT_SATURATION))
    return {
        "intent": intent,
        "seed": seed,
        "source": c.source_rank,
        "abstract": 1.0 if c.abstract else 0.0,
        "impact": impact,
        "recency": recency,
        "passed": passed,
    }


def _reason(c: Candidate, f: dict[str, float], ctx: RankContext, best_seed: Seed | None) -> Reason:
    contributions = {
        k: WEIGHTS[k] * f[k] for k in ("intent", "seed", "impact", "recency", "source")
    }
    top = max(contributions, key=lambda k: contributions[k])
    # A strong tie to something the user matched is the most useful thing to tell them,
    # even when the intent term contributed slightly more to the score.
    if best_seed is not None and (c.neighbor_of == best_seed.key or f["seed"] >= SEED_REASON_MIN):
        top = "seed"
    if top == "seed" and best_seed is not None:
        if c.neighbor_of == best_seed.key:
            return Reason(
                "similar_to_match",
                f"OpenAlex lists me as related to “{best_seed.title}”, which you matched.",
                best_seed.key,
            )
        return Reason(
            "similar_to_match",
            f"Similar to “{best_seed.title}”, which you matched.",
            best_seed.key,
        )
    if top == "intent":
        if ctx.intent_is_user_text:
            return Reason("looking_for", "Close to what you said you're looking for.")
        if c.query_label:
            return Reason("interest", f"A standout in {c.query_label}, one of your interests.")
        return Reason("interest", "Fits the interests you picked.")
    if top == "impact":
        year = c.publication_year
        since = f" since {year}" if year else ""
        return Reason("impact", f"Widely cited for my age: {c.cited_by_count:,} citations{since}.")
    if top == "recency" and c.publication_year:
        return Reason("recent", f"Fresh: published in {c.publication_year}.")
    return Reason("search_rank", "Ranked highly by OpenAlex for your search.")


def _group_key(c: Candidate, ctx: RankContext) -> str | None:
    if c.query is not None or c.embedding is None or not ctx.query_embeddings:
        return c.query
    emb = c.embedding
    return max(ctx.query_embeddings, key=lambda q: cosine(ctx.query_embeddings[q], emb))


def _relevance_floor(candidates: Sequence[Candidate], ctx: RankContext) -> float | None:
    """With typed text, "relevant to what I asked" = at least as close to the text as the
    median direct search hit. Old matches and their neighbours must clear it to count, so a
    new query starts clean unless the user's history is actually related to it."""
    if not ctx.intent_is_user_text:
        return None
    direct = [_intent(c, ctx) for c in candidates if c.sources != {"neighbor"}]
    return statistics.median(direct) if direct else None


def _seed_intent(s: Seed, ctx: RankContext) -> float:
    vectors = list(ctx.query_embeddings.values()) or (
        [ctx.intent_embedding] if ctx.intent_embedding is not None else []
    )
    if s.embedding is None or not vectors:
        return math.inf  # can't judge without embeddings: keep it
    emb = s.embedding
    return max(cosine(v, emb) for v in vectors)


def rank(candidates: Sequence[Candidate], ctx: RankContext, limit: int) -> list[Ranked]:
    """Score every candidate, then pick ``limit`` of them with MMR for diversity."""
    if not candidates or limit <= 0:
        return []
    floor = _relevance_floor(candidates, ctx)
    if floor is not None:
        ctx = replace(
            ctx,
            seeds=[x for x in ctx.seeds if _seed_intent(x, ctx) >= floor],
            passed=[x for x in ctx.passed if _seed_intent(x, ctx) >= floor],
        )
        # A shorter honest deck beats padding it with an old topic's neighbours.
        candidates = [
            c for c in candidates if c.sources != {"neighbor"} or _intent(c, ctx) >= floor
        ]
        if not candidates:
            return []
    raw = [_raw_features(c, ctx) for c in candidates]
    # Similarities are only meaningful relative to comparable candidates: intent is
    # normalised within each query's group so one interest can't crowd out another.
    # A card with no query of its own (a neighbour while browsing) joins the group of
    # the interest it is closest to, so it's judged on the same scale.
    groups: dict[str | None, list[int]] = {}
    for i, c in enumerate(candidates):
        groups.setdefault(_group_key(c, ctx), []).append(i)
    for idx in groups.values():
        col = _minmax([raw[i]["intent"] for i in idx])
        for i, v in zip(idx, col, strict=True):
            raw[i]["intent"] = v
    for k in ("seed", "passed"):
        col = _minmax([r[k] for r in raw])
        for r, v in zip(raw, col, strict=True):
            r[k] = v if (k != "seed" or ctx.seeds) and (k != "passed" or ctx.passed) else 0.0
    scores = [sum(WEIGHTS[k] * r[k] for k in WEIGHTS) for r in raw]
    norm = _minmax(scores)

    # Greedy MMR. Redundancy (max similarity to anything already chosen) is updated
    # incrementally, so each step costs one similarity per remaining candidate.
    chosen: list[int] = []
    remaining = list(range(len(candidates)))
    redundancy = [0.0] * len(candidates)
    while remaining and len(chosen) < limit:
        best = max(
            remaining,
            key=lambda i: (
                MMR_LAMBDA * norm[i] - (1 - MMR_LAMBDA) * redundancy[i],
                norm[i],
                candidates[i].key,
            ),
        )
        chosen.append(best)
        remaining.remove(best)
        for i in remaining:
            redundancy[i] = max(redundancy[i], _sim(candidates[i], candidates[best]))

    out: list[Ranked] = []
    for i in chosen:
        c = candidates[i]
        best_seed = max(ctx.seeds, key=lambda s: _sim(c, s), default=None)
        features = {k: round(v, 4) for k, v in raw[i].items()}
        out.append(Ranked(c, round(scores[i], 4), features, _reason(c, raw[i], ctx, best_seed)))
    return out
