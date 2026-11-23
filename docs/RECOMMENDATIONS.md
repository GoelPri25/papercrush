# Recommendation engine (M3)

`POST /v1/recommendations/deck` builds one swipe deck. Version: `rerank-v1+semantic`, or `rerank-v1+lexical` when the embedding model is unavailable.

## Privacy model
Swipes stay on the phone. With each deck request the app sends OpenAlex ids only: recent matches, recent passes and everything already seen. It sends no titles, timestamps or user id. The server uses them for that one request and stores nothing per user. `deck_logs` keeps the served candidates, their scores and features, plus counts such as "3 matches". It never stores the ids themselves.

## No hard-coded search
The code contains no search strings, interest lists or keyword-rewriting rules.
- **Interests are OpenAlex topics.** That is OpenAlex's own taxonomy of about 4,500 topics. The app searches it as you type (`GET /v1/topics?q=`). With an empty box it shows the largest topics. Offline, the topics come from the bundled papers' own OpenAlex topics.
- **"Looking for" text is sent exactly as typed**, with whitespace tidied. It goes to OpenAlex **semantic search** (`search.semantic`), which reads natural language, so filler words need no rule.
- **"Need ideas?" chips** are the OpenAlex keywords of the topics you picked.
- **Browsing a topic is a filter, not a text search.** It fetches the most-cited works tagged with that topic, all-time and from the last 2 years.
- **The evaluation script** uses the queries users actually typed (from `deck_logs`) or `--query`.

The one remaining word list is a generic English stopword list. It is used only to highlight matched words in "We're a match if…" and for the keyword fallback, never to build a search.

## Pipeline
```
looking-for text ─── OpenAlex semantic search ───┐                ┌─ features ─┐
picked topics (≤3) ─ OpenAlex topic filter ──────┼─ candidates ──┤            ├─ score ─ MMR ─ deck + "why"
last 3 matches ───── OpenAlex related works ─────┘                └ embeddings ┘
```
1. **Candidates.** All candidates are real OpenAlex records.
   - With "looking for" text, semantic search returns 50 results with abstracts.
   - When just browsing, each picked topic gives its 15 most-cited works plus 10 most-cited from the last 2 years. The topic's OpenAlex name, description and keywords are what that interest "means" when ranking.
   - Up to 12 OpenAlex `related_works` are added for each of the 3 most recent matches. If that lookup fails, the deck ships without them.
   - Retracted works are dropped. Duplicates are merged, as are papers the user already matched, passed or saw.
2. **Embeddings.** These come from `nomic-embed-text` running in local Ollama (open model, free, 768-d), stored in `paper_embeddings` (pgvector, HNSW cosine index). Vectors are keyed by model and text hash, so each paper is embedded once.
3. **Features** (`backend/src/papercrush/recommend/ranker.py`):

| feature | meaning | weight |
|---|---|---|
| intent | cosine(query, paper), min-max scaled per query (each interest judged against its own query) | 0.40 |
| seed | max similarity to a matched paper | 0.20 |
| source | OpenAlex's own rank for the query | 0.15 |
| impact | log citations per year, saturating at 500/yr | 0.10 |
| abstract | has an abstract, so it can get a grounded profile | 0.08 |
| recency | half-life 8 years | 0.07 |
| passed | max similarity to a passed paper | −0.10 |

   A pass is treated as a skip, not a dislike. Its weight is smaller than the match weight, so it only breaks near-ties.
4. **Diversity.** Greedy MMR with λ = 0.7 keeps near-duplicate papers from being served back to back.
5. **Why.** Every card carries `why.kind` and `why.text`. `why.kind` is one of `looking_for`, `similar_to_match`, `interest`, `impact`, `recent` or `search_rank`. Each card also carries the raw feature values. A strong tie to a match always wins the explanation, because it is the most useful one to show.

Cost per deck under OpenAlex's metered API: one semantic search ($0.001), or 2 cheap filter calls per topic ($0.0001 each, the topic record itself is free), plus one or two calls for related works. Profiles are queued only for served cards. Every OpenAlex response is cached in `openalex_cache` for 24 h. OpenAlex meters anonymous use per IP, so caching matters. When the daily budget is gone, the API returns `503 upstream_rate_limited` with a plain message rather than retrying for hours.

## Fallbacks
| failure | behaviour |
|---|---|
| Ollama down or model missing | Lexical ranking (term coverage plus title/topic overlap), `embedding_mode: "lexical"`, and the app shows a one-line notice |
| related-works lookup fails | Deck is built from search candidates only |
| OpenAlex search down | `503 upstream_unavailable` |
| OpenAlex daily budget exhausted | `503 upstream_rate_limited` |

## Evaluating
`backend/scripts/evaluate_recommender.py` compares OpenAlex's semantic-search order with rerank-v1 at K = 10. It runs on the most recent distinct queries users typed, or on `--query "..."`. It measures:
- abstract coverage
- mean intent similarity
- redundancy (mean pairwise cosine)
- citation-link nDCG after "matching" the top result
- latency

It needs the stack and Ollama running. The weights are hand-set starting values. Re-fit them from logged decks plus app swipes once real usage exists, and keep the old version for A/B comparison.

## Setup
```bash
ollama pull nomic-embed-text      # once; Ollama must be running on the host
docker compose up --build         # the db image is now pgvector/pgvector:pg16
```
Set `PAPERCRUSH_EMBEDDING_PROVIDER=none` to run without embeddings.
