"""Offline comparison: OpenAlex semantic search order (baseline) vs the rerank-v1 deck.

Queries are what users actually typed (recent distinct `deck_logs.query` values) or
whatever you pass with --query; nothing is hard-coded.

Needs the local stack (API on :8000, Postgres on :5433) and Ollama. Uses real OpenAlex
data. Metrics, all at K=10:
  * abstract@K        share of cards with an abstract (=> a real profile)
  * intent_sim@K      mean cosine between the query and the cards (embeddings)
  * redundancy@K      mean pairwise cosine between cards (lower = more diverse)
  * cite_ndcg@K       personalisation proxy: after "matching" the top search result S,
                      a card is relevant if it cites S or S cites it (citation links,
                      a different signal from the OpenAlex related-works the deck uses)
  * latency_s         wall time of the request

Usage: .venv/bin/python scripts/evaluate_recommender.py [--query "..."]... [--api URL]
"""

import argparse
import math
import statistics
import time
from collections.abc import Sequence
from typing import Any

import httpx
from sqlalchemy import func, select

from papercrush.config import get_settings
from papercrush.db import Database
from papercrush.embeddings import cosine, embedder_from_settings
from papercrush.ingestion.cache import DbResponseCache
from papercrush.ingestion.openalex import client_from_settings
from papercrush.models import DeckLog, Paper, PaperEmbedding

K = 10
MAX_LOGGED_QUERIES = 6


def ndcg(rels: Sequence[int], k: int = K) -> float:
    dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rels[:k]))
    ideal = sorted(rels, reverse=True)[:k]
    idcg = sum(r / math.log2(i + 2) for i, r in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--query", action="append", default=[], help="repeatable")
    args = parser.parse_args()
    settings = get_settings()
    db = Database(settings.database_url)
    embedder = embedder_from_settings(settings)
    openalex = client_from_settings(settings, DbResponseCache(db))
    http = httpx.Client(base_url=args.api, timeout=180)

    def vectors(ids: list[str]) -> dict[str, list[float]]:
        with db.session() as s:
            rows = s.execute(
                select(Paper.openalex_id, PaperEmbedding.embedding)
                .join(PaperEmbedding, PaperEmbedding.paper_id == Paper.id)
                .where(Paper.openalex_id.in_(ids))
            ).all()
        return {oid: list(v) for oid, v in rows}

    def metrics(
        cards: list[dict[str, Any]], qvec: list[float], linked: set[str]
    ) -> dict[str, float]:
        top = cards[:K]
        vecs = vectors([c["openalex_id"] for c in top])
        vs = [vecs[c["openalex_id"]] for c in top if c["openalex_id"] in vecs]
        pairs = [cosine(a, b) for i, a in enumerate(vs) for b in vs[i + 1 :]]
        return {
            "abstract": sum(1 for c in top if c["abstract"]) / max(1, len(top)),
            "intent_sim": statistics.fmean(cosine(qvec, v) for v in vs) if vs else 0.0,
            "redundancy": statistics.fmean(pairs) if pairs else 0.0,
            "cite_ndcg": ndcg([1 if c["openalex_id"] in linked else 0 for c in top]),
        }

    queries: list[str] = args.query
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
        raise SystemExit("No logged queries yet: use the app's 'looking for', or pass --query.")

    rows: list[tuple[str, str, dict[str, float]]] = []
    for q in queries:
        t = time.monotonic()
        raw = openalex.semantic_search_works(q, per_page=20).results
        base_s = time.monotonic() - t
        base = [
            {
                "openalex_id": str(w["id"]).rsplit("/", 1)[-1],
                "abstract": w.get("abstract_inverted_index"),
            }
            for w in raw
        ]
        # Make sure every baseline card has an embedding for the diversity metric.
        http.post("/v1/recommendations/deck", json={"looking_for": q, "limit": 20})
        seed = base[0]["openalex_id"]
        with db.session() as s:
            refs = set(
                s.scalar(select(Paper.referenced_work_ids).where(Paper.openalex_id == seed)) or []
            )
        citing = {
            str(w["id"]).rsplit("/", 1)[-1]
            for w in openalex._page(
                openalex._get(
                    "/works", {"filter": f"cites:{seed}", "per-page": 200, "select": "id"}
                )
            ).results
        }
        linked = refs | citing
        qvec = embedder.embed([q], "query")[0]
        remaining = base[1:]  # the matched seed is not re-served by either system
        t = time.monotonic()
        deck = http.post(
            "/v1/recommendations/deck", json={"looking_for": q, "matched_ids": [seed], "limit": 20}
        ).json()["results"]
        deck_s = time.monotonic() - t
        rows.append((q, "baseline", {**metrics(remaining, qvec, linked), "latency_s": base_s}))
        rows.append((q, "rerank-v1", {**metrics(deck, qvec, linked), "latency_s": deck_s}))

    cols = ["abstract", "intent_sim", "redundancy", "cite_ndcg", "latency_s"]
    print(
        "| query | system | "
        + " | ".join(f"{c}@{K}" if c != "latency_s" else c for c in cols)
        + " |"
    )
    print("|---|---|" + "---|" * len(cols))
    for q, system, m in rows:
        print(f"| {q} | {system} | " + " | ".join(f"{m[c]:.2f}" for c in cols) + " |")
    for system in ("baseline", "rerank-v1"):
        ms = [m for _, s, m in rows if s == system]
        means = " | ".join(f"**{statistics.fmean(m[c] for m in ms):.2f}**" for c in cols)
        print(f"| **mean** | **{system}** | {means} |")
    http.close()
    openalex.close()


if __name__ == "__main__":
    main()
