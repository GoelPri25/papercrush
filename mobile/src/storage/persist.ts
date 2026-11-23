import AsyncStorage from '@react-native-async-storage/async-storage';

import type { Topic } from '@/models/paper';
import { emptyLibrary, parseLibrary, type Library } from '@/state/library';

const LIBRARY_KEY = 'papercrush:library:v1';
const PREFS_KEY = 'papercrush:prefs:v1';

export interface Prefs {
  onboarded: boolean;
  interests: Topic[];
  /** Free-text "what I'm looking for". Stored on device; sent only to the PaperCrush API as a search query. */
  lookingFor: string;
}

export const defaultPrefs: Prefs = { onboarded: false, interests: [], lookingFor: '' };

export async function loadAll(): Promise<{ library: Library; prefs: Prefs }> {
  try {
    const [lib, prefs] = await Promise.all([
      AsyncStorage.getItem(LIBRARY_KEY),
      AsyncStorage.getItem(PREFS_KEY),
    ]);
    const parsed = prefs ? (JSON.parse(prefs) as Partial<Record<keyof Prefs, unknown>>) : {};
    const interests = parseTopics(parsed.interests);
    return {
      library: parseLibrary(lib),
      prefs: {
        // Older versions stored hard-coded interest keys; those users pick real topics again.
        onboarded: parsed.onboarded === true && interests.length > 0,
        interests,
        lookingFor: typeof parsed.lookingFor === 'string' ? parsed.lookingFor : '',
      },
    };
  } catch {
    return { library: emptyLibrary, prefs: defaultPrefs };
  }
}

function parseTopics(raw: unknown): Topic[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((t): t is Topic => !!t && typeof t === 'object' && typeof t.id === 'string' && typeof t.name === 'string')
    .map((t) => ({ ...t, keywords: Array.isArray(t.keywords) ? t.keywords.filter((k) => typeof k === 'string') : [] }));
}

export const saveLibrary = (lib: Library) => AsyncStorage.setItem(LIBRARY_KEY, JSON.stringify(lib));
export const savePrefs = (p: Prefs) => AsyncStorage.setItem(PREFS_KEY, JSON.stringify(p));
export const clearAll = () => AsyncStorage.multiRemove([LIBRARY_KEY, PREFS_KEY]);
