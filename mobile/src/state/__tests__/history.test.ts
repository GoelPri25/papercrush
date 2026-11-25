import { makePaper } from '@/test/fixtures';

import { deckHistory, emptyLibrary, recordDecision, undoDecision, withPending } from '../library';

const meta = { at: '2026-01-01T00:00:00Z', algorithmVersion: 'v', surface: 'deck' as const };

test('history holds OpenAlex ids only: matches oldest-first, passes, everything seen', () => {
  let lib = emptyLibrary;
  lib = recordDecision(lib, makePaper({ id: 'a', openalex_id: 'W1' }), 'match', meta);
  lib = recordDecision(lib, makePaper({ id: 'b', openalex_id: 'W2' }), 'pass', meta);
  lib = recordDecision(lib, makePaper({ id: 'c', openalex_id: 'W3' }), 'match', meta);
  lib = recordDecision(lib, makePaper({ id: 'b', openalex_id: 'W2' }), 'pass', meta);
  const h = deckHistory(lib);
  expect(h).toEqual({ matchedIds: ['W1', 'W3'], passedIds: ['W2'], seenIds: ['W1', 'W3', 'W2'] });
  expect(JSON.stringify(h)).not.toMatch(/2026|deck|title/);
});

test('a pass later matched counts as a match, and undo removes it from history', () => {
  let lib = emptyLibrary;
  const p = makePaper({ id: 'a', openalex_id: 'W1' });
  lib = recordDecision(lib, p, 'pass', meta);
  lib = recordDecision(lib, p, 'match', meta);
  expect(deckHistory(lib)).toMatchObject({ matchedIds: ['W1'], passedIds: [] });
  lib = undoDecision(lib, 'a');
  expect(deckHistory(lib)).toMatchObject({ matchedIds: [], passedIds: ['W1'] });
});

test('older interactions without an OpenAlex id are skipped', () => {
  const lib = { ...emptyLibrary, interactions: [{ paperId: 'x', title: 't', decision: 'pass' as const, ...meta }] };
  expect(deckHistory(lib)).toEqual({ matchedIds: [], passedIds: [], seenIds: [] });
});

test('a deck fetched mid-stack also skips the cards still on screen', () => {
  const h = { matchedIds: ['W1'], passedIds: ['W2'], seenIds: ['W1', 'W2'] };
  expect(withPending(h, ['W3', 'W1', '', 'W4'])).toEqual({
    matchedIds: ['W1'],
    passedIds: ['W2'],
    seenIds: ['W1', 'W2', 'W3', 'W4'],
  });
  expect(h.seenIds).toEqual(['W1', 'W2']); // not mutated
});

test('a match is never dropped from the exclusion list, however many cards came after', () => {
  let lib = emptyLibrary;
  lib = recordDecision(lib, makePaper({ id: 'm', openalex_id: 'W0' }), 'match', meta);
  for (let i = 1; i <= 1100; i++) lib = recordDecision(lib, makePaper({ id: `p${i}`, openalex_id: `W${i}` }), 'pass', meta);
  const h = deckHistory(lib);
  expect(h.seenIds).toHaveLength(1000);
  expect(h.seenIds).toContain('W0');
  expect(h.seenIds).toContain('W1100');
  expect(h.seenIds).not.toContain('W1');
});
