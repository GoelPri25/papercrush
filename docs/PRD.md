# PaperCrush — Product Requirements Document

Status: Draft v0.1 | Scope: Android mobile MVP

## Problem
Academic search produces long lists of papers with limited contextual relevance and little engaging interaction. Researchers want to discover papers quickly, understand their essential contributions, and save useful work.

## Product goal
An Android app that lets users define research interests, express a search intent, swipe through credible paper profiles, and save matches for later.

## Target user
Initially AI/ML students, engineers, and researchers. Broad academic disciplines and social collaboration are future possibilities, not v1 requirements.

## Success criteria (first release)
- A new user can complete optional onboarding and browse a 20-card mock deck.
- Right swipe saves paper; left swipe passes without saving.
- Saved matches survive app restart on the same device.
- Undo restores prior card and associated saved state.
- User can open a paper detail page and external canonical source link.
- Every feature has an accessible tap-button alternative to gesture actions.
- UI supports loading, empty, and error states.
- No invented research claims on cards.

## Main journey
1. Welcome -> Continue as guest (account optional).
2. Select research interests (optional, editable later).
3. Enter research query and choose discovery mode/filter options.
4. Receive up to 20 paper recommendations per deck; preload/display first few cards.
5. Swipe right for Match/Save, left for Pass; tap for details; Undo last swipe.
6. My Matches shows saved papers; remove or open original source.
7. At deck end, see explored/matched/passed counts and request next deck.

## Screens
### Welcome / Profile
Inputs: optional topics, technical depth. Outputs: locally stored preferences. No university, employer or public profile required.

### Find My Match
Inputs: free-text research query (required for topic search), discovery mode (relevance/latest/surprise), year window, optional full-text availability. Output: new deck/session.

### Discover
Displays one paper at a time: title, year, authors, topic badges, concise About Me, main contribution, publication link. Expand for evidence-grounded limitations and why matched (when available). Actions: Match, Pass, Undo, Details.

### My Matches
Saved paper list with open paper and remove actions. Persist across restart.

### Preferences
Change research interests; clear local guest data after confirmation.

## Interaction semantics
- `match`: explicitly liked/saved paper.
- `pass`: skipped, *not* definitively negative relevance.
- `undo`: retracts the most recent action and restores prior state.
- `read_source`: open canonical paper URL.
- Unlimited saved matches; 20 recommendations per deck is an initial UX default, not a daily limit.
- Avoid duplicate papers in subsequent decks if a backend is present.

## Card content and reliability
Required: stable identifier, title, authors, publication year, paper URL, topics, short non-misleading description.
Optional: Biggest Flex (substantiated contribution/result), Red Flags (documented limitations), personalization rationale. Never fabricate unavailable claims or pretend an abstract-only view is full-paper analysis.

## Out of scope for mobile MVP
Real multi-agent debates, code generation, Paper Factory, automated experiments, contextual bandit / RL, public profiles, researcher matching, workshops, payments, push notifications.

## Planned milestones
M0: project bootstrapping, working UI with mocked data.
M1: real paper search and persistence via FastAPI and OpenAlex.
M2: structured LLM card generation, grounded and cached.
M3: embeddings and personalized recommendations.
M4: citation-grounded paper chat (single then multi-paper).
M5: Arena and Factory research experiments (after evaluation).

## Open decisions
Brand name/logo, final colors, preferred sign-in provider, cloud hosting choice, whether source figures appear in cards. These do not block M0.
