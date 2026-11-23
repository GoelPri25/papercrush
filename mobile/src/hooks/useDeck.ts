import { useEffect, useReducer, useState } from 'react';

import type { DeckResult, Paper } from '@/models/paper';
import { useApp } from '@/state/AppStore';
import { currentId, deckReducer, emptyDeck, lastDecision, type Decision } from '@/state/deck';
import { deckHistory } from '@/state/library';

type Load = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; result: DeckResult };

export function useDeck() {
  const app = useApp();
  const [deck, dispatch] = useReducer(deckReducer, emptyDeck);
  const [nonce, setNonce] = useState(0);
  const interestsKey = app.prefs.interests.map((t) => t.id).join(',');
  const lookingFor = app.prefs.lookingFor;
  const requestKey = `${interestsKey}|${lookingFor}|${nonce}`;
  // Results are tagged with the request that produced them; a stale tag means "loading".
  const [loaded, setLoaded] = useState<{ key: string; load: Load } | null>(null);
  const load: Load = loaded?.key === requestKey ? loaded.load : { status: 'loading' };
  const setLoad = (l: Load) => setLoaded({ key: requestKey, load: l });

  useEffect(() => {
    let alive = true;
    app.repository
      // History is read once per load: swiping doesn't reshuffle the deck mid-stack,
      // but the next deck (refresh, new interests) learns from everything so far.
      .getDeck({
        interests: app.prefs.interests,
        lookingFor,
        history: deckHistory(app.library),
      })
      .then((result) => {
        if (!alive) return;
        app.rememberPapers(result.papers);
        // Already-saved papers don't need to be pitched again; passes may come back later.
        const fresh = result.papers.filter((p) => !app.library.matches.some((m) => m.paper.id === p.id));
        dispatch({ type: 'load', ids: fresh.map((p) => p.id) });
        setLoad({ status: 'ready', result: { ...result, papers: fresh } });
      })
      .catch((e: unknown) => alive && setLoad({ status: 'error', message: e instanceof Error ? e.message : 'Something went wrong' }));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload only on interests/refresh, not on every save
  }, [requestKey, app.repository]);

  // React Compiler memoizes this; no manual useMemo needed.
  const byId = new Map<string, Paper>(load.status === 'ready' ? load.result.papers.map((p) => [p.id, p]) : []);
  const algorithmVersion = load.status === 'ready' ? load.result.algorithmVersion : 'unknown';
  const query = load.status === 'ready' ? load.result.query : undefined;

  const decide = (decision: Decision) => {
    const id = currentId(deck);
    const paper = id ? byId.get(id) : undefined;
    if (!paper) return;
    dispatch({ type: 'decide', decision });
    app.decide(paper, decision, { algorithmVersion, surface: 'deck', query });
  };

  const undo = () => {
    const last = lastDecision(deck);
    if (!last) return;
    dispatch({ type: 'undo' });
    app.undo(last.paperId);
  };

  return { load, deck, byId, decide, undo, reload: () => setNonce((n) => n + 1) };
}
