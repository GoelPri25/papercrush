# Architecture decision record — preliminary

## Initial
Mobile (Expo, React Native, TypeScript) -> local mock repository -> on-device storage. No external API required in M0.

## Planned (backend ingestion slice implemented: see BACKEND_ARCHITECTURE.md)
Mobile -> FastAPI -> PostgreSQL/Supabase; FastAPI -> OpenAlex for candidate retrieval; asynchronous AI card generation and cached storage; optional pgvector search.

## Principles
- Keep API stable as mock data becomes real data.
- Separate UI, service, repository and state layers.
- Represent papers using stable IDs; canonical DOI/OpenAlex fallback.
- Save metadata provenance and model/prompt version for AI cards.
- Don't use full-paper critique when only abstract is available.
- Avoid running LLM calls on every swipe; cache shared summaries.
- Store interaction events and current saved state consistently.

## Data flow, M1
query/profile -> retrieve paper candidates -> normalize/deduplicate -> rank -> choose up to 20 unique papers -> serve deck -> capture interactions -> refresh recommendation state.
