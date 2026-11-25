/**
 * The user's stored data: saved matches and an interaction log.
 * Match and pass are modelled distinctly; a pass is a skip, not a negative label.
 */
import type { Paper } from '@/models/paper';

import type { Decision } from './deck';

export const LIBRARY_VERSION = 1;

export interface Interaction {
  paperId: string;
  /** OpenAlex work id (sent to the recommender as history; older entries may lack it). */
  openalexId?: string;
  title: string;
  decision: Decision;
  at: string;
  /** Which ranking produced the card (for future evaluation). */
  algorithmVersion: string;
  surface: 'deck' | 'search' | 'detail';
  /** The query that served this card (for future evaluation). */
  query?: string;
}

export interface SavedMatch {
  paper: Paper;
  savedAt: string;
}

export interface Library {
  version: number;
  matches: SavedMatch[];
  interactions: Interaction[];
}

export const emptyLibrary: Library = { version: LIBRARY_VERSION, matches: [], interactions: [] };
const MAX_INTERACTIONS = 1000; // enough to never re-serve the last 1,000 cards

export function recordDecision(
  lib: Library,
  paper: Paper,
  decision: Decision,
  meta: { at: string; algorithmVersion: string; surface: Interaction['surface']; query?: string },
): Library {
  const interactions = [
    ...lib.interactions,
    { paperId: paper.id, openalexId: paper.openalex_id, title: paper.title, decision, ...meta },
  ].slice(-MAX_INTERACTIONS);
  const already = lib.matches.some((m) => m.paper.id === paper.id);
  const matches =
    decision === 'match' && !already ? [{ paper, savedAt: meta.at }, ...lib.matches] : lib.matches;
  return { ...lib, matches, interactions };
}

/** Undo the most recent interaction for this paper (and its save, if no other match remains). */
export function undoDecision(lib: Library, paperId: string): Library {
  const idx = lib.interactions.map((i) => i.paperId).lastIndexOf(paperId);
  if (idx === -1) return lib;
  const interactions = lib.interactions.filter((_, i) => i !== idx);
  const stillMatched = interactions.some((i) => i.paperId === paperId && i.decision === 'match');
  const matches = stillMatched ? lib.matches : lib.matches.filter((m) => m.paper.id !== paperId);
  return { ...lib, matches, interactions };
}

export function removeMatch(lib: Library, paperId: string): Library {
  return {
    ...lib,
    matches: lib.matches.filter((m) => m.paper.id !== paperId),
    interactions: lib.interactions.filter((i) => i.paperId !== paperId),
  };
}

export const isMatched = (lib: Library, paperId: string): boolean =>
  lib.matches.some((m) => m.paper.id === paperId);

/** Defensive parse of persisted JSON: unknown/corrupt data resets instead of crashing. */
export function parseLibrary(raw: string | null): Library {
  if (!raw) return emptyLibrary;
  try {
    const data = JSON.parse(raw) as Partial<Library>;
    if (data.version !== LIBRARY_VERSION || !Array.isArray(data.matches) || !Array.isArray(data.interactions)) {
      return emptyLibrary;
    }
    return { version: LIBRARY_VERSION, matches: data.matches, interactions: data.interactions };
  } catch {
    return emptyLibrary;
  }
}

/** What the recommender may see: OpenAlex ids only, never titles, times or queries. */
export interface DeckHistory {
  /** Saved matches, oldest first (the server uses the most recent ones as seeds). */
  matchedIds: string[];
  /** Recent passes (a light "less like this", not a ban). */
  passedIds: string[];
  /** Everything already swiped, so it is not pitched again. */
  seenIds: string[];
}

const MAX_HISTORY_MATCHES = 50;
const MAX_HISTORY_PASSES = 100;
const MAX_HISTORY_SEEN = 1000; // matches the server's exclude_ids limit

export function deckHistory(lib: Library): DeckHistory {
  const matched = lib.matches.map((m) => m.paper.openalex_id).filter(Boolean).reverse();
  const matchedSet = new Set(matched);
  const passed: string[] = [];
  const seen: string[] = [];
  for (const i of [...lib.interactions].reverse()) {
    if (!i.openalexId) continue;
    if (!seen.includes(i.openalexId)) seen.push(i.openalexId);
    if (i.decision === 'pass' && !matchedSet.has(i.openalexId) && !passed.includes(i.openalexId)) {
      passed.push(i.openalexId);
    }
  }
  // Every match is always excluded, however long ago; the rest of the room goes to the
  // most recent swipes. Oldest first, like the other lists.
  const keep = new Set([...matched, ...seen.slice(0, Math.max(0, MAX_HISTORY_SEEN - matched.length))]);
  const seenIds = [
    ...matched.filter((id) => !seen.includes(id)),
    ...seen.filter((id) => keep.has(id)).reverse(),
  ].slice(-MAX_HISTORY_SEEN);
  return {
    matchedIds: matched.slice(-MAX_HISTORY_MATCHES),
    passedIds: passed.slice(0, MAX_HISTORY_PASSES).reverse(),
    seenIds,
  };
}

/**
 * History for a deck requested while cards are still on screen: the unswiped ones are
 * excluded too, so the next deck doesn't repeat what the user is about to see.
 */
export function withPending(history: DeckHistory, pendingIds: string[]): DeckHistory {
  const seen = [...history.seenIds];
  for (const id of pendingIds) if (id && !seen.includes(id)) seen.push(id);
  return { ...history, seenIds: seen.slice(-MAX_HISTORY_SEEN) };
}
