"""Deck use case: candidates -> persist -> embed (cached) -> rerank -> serve -> log.

Candidate sources (all real OpenAlex records; no hand-written queries anywhere):
  * intent   - OpenAlex semantic search on the user's own words, unmodified
  * keyword  - OpenAlex keyword search on the same words, unmodified (finds new or niche
               terms the semantic index misses; the reranker sorts out loose matches)
  * agent    - optional: an LLM plans extra OpenAlex searches via tool calls (search_agent)
Optionally an LLM judge then grades the top candidates against the user's words.
  * interest - most-cited works (all-time and recent) in each OpenAlex topic the user picked
  * neighbor - OpenAlex "related works" of the user's most recent matches
Embeddings come from a local open model; if it is down the deck still ships, ranked
lexically, and the response says so (embedding_mode="lexical").
"""

import logging
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from papercrush.embeddings import Embedder, EmbeddingUnavailable, document_text, text_hash
from papercrush.ingestion.dedupe import MIN_TITLE_KEY_LEN, dedupe_papers
from papercrush.ingestion.domain import NormalizedPaper
from papercrush.ingestion.normalize import normalize_work
from papercrush.ingestion.openalex import OpenAlexClient, OpenAlexError, OpenAlexRateLimited
from papercrush.ingestion.repository import upsert_papers
from papercrush.ingestion.topics import Topic, parse_topic
from papercrush.llm.client import ChatClient
from papercrush.matching import explain_match
from papercrush.models import DeckLog, Paper, PaperEmbedding, PaperProfile
from papercrush.profiles.generator import ProfileGenerator
from papercrush.profiles.jobs import enqueue_profiles, latest_profiles, snapshot
from papercrush.profiles.llm import ExtractiveProfileClient, LLMError
from papercrush.recommend.llm_rerank import JUDGE_VERSION, RerankResult, llm_rerank
from papercrush.recommend.ranker import RANKER_VERSION, Candidate, RankContext, Seed, rank
from papercrush.recommend.search_agent import AGENT_VERSION, SearchAgent, SearchPlan
from papercrush.schemas import DeckRequest, DeckResponse, PaperOut, ProfileOut, RecommendationWhy

logger = logging.getLogger(__name__)

INTENT_POOL = 50
KEYWORD_POOL = 25
TOPIC_POOL_ALL_TIME = 15
TOPIC_POOL_RECENT = 10
RECENT_YEARS = 2
MAX_TOPICS = 3
MAX_SEEDS = 3
NEIGHBORS_PER_SEED = 12
MAX_PASSED_FOR_RANKING = 20
NEIGHBOR_WEIGHT = 0.5  # neighbours are a bonus; topic/intent hits lead the pool
MAX_PARALLEL_CALLS = 8
MIN_AFTER_CONSTRAINTS = 5

T = TypeVar("T")


@dataclass
class _Pooled:
    paper: NormalizedPaper
    sources: set[str]
    source_rank: float
    neighbor_of: str | None
    query: str | None  # text that surfaced it (looking-for text or topic description)
    label: str | None = None  # topic name
    match_query: str | None = None  # words for the per-card "we're a match if" text


@dataclass
class Retrieval:
    pooled: list[_Pooled]  # before exclusion/dedupe, in a deterministic order
    topics: list[Topic]
    duration_ms: int
    call_ms: dict[str, int]  # per OpenAlex call (they overlap, so they don't sum)
    plan: SearchPlan | None = None


def _from_page(
    results: list[dict[str, object]],
    source: str,
    query: str | None,
    *,
    label: str | None = None,
    match_query: str | None = None,
    weight: float = 1.0,
) -> list[_Pooled]:
    """Turn one ranked OpenAlex page into candidates; position becomes source_rank."""
    n = max(1, len(results))
    out = []
    for i, raw in enumerate(results):
        paper = normalize_work(raw)
        if paper is None or paper.is_retracted:
            continue
        rank = weight * (1.0 - i / n)
        out.append(_Pooled(paper, {source}, rank, None, query, label, match_query))
    return out


