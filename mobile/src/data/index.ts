import { ApiPaperRepository } from './apiRepository';
import { BundledPaperRepository, type DeckSnapshot } from './bundledRepository';
import type { PaperRepository } from './repository';

export const BUNDLED_DECKS: Record<string, DeckSnapshot> = {
  'language-models': require('./deck-language-models.json') as DeckSnapshot,
  vision: require('./deck-vision.json') as DeckSnapshot,
  robotics: require('./deck-robotics.json') as DeckSnapshot,
  biology: require('./deck-biology.json') as DeckSnapshot,
  graphs: require('./deck-graphs.json') as DeckSnapshot,
};

/** Live API when EXPO_PUBLIC_API_URL is set (no secrets in the app), offline sample otherwise. */
export function createRepository(apiUrl = process.env.EXPO_PUBLIC_API_URL): PaperRepository {
  return apiUrl ? new ApiPaperRepository(apiUrl) : new BundledPaperRepository(BUNDLED_DECKS);
}

export { INTERESTS, type Interest, type PaperRepository } from './repository';
