import { createContext, use, useEffect, useRef, useState, type ReactNode } from 'react';

import { createRepository, type PaperRepository } from '@/data';
import { MAX_INTENT_CHARS } from '@/lib/intent';
import type { Paper, Topic } from '@/models/paper';
import * as persist from '@/storage/persist';

import type { Decision } from './deck';
import * as lib from './library';

interface AppStore {
  hydrated: boolean;
  repository: PaperRepository;
  prefs: persist.Prefs;
  library: lib.Library;
  setInterests(topics: Topic[]): void;
  setLookingFor(text: string): void;
  finishOnboarding(): void;
  decide(
    paper: Paper,
    decision: Decision,
    meta: { algorithmVersion: string; surface: lib.Interaction['surface']; query?: string },
  ): void;
  undo(paperId: string): void;
  removeMatch(paperId: string): void;
  clearAllData(): Promise<void>;
  /** In-memory cache so detail screens open instantly for cards already on screen. */
  rememberPapers(papers: Paper[]): void;
  cachedPaper(id: string): Paper | undefined;
}

const Ctx = createContext<AppStore | null>(null);

export function AppStoreProvider({ children, repository }: { children: ReactNode; repository?: PaperRepository }) {
  const [repo] = useState(() => repository ?? createRepository());
  const [hydrated, setHydrated] = useState(false);
  const [prefs, setPrefs] = useState(persist.defaultPrefs);
  const [library, setLibrary] = useState(lib.emptyLibrary);
  const cache = useRef(new Map<string, Paper>());

  useEffect(() => {
    let alive = true;
    persist.loadAll().then((s) => {
      if (!alive) return;
      setPrefs(s.prefs);
      setLibrary(s.library);
      setHydrated(true);
    });
    return () => {
      alive = false;
    };
  }, []);

  const updateLibrary = (fn: (l: lib.Library) => lib.Library) =>
    setLibrary((prev) => {
      const next = fn(prev);
      persist.saveLibrary(next).catch(() => undefined);
      return next;
    });
  const updatePrefs = (fn: (p: persist.Prefs) => persist.Prefs) =>
    setPrefs((prev) => {
      const next = fn(prev);
      persist.savePrefs(next).catch(() => undefined);
      return next;
    });

  const store: AppStore = {
    hydrated,
    repository: repo,
    prefs,
    library,
    setInterests: (topics) => updatePrefs((p) => ({ ...p, interests: topics })),
    setLookingFor: (text) => updatePrefs((p) => ({ ...p, lookingFor: text.trim().slice(0, MAX_INTENT_CHARS) })),
    finishOnboarding: () => updatePrefs((p) => ({ ...p, onboarded: true })),
    decide: (paper, decision, meta) =>
      updateLibrary((l) => lib.recordDecision(l, paper, decision, { at: new Date().toISOString(), ...meta })),
    undo: (id) => updateLibrary((l) => lib.undoDecision(l, id)),
    removeMatch: (id) => updateLibrary((l) => lib.removeMatch(l, id)),
    clearAllData: async () => {
      await persist.clearAll();
      setLibrary(lib.emptyLibrary);
      setPrefs(persist.defaultPrefs);
    },
    rememberPapers: (papers) => papers.forEach((p) => cache.current.set(p.id, p)),
    cachedPaper: (id) => cache.current.get(id) ?? library.matches.find((m) => m.paper.id === id)?.paper,
  };
  return <Ctx value={store}>{children}</Ctx>;
}

export function useApp(): AppStore {
  const s = use(Ctx);
  if (!s) throw new Error('useApp must be used inside AppStoreProvider');
  return s;
}
