"""Deck use case: candidates -> persist -> embed (cached) -> rerank -> serve -> log.

Candidate sources (all real OpenAlex records; no hand-written queries anywhere):
  * intent   - OpenAlex semantic search on the user's own words, unmodified
  * interest - most-cited works (all-time and recent) in each OpenAlex topic the user picked
  * neighbor - OpenAlex "related works" of the user's most recent matches
Embeddings come from a local open model; if it is down the deck still ships, ranked
lexically, and the response says so (embedding_mode="lexical").
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from papercrush.embeddings import Embedder, EmbeddingUnavailable, document_text, text_hash
from papercrush.ingestion.dedupe import dedupe_papers
from papercrush.ingestion.domain import NormalizedPaper
from papercrush.ingestion.normalize import normalize_work
from papercrush.ingestion.openalex import OpenAlexClient, OpenAlexError, OpenAlexRateLimited
from papercrush.ingestion.repository import upsert_papers
from papercrush.ingestion.topics import Topic, parse_topic
from papercrush.matching import explain_match
from papercrush.models import DeckLog, Paper, PaperEmbedding
from papercrush.profiles.jobs import enqueue_profiles, latest_profiles
from papercrush.recommend.ranker import RANKER_VERSION, Candidate, RankContext, Seed, rank
from papercrush.schemas import DeckRequest, DeckResponse, PaperOut, RecommendationWhy

logger = logging.getLogger(__name__)

INTENT_POOL = 50
TOPIC_POOL_ALL_TIME = 15
TOPIC_POOL_RECENT = 10
RECENT_YEARS = 2
MAX_TOPICS = 3
MAX_SEEDS = 3
NEIGHBORS_PER_SEED = 12
MAX_PASSED_FOR_RANKING = 20


@dataclass
class _Pooled:
    paper: NormalizedPaper
    sources: set[str]
    source_rank: float
    neighbor_of: str | None
    query: str | None  # text that surfaced it (looking-for text or topic description)
    label: str | None = None  # topic name
    match_query: str | None = None  # words for the per-card "we're a match if" text


class EmbeddingStore:
    """Read-through cache of document embeddings in ``paper_embeddings``."""

    def __init__(self, embedder: Embedder) -> None:
        self.embedder = embedder

    def for_papers(self, session: Session, rows: list[Paper]) -> dict[uuid.UUID, list[float]]:
        texts = {r.id: document_text(r.title, r.abstract, r.topics or []) for r in rows}
        hashes = {pid: text_hash(self.embedder.model, t) for pid, t in texts.items()}
        cached = session.scalars(
            select(PaperEmbedding).where(PaperEmbedding.paper_id.in_(list(texts)))
        ).all()
        out = {
            e.paper_id: list(e.embedding)
            for e in cached
            if e.model == self.embedder.model and e.text_hash == hashes[e.paper_id]
        }
        missing = [pid for pid in texts if pid not in out]
        if missing:
            vectors = self.embedder.embed([texts[pid] for pid in missing], "document")
            for pid, vec in zip(missing, vectors, strict=True):
                out[pid] = vec
                session.merge(
                    PaperEmbedding(
                        paper_id=pid,
                        model=self.embedder.model,
                        text_hash=hashes[pid],
                        embedding=vec,
                    )
                )
            session.flush()
        return out


class RecommendationService:
    def __init__(
        self, openalex: OpenAlexClient, embedder: Embedder, provider: str, model: str
    ) -> None:
        self.openalex = openalex
        self.embeddings = EmbeddingStore(embedder)
        self.provider = provider
        self.model = model

    # -- candidates ------------------------------------------------------------------
    def topics(self, req: DeckRequest) -> list[Topic]:
        out = []
        for tid in req.topic_ids[:MAX_TOPICS]:
            try:
                topic = parse_topic(self.openalex.get_topic(tid))
            except OpenAlexRateLimited:
                raise
            except OpenAlexError:
                logger.warning("deck.topic_unavailable", extra={"topic_id": tid})
                continue
            if topic:
                out.append(topic)
        return out

    def _pool(self, req: DeckRequest, topics: list[Topic]) -> list[_Pooled]:
        pooled: list[_Pooled] = []

        def add(
            results: list[dict[str, object]],
            source: str,
            query: str | None,
            *,
            of: str | None = None,
            label: str | None = None,
            match_query: str | None = None,
            weight: float = 1.0,
        ) -> None:
            n = max(1, len(results))
            for i, raw in enumerate(results):
                paper = normalize_work(raw)
                if paper is None or paper.is_retracted:
                    continue
                rank = weight * (1.0 - i / n)
                pooled.append(_Pooled(paper, {source}, rank, of, query, label, match_query))

        if req.looking_for:
            page = self.openalex.semantic_search_works(req.looking_for, per_page=INTENT_POOL)
            add(page.results, "intent", req.looking_for, match_query=req.looking_for)
        else:
            recent_from = date.today().year - RECENT_YEARS
            for t in topics:
                text = t.embedding_text()
                for page, weight in (
                    (self.openalex.works_in_topic(t.id, per_page=TOPIC_POOL_ALL_TIME), 1.0),
                    (
                        self.openalex.works_in_topic(
                            t.id, from_year=recent_from, per_page=TOPIC_POOL_RECENT
                        ),
                        0.9,
                    ),
                ):
                    add(
                        page.results,
                        "interest",
                        text,
                        label=t.name,
                        match_query=t.name,
                        weight=weight,
                    )

        seeds = req.matched_ids[-MAX_SEEDS:]
        if seeds:
            try:
                related = self.openalex.related_work_ids(seeds)
                neighbor_ids: list[str] = []
                owner: dict[str, str] = {}
                for seed in reversed(seeds):  # most recent match first
                    for wid in related.get(seed, [])[:NEIGHBORS_PER_SEED]:
                        owner.setdefault(wid, seed)
                        neighbor_ids.append(wid)
                works = self.openalex.get_works(neighbor_ids, full=True)
                by_id = {str(w.get("id", "")).rsplit("/", 1)[-1]: w for w in works}
                ordered = [by_id[w] for w in dict.fromkeys(neighbor_ids) if w in by_id]
                for i, raw in enumerate(ordered):
                    paper = normalize_work(raw)
                    if paper and not paper.is_retracted:
                        of = owner.get(paper.openalex_id)
                        rank = 0.5 * (1 - i / len(ordered))
                        pooled.append(_Pooled(paper, {"neighbor"}, rank, of, None))
            except OpenAlexError:
                # Personalised neighbours are a bonus; never fail the deck over them.
                logger.warning("deck.neighbors_unavailable", extra={"seeds": len(seeds)})
        return pooled

    @staticmethod
    def _merge(pooled: list[_Pooled], exclude: set[str]) -> list[_Pooled]:
        keep = [p for p in pooled if p.paper.openalex_id not in exclude]
        unique = dedupe_papers([p.paper for p in keep])
        merged: dict[str, _Pooled] = {}
        for p in keep:
            key = p.paper.openalex_id
            if key in merged:
                m = merged[key]
                m.sources |= p.sources
                m.source_rank = max(m.source_rank, p.source_rank)
                m.neighbor_of = m.neighbor_of or p.neighbor_of
                if m.query is None:
                    m.query, m.label, m.match_query = p.query, p.label, p.match_query
            else:
                merged[key] = p
        survivors = {u.openalex_id for u in unique}
        return [merged[k] for k in merged if k in survivors]

    # -- deck ------------------------------------------------------------------------
    def deck(self, session: Session, req: DeckRequest) -> DeckResponse:
        started = time.monotonic()
        exclude = set(req.exclude_ids) | set(req.matched_ids) | set(req.passed_ids)
        topics = self.topics(req)
        pool = self._merge(self._pool(req, topics), exclude)
        rows = upsert_papers(session, [p.paper for p in pool])
        row_by_key = {r.openalex_id: r for r in rows}

        known = {
            r.openalex_id: r
            for r in session.scalars(
                select(Paper).where(
                    Paper.openalex_id.in_(
                        req.matched_ids[-MAX_SEEDS:] + req.passed_ids[-MAX_PASSED_FOR_RANKING:]
                    )
                )
            )
        }
        intent_text = req.looking_for or " ".join(t.name for t in topics)
        mode = "semantic"
        vectors: dict[uuid.UUID, list[float]] = {}
        intent_vec: list[float] | None = None
        queries = [req.looking_for] if req.looking_for else [t.embedding_text() for t in topics]
        query_vecs: dict[str, list[float]] = {}
        try:
            vectors = self.embeddings.for_papers(session, rows + list(known.values()))
            if queries:
                query_vecs = dict(
                    zip(queries, self.embeddings.embedder.embed(queries, "query"), strict=True)
                )
                intent_vec = query_vecs[queries[0]] if req.looking_for else None
        except EmbeddingUnavailable as exc:
            mode = "lexical"
            vectors, intent_vec, query_vecs = {}, None, {}
            logger.warning("deck.embeddings_unavailable", extra={"reason": str(exc)})

        def seed(key: str) -> Seed | None:
            r = known.get(key)
            return (
                Seed(r.openalex_id, r.title, list(r.topics or []), vectors.get(r.id)) if r else None
            )

        ctx = RankContext(
            intent_text=intent_text,
            intent_is_user_text=req.looking_for is not None,
            intent_embedding=intent_vec,
            query_embeddings=query_vecs,
            seeds=[s for k in req.matched_ids[-MAX_SEEDS:] if (s := seed(k))],
            passed=[s for k in req.passed_ids[-MAX_PASSED_FOR_RANKING:] if (s := seed(k))],
        )
        candidates = [
            Candidate(
                key=p.paper.openalex_id,
                title=p.paper.title,
                abstract=p.paper.abstract,
                topics=p.paper.topics,
                publication_year=p.paper.publication_year,
                cited_by_count=p.paper.cited_by_count,
                sources=p.sources,
                source_rank=p.source_rank,
                neighbor_of=p.neighbor_of,
                embedding=vectors.get(row_by_key[p.paper.openalex_id].id),
                query=p.query,
                query_label=p.label,
            )
            for p in pool
            if p.paper.openalex_id in row_by_key
        ]
        ranked = rank(candidates, ctx, req.limit)
        algorithm = f"{RANKER_VERSION}+{mode}"

        served_rows = [row_by_key[r.candidate.key] for r in ranked]
        enqueued = enqueue_profiles(session, served_rows, self.provider, self.model)
        profiles = latest_profiles(session, [r.id for r in served_rows])
        query_of = {p.paper.openalex_id: p.match_query for p in pool}
        log = DeckLog(
            algorithm_version=algorithm,
            query=req.looking_for,
            context={
                "topic_ids": req.topic_ids,
                "matched_count": len(req.matched_ids),
                "passed_count": len(req.passed_ids),
                "excluded_count": len(exclude),
                "embedding_mode": mode,
            },
            candidate_count=len(candidates),
            served=[
                {
                    "position": i,
                    "paper_id": str(row_by_key[r.candidate.key].id),
                    "openalex_id": r.candidate.key,
                    "score": r.score,
                    "features": r.features,
                    "sources": sorted(r.candidate.sources),
                    "reason": r.reason.kind,
                }
                for i, r in enumerate(ranked)
            ],
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        session.add(log)
        session.commit()
        logger.info(
            "deck.served",
            extra={
                "deck_id": str(log.id),
                "algorithm_version": algorithm,
                "candidates": len(candidates),
                "served": len(ranked),
                "seeds": len(ctx.seeds),
                "profiles_enqueued": enqueued,
                "duration_ms": log.duration_ms,
            },
        )

        results = []
        for r in ranked:
            row = row_by_key[r.candidate.key]
            q = query_of.get(r.candidate.key) or intent_text
            match = (
                explain_match(q, title=row.title, abstract=row.abstract, topics=row.topics)
                if q
                else None
            )
            why = RecommendationWhy(
                kind=r.reason.kind,
                text=r.reason.text,
                related_openalex_id=r.reason.related_key,
                score=r.score,
                features=r.features,
            )
            results.append(PaperOut.from_row(row, profiles.get(row.id), match, why))
        return DeckResponse(
            deck_id=log.id,
            algorithm_version=algorithm,
            query=req.looking_for,
            embedding_mode=mode,
            candidate_count=len(candidates),
            result_count=len(results),
            results=results,
        )
