import type { DeckResult, Paper, SearchMode } from '@/models/paper';

/** Data access boundary: screens never fetch or read JSON directly. */
export interface DeckRequest {
  interests: string[];
  /** Free text: what the user says they are looking for. Empty = just browsing. */
  lookingFor?: string;
}

export interface PaperRepository {
  readonly kind: 'bundled' | 'api';
  readonly label: string;
  getDeck(req: DeckRequest): Promise<DeckResult>;
  search(query: string, mode?: SearchMode): Promise<DeckResult>;
  getPaper(id: string): Promise<Paper | null>;
}

export interface Interest {
  key: string;
  label: string;
  emoji: string;
  /** Query used against the live API for this interest. */
  query: string;
  /** Example "looking for" prompts shown as suggestions. */
  examples: string[];
}

export const INTERESTS: Interest[] = [
  {
    key: 'language-models',
    label: 'Language models',
    emoji: '💬',
    query: 'transformer language models',
    examples: ['How transformers handle long context', 'Pretrained language models for speech recognition'],
  },
  {
    key: 'vision',
    label: 'Image generation',
    emoji: '🎨',
    query: 'image generation diffusion models',
    examples: ['Controllable text-to-image diffusion', 'Generating video from text'],
  },
  {
    key: 'robotics',
    label: 'RL & robotics',
    emoji: '🤖',
    query: 'reinforcement learning robotics',
    examples: ['Safe reinforcement learning on real robots', 'Robots learning from imitation'],
  },
  {
    key: 'biology',
    label: 'Protein & biology AI',
    emoji: '🧬',
    query: 'protein structure prediction deep learning',
    examples: ['Predicting protein structure from sequence', 'Protein–RNA interaction prediction'],
  },
  {
    key: 'graphs',
    label: 'Graph learning',
    emoji: '🕸️',
    query: 'graph neural networks',
    examples: ['Graph neural networks for recommendation', 'Explaining graph neural network predictions'],
  },
];
