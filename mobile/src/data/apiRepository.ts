/** Live repository: talks to the PaperCrush FastAPI backend. Holds no API keys. */
import type { DeckResult, Paper, SearchMode } from '@/models/paper';

import { hasIntent, intentQuery } from '@/lib/intent';

import { INTERESTS, type DeckRequest, type PaperRepository } from './repository';

const TIMEOUT_MS = 12_000;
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

export class ApiPaperRepository implements PaperRepository {
  readonly kind = 'api' as const;
  readonly label: string;

  constructor(
    private readonly baseUrl: string,
    private readonly fetchImpl: Fetch = fetch,
  ) {
    this.label = `Live · ${baseUrl.replace(/^https?:\/\//, '')}`;
  }

  private async get<T>(path: string): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    try {
      const res = await this.fetchImpl(`${this.baseUrl.replace(/\/$/, '')}${path}`, {
        signal: controller.signal,
        headers: { Accept: 'application/json' },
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

  async getDeck({ interests, lookingFor }: DeckRequest): Promise<DeckResult> {
    if (hasIntent(lookingFor)) {
      // The user's own words drive the deck; the server's match explanation quotes them.
      const res = await this.search(intentQuery(lookingFor), 'relevance', DECK_SIZE);
      return { ...res, algorithmVersion: `intent:${res.algorithmVersion}` };
    }
    const chosen = INTERESTS.filter((i) => interests.includes(i.key));
    const queries = (chosen.length ? chosen : INTERESTS.slice(0, 1)).map((i) => i.query);
    const per = Math.ceil(DECK_SIZE / queries.length);
    const results = await Promise.all(queries.map((q) => this.search(q, 'relevance', per)));
    const seen = new Set<string>();
    const papers: Paper[] = [];
    for (let i = 0; i < per; i++) {
      for (const r of results) {
        const p = r.papers[i];
        if (p && !seen.has(p.id)) {
          seen.add(p.id);
          papers.push(p);
        }
      }
    }
    return { papers, algorithmVersion: `interests:${results[0].algorithmVersion}`, sourceLabel: this.label };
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
