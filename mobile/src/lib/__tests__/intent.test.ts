import { cleanIntent, hasIntent, MAX_INTENT_CHARS } from '../intent';

test('the user\'s words are kept as written, only whitespace is tidied', () => {
  expect(cleanIntent('  I want papers about\n efficient   attention ')).toBe('I want papers about efficient attention');
});

test('blank or tiny text is not an intent', () => {
  expect(hasIntent('')).toBe(false);
  expect(hasIntent('  ')).toBe(false);
  expect(hasIntent('ab')).toBe(false);
  expect(hasIntent('diffusion')).toBe(true);
});

test('very long text is capped', () => {
  expect(cleanIntent('robot '.repeat(500)).length).toBeLessThanOrEqual(MAX_INTENT_CHARS);
});
