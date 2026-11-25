# Recommendation engine (M3)

`POST /v1/recommendations/deck` builds one swipe deck. Version: `rerank-v2+semantic`, or `rerank-v2+lexical` when the embedding model is unavailable.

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
   - With "looking for" text, semantic search returns 50 results with abstracts, and OpenAlex keyword search on the same unmodified words adds 25 more. Keyword search matters for new or niche terms: for "weight space programming", semantic search returned only 7 works (mostly about weight loss) while keyword search found the 2026 papers that coined the term.
   - When just browsing, each picked topic gives its 15 most-cited works plus 10 most-cited from the last 2 years. The topic's OpenAlex name, description and keywords are what that interest "means" when ranking.
   - Up to 12 OpenAlex `related_works` are added for each of the 3 most recent matches. If that lookup fails, the deck ships without them. Neighbours are judged against what the user is looking for *now*: with typed text, a card that is only a neighbour must be at least as close to the text as the median direct hit, so matches from an earlier topic can't flood a deck about something new (a shorter deck is preferred to padding). While browsing, a neighbour is scaled within the interest it is closest to.
   - Retracted works are dropped. Duplicates are merged, as are papers the user already matched, passed or saw.
   - Independent OpenAlex calls run concurrently (`RecommendationService.retrieve`); the client's rate limiter still spaces them, and results are merged in a fixed order so the pool is deterministic. Topic records are only fetched when browsing, the only time they are used.
   - Each deck log records `retrieval_ms`, per-call `call_ms` and `pool_by_source`.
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

## Search LLM: agent with tool calls + relevance judge (optional)
Embeddings measure "these texts sound alike". They miss constraints ("after 2024", "surveys"), intent ("papers that *use* X") and exclusions ("not social networks"). With `PAPERCRUSH_SEARCH_LLM_BASE_URL` set (any OpenAI-compatible endpoint: Groq, the Hugging Face router, or local Ollama), two LLM steps run on typed text:

1. **Search agent** (`recommend/search_agent.py`, `search-agent-v1`). The model gets three tools (`semantic_search`, `keyword_search`, `finish`) with Pydantic-validated arguments. It rewrites the request into the field's terminology, issues up to 3 searches in parallel (at most one semantic, because OpenAlex allows one semantic search per second; extra semantic calls run as keyword searches and are counted in the log), and records year limits the user stated. It runs alongside the normal searches. Every candidate is a real OpenAlex record (the model never names papers), and agent results are still scored against the user's *original* words. Invalid or unknown tool calls are rejected and answered, not executed. Tool results go back as untrusted data. A year limit is applied to the whole pool unless it would leave fewer than 5 papers.
2. **Relevance judge** (`recommend/llm_rerank.py`, `llm-judge-v1`). The model grades the top 30 (by `rerank-v2`) from title plus the first 40 abstract words, 0–3, as JSON. Papers are referred to as P1…Pn so it can't invent IDs. The deck is sorted by grade, keeping `rerank-v2` order within a grade, and grade-0 papers are dropped, never to an empty deck. Grades appear in `why.features.llm_relevance`, and grades plus one-line reasons are logged per served card.

Both steps are bounded (one planning turn, ≤ 4 searches, timeouts) and fail open. If the model is down, over quota (429/413) or replies with bad JSON, the deck ships with `rerank-v2` alone, and the algorithm string only gains `+search-agent-v1` / `+llm-judge-v1` when the step actually worked. Every deck log records models, tool calls, tokens, latency and errors.

Defaults are chosen for Groq's free tier, which counts tokens per model per minute (8K at the time of writing): the planner is `qwen/qwen3.8-27b` (it makes several parallel tool calls in one turn; gpt-oss models tended to make one) and the judge is `openai/gpt-oss-120b`, so they don't share a quota. A deck costs about 1K planner tokens and 3–4K judge tokens, plus about $0.005 of OpenAlex budget (OpenAlex charges $0.001 per semantic *or* keyword search and $0.0001 per filter call, per its `/rate-limit` endpoint): a typed deck makes 2 searches of its own plus up to 3 agent searches. That is roughly 20 new typed decks a day on the anonymous $0.10/day allowance, or about 190 with a free OpenAlex key ($1/day). Cached repeats are free. Measured on 2026-11-24 (cold cache, through the API): about 7–12 s per new typed query, of which the planner takes 0.7–2 s and the judge about 2.5 s. Examples: "graph neural networks for recommendation but not social networks" dropped the social-recommendation papers; "recent surveys on RL for LLM reasoning, after 2024" kept 2025+ surveys only.

Not measured yet: whether this improves relevance on labelled queries. The retrieval label sheet (`scripts/evaluate_retrieval.py --export-labels`) is the next step, then comparing rerank-v2 alone vs judge vs agent+judge on nDCG@10.

