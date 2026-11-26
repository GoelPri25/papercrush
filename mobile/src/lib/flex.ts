import { paperNumbers, pickHeadline, type Stat, stickerLine, tidyClaim } from '@/lib/stats';
import { abstractOf, type Paper } from '@/models/paper';

/** What the card's "My biggest flex" sticker shows: a number (if any) and one short line. */
export interface CardFlex {
  stat: Stat | null;
  text: string | null;
}

/**
 * Best source first:
 * 1. the fact sheet's headline result (AI-picked, number and metric verified in a quote);
 * 2. a number found by rules in the profile or abstract;
 * 3. the fact sheet's verified "also" result;
 * 4. the profile's result sentence (picked by keywords).
 */
export function cardFlex(paper: Paper): CardFlex {
  const p = paper.profile.personality;
  const facts = p?.facts_status === 'ready' ? p.facts : null;
  const h = facts?.headline;
  if (h) {
    return {
      stat: { value: h.number, metric: h.metric, better: h.better ?? null, change: h.was ? `from ${h.was}` : null },
      text: h.context ? `${h.metric} ${h.context}` : h.metric,
    };
  }
  const flex = p?.biggest_flex ?? null;
  const experiments = (p?.green_flags ?? []).filter((g) => g.kind === 'experimental').map((g) => g.text);
  const headline = pickHeadline(paperNumbers([flex?.text, ...experiments, abstractOf(paper)?.text], 5));
  if (headline) return { stat: headline, text: stickerLine(headline, facts?.data[0]?.value) };
  if (facts?.also) return { stat: null, text: facts.also.value };
  return { stat: null, text: flex ? tidyClaim(flex.text) : null };
}
