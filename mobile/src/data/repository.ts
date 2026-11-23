import type { DeckResult, Paper, SearchMode } from '@/models/paper';

/** Data access boundary: screens never fetch or read JSON directly. */
export interface PaperRepository {
  readonly kind: 'bundled' | 'api';
  readonly label: string;
  getDeck(interestKeys: string[]): Promise<DeckResult>;
  search(query: string, mode?: SearchMode): Promise<DeckResult>;
  getPaper(id: string): Promise<Paper | null>;
}

export interface Interest {
  key: string;
  label: string;
  emoji: string;
  /** Query used against the live API for this interest. */
  query: string;
}

export const INTERESTS: Interest[] = [
  { key: 'language-models', label: 'Language models', emoji: '💬', query: 'transformer language models' },
  { key: 'vision', label: 'Image generation', emoji: '🎨', query: 'image generation diffusion models' },
  { key: 'robotics', label: 'RL & robotics', emoji: '🤖', query: 'reinforcement learning robotics' },
  { key: 'biology', label: 'Protein & biology AI', emoji: '🧬', query: 'protein structure prediction deep learning' },
  { key: 'graphs', label: 'Graph learning', emoji: '🕸️', query: 'graph neural networks' },
];