def _within(year: int | None, lo: int | None, hi: int | None) -> bool:
    return year is not None and (lo is None or year >= lo) and (hi is None or year <= hi)


def source_counts(pool: list[_Pooled]) -> dict[str, int]:
    """How many merged candidates each source contributed (a paper can count for several)."""
    counts: dict[str, int] = {}
    for p in pool:
        for src in p.sources:
            counts[src] = counts.get(src, 0) + 1
    return dict(sorted(counts.items()))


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
        self,
        openalex: OpenAlexClient,
        embedder: Embedder,
        provider: str,
        model: str,
        *,
        llm: ChatClient | None = None,
        agent_rounds: int = 1,
        rerank_top: int = 30,
        judge_model: str | None = None,
        judge_reasoning_effort: str | None = None,
        instant_profiles: int = 3,
    ) -> None:
        self.openalex = openalex
        self.embeddings = EmbeddingStore(embedder)
        self.provider = provider
        self.model = model
        self.llm = llm
        self.agent = SearchAgent(llm, openalex, max_rounds=agent_rounds) if llm else None
        self.rerank_top = rerank_top
        self.judge_model = judge_model
        self.judge_reasoning_effort = judge_reasoning_effort
        # The first cards get a profile written inline (milliseconds with the extractive
        # writer; no family tree), so they never show "still being written". The background
        # job still runs and replaces it with the full profile. Off for slow/paid writers.
        self.instant_profiles = (
            instant_profiles if provider == ExtractiveProfileClient.provider else 0
        )
        self._instant = ProfileGenerator(ExtractiveProfileClient())

    def _previews(
        self, rows: list[Paper], profiles: dict[uuid.UUID, PaperProfile]
    ) -> dict[uuid.UUID, ProfileOut]:
        """Inline profiles for cards whose background profile isn't written yet. Served
        with the job's real status ("pending"), so the app keeps checking for the full one."""
        out: dict[uuid.UUID, ProfileOut] = {}
        for row in rows:
            current = ProfileOut.from_row(profiles.get(row.id))
            if current.personality is not None:
                continue
            try:
                result = self._instant.generate(snapshot(row))
            except (LLMError, ValueError):
                logger.warning("deck.instant_profile_failed", extra={"paper_id": str(row.id)})
                continue
            out[row.id] = current.model_copy(
                update={
                    "personality": result.personality,
                    "provider": result.provider,
                    "model": result.model,
                    "source_basis": result.source_coverage.value,
                }
            )
        return out

    # -- candidates ------------------------------------------------------------------
    def _topic(self, tid: str) -> Topic | None:
        try:
            return parse_topic(self.openalex.get_topic(tid))
        except OpenAlexRateLimited:
            raise
        except OpenAlexError:
            logger.warning("deck.topic_unavailable", extra={"topic_id": tid})
            return None

    def _neighbors(self, seeds: list[str], query: str | None) -> list[_Pooled]:
        """OpenAlex "related works" of the most recent matches. A bonus: never fails a deck."""
        try:
            related = self.openalex.related_work_ids(seeds)
            neighbor_ids: list[str] = []
            owner: dict[str, str] = {}
            for seed in reversed(seeds):  # most recent match first
                for wid in related.get(seed, [])[:NEIGHBORS_PER_SEED]:
                    owner.setdefault(wid, seed)
                    neighbor_ids.append(wid)
            if not neighbor_ids:
                return []
            works = self.openalex.get_works(neighbor_ids, full=True)
        except OpenAlexError:
            logger.warning("deck.neighbors_unavailable", extra={"seeds": len(seeds)})
            return []
        by_id = {str(w.get("id", "")).rsplit("/", 1)[-1]: w for w in works}
        ordered = [by_id[w] for w in dict.fromkeys(neighbor_ids) if w in by_id]
        out = []
        for i, raw in enumerate(ordered):
            paper = normalize_work(raw)
            if paper and not paper.is_retracted:
                rank = NEIGHBOR_WEIGHT * (1 - i / len(ordered))
                # Judged against what the user is looking for now, like every other card.
                of = owner.get(paper.openalex_id)
                out.append(_Pooled(paper, {"neighbor"}, rank, of, query, None, query))
        return out

    def retrieve(self, req: DeckRequest) -> Retrieval:
        """Candidate generation. Independent OpenAlex calls run concurrently (the client's
        rate limiter still spaces them); results are added in a fixed order so the pool is
        deterministic. Topic lookups only happen when browsing, the only time they're used.
        """
        started = time.monotonic()
        timings: dict[str, int] = {}

        def timed(name: str, fn: Callable[[], T]) -> T:
            t0 = time.monotonic()
            try:
                return fn()
            finally:
                timings[name] = round((time.monotonic() - t0) * 1000)

        seeds = req.matched_ids[-MAX_SEEDS:]
        browse_ids = [] if req.looking_for else req.topic_ids[:MAX_TOPICS]
        recent_from = date.today().year - RECENT_YEARS
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_CALLS) as ex:
            neighbors_f = (
                ex.submit(timed, "neighbor", lambda: self._neighbors(seeds, req.looking_for))
                if seeds
                else None
            )
            intent_f = (
                ex.submit(
                    timed,
                    "intent",
                    lambda: self.openalex.semantic_search_works(
                        req.looking_for or "", per_page=INTENT_POOL
                    ),
                )
                if req.looking_for
                else None
            )
            keyword_f = (
                ex.submit(
                    timed,
                    "keyword",
                    lambda: self.openalex.search_works(
                        req.looking_for or "", require_abstract=True, per_page=KEYWORD_POOL
                    ),
                )
                if req.looking_for
                else None
            )
            agent = self.agent
            plan_f = (
                ex.submit(timed, "agent", lambda: agent.plan(req.looking_for or ""))
                if agent is not None and req.looking_for
                else None
            )
            topic_fs = [
                (
                    ex.submit(timed, f"topic:{tid}", lambda tid=tid: self._topic(tid)),
                    ex.submit(
                        timed,
                        f"interest:{tid}",
                        lambda tid=tid: self.openalex.works_in_topic(
                            tid, per_page=TOPIC_POOL_ALL_TIME
                        ),
                    ),
                    ex.submit(
                        timed,
                        f"interest_recent:{tid}",
                        lambda tid=tid: self.openalex.works_in_topic(
                            tid, from_year=recent_from, per_page=TOPIC_POOL_RECENT
                        ),
                    ),
                )
                for tid in browse_ids
            ]

            pooled: list[_Pooled] = []
            if intent_f is not None:
                q = req.looking_for
                pooled += _from_page(intent_f.result().results, "intent", q, match_query=q)
            if keyword_f is not None:
                q = req.looking_for
                pooled += _from_page(
                    keyword_f.result().results, "keyword", q, match_query=q, weight=0.9
                )
            topics: list[Topic] = []
            for topic_f, all_time_f, recent_f in topic_fs:
                topic = topic_f.result()
                all_time, recent = all_time_f.result(), recent_f.result()
                if topic is None:
                    continue
                topics.append(topic)
                text = topic.embedding_text()
                for results, weight in ((all_time.results, 1.0), (recent.results, 0.9)):
                    pooled += _from_page(
                        results,
                        "interest",
                        text,
                        label=topic.name,
                        match_query=topic.name,
                        weight=weight,
                    )
            plan = plan_f.result() if plan_f is not None else None
            for run in plan.runs if plan else []:
                q = req.looking_for  # judged against the user's words, not the rewrite
                pooled += _from_page(run.results, "agent", q, match_query=q, weight=0.85)
            if neighbors_f is not None:
                pooled += neighbors_f.result()
        ms = round((time.monotonic() - started) * 1000)
        return Retrieval(pooled, topics, ms, timings, plan)

    @staticmethod
    def _year_constraints(plan: SearchPlan | None) -> tuple[int | None, int | None] | None:
        if plan is None or (plan.from_year is None and plan.to_year is None):
            return None
        return plan.from_year, plan.to_year

    @staticmethod
    def _seen_versions(session: Session, exclude: set[str]) -> tuple[set[str], set[str]]:
        """DOIs and long title keys of papers already seen, so another OpenAlex record
        of the same work (preprint vs published, a second DOI) is not served again."""
        if not exclude:
            return set(), set()
        rows = session.execute(
            select(Paper.doi, Paper.title_key).where(Paper.openalex_id.in_(exclude))
        ).all()
        dois = {d for d, _ in rows if d}
        titles = {t for _, t in rows if t and len(t) >= MIN_TITLE_KEY_LEN}
        return dois, titles

    @staticmethod
    def _merge(
        pooled: list[_Pooled],
        exclude: set[str],
        seen: tuple[set[str], set[str]] = (set(), set()),
    ) -> list[_Pooled]:
        dois, titles = seen
        keep = [
            p
            for p in pooled
            if p.paper.openalex_id not in exclude
            and not (p.paper.doi and p.paper.doi in dois)
            and p.paper.title_key not in titles
        ]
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
        stage_ms: dict[str, int] = {}
        last = [time.monotonic()]

        def mark(stage: str) -> None:
            now = time.monotonic()
            stage_ms[stage] = round((now - last[0]) * 1000)
            last[0] = now

        retrieval = self.retrieve(req)
        mark("retrieve")
        topics = retrieval.topics
        pool = self._merge(retrieval.pooled, exclude, self._seen_versions(session, exclude))
        constraints = self._year_constraints(retrieval.plan)
        if constraints:
            lo, hi = constraints
            within = [p for p in pool if _within(p.paper.publication_year, lo, hi)]
            # Honour the user's time range unless it would leave almost nothing.
            if len(within) >= MIN_AFTER_CONSTRAINTS:
                pool = within
            else:
                constraints = None
        rows = upsert_papers(session, [p.paper for p in pool])
        mark("persist")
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
        mark("embed")
        judge = self.llm is not None and req.looking_for is not None
        ranked = rank(candidates, ctx, max(req.limit, self.rerank_top) if judge else req.limit)
        mark("rank")
        algorithm = f"{RANKER_VERSION}+{mode}"
        plan = retrieval.plan
        if plan is not None and plan.runs:
            algorithm += f"+{AGENT_VERSION}"
        rerank: RerankResult | None = None
        if judge and self.llm is not None and req.looking_for:
            rerank = llm_rerank(
                self.llm,
                req.looking_for,
                ranked,
                req.limit,
                model=self.judge_model,
                reasoning_effort=self.judge_reasoning_effort,
            )
            ranked = rerank.ranked
            if rerank.error is None:
                algorithm += f"+{JUDGE_VERSION}"
            mark("judge")
        judgements = rerank.judgements if rerank else {}

        served_rows = [row_by_key[r.candidate.key] for r in ranked]
        enqueued = enqueue_profiles(session, served_rows, self.provider, self.model)
        profiles = latest_profiles(session, [r.id for r in served_rows])
        previews = self._previews(served_rows[: self.instant_profiles], profiles)
        mark("profiles")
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
                "retrieval_ms": retrieval.duration_ms,
                "call_ms": retrieval.call_ms,
                "pool_by_source": source_counts(pool),
                "stage_ms": stage_ms,
                "llm_model": self.llm.model if self.llm else None,
                "judge_model": (self.judge_model or self.llm.model) if self.llm else None,
                "agent": plan.as_log() if plan else None,
                "judge": rerank.as_log() if rerank else None,
                "year_constraints": list(constraints) if constraints else None,
                "instant_profiles": len(previews),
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
                    "llm_relevance": j.score if (j := judgements.get(r.candidate.key)) else None,
                    "llm_why": j.why if j else None,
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
            out = PaperOut.from_row(row, profiles.get(row.id), match, why)
            if row.id in previews:
                out = out.model_copy(update={"profile": previews[row.id]})
            results.append(out)
        mark("log_and_respond")
        logger.info("deck.timing", extra={"deck_id": str(log.id), "stage_ms": stage_ms})
        return DeckResponse(
            deck_id=log.id,
            algorithm_version=algorithm,
            query=req.looking_for,
            embedding_mode=mode,
            candidate_count=len(candidates),
            result_count=len(results),
            results=results,
        )
