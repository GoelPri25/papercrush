# Roadmap

## M0 — Android UI
- Bootstrap Expo + TypeScript
- Establish visual design tokens
- Onboarding interests; free-text research prompt
- Discover screen with Tinder-style animated paper cards
- Match / Pass / Undo / More Details
- 20 clearly labeled mock papers
- My Matches with local persistence
- Android manual QA and basic automated checks

## M1 — Real paper discovery
- FastAPI and API contract
- OpenAlex ingestion with rate limits, dedupe, retries
- Sessions and recommendations API
- Store canonical IDs, metadata, swipe events
- Auth with guest migration if needed

## M2 — AI profiles
- Structured outputs: bio, method, strength, evidence, caveat
- Source provenance and hallucination checks
- Cached LLM-generated profiles
- Evaluation fixture: supported claim rate, schema pass rate

## M3 — Recommendation engine
- Sentence embeddings + pgvector
- Relevance and novelty reranking
- Simple preference learning from swipes
- Baseline and offline NDCG@K / diversity / latency
- Optional contextual bandit only after suitable evaluation data

## M4 — Chat with matched papers
- PDF/full-text ingestion and chunk provenance
- Source-bounded RAG, citations, abstract-only label when needed
- Single and multi-paper conversations

## M5 — Arena / Factory (research prototype)
- Evidence-grounded moderated debates
- Human-controlled component editor
- Structured architecture and hypothesis provenance
- Compatibility checks and experiment proposals

## M6 — Production
- Docker backend, GitHub Actions, staging and smoke tests
- Model-evaluation gates, observability, rollback
- Android distribution and security review
