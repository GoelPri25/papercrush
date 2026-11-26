import { cardsLeft, currentId, deckReducer, deckSummary, emptyDeck, isFinished, PREFETCH_WHEN_LEFT, shouldPrefetch } from '../deck';

const loaded = deckReducer(emptyDeck, { type: 'load', ids: ['a', 'b', 'a', 'c'] });

test('load dedupes ids and starts at the top', () => {
  expect(loaded.ids).toEqual(['a', 'b', 'c']);
  expect(currentId(loaded)).toBe('a');
});

test('match and pass advance and are recorded distinctly', () => {
  let s = deckReducer(loaded, { type: 'decide', decision: 'match' });
  s = deckReducer(s, { type: 'decide', decision: 'pass' });
  expect(currentId(s)).toBe('c');
  expect(s.history).toEqual([
    { paperId: 'a', decision: 'match' },
    { paperId: 'b', decision: 'pass' },
  ]);
  expect(deckSummary(s)).toEqual({ matched: ['a'], passed: 1, seen: 2 });
});

test('undo restores the previous card; undo on empty history is a no-op', () => {
  const s = deckReducer(loaded, { type: 'decide', decision: 'match' });
  const back = deckReducer(s, { type: 'undo' });
  expect(currentId(back)).toBe('a');
  expect(back.history).toEqual([]);
  expect(deckReducer(back, { type: 'undo' })).toBe(back);
});

test('deck finishes and ignores extra decisions', () => {
  let s = loaded;
  for (let i = 0; i < 3; i++) s = deckReducer(s, { type: 'decide', decision: 'pass' });
  expect(isFinished(s)).toBe(true);
  expect(deckReducer(s, { type: 'decide', decision: 'match' })).toBe(s);
});

test('the next deck is prefetched only when the stack is nearly done', () => {
  const ids = Array.from({ length: PREFETCH_WHEN_LEFT + 3 }, (_, i) => `p${i}`);
  let s = deckReducer(emptyDeck, { type: 'load', ids });
  expect(shouldPrefetch(emptyDeck)).toBe(false); // nothing loaded yet
  expect(shouldPrefetch(s)).toBe(false);
  for (let i = 0; i < 3; i++) s = deckReducer(s, { type: 'decide', decision: 'pass' });
  expect(cardsLeft(s)).toBe(PREFETCH_WHEN_LEFT);
  expect(shouldPrefetch(s)).toBe(true);
  const small = deckReducer(emptyDeck, { type: 'load', ids: ['a', 'b'] });
  expect(shouldPrefetch(small)).toBe(true); // short decks prefetch straight away
});

test('drop: unfinishable cards leave, ranked order is kept, swiped cards untouched', () => {
  let s = deckReducer(emptyDeck, { type: 'load', ids: ['a', 'b', 'c', 'd', 'e'] });
  s = deckReducer(s, { type: 'decide', decision: 'pass' });
  s = deckReducer(s, { type: 'drop', ids: ['a', 'c'] });
  expect(s.ids).toEqual(['a', 'b', 'd', 'e']);
  expect(currentId(s)).toBe('b');
  expect(deckReducer(s, { type: 'drop', ids: ['zzz'] })).toBe(s);
  s = deckReducer(s, { type: 'undo' });
  expect(currentId(s)).toBe('a');
});
