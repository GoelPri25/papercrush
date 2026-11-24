import { useEffect, useReducer, useRef, useState } from 'react';

import type { DeckResult, Paper } from '@/models/paper';
import { useApp } from '@/state/AppStore';
import { currentId, deckReducer, emptyDeck, lastDecision, shouldPrefetch, type Decision } from '@/state/deck';
import { deckHistory, withPending } from '@/state/library';

type Load = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; result: DeckResult };

/** A deck fetched in the background while the user swipes, for the next refresh. */
interface Prefetch {
  /** Interests + looking-for it was requested with; stale if those change. */
  prefsKey: string;
  /** The refresh (nonce) it is meant for. */
  forNonce: number;
  promise: Promise<DeckResult>;
}

export function useDeck() {
  const app = useApp();
  const [deck, dispatch] = useReducer(deckReducer, emptyDeck);
  const [nonce, setNonce] = useState(0);
  const interestsKey = app.prefs.interests.map((t) => t.id).join(',');
  const lookingFor = app.prefs.lookingFor;
  const prefsKey = `${interestsKey}|${lookingFor}`;
  const requestKey = `${prefsKey}|${nonce}`;
  // Results are tagged with the request that produced them; a stale tag means "loading".
  const [loaded, setLoaded] = useState<{ key: string; load: Load } | null>(null);
  const load: Load = loaded?.key === requestKey ? loaded.load : { status: 'loading' };
  const setLoad = (l: Load) => setLoaded({ key: requestKey, load: l });
  const prefetch = useRef<Prefetch | null>(null);

  useEffect(() => {
    let alive = true;
    const fetchNow = () =>
      app.repository.getDeck({
        interests: app.prefs.interests,
        lookingFor,
        // History is read once per load: swiping doesn't reshuffle the deck mid-stack,
        // but the next deck (refresh, new interests) learns from everything so far.
        history: deckHistory(app.library),
      });
    const ready = prefetch.current;
    prefetch.current = null;
    const usable = ready && ready.prefsKey === prefsKey && ready.forNonce === nonce;
    // A failed prefetch just means we fetch now, as if there had been none.
    const pending = usable ? ready.promise.catch(fetchNow) : fetchNow();
    pending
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

  // Near the end of the stack, quietly fetch the next deck so "next deck" is instant.
  // It uses every swipe so far and skips the cards still on screen.
  const prefetchDue = load.status === 'ready' && shouldPrefetch(deck);
  useEffect(() => {
    if (!prefetchDue) return;
    const current = prefetch.current;
    if (current && current.prefsKey === prefsKey && current.forNonce === nonce + 1) return;
    const pendingIds = deck.ids.slice(deck.index).map((id) => byId.get(id)?.openalex_id ?? '');
    const promise = app.repository.getDeck({
      interests: app.prefs.interests,
      lookingFor,
      history: withPending(deckHistory(app.library), pendingIds),
    });
    promise.catch(() => undefined); // surfaced (and retried) only if the user asks for it
    prefetch.current = { prefsKey, forNonce: nonce + 1, promise };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per deck, when it becomes due
  }, [prefetchDue, prefsKey, nonce, app.repository]);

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
