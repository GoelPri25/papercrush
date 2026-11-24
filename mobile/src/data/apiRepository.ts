/** Live repository: talks to the PaperCrush FastAPI backend. Holds no API keys. */
import type { DeckResult, Paper, ProfileOut, SearchMode, Topic } from '@/models/paper';

import { cleanIntent, hasIntent } from '@/lib/intent';

import type { DeckRequest, PaperRepository } from './repository';

const TIMEOUT_MS = 12_000;
// Deck requests embed new candidates on the server the first time they are seen.
const DECK_TIMEOUT_MS = 45_000;
const DECK_SIZE = 20;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
  ) {
    super(message);
  }
}

type Fetch = typeof fetch;

interface DeckResponse {
  deck_id: string;
  algorithm_version: string;
  embedding_mode: 'semantic' | 'lexical';
  results: Paper[];
}

export class ApiPaperRepository implements PaperRepository {
  readonly kind = 'api' as const;
  readonly label: string;

  constructor(
    private readonly baseUrl: string,
    private readonly fetchImpl: Fetch = fetch,
  ) {
    this.label = `Live · ${baseUrl.replace(/^https?:\/\//, '')}`;
  }

  private get<T>(path: string): Promise<T> {
    return this.request<T>(path);
  }

  private async request<T>(path: string, json?: unknown): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), json === undefined ? TIMEOUT_MS : DECK_TIMEOUT_MS);
    try {
      // Call fetch unbound: browsers throw "Illegal invocation" when window.fetch is called
      // as a method of another object (this broke the web build; native didn't care).
      const doFetch = this.fetchImpl;
      const res = await doFetch(`${this.baseUrl.replace(/\/$/, '')}${path}`, {
        signal: controller.signal,
        ...(json === undefined
          ? { headers: { Accept: 'application/json' } }
          : {
              method: 'POST',
              headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
              body: JSON.stringify(json),
            }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
        throw new ApiError(body?.error?.message ?? `Request failed (${res.status})`, res.status);
      }
      return (await res.json()) as T;
    } catch (e) {
      if (e instanceof ApiError) throw e;
      throw new ApiError("Couldn't reach the PaperCrush server. Check your connection.");
    } finally {
      clearTimeout(timer);
    }
  }

  async search(query: string, mode: SearchMode = 'relevance', limit = 20): Promise<DeckResult> {
    const qs = new URLSearchParams({ q: query, mode, limit: String(limit) });
    const body = await this.get<{ algorithm_version: string; results: Paper[] }>(
      `/v1/papers/search?${qs.toString()}`,
    );
    return { papers: body.results, algorithmVersion: body.algorithm_version, sourceLabel: this.label, query };
  }

  async getDeck({ interests, lookingFor, history }: DeckRequest): Promise<DeckResult> {
    const intent = hasIntent(lookingFor) ? cleanIntent(lookingFor) : undefined;
    const body = await this.request<DeckResponse>('/v1/recommendations/deck', {
      looking_for: intent ?? null,
      topic_ids: interests.map((t) => t.id),
      matched_ids: history?.matchedIds ?? [],
      passed_ids: history?.passedIds ?? [],
      exclude_ids: history?.seenIds ?? [],
      limit: DECK_SIZE,
    });
    return {
      papers: body.results,
      algorithmVersion: body.algorithm_version,
      sourceLabel: this.label,
      query: intent,
      deckId: body.deck_id,
      rankingNotice:
        body.embedding_mode === 'lexical'
          ? 'Smart ranking is offline right now, so this deck is matched by keywords.'
          : undefined,
    };
  }

  async searchTopics(query: string): Promise<Topic[]> {
    const qs = new URLSearchParams({ q: query.trim(), limit: '12' });
    const body = await this.get<{ results: Topic[] }>(`/v1/topics?${qs.toString()}`);
    return body.results;
  }

  async getProfile(id: string): Promise<ProfileOut | null> {
    try {
      return await this.get<ProfileOut>(`/v1/papers/${encodeURIComponent(id)}/profile`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  }

  async getPaper(id: string): Promise<Paper | null> {
    try {
      return await this.get<Paper>(`/v1/papers/${encodeURIComponent(id)}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  }
}
