import { realPapers } from '@/test/fixtures';

import { emptyLibrary, isMatched, parseLibrary, recordDecision, removeMatch, undoDecision } from '../library';

const [p1, p2] = realPapers;
const meta = { at: '2026-11-23T00:00:00Z', algorithmVersion: 'test', surface: 'deck' as const, query: 'graph' };

test('match saves once; pass only logs an interaction', () => {
  let lib = recordDecision(emptyLibrary, p1, 'match', meta);
  lib = recordDecision(lib, p1, 'match', meta);
  lib = recordDecision(lib, p2, 'pass', meta);
  expect(lib.matches.map((m) => m.paper.id)).toEqual([p1.id]);
  expect(isMatched(lib, p2.id)).toBe(false);
  expect(lib.interactions.map((i) => i.decision)).toEqual(['match', 'match', 'pass']);
  expect(lib.interactions[2].algorithmVersion).toBe('test');
  expect(lib.interactions[2].query).toBe('graph');
});

test('undo removes the latest interaction and the save', () => {
  const lib = undoDecision(recordDecision(emptyLibrary, p1, 'match', meta), p1.id);
  expect(lib.matches).toEqual([]);
  expect(lib.interactions).toEqual([]);
});

test('removeMatch forgets the paper entirely', () => {
  const lib = removeMatch(recordDecision(emptyLibrary, p1, 'match', meta), p1.id);
  expect(lib).toEqual(emptyLibrary);
});

test('corrupt or old persisted data resets safely', () => {
  expect(parseLibrary('{nope')).toEqual(emptyLibrary);
  expect(parseLibrary(JSON.stringify({ version: 0, matches: [] }))).toEqual(emptyLibrary);
  const saved = recordDecision(emptyLibrary, p1, 'match', meta);
  expect(parseLibrary(JSON.stringify(saved))).toEqual(saved);
});
