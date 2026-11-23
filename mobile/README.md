# PaperCrush mobile (Expo, Android-first)

Run steps live in the root `README.md`. Layout:

| Path | What |
| --- | --- |
| `src/app/` | Expo Router screens: `welcome`, `interests` (topic search), `looking-for`, `(tabs)/discover · search · matches · profile`, `paper/[id]` |
| `src/components/` | `SwipeCard` (gesture + animation), `CardBody`, `ProfileSections`, `ClaimBlock`, `PaperGraphic`, UI primitives |
| `src/models/paper.ts` | Types mirroring the backend API and personality schema v2 |
| `src/data/` | `PaperRepository` interface, bundled real-paper repository, live API repository |
| `src/state/` | Pure deck reducer, library (matches + interaction log), `AppStore` context |
| `src/storage/` | AsyncStorage persistence (device-only; clearable from the You tab) |
| `src/theme/` | Tokens (coral `#FF5A7A`, indigo `#5B5BD6`), light/dark |

Match and pass are stored distinctly; a pass is a skip. Every interaction records the
`algorithmVersion` that served the card.
