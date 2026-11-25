import { ApiError, ApiPaperRepository } from '../apiRepository';
import { BundledPaperRepository } from '../bundledRepository';
import { BUNDLED_DECKS } from '../index';
import { realPapers } from '@/test/fixtures';

describe('BundledPaperRepository', () => {
  const repo = new BundledPaperRepository(BUNDLED_DECKS);
  const topic = async (q: string) => (await repo.searchTopics(q))[0];

  test('interests are the topics found in the bundled papers, searchable by name', async () => {
    const popular = await repo.searchTopics('');
    expect(popular.length).toBe(12);
    const all = new Set(realPapers.flatMap((p) => p.topics));
    expect(popular.every((t) => all.has(t.name))).toBe(true);
    const graph = await repo.searchTopics('graph neural');
    expect(graph.length).toBeGreaterThan(0);
    expect(graph.every((t) => /graph neural/i.test(t.name))).toBe(true);
    expect(graph[0].keywords.length).toBeGreaterThan(0); // co-occurring topics as ideas
    expect(await repo.searchTopics('zzzz')).toEqual([]);
  });

  test('deck interleaves the chosen topics without duplicates', async () => {
    const g = await topic('Advanced Graph Neural Networks');
    const b = await topic('Protein Structure and Dynamics');
    const deck = await repo.getDeck({ interests: [g, b] });
    const ids = deck.papers.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(deck.papers[0].topics).toContain(g.name);
    expect(deck.papers[1].topics).toContain(b.name);
    expect(deck.algorithmVersion).toBe('offline-topics-v1');
    expect(deck.sourceLabel).toMatch(/real papers/);
  });

  test('topics the snapshot does not have fall back to the whole sample', async () => {
    const deck = await repo.getDeck({ interests: [{ id: 'T1', name: 'Volcanology', keywords: [] }] });
    expect(deck.papers.length).toBe(new Set(realPapers.map((p) => p.id)).size);
  });

  test('search filters locally and explains matches honestly', async () => {
    const res = await repo.search('graph neural networks');
    expect(res.papers.length).toBeGreaterThan(0);
    expect(res.papers[0].match?.matched_terms).toEqual(expect.arrayContaining(['graph']));
    expect((await repo.search('zzzz qqqq')).papers).toEqual([]);
  });

  test('deck follows what the user is looking for, in their own words', async () => {
    const text = 'I want papers about graph neural networks for recommendation';
    const deck = await repo.getDeck({ interests: [await topic('Generative')], lookingFor: text });
    expect(deck.query).toBe(text);
    expect(deck.algorithmVersion).toBe('offline-intent-keyword-v1');
    expect(deck.papers[0].title).toMatch(/Graph Neural Networks/i);
    expect(deck.papers[0].match?.matched_terms).toEqual(expect.arrayContaining(['graph', 'recommendation']));
    expect(new Set(deck.papers.map((p) => p.id)).size).toBe(deck.papers.length);
  });

  test('few hits are topped up from interests with honest match text', async () => {
    const deck = await repo.getDeck({ interests: [await topic('Protein Structure')], lookingFor: 'volcano eruption forecasting' });
    expect(deck.papers.length).toBeGreaterThanOrEqual(BundledPaperRepository.MIN_INTENT_HITS);
    const topUp = deck.papers.find((p) => p.match?.strength === 'weak');
    expect(topUp?.match?.text).toMatch(/don't use your exact words/);
  });

  test('blank text falls back to browsing interests', async () => {
    const deck = await repo.getDeck({ interests: [await topic('graph')], lookingFor: '   ' });
    expect(deck.algorithmVersion).toBe('offline-topics-v1');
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

  test('deck POSTs looking-for, interests and swipe history to the recommender', async () => {
    const fetchMock = jest.fn((_url: string, _init?: RequestInit) =>
      ok({ deck_id: 'd1', algorithm_version: 'rerank-v1+semantic', embedding_mode: 'semantic', results: [] }),
    );
    const repo = new ApiPaperRepository('http://x/', fetchMock as unknown as typeof fetch);
    const res = await repo.getDeck({
      interests: [{ id: 'T10064', name: 'Graph Neural Network Models', keywords: [] }],
      lookingFor: '  Looking for efficient attention\n for long documents! ',
      history: { matchedIds: ['W1'], passedIds: ['W2'], seenIds: ['W1', 'W2'] },
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://x/v1/recommendations/deck');
    expect(init?.method).toBe('POST');
    expect(JSON.parse(String(init?.body))).toEqual({
      looking_for: 'Looking for efficient attention for long documents!',
      topic_ids: ['T10064'],
      matched_ids: ['W1'],
      passed_ids: ['W2'],
      exclude_ids: ['W1', 'W2'],
      limit: 20,
    });
    expect(res).toMatchObject({
      algorithmVersion: 'rerank-v1+semantic',
      deckId: 'd1',
      query: 'Looking for efficient attention for long documents!',
    });
    expect(res.rankingNotice).toBeUndefined();
  });

  test('browsing deck sends interests only and flags keyword-only ranking', async () => {
    const fetchMock = jest.fn((_url: string, _init?: RequestInit) =>
      ok({ deck_id: 'd2', algorithm_version: 'rerank-v1+lexical', embedding_mode: 'lexical', results: [] }),
    );
    const repo = new ApiPaperRepository('http://x', fetchMock as unknown as typeof fetch);
    const topics = [
      { id: 'T1', name: 'A', keywords: [] },
      { id: 'T2', name: 'B', keywords: [] },
    ];
    const res = await repo.getDeck({ interests: topics, lookingFor: ' ' });
    const sent = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
    expect(sent.looking_for).toBeNull();
    expect(sent.topic_ids).toEqual(['T1', 'T2']);
    expect(sent.matched_ids).toEqual([]);
    expect(res.rankingNotice).toMatch(/keywords/);
  });

  test('topics are searched on the server (OpenAlex taxonomy)', async () => {
    const fetchMock = jest.fn((_url: string) => ok({ query: 'graph', results: [{ id: 'T1', name: 'Graphs', keywords: ['GNN'] }] }));
    const repo = new ApiPaperRepository('http://x', fetchMock as unknown as typeof fetch);
    const topics = await repo.searchTopics(' graph ');
    expect(fetchMock.mock.calls[0][0]).toBe('http://x/v1/topics?q=graph&limit=12');
    expect(topics[0]).toMatchObject({ id: 'T1', keywords: ['GNN'] });
  });

  test('404 on a paper maps to null', async () => {
    const repo = new ApiPaperRepository('http://x', (() =>
      Promise.resolve(new Response('{}', { status: 404 }))) as unknown as typeof fetch);
    expect(await repo.getPaper('abc')).toBeNull();
  });
});

test('fetch is called unbound, as browsers require (web build)', async () => {
  // Mimics window.fetch: throws "Illegal invocation" when called as another object's method.
  const strictFetch = function (this: unknown, input: string) {
    if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation');
    return Promise.resolve({ ok: true, json: async () => ({ results: [{ id: 'T1', name: 'Graphs', keywords: [] }] }), input });
  };
  const repo = new ApiPaperRepository('http://x', strictFetch as unknown as typeof fetch);
  await expect(repo.searchTopics('graphs')).resolves.toHaveLength(1);
});

test('PDF links get their own row; "Read the paper" opens a page', () => {
  const { isPdfUrl, paperLink, pdfLink } = jest.requireActual('@/models/paper');
  const base = { doi: '10.1/x', source_url: 'https://openalex.org/W1' };
  const pdf = { ...base, open_access_url: 'https://link.springer.com/content/pdf/10.1007/s10894.pdf' };
  expect(isPdfUrl(pdf.open_access_url)).toBe(true);
  expect(paperLink(pdf)).toBe('https://doi.org/10.1/x');
  expect(pdfLink(pdf)).toBe(pdf.open_access_url);
  const page = { ...base, open_access_url: 'https://hal.science/jpa-00210670' };
  expect(paperLink(page)).toBe(page.open_access_url);
  expect(pdfLink(page)).toBeNull();
});
