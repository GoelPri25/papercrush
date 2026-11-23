/**
 * Turns what the user says they're looking for into a search query.
 * "I want papers about efficient attention for long documents"
 *   -> "efficient attention long documents"
 */
export const MAX_INTENT_CHARS = 200;

const FILLER = new Set(
  ('i im i\'m me my we our you want wanna looking look need find finding show give get some something ' +
    'anything any interested interest into like love would could should please help learn learning about ' +
    'paper papers work works article articles study studies research recent latest good best cool new on ' +
    'for of the a an and or to in with that this which what how is are be can do does using use').split(' '),
);
// "learning" is filler in "help me with learning about X" but meaningful in "deep learning"/"reinforcement learning".
const KEEP_BEFORE_LEARNING = new Set(['deep', 'machine', 'reinforcement', 'representation', 'contrastive', 'transfer', 'federated', 'meta', 'self-supervised', 'few-shot', 'active', 'online', 'multi-task', 'graph']);

export function intentQuery(text: string): string {
  const words = text
    .slice(0, MAX_INTENT_CHARS)
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s'-]/gu, ' ')
    .split(/\s+/)
    .filter(Boolean);
  const kept = words.filter((w, i) => {
    if (w === 'learning' && KEEP_BEFORE_LEARNING.has(words[i - 1] ?? '')) return true;
    return !FILLER.has(w);
  });
  return [...new Set(kept)].join(' ');
}

/** True when the text carries a usable topic (otherwise fall back to interests). */
export const hasIntent = (text: string | undefined): text is string => !!text && intentQuery(text).length >= 3;
