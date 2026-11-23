# Planned data model

Initial mobile mock types:
- Paper: id, title, authors[], year, sourceUrl, abstract?, topics[], profileBio?, verifiedContribution?, caveat?
- ResearchProfile: interests[], technicalDepth?
- DiscoverySession: id, query, mode, createdAt, paperIds[]
- SwipeEvent: id, sessionId, paperId, action ('match'|'pass'), occurredAt, undoneAt?
- SavedPaper: paperId, savedAt

Future persistent tables: users, research_profiles, papers, discovery_sessions, recommendations, swipe_events. Recommendations record rank, model_version, and (for later online learning) selection probability.

Safety/privacy: guest data local; private by default; require explicit consent before any social discovery feature; no hidden sharing of paper preferences.
