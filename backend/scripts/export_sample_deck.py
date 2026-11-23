"""Export a deck of REAL papers with grounded personalities for the app's offline mode.

Runs the same pipeline as the API + worker, without a database:
OpenAlex search -> normalize -> dedupe -> personality (extractive generator, grounded)
-> family tree (OpenAlex citations) -> per-query match explanation.

Usage:
    .venv/bin/python scripts/export_sample_deck.py \
        --query "transformer language models" --out ../mobile/src/data/sampleDeck.json
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from papercrush.config import get_settings
from papercrush.ingestion.dedupe import dedupe_papers
from papercrush.ingestion.domain import NormalizedPaper
from papercrush.ingestion.normalize import normalize_work
from papercrush.ingestion.openalex import client_from_settings
from papercrush.matching import explain_match
from papercrush.profiles.family_tree import OpenAlexFamilyTree
from papercrush.profiles.generator import ProfileGenerator
from papercrush.profiles.llm import ExtractiveProfileClient
from papercrush.profiles.schema import GENERATOR_VERSION, PaperSnapshot

NOTICE = (
    "Offline snapshot of REAL papers retrieved from OpenAlex. Metadata and links are "
    "unmodified; personalities were produced by the extractive generator (verbatim "
    "abstract sentences, no LLM) and the family tree comes from OpenAlex citations."
)


def to_item(
    p: NormalizedPaper, query: str, generator: ProfileGenerator, now: str
) -> dict[str, Any]:
    snap = PaperSnapshot(
        paper_id=p.openalex_id,
        openalex_id=p.openalex_id,
        title=p.title,
        abstract=p.abstract,
        publication_year=p.publication_year,
        venue=p.venue,
        work_type=p.work_type,
        topics=p.topics,
        referenced_work_ids=p.referenced_work_ids,
    )
    result = generator.generate(snap)
    return {
        "id": p.openalex_id,
        "openalex_id": p.openalex_id,
        "doi": p.doi,
        "title": p.title,
        "authors": [{"name": a.name, "orcid": a.orcid} for a in p.authors],
        "publication_year": p.publication_year,
        "venue": p.venue,
        "abstract": p.abstract,
        "topics": p.topics,
        "source_url": p.source_url,
        "open_access_url": p.open_access_url,
        "is_open_access": p.is_open_access,
        "cited_by_count": p.cited_by_count,
        "work_type": p.work_type,
        "is_mock": False,
        "provenance": {
            "metadata_source": "openalex",
            "source_record_url": f"https://openalex.org/{p.openalex_id}",
            "retrieved_at": now,
        },
        "profile": {
            "status": result.status.value,
            "generator_version": GENERATOR_VERSION,
            "source_basis": result.source_coverage.value,
            "provider": result.provider,
            "model": result.model,
            "generated_at": now,
            "personality": result.personality.model_dump(mode="json"),
        },
        "match": explain_match(
            query, title=p.title, abstract=p.abstract, topics=p.topics
        ).model_dump(mode="json"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--query", required=True)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument(
        "--mode", choices=["relevance", "latest", "most_cited"], default="most_cited"
    )
    parser.add_argument("--from-year", type=int)
    parser.add_argument("--require-abstract", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    client = client_from_settings(get_settings())
    try:
        page = client.search_works(
            args.query,
            mode=args.mode,
            from_year=args.from_year,
            require_abstract=args.require_abstract,
            per_page=min(args.limit * 2, 100),
        )
        papers = [n for r in page.results if (n := normalize_work(r)) and not n.is_retracted]
        papers = dedupe_papers(papers)[: args.limit]
        generator = ProfileGenerator(ExtractiveProfileClient(), OpenAlexFamilyTree(client))
        now = datetime.now(UTC).isoformat()
        deck = {
            "kind": "offline_snapshot",
            "notice": NOTICE,
            "query": args.query,
            "mode": args.mode,
            "generated_at": now,
            "algorithm_version": "offline-snapshot-v1",
            "result_count": len(papers),
            "results": [to_item(p, args.query, generator, now) for p in papers],
        }
    finally:
        client.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(deck, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {len(papers)} real papers to {args.out}")


if __name__ == "__main__":
    main()
