# PaperCrush

**Find your next research match.**

Android-first research paper discovery app. Swipe through source-grounded paper profiles, save matches, and eventually chat with papers.

## Current phase
M0 Android app (Expo) with swipeable paper personality cards, plus the ingestion backend.
The app ships an **offline snapshot of real OpenAlex papers** (no mock papers) and can switch to the live backend with one env var.
Personality profiles: `docs/PERSONALITY_PROFILES.md`. Recommendations (M3): `docs/RECOMMENDATIONS.md`.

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

## Mobile app (Android, Expo)
Code in `mobile/`. Needs Node 20+.

```bash
cd mobile
npm install
npx expo start            # scan the QR code with Expo Go on your Android phone
```

- Offline by default: decks come from `mobile/src/data/deck-*.json` (real OpenAlex records, labelled as an offline snapshot).
- Live data: start the backend (below), then `EXPO_PUBLIC_API_URL=http://<your-computer-LAN-IP>:8000 npx expo start`.
  Use `http://10.0.2.2:8000` from an Android emulator. The app never holds API keys.
- Checks: `npm test`, `npx tsc --noEmit`, `npx expo lint`, `npx expo export --platform android` (bundle check).
- Refresh the offline decks (needs network, no API key):
  `cd backend && .venv/bin/python scripts/export_sample_deck.py --query "graph neural networks" --mode relevance --limit 15 --require-abstract --out ../mobile/src/data/deck-graphs.json`

Manual test on a phone: onboarding → search for and pick topics (with the live backend these come from OpenAlex's topic taxonomy; offline, from the sample papers) → type what you're looking for in your own words (or tap a keyword idea / Just browsing) → swipe right (match) / left (pass) or use the buttons → Undo → with the live backend, each card shows why it was served (🔭 looking for, 💞 similar to a match…); match a few, finish the deck and tap "Shuffle a new deck" to see related papers → tap a card for the full profile (flags, family tree, links) → tap the 🔭 pill on Discover to change what you're looking for → Matches tab → You tab → Forget / Clear all data.

## Backend (paper ingestion + grounded profiles)
Design: `docs/BACKEND_ARCHITECTURE.md`. Diagrams (a simple input → output overview, then system context, deployment, components, sequences, job state machine, grounding pipeline, ER model): `docs/SYSTEM_DESIGN.md`. Code lives in `backend/`. Requires Docker. For running tests locally you also need Python 3.12+.

Run the whole stack (Postgres, migrations, API and worker):
```bash
docker compose up --build
# open http://localhost:8000/docs
curl "http://localhost:8000/v1/papers/search?q=sparse%20attention&limit=5"
curl "http://localhost:8000/v1/papers/<id>/profile"   # poll until ready / insufficient_source
curl -X POST localhost:8000/v1/recommendations/deck -H 'Content-Type: application/json' \
  -d '{"looking_for":"efficient attention long documents","matched_ids":[],"limit":10}'
```
Smart ranking uses a free local embedding model: install [Ollama](https://ollama.com), run `ollama pull nomic-embed-text`, and keep it running. Without it, decks are still served, ranked by keywords.
OpenAlex gives anonymous users a small daily budget shared per network. Responses are cached for 24 h. If you hit the limit, the API says so (`upstream_rate_limited`). A free OpenAlex API key in `PAPERCRUSH_OPENALEX_API_KEY` raises the limit.
By default, profiles come from the offline `extractive` generator, which costs nothing. To use Claude instead, which is paid, set `PAPERCRUSH_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` before running `docker compose up`.

Local development and checks:
```bash
docker compose up -d db                       # Postgres on localhost:5433 (+ papercrush_test DB)
cd backend
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check src tests scripts migrations && .venv/bin/ruff format --check src tests scripts migrations
.venv/bin/mypy
.venv/bin/pytest                              # DB tests skip if Postgres isn't reachable
.venv/bin/alembic upgrade head                # migrate the dev DB (uses PAPERCRUSH_DATABASE_URL)
.venv/bin/uvicorn papercrush.api:app_factory --factory --reload
.venv/bin/python -m papercrush.worker         # or --once
.venv/bin/python scripts/evaluate_recommender.py   # baseline vs rerank-v2 (needs stack + Ollama + OpenAlex)
.venv/bin/python scripts/evaluate_retrieval.py --query "..."   # candidate pool, per source; --export-labels/--labels for recall
```
Configuration uses `PAPERCRUSH_*` environment variables (see `backend/.env.example`). The compose Postgres password is a local-only development credential.

## Working policy
Keep each feature on a branch, run tests/checks, review the diff, then merge.

See `docs/ROADMAP.md` for further milestones.
