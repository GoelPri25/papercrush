import { BUNDLED_DECKS } from '@/data';
import type { Paper } from '@/models/paper';

export const realPapers: Paper[] = Object.values(BUNDLED_DECKS).flatMap((d) => d.results);

/** A real paper from the bundled snapshot with LLM-style flags added for UI tests. */
export function paperWithFlags(): Paper {
  const base = realPapers.find((p) => p.profile.personality?.biggest_flex)!;
  const pers = base.profile.personality!;
  const quote = pers.about_me.evidence[0];
  return {
    ...base,
    profile: {
      ...base.profile,
      personality: {
        ...pers,
        looking_for: [{ text: 'Maybe legal document review?', basis: 'hypothesis', evidence: [] }],
        green_flags: [{ text: 'Clean design.', basis: 'verified_quote', evidence: [quote], kind: 'architectural' }],
        red_flags: [{ text: 'Might be hard to tune.', basis: 'verified_quote', evidence: [quote], origin: 'ai_inferred' }],
      },
    },
  };
}

/** A real bundled paper with test-only overrides (ids etc.). */
export function makePaper(overrides: Partial<Paper>): Paper {
  return { ...realPapers[0], ...overrides };
}
