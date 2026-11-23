import AsyncStorage from '@react-native-async-storage/async-storage';

import { emptyLibrary, parseLibrary, type Library } from '@/state/library';

const LIBRARY_KEY = 'papercrush:library:v1';
const PREFS_KEY = 'papercrush:prefs:v1';

export interface Prefs {
  onboarded: boolean;
  interests: string[];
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
    const parsed = prefs ? (JSON.parse(prefs) as Partial<Prefs>) : {};
    return {
      library: parseLibrary(lib),
      prefs: {
        onboarded: parsed.onboarded === true,
        interests: Array.isArray(parsed.interests) ? parsed.interests : [],
        lookingFor: typeof parsed.lookingFor === 'string' ? parsed.lookingFor : '',
      },
    };
  } catch {
    return { library: emptyLibrary, prefs: defaultPrefs };
  }
}

export const saveLibrary = (lib: Library) => AsyncStorage.setItem(LIBRARY_KEY, JSON.stringify(lib));
export const savePrefs = (p: Prefs) => AsyncStorage.setItem(PREFS_KEY, JSON.stringify(p));
export const clearAll = () => AsyncStorage.multiRemove([LIBRARY_KEY, PREFS_KEY]);
