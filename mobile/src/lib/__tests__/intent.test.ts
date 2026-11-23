import { hasIntent, intentQuery, MAX_INTENT_CHARS } from '../intent';

test.each([
  ['I want papers about efficient attention for long documents', 'efficient attention long documents'],
  ['Looking for recent work on protein–RNA interaction!', 'protein rna interaction'],
  ['help me find deep learning for robots', 'deep learning robots'],
  ['Graph neural networks, graph neural networks', 'graph neural networks'],
])('%s -> %s', (text, query) => {
  expect(intentQuery(text)).toBe(query);
});

test('filler-only or empty text is not an intent', () => {
  expect(hasIntent('')).toBe(false);
  expect(hasIntent('I want some good papers please')).toBe(false);
  expect(hasIntent('diffusion')).toBe(true);
});

test('very long text is capped', () => {
  expect(intentQuery('robot '.repeat(500)).length).toBeLessThanOrEqual(MAX_INTENT_CHARS);
});
