import { realPapers } from '@/test/fixtures';

import { explainLocalMatch, queryTerms } from '../match';

test('query terms drop stopwords and duplicates', () => {
  expect(queryTerms('A model for Graph graph NETWORKS')).toEqual(['graph', 'networks']);
});

test('explanations only cite text that exists in the paper', () => {
  const paper = realPapers.find((p) => /graph neural network/i.test(p.title))!;
  const m = explainLocalMatch('graph neural networks', paper);
  expect(m.strength).toBe('strong');
  for (const e of m.evidence) {
    if (e.source === 'abstract') expect(paper.abstract).toContain(e.quote);
  }
});

test('no overlap gives an honest weak match', () => {
  const m = explainLocalMatch('volcano tourism', realPapers[0]);
  expect(m.strength).toBe('weak');
  expect(m.evidence).toEqual([]);
});
