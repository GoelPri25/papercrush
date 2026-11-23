# PaperCrush

**Find your next research match.**

Android-first research paper discovery app. Swipe through source-grounded paper profiles, save matches, and eventually chat with papers.

## Current phase
Phase 1: Expo mobile UI with 20 mock paper cards and local persistence. No backend or LLM API required yet.

## Architecture (planned)
- Mobile: React Native, Expo Router, TypeScript, Reanimated, Gesture Handler
- API: FastAPI + Pydantic
- Storage: PostgreSQL/Supabase; local storage for initial prototype
- Retrieval: OpenAlex
- AI: cached structured paper profiles, semantic ranking, later RAG

## Start
1. Read `docs/PRD.md`, `docs/ROADMAP.md`, and `CLAUDE.md`.
2. Use `prompts/01-design.md` in Claude Code for the initial UI plan.
3. Use `prompts/02-mobile-mvp.md` for implementation.
4. When bootstrapping the mobile app, run `npx create-expo-app@latest mobile` from the repository root, **only if `mobile/` is empty**. If the existing empty placeholder directory prevents creation, remove it first.
5. Run mobile app following current Expo documentation.

## Backend (paper ingestion + grounded profiles)
Design: `docs/BACKEND_ARCHITECTURE.md`. Diagrams (a simple input → output overview, then system context, deployment, components, sequences, job state machine, grounding pipeline, ER model): `docs/SYSTEM_DESIGN.md`. Code lives in `backend/`. Requires Docker. For running tests locally you also need Python 3.12+.

Run the whole stack (Postgres, migrations, API and worker):
```bash
docker compose up --build
# open http://localhost:8000/docs
curl "http://localhost:8000/v1/papers/search?q=sparse%20attention&limit=5"
curl "http://localhost:8000/v1/papers/<id>/profile"   # poll until ready / insufficient_source
```
By default, profiles come from the offline `extractive` generator, which costs nothing. To use Claude instead, which is paid, set `PAPERCRUSH_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` before running `docker compose up`.

Local development and checks:
```bash
docker compose up -d db                       # Postgres on localhost:5433 (+ papercrush_test DB)
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check src tests migrations && .venv/bin/ruff format --check src tests migrations
.venv/bin/mypy
.venv/bin/pytest                              # DB tests skip if Postgres isn't reachable
.venv/bin/alembic upgrade head                # migrate the dev DB (uses PAPERCRUSH_DATABASE_URL)
.venv/bin/uvicorn papercrush.api:app_factory --factory --reload
.venv/bin/python -m papercrush.worker         # or --once
```
Configuration uses `PAPERCRUSH_*` environment variables (see `backend/.env.example`). The compose Postgres password is a local-only development credential.

## Working policy
Keep each feature on a branch, run tests/checks, review the diff, then merge.

See `docs/ROADMAP.md` for further milestones.