## Fallbacks
| failure | behaviour |
|---|---|
| Ollama down or model missing | Lexical ranking (term coverage plus title/topic overlap), `embedding_mode: "lexical"`, and the app shows a one-line notice |
| related-works lookup fails | Deck is built from search candidates only |
| OpenAlex search down | `503 upstream_unavailable` |
| OpenAlex daily budget exhausted | `503 upstream_rate_limited` |
| Search LLM down, over quota or bad JSON | Deck ships with `rerank-v2` only; error logged in `deck_logs.context` |

## Evaluating
`backend/scripts/evaluate_recommender.py` compares OpenAlex's semantic-search order with rerank-v2 at K = 10. It runs on the most recent distinct queries users typed, or on `--query "..."`. It measures:
- abstract coverage
- mean intent similarity
- redundancy (mean pairwise cosine)
- citation-link nDCG after "matching" the top result
- latency

It needs the stack and Ollama running.

`backend/scripts/evaluate_retrieval.py` measures candidate generation on its own, since the ranker can only order what retrieval finds. Per query it reports:
- pool size, and each source's count and *unique* contribution
- Jaccard overlap between sources
- abstract coverage and mean query-paper cosine, overall and per source
- wall time, plus what the calls would take run one after another
- recall overall and per source, against human labels: `--export-labels labels.csv` writes the pool with a blank `relevant` column; fill it in with 1/0 and pass `--labels labels.csv`. Labels are pooled judgements, so recall is relative to what was judged.

Measured on 2026-11-24 with a cold cache (`--no-cache`), live OpenAlex:
| case | pool | wall | sequential | abstract | mean cosine |
|---|---|---|---|---|---|
| browse 2 topics + 1 match | 60 | 1.97 s | 9.41 s | 0.95 | 0.77 |
| "graph neural networks for recommendation" + 1 match | 57 | 2.72 s | 3.68 s | 0.95 | 0.84 |

Neighbours (related works) add 8–10 candidates nobody else found, but only 70% of them have abstracts; the other sources filter for abstracts at OpenAlex. No recall numbers yet: none of the label sheets are filled in.

The weights are hand-set starting values. Re-fit them from logged decks plus app swipes once real usage exists, and keep the old version for A/B comparison.

## Setup
```bash
ollama pull nomic-embed-text      # once; Ollama must be running on the host
docker compose up --build         # the db image is now pgvector/pgvector:pg16
```
Set `PAPERCRUSH_EMBEDDING_PROVIDER=none` to run without embeddings.

## Card fact sheets (facts-v1)

Swipe cards show short labelled facts (TL;DR, task, method, data, beats, also, code,
strength chips) instead of abstract sentences. The worker writes them after the instant
profile, on a separate thread paced for the free tier (`PAPERCRUSH_PROFILE_FACTS_*`,
default `openai/gpt-oss-20b` on the search LLM endpoint, ~9 papers/min, newest deck first).

Each fact must come with a verbatim abstract quote; it is dropped if the quote is not in
the abstract, a dataset/baseline name is not in the abstract, a number is not in its quote,
or the value is too long. Drops are logged in `grounding_report.facts`. Quota errors retry
(up to 3 attempts); with no LLM configured, cards fall back to the grounded profile.
The big number on the card still comes from the deterministic extractor, never the LLM.

## Missing abstracts (rescue-v1)

About 5% of OpenAlex records have no abstract (measured 2026-11-25: 123 of 2,635 stored
papers), so their cards were metadata only. Before writing such a profile, the worker
tries two free sources (`ingestion/fulltext.py`), once per paper:

1. **Semantic Scholar** Graph API by DOI (no account; `PAPERCRUSH_SEMANTIC_SCHOLAR_API_KEY`
   is optional and only raises the shared rate limit). Its abstract is used if it has one.
2. **The open-access PDF**: the OpenAlex link, Semantic Scholar's PDF link, or arXiv.
   Downloaded with a 10 s timeout and 15 MB cap, rejected unless it starts with `%PDF`,
   and only the first 3 pages are read (PyMuPDF). The text under the "Abstract" heading
   is taken verbatim, by code, not by an LLM.

The result is stored in `abstract_rescues` (status, source, URL, page, notes), never in
`papers.abstract`, so OpenAlex fields stay as OpenAlex sent them. The profile and fact
sheet are then written from it as usual, with the same quote checks, and the card says
where the abstract came from ("ABSTRACT READ FROM THE PDF"). A busy Semantic Scholar is
retried up to 3 times; "not found" is not asked again. On start, the worker re-queues
metadata-only profiles that were never looked up.

Measured on the 123 papers: 20 abstracts from Semantic Scholar, 5 from PDFs, 100 not
found (no free copy, publisher blocked the download, or the link was a web page). About
2.5 s per paper; all 123, fact sheets included, done in about 5 minutes.
