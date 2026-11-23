# Backend architecture: paper ingestion + grounded profiles

Status: implemented (M1 ingestion slice + M2 profile service foundation).
Diagrams: [`SYSTEM_DESIGN.md`](SYSTEM_DESIGN.md).
Out of scope here: personalised recommendations, embeddings, RAG/chat, Arena, Factory, sessions/swipes API.

## Components

```
 mobile ──HTTP──▶ FastAPI (papercrush.api)
                    │  GET /v1/papers/search
                    │    1. OpenAlex /works (timeouts, retries, rate limit)
                    │    2. normalize  → NormalizedPaper (missing data stays missing)
                    │    3. dedupe     → DOI / OpenAlex id / long title + near year
                    │    4. upsert     → papers (cross-search dedupe)
                    │    5. enqueue    → paper_profiles (pending, ON CONFLICT DO NOTHING)
                    │    6. log        → search_logs (algorithm_version, served ids)
                    │    7. respond    → papers + current profile status (no LLM wait)
                    ▼
                PostgreSQL ◀── worker (papercrush.worker)
                                 claim (FOR UPDATE SKIP LOCKED) → generate → ground → store
```

Two processes share one Postgres database. The job queue is the `paper_profiles`
table, so there's no Redis or Celery.

## Data model (migration `0001`)

| table | purpose |
|---|---|
| `papers` | Canonical metadata copied from OpenAlex: `openalex_id` (unique), `doi` (unique when present), title, authors, year, venue, abstract, topics, URLs, `retrieved_at`, `metadata_source`. Nothing in this table is generated. |
| `paper_profiles` | Cached AI card and job state. Unique key: `(paper_id, generator_version, input_hash)`. Columns: `status`, `content` (card JSON), `grounding_report`, `provider`, `model`, `prompt_version`, `attempts`, `next_attempt_at`, `locked_at`. |
| `search_logs` | The query, its parameters, `algorithm_version` and the ordered served paper ids, kept for offline evaluation. Not linked to any user. |

## Profile generation

* **Versioning.** `GENERATOR_VERSION` and `PROMPT_VERSION` live in `profiles/schema.py`.
  `input_hash` = sha256(generator version, prompt version, provider, model, title,
  abstract, year, venue, type, topics). Changing any of these produces a new row and a new
  generation, and the old row is left in place. Bump `GENERATOR_VERSION` whenever the
  prompt, schema, grounding rules or fallbacks change.
* **No duplicate generation.** Enqueue uses `INSERT … ON CONFLICT DO NOTHING` on the
  unique key, and workers claim jobs with `SKIP LOCKED`. When a job's inputs change after
  it was enqueued, the job is marked `superseded` and is not generated.
* **Providers.** The default is `extractive`: it is deterministic, runs offline, costs
  nothing and is grounded by construction. `anthropic` is opt-in through
  `PAPERCRUSH_LLM_PROVIDER=anthropic` plus `ANTHROPIC_API_KEY`. It uses Claude structured
  outputs (JSON schema built from `LLMProfileOutput`), `effort=low` and server-side refusal
  fallback. It also checks `stop_reason` and validates the output locally with Pydantic.
* **Grounding (`profiles/grounding.py`).** A claim from the model is kept only if:
  1. each evidence quote is a verbatim substring of the abstract (matching ignores case,
     whitespace and typographic quotes) and is at least 3 words long;
  2. every number in the claim text appears in its quotes, except the publication year,
     which comes from metadata;
  3. for red flags, the quote contains limitation language.

  Before the model sees the abstract, and before grounding runs, any sentences that look
  like prompt injections are removed. Claims that fail are dropped and recorded in
  `grounding_report` together with `supported_claim_rate`. If `about_me` fails, it falls
  back to the first sentence of the abstract.
* **Abstract-only and metadata-only.** Every card states its `source_basis`:
  * `abstract_only`: the card carries a disclaimer that it was not made from the full paper.
  * `metadata_only`: used when the abstract is missing or shorter than 30 words. No model
    is called, the status is `insufficient_source`, and the card cites only metadata fields.
* **Failure handling.** Retryable errors (429, 5xx, connection errors, output that fails
  the schema) back off exponentially, up to `worker_max_attempts`. Refusals and 4xx
  errors fail immediately. Jobs stuck in `running` past `worker_stale_after_s` go back to
  the queue. A paper whose profile failed is still served with its real metadata.

## API (v1)

| endpoint | notes |
|---|---|
| `GET /v1/papers/search?q=&mode=relevance\|latest&from_year=&to_year=&open_access_only=&limit=` | `limit` ≤ 50, default 20. Returns `search_id`, `algorithm_version`, `results[]`, each with `profile.status`. OpenAlex outage → 503 `upstream_unavailable`; upstream 4xx → 502. |
| `GET /v1/papers/{id}` | Paper and its latest profile for the current generator version. |
| `GET /v1/papers/{id}/profile` | Poll this until `status` is `ready`, `insufficient_source` or `failed`. |
| `GET /healthz`, `GET /readyz` | Liveness, and DB readiness. |

Every paper includes `provenance` (source, OpenAlex record URL, `retrieved_at`) and
`is_mock: false`.

## Logging

Logs are written to stdout as one JSON object per line: `ts`, `level`, `logger`, `event`,
`request_id`, plus fields specific to each event. Events include `http.request`,
`search.completed`, `openalex.request.*`, `profile.generated`, `profile.failed` and
`llm.response` (with token counts and the Anthropic request id). Query text is never
logged; a 12-character hash is logged instead. Neither abstracts nor keys are logged.
