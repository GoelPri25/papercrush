Read `CLAUDE.md`, `docs/PRD.md`, `docs/ARCHITECTURE.md`, and the approved M0 design plan. Implement **only M0** for PaperCrush.

Tasks:
- If needed, initialize `mobile/` with the current stable Expo TypeScript starter following official docs.
- Build a polished Android-first UI with navigation: Welcome/Interests, Search, Discover, Paper Detail, My Matches, Preferences.
- Provide 20 clearly labeled mock papers and deterministic deck state.
- Implement animated drag-to-swipe and equivalent visible Match/Pass buttons.
- Implement Undo, details modal/screen, source links, deck summary and restart.
- Persist user interests and saved matches locally; prevent duplicate saved IDs.
- Use typed data models and clean component boundaries.
- Include accessibility labels, empty/error states, and resilient navigation.
- Add appropriate typechecking, lint and tests available in the Expo setup.

Workflow:
1. Inspect repository. Announce the planned file changes.
2. Implement screen by screen. Keep changes small and readable.
3. Run checks and fix failures.
4. Report exact commands, outcomes, files edited and how to test on Android.
5. Do not add paid services, backend, API keys, or push code without permission.

Acceptance: user can launch on Android, choose interests, enter a query, view 20 mock cards, swipe/button match/pass, undo, inspect details, see saved papers after app restart.
