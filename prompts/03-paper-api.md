Read requirements and current mobile code. Implement M1 only after M0 is tested.

Create FastAPI endpoints for sessions/decks, papers/details, swipes/undo and matches. Integrate OpenAlex for real scholarly metadata with robust timeouts, retries, sensible rate limiting, canonical IDs, deduplication, and source URLs. Add PostgreSQL models/migrations and privacy-safe per-user access. Implement typed API client in mobile and a feature switch to fall back to mock data. Do not add LLM generation yet.

Before implementation: propose endpoint schemas and database migrations for approval. After implementation: run API integration tests, handle missing abstracts, incomplete author/year metadata, fewer than 20 results, network failure and duplicate items. Never claim a paper is real unless retrieved from a trusted source.
