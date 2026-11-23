/**
 * Offline "We're a match if..." for bundled data. Mirrors the backend's
 * match-keyword-v1: only points at words that really occur in the paper.
 */
import type { MatchExplanation, Paper } from '@/models/paper';

export const LOCAL_MATCH_METHOD = 'match-keyword-local-v1';
const STOPWORDS = new Set(
  ('a an and are as at be by for from how in into is it of on or that the this to using via vs ' +
    'what when where which with without about over under between based new paper papers study ' +
    'research approach approaches method methods model models').split(' '),
);

export function queryTerms(query: string): string[] {
  const terms = (query.toLowerCase().match(/[a-z0-9][a-z0-9-]+/g) ?? []).filter(
    (t) => t.length > 2 && !STOPWORDS.has(t),
  );
  return [...new Set(terms)];
}

function hit(term: string, text: string): boolean {
  const stem = term.endsWith('s') && term.length > 4 ? term.slice(0, -1) : term;
  return new RegExp(`\\b${stem.replace(/[-]/g, '\\-')}`).test(text);
}

export function splitSentences(text: string): string[] {
  return text
    .split(/(?<=[.!?])\s+(?=[A-Z0-9])/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function truncateWords(text: string, max: number): string {
  const words = text.split(/\s+/);
  return words.length <= max ? text : `${words.slice(0, max).join(' ')}…`;
}

export function explainLocalMatch(query: string, paper: Paper): MatchExplanation {
  const terms = queryTerms(query);
  const title = paper.title.toLowerCase();
  const topicHits = paper.topics.filter((t) => terms.some((q) => hit(q, t.toLowerCase())));
  let best: { s: string; hits: string[] } | null = null;
  for (const s of splitSentences(paper.abstract ?? '')) {
    const hits = terms.filter((q) => hit(q, s.toLowerCase()));
    if (hits.length > (best?.hits.length ?? 0)) best = { s, hits };
  }
  const titleTerms = terms.filter((q) => hit(q, title));
  const matched = [
    ...new Set([
      ...titleTerms,
      ...(best?.hits ?? []),
      ...terms.filter((q) => paper.topics.some((t) => hit(q, t.toLowerCase()))),
    ]),
  ];
  const parts: string[] = [];
  const evidence: MatchExplanation['evidence'] = [];
  if (topicHits.length) {
    parts.push(`I'm literally into ${topicHits.slice(0, 2).join(', ')}`);
    evidence.push({ source: 'metadata', quote: `topics: ${topicHits.slice(0, 2).join(', ')}` });
  } else if (titleTerms.length) {
    parts.push(`my title already says “${titleTerms.slice(0, 3).join(', ')}”`);
    evidence.push({ source: 'metadata', quote: `title: ${paper.title}` });
  }
  if (best) {
    parts.push(`my abstract says: “${truncateWords(best.s, 22)}”`);
    evidence.push({ source: 'abstract', quote: best.s });
  }
  const coverage = terms.length ? matched.length / terms.length : 0;
  return {
    text: parts.length
      ? `You're after ${(matched.length ? matched : terms).slice(0, 4).join(', ')} — ${parts.join('; ')}.`
      : "I showed up for your search, but I don't use your exact words. Peek at my abstract to judge the chemistry yourself.",
    matched_terms: matched,
    evidence: evidence.slice(0, 2),
    method: LOCAL_MATCH_METHOD,
    strength: coverage >= 0.66 ? 'strong' : matched.length ? 'partial' : 'weak',
  };
}
