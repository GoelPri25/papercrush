"""Evaluate candidate generation (retrieval) on its own, before any reranking.

For each query it runs the real deck retrieval (OpenAlex semantic search, topic filters,
related works of --matched papers), then reports pool size, what each source adds,
source overlap, abstract coverage, how on-topic each source is (cosine to the query with
the local embedding model) and wall time. Nothing is written to the app's tables.

Recall needs human judgements:
  1. --export-labels labels.csv     writes every candidate with a blank `relevant` column
  2. fill it in with 1/0 (add rows for relevant papers retrieval missed, if you know any)
  3. --labels labels.csv            reports recall overall and per source

Queries come from --query, or the most recent distinct ones users typed (deck_logs).
Use --topic to evaluate browsing (no typed text) with OpenAlex topic ids.

Usage:
  .venv/bin/python scripts/evaluate_retrieval.py --query "..." [--matched W123] [--no-cache]
  .venv/bin/python scripts/evaluate_retrieval.py --topic T10064 --topic T10181
"""

import argparse
from pathlib import Path

from sqlalchemy import func, select

from papercrush.config import get_settings
from papercrush.db import Database
from papercrush.embeddings import (
    DisabledEmbedder,
    EmbeddingUnavailable,
    cosine,
    document_text,
    embedder_from_settings,
)
from papercrush.ingestion.cache import DbResponseCache
from papercrush.ingestion.openalex import client_from_settings
from papercrush.models import DeckLog
from papercrush.recommend.retrieval_eval import (
    PoolItem,
    QueryReport,
    read_labels,
    report,
    write_label_sheet,
)
from papercrush.recommend.service import RecommendationService
from papercrush.schemas import DeckRequest

MAX_LOGGED_QUERIES = 6


def fmt(x: float | None) -> str:
    return "—" if x is None else f"{x:.2f}"


def print_reports(reports: list[QueryReport]) -> None:
    print("| query | pool | abstract | sim | ms | recall (labels) |")
    print("|---|---|---|---|---|---|")
    for r in reports:
        rec = f"{fmt(r.recall)} ({r.labelled})" if r.labelled else "—"
        print(
            f"| {r.query} | {r.pool_size} | {fmt(r.abstract_rate)} | "
            f"{fmt(r.mean_similarity)} | {r.duration_ms} | {rec} |"
        )
    print("\n| query | source | count | unique | abstract | sim | recall |")
    print("|---|---|---|---|---|---|---|")
    for r in reports:
        for s, st in r.by_source.items():
            print(
                f"| {r.query} | {s} | {st.count} | {st.unique} | {fmt(st.abstract_rate)} | "
                f"{fmt(st.mean_similarity)} | {fmt(r.recall_by_source.get(s))} |"
            )
    overlaps = [(r.query, k, v) for r in reports for k, v in r.overlap.items()]
    if overlaps:
        print("\n| query | sources | jaccard |\n|---|---|---|")
        for q, k, v in overlaps:
            print(f"| {q} | {k} | {v:.2f} |")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", action="append", default=[], help="repeatable")
    parser.add_argument("--topic", action="append", default=[], help="OpenAlex topic id")
    parser.add_argument("--matched", action="append", default=[], help="OpenAlex work id")
    parser.add_argument("--no-cache", action="store_true", help="measure cold OpenAlex calls")
    parser.add_argument("--no-embed", action="store_true", help="skip similarity metrics")
    parser.add_argument("--labels", type=Path, help="CSV with a filled-in `relevant` column")
    parser.add_argument("--export-labels", type=Path, help="write a CSV to label")
    args = parser.parse_args()

    settings = get_settings()
    db = Database(settings.database_url)
    openalex = client_from_settings(settings, None if args.no_cache else DbResponseCache(db))
    embedder = DisabledEmbedder() if args.no_embed else embedder_from_settings(settings)
    service = RecommendationService(openalex, embedder, "eval", "eval")

    queries: list[str | None] = list(args.query)
    if args.topic and not queries:
        queries = [None]  # browsing: topics only
    if not queries:
        with db.session() as s:
            logged = s.execute(
                select(DeckLog.query, func.max(DeckLog.created_at))
                .where(DeckLog.query.is_not(None))
                .group_by(DeckLog.query)
                .order_by(func.max(DeckLog.created_at).desc())
                .limit(MAX_LOGGED_QUERIES)
            ).all()
        queries = [q for q, _ in logged if q]
    if not queries:
        raise SystemExit("No queries: pass --query/--topic, or use 'looking for' in the app.")

    labels = read_labels(args.labels) if args.labels else {}
    reports: list[QueryReport] = []
    pools: dict[str, list[PoolItem]] = {}
    for q in queries:
        req = DeckRequest(looking_for=q, topic_ids=args.topic, matched_ids=args.matched)
        got = service.retrieve(req)
        merged = service._merge(got.pooled, set(req.matched_ids))
        name = q or "browse: " + ", ".join(t.name for t in got.topics)
        query_text = q or " ".join(t.embedding_text() for t in got.topics)
        sims: list[float | None] = [None] * len(merged)
        try:
            if not args.no_embed and merged:
                qv = embedder.embed([query_text], "query")[0]
                docs = [
                    document_text(p.paper.title, p.paper.abstract, p.paper.topics) for p in merged
                ]
                sims = [cosine(qv, v) for v in embedder.embed(docs, "document")]
        except EmbeddingUnavailable as exc:
            print(f"(similarity skipped: {exc})")
        pool = [
            PoolItem(
                openalex_id=p.paper.openalex_id,
                title=p.paper.title,
                publication_year=p.paper.publication_year,
                has_abstract=bool(p.paper.abstract),
                sources=set(p.sources),
                similarity=sim,
            )
            for p, sim in zip(merged, sims, strict=True)
        ]
        pools[name] = pool
        reports.append(report(name, pool, got.duration_ms, labels.get(name)))
        slowest = sorted(got.call_ms.items(), key=lambda kv: -kv[1])[:3]
        print(
            f"{name}: {got.duration_ms} ms wall, {sum(got.call_ms.values())} ms if run one "
            f"after another ({len(got.call_ms)} call groups); slowest {slowest}"
        )

    print()
    print_reports(reports)
    if args.export_labels:
        n = write_label_sheet(args.export_labels, pools)
        print(f"\nWrote {n} rows to {args.export_labels}; fill in `relevant` with 1/0.")
    openalex.close()


if __name__ == "__main__":
    main()
