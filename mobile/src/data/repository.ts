import type { DeckResult, Paper, ProfileOut, SearchMode, Topic } from '@/models/paper';
import type { DeckHistory } from '@/state/library';

/** Data access boundary: screens never fetch or read JSON directly. */
export interface DeckRequest {
  /** Topics the user picked (from searchTopics, never a hard-coded list). */
  interests: Topic[];
  /** Free text: what the user says they are looking for. Empty = just browsing. */
  lookingFor?: string;
  /** Swipe history (stays on the phone; sent per request to personalise the live deck). */
  history?: DeckHistory;
}

export interface PaperRepository {
  readonly kind: 'bundled' | 'api';
  readonly label: string;
  getDeck(req: DeckRequest): Promise<DeckResult>;
  search(query: string, mode?: SearchMode): Promise<DeckResult>;
  getPaper(id: string): Promise<Paper | null>;
  /** Latest profile for a paper (profiles are written in the background after a deck). */
  getProfile(id: string): Promise<ProfileOut | null>;
  /** Find interests by name. Empty query = the biggest topics. */
  searchTopics(query: string): Promise<Topic[]>;
}

