import { ApiError, ApiPaperRepository } from '../apiRepository';
import { BundledPaperRepository } from '../bundledRepository';
import { BUNDLED_DECKS } from '../index';

describe('BundledPaperRepository', () => {
  const repo = new BundledPaperRepository(BUNDLED_DECKS);

  test('deck interleaves the chosen interests without duplicates', async () => {
    const deck = await repo.getDeck({ interests: ['graphs', 'biology'] });
    const ids = deck.papers.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    const g = new Set(BUNDLED_DECKS.graphs.results.map((p) => p.id));
    expect(g.has(ids[0])).toBe(true);
    expect(g.has(ids[1])).toBe(false);
    expect(deck.sourceLabel).toMatch(/real papers/);
  });

  test('search filters locally and explains matches honestly', async () => {
    const res = await repo.search('graph neural networks');
    expect(res.papers.length).toBeGreaterThan(0);
    expect(res.papers[0].match?.matched_terms).toEqual(expect.arrayContaining(['graph']));
    expect((await repo.search('zzzz qqqq')).papers).toEqual([]);
  });

  test('deck follows what the user is looking for, best matches first', async () => {
    const deck = await repo.getDeck({
      interests: ['vision'],
      lookingFor: 'I want papers about graph neural networks for recommendation',
    });
    expect(deck.query).toBe('graph neural networks recommendation');
    expect(deck.algorithmVersion).toBe('offline-intent-keyword-v1');
    expect(deck.papers[0].title).toMatch(/Graph Neural Networks/i);
    expect(deck.papers[0].match?.matched_terms).toEqual(expect.arrayContaining(['graph', 'recommendation']));
    expect(new Set(deck.papers.map((p) => p.id)).size).toBe(deck.papers.length);
  });

  test('few hits are topped up from interests with honest match text', async () => {
    const deck = await repo.getDeck({ interests: ['biology'], lookingFor: 'volcano eruption forecasting' });
    expect(deck.papers.length).toBeGreaterThanOrEqual(BundledPaperRepository.MIN_INTENT_HITS);
    const topUp = deck.papers.find((p) => p.match?.strength === 'weak');
    expect(topUp?.match?.text).toMatch(/don't use your exact words/);
  });

  test('filler-only text falls back to browsing interests', async () => {
    const deck = await repo.getDeck({ interests: ['graphs'], lookingFor: 'I want some good papers' });
    expect(deck.algorithmVersion).toBe('offline-interleave-v1');
  });

  test('getPaper returns null for unknown ids', async () => {
    expect(await repo.getPaper('W0')).toBeNull();
  });
});

describe('ApiPaperRepository', () => {
  const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

  test('search hits the API with query params and returns results', async () => {
    const fetchMock = jest.fn(() => ok({ algorithm_version: 'v1', results: [] }));
    const repo = new ApiPaperRepository('http://10.0.2.2:8000/', fetchMock as unknown as typeof fetch);
    const res = await repo.search('sparse attention', 'latest');
    const url = (fetchMock.mock.calls[0] as unknown[])[0] as string;
    expect(url).toBe('http://10.0.2.2:8000/v1/papers/search?q=sparse+attention&mode=latest&limit=20');
    expect(res.algorithmVersion).toBe('v1');
  });

  test('server errors surface the API message; network errors are friendly', async () => {
    const err = new ApiPaperRepository('http://x', (() =>
      Promise.resolve(new Response(JSON.stringify({ error: { code: 'upstream', message: 'OpenAlex is down' } }), { status: 502 }))) as unknown as typeof fetch);
    await expect(err.search('abc')).rejects.toThrow('OpenAlex is down');
    const down = new ApiPaperRepository('http://x', (() => Promise.reject(new TypeError('net'))) as unknown as typeof fetch);
    await expect(down.search('abc')).rejects.toBeInstanceOf(ApiError);
  });

  test('deck uses the cleaned looking-for text as the query', async () => {
    const fetchMock = jest.fn(() => ok({ algorithm_version: 'v1', results: [] }));
    const repo = new ApiPaperRepository('http://x', fetchMock as unknown as typeof fetch);
    const res = await repo.getDeck({ interests: ['graphs'], lookingFor: 'Looking for efficient attention for long documents!' });
    const url = (fetchMock.mock.calls[0] as unknown[])[0] as string;
    expect(url).toBe('http://x/v1/papers/search?q=efficient+attention+long+documents&mode=relevance&limit=20');
    expect(res.algorithmVersion).toBe('intent:v1');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  test('without looking-for text, every chosen interest is searched and interleaved', async () => {
    const paper = (id: string) => ({ id });
    const fetchMock = jest.fn((url: string) =>
      ok({ algorithm_version: 'v1', results: url.includes('graph') ? [paper('g1'), paper('g2')] : [paper('b1'), paper('g1')] }),
    );
    const repo = new ApiPaperRepository('http://x', fetchMock as unknown as typeof fetch);
    const res = await repo.getDeck({ interests: ['graphs', 'biology'] });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect((fetchMock.mock.calls[0] as unknown[])[0]).toContain('mode=relevance&limit=10');
    expect(res.papers.map((p) => p.id)).toEqual(['b1', 'g1', 'g2']); // interest order, deduped
  });

  test('404 on a paper maps to null', async () => {
    const repo = new ApiPaperRepository('http://x', (() =>
      Promise.resolve(new Response('{}', { status: 404 }))) as unknown as typeof fetch);
    expect(await repo.getPaper('abc')).toBeNull();
  });
});
