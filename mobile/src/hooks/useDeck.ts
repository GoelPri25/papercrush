import { useEffect, useReducer, useRef, useState } from 'react';

import type { DeckResult, Paper, ProfileOut } from '@/models/paper';
import { useApp } from '@/state/AppStore';
import { currentId, deckReducer, emptyDeck, lastDecision, shouldPrefetch, type Decision } from '@/state/deck';
import { deckHistory, withPending } from '@/state/library';

/** Cards ahead of the current one whose profiles we keep checking for. */
const PROFILE_LOOKAHEAD = 3;
// Profiles land within seconds; fact sheets are paced for the LLM free tier (~9 a minute),
// so keep checking for a few minutes, slowing down as we go.
const PROFILE_POLL_TRIES = 40;
const pollDelay = (tries: number) => Math.min(6000, 1500 * 1.12 ** tries);

export function profileInProgress(p: Pick<Paper, 'profile'>): boolean {
  const facts = p.profile.personality?.facts_status;
  // "disabled" = not asked for yet: asking for the profile queues the fact sheet (the
  // server leaves it "disabled" only when it can't write one, and polling stops after a while).
  return (
    ['not_requested', 'pending', 'running'].includes(p.profile.status) ||
    facts === 'pending' ||
    facts === 'running' ||
    (facts === 'disabled' && !!p.profile.personality && p.profile.personality.source_coverage !== 'metadata_only')
  );
}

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
  // Profiles are written by the server after the deck is sent; fresher copies land here.
  const [profiles, setProfiles] = useState<ReadonlyMap<string, ProfileOut>>(new Map());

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
  const byId = new Map<string, Paper>(
    load.status === 'ready'
      ? load.result.papers.map((p) => {
          const fresh = profiles.get(p.id);
          return [p.id, fresh ? { ...p, profile: fresh } : p];
        })
      : [],
  );
  const algorithmVersion = load.status === 'ready' ? load.result.algorithmVersion : 'unknown';
  const query = load.status === 'ready' ? load.result.query : undefined;

  // Near the end of the stack, quietly fetch the next deck so "next deck" is instant.
  // It uses every swipe so far and skips the cards still on screen.
  // Only once the user is actually swiping (never while the first cards are being prepared).
  const prefetchDue = load.status === 'ready' && deck.history.length > 0 && shouldPrefetch(deck);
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

  // Keep checking the next cards until their profiles and fact sheets are ready, so they
  // fill in while you swipe. Cards are never held back or reordered: ranked order wins.
  const waiting = deck.ids.slice(deck.index, deck.index + PROFILE_LOOKAHEAD).filter((id) => {
    const p = byId.get(id);
    return p && profileInProgress(p);
  });
  const waitingKey = waiting.join(',');
  useEffect(() => {
    if (!waitingKey) return;
    let alive = true;
    let tries = 0;
    let timer: ReturnType<typeof setTimeout>;
    const ids = waitingKey.split(',');
    const tick = async () => {
      tries += 1;
      const got = await Promise.all(ids.map((id) => app.repository.getProfile(id).catch(() => null)));
      if (!alive) return;
      const done = got
        .map((profile, i) => [ids[i], profile] as const)
        .filter((e): e is readonly [string, ProfileOut] => !!e[1] && !profileInProgress({ profile: e[1] }));
      if (done.length) {
        setProfiles((prev) => new Map([...prev, ...done]));
        const papers = done.flatMap(([id, profile]) => {
          const p = byId.get(id);
          return p ? [{ ...p, profile }] : [];
        });
        app.rememberPapers(papers);
      }
      if (done.length < ids.length && tries < PROFILE_POLL_TRIES) timer = setTimeout(tick, pollDelay(tries));
    };
    timer = setTimeout(tick, 600);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- restart only when the set of waiting cards changes
  }, [waitingKey, app.repository]);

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
