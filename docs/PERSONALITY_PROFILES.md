# Paper personality profiles (schema v2)

Tinder-style profiles for research papers. They are playful in tone and strict about facts.

## Pipeline

```
OpenAlex search → normalize → dedupe → upsert papers ──► search response (never waits)
                                         │
                                         └─ enqueue paper_profiles(pending) if no row for
                                            (paper_id, generator_version, input_hash)
worker: claim (SKIP LOCKED) → abstract present? ── no ──► metadata-only profile (no LLM call)
                                │ yes
                                ▼
          strip instruction-like sentences → LLM structured output (fact + persona_text)
          → Pydantic validation → evidence grounding → family tree (OpenAlex citations)
          → PaperPersonality JSONB (versioned) in paper_profiles.content
```

* **Reusable personality** (`PaperPersonality`): cached once per paper, generator and input hash, then shared by all users.
* **"We're a match if…"** (`MatchExplanation`, `backend/src/papercrush/matching.py`): computed per query at search time. It is deterministic and quotes the abstract verbatim. It is never stored with the personality.

## Schema
Defined in `backend/src/papercrush/profiles/schema.py` and mirrored in `mobile/src/models/paper.ts`.

| Field | Rule |
| --- | --- |
| `paper_id`, `generator_version`, `prompt_version`, `provider`, `model`, `generated_at`, `schema_version` | Provenance and versioning |
| `source_coverage` | `full_text` · `abstract_only` · `metadata_only` |
| `verification_status` | `verified` (all claims passed) · `partially_verified` (some dropped) · `metadata_only` |
| `about_me` | First person, ≤ 40 words; falls back to the first abstract sentence if unsupported |
| `biggest_flex` | Must quote the abstract; every number must appear in the quote; may be null |
| `interests` | ≤ 5 standardized OpenAlex topics/keywords (not LLM-generated) |
| `looking_for` | ≤ 3; without verbatim evidence it is downgraded to `basis: hypothesis` and shown as "Hypothesis" |
| `green_flags` | ≤ 3; `kind: architectural \| experimental`; experimental flags need a reported-result cue |
| `red_flags` | ≤ 3; `origin: author_reported \| ai_inferred`; author-reported flags need a limitation cue; never invented (an empty list is fine) |
| `family_tree` | Verified bibliographic links from OpenAlex: top-cited references (`foundations`) and top-cited citing works (`follow_ups`). Never produced by the LLM |

Each claim carries `text` (the creative rewrite), `fact` (the neutral extraction), `basis` and `evidence[]` (verbatim quotes).
**Extraction and rewriting are separate fields.** Grounding checks the rewrite too, so an inflated number in the persona text drops the claim.

## Prompt
`backend/src/papercrush/profiles/prompt.py` (`PROMPT_VERSION = personality-prompt-v2`). The prompt:
* asks for a `fact` and then a `persona_text` for every claim;
* says to use only the abstract, to copy quotes exactly, and to add no new numbers;
* treats the paper text as untrusted data.

The output schema is `LLMPersonalityOutput`, enforced through the Anthropic structured-output JSON schema and then validated locally.

Providers:
* `extractive` (default, free, offline): uses verbatim abstract sentences. It never guesses `looking_for`.
* `anthropic` (opt-in, `PAPERCRUSH_LLM_PROVIDER=anthropic`, needs `ANTHROPIC_API_KEY` on the server only).

## Example (real paper)
`docs/examples/attention-is-all-you-need.personality.json` is the stored profile for *Attention Is All You Need* (OpenAlex W2626778328):
* Metadata, interests and the family tree are real OpenAlex data.
* The claim text comes from a hand-written structured output in the exact LLM format (`backend/tests/fixtures/attention_llm_output.json`).
* That output passed grounding against the real abstract; `backend/tests/unit/test_real_paper_example.py` checks this.

No live LLM example is included because none was generated without an API key.

## Database
No new table is needed: profiles live in `paper_profiles.content` (JSONB). Rows are versioned by:
* `generator_version` and `input_hash` (unique together with `paper_id`);
* `provider`, `model` and `source_basis`.

`grounding_report` (JSONB) records dropped, downgraded and removed items. Migration `0002_paper_references` adds `papers.referenced_work_ids` (JSONB) so the family tree uses verified references.

## Tests
Backend (`backend/tests`) covers:
* schema validation (`test_schema.py`);
* grounding, including invented metrics, the word limit, flag provenance and hypotheses (`test_grounding.py`);
* generator behaviour with a missing abstract, a too-short abstract, prompt injection and LLM errors (`test_generator.py`);
* the real-paper example;
* mocked OpenAlex for the family tree (`test_family_tree.py`);
* a mocked Anthropic transport;
* worker and search integration against Postgres.

Mobile (`mobile/src/**/__tests__`) covers:
* the deck reducer and the library (match vs pass, undo, clearing data);
* bundled-data integrity: every abstract quote must appear verbatim in the real abstract;
* both repositories, with a mocked `fetch`;
* rendering of the card and the full profile.

## PRD notes / inconsistencies
* The PRD says M0 uses a "20-card mock deck". At the user's request, M0 instead ships an **offline snapshot of real papers** (75 papers across 5 interests), labelled as such. `is_mock` is `false`.
* The PRD card lists a "main contribution" field. Schema v2 replaces it with **About Me** and **Biggest Flex**, as the personality spec requires.
* The PRD defines Red Flags as "documented limitations". The spec also allows clearly labelled **AI-inferred** concerns. Both are supported and labelled; the extractive generator only emits author-reported ones.
* The PRD places LLM cards at M2. The schema, prompt and validation are done now; the default generator is extractive, so nothing paid is enabled silently.
