/** Pure swipe-deck state: which card is on top, what was decided, undo. */
export type Decision = 'match' | 'pass';

export interface DeckDecision {
  paperId: string;
  decision: Decision;
}

export interface DeckState {
  ids: string[];
  index: number;
  history: DeckDecision[];
}

export type DeckAction =
  | { type: 'load'; ids: string[] }
  | { type: 'decide'; decision: Decision }
  | { type: 'undo' }
  /** Live deck: drop upcoming cards that can't be completed (order is kept). */
  | { type: 'drop'; ids: string[] };

export const emptyDeck: DeckState = { ids: [], index: 0, history: [] };

export function deckReducer(state: DeckState, action: DeckAction): DeckState {
  switch (action.type) {
    case 'load': {
      const ids = [...new Set(action.ids)];
      return { ids, index: 0, history: [] };
    }
    case 'decide': {
      const paperId = state.ids[state.index];
      if (paperId === undefined) return state;
      return {
        ...state,
        index: state.index + 1,
        history: [...state.history, { paperId, decision: action.decision }],
      };
    }
    case 'drop': {
      const drop = new Set(action.ids);
      const ids = [...state.ids.slice(0, state.index), ...state.ids.slice(state.index).filter((id) => !drop.has(id))];
      return ids.length === state.ids.length ? state : { ...state, ids };
    }
    case 'undo': {
      if (state.history.length === 0) return state;
      return { ...state, index: state.index - 1, history: state.history.slice(0, -1) };
    }
  }
}

export const currentId = (s: DeckState): string | undefined => s.ids[s.index];
export const isFinished = (s: DeckState): boolean => s.ids.length > 0 && s.index >= s.ids.length;
export const lastDecision = (s: DeckState): DeckDecision | undefined => s.history.at(-1);

export function deckSummary(s: DeckState): { matched: string[]; passed: number; seen: number } {
  const matched = s.history.filter((h) => h.decision === 'match').map((h) => h.paperId);
  return { matched, passed: s.history.length - matched.length, seen: s.history.length };
}

/** Start loading the next deck when this many unswiped cards are left. */
export const PREFETCH_WHEN_LEFT = 5;

export const cardsLeft = (s: DeckState): number => Math.max(0, s.ids.length - s.index);

/** Prefetch once the stack is nearly done (or empty after loading, nothing to wait for). */
export const shouldPrefetch = (s: DeckState): boolean => s.ids.length > 0 && cardsLeft(s) <= PREFETCH_WHEN_LEFT;
