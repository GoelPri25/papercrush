/** Guards the bundled snapshot: real, labelled, grounded data only. */
import { BUNDLED_DECKS } from '@/data';
import { realPapers } from '@/test/fixtures';

const norm = (s: string) =>
  s
    .toLowerCase()
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/[‐-―]/g, '-')
    .replace(/\s+/g, ' ')
    .trim();

test('every deck is a labelled offline snapshot of real OpenAlex records', () => {
  for (const deck of Object.values(BUNDLED_DECKS)) {
    expect(deck.kind).toBe('offline_snapshot');
    expect(deck.notice).toMatch(/REAL papers retrieved from OpenAlex/);
    expect(deck.results.length).toBeGreaterThan(5);
  }
  for (const p of realPapers) {
    expect(p.is_mock).toBe(false);
    expect(p.openalex_id).toMatch(/^W\d+$/);
    expect(p.provenance.source_record_url).toBe(`https://openalex.org/${p.openalex_id}`);
  }
});

test('personalities follow the schema rules', () => {
  for (const p of realPapers) {
    const pers = p.profile.personality!;
    expect(pers.schema_version).toBe('2');
    expect(pers.about_me.text.split(/\s+/).length).toBeLessThanOrEqual(40);
    expect(pers.interests.length).toBeLessThanOrEqual(5);
    expect(pers.green_flags.length).toBeLessThanOrEqual(3);
    expect(pers.red_flags.length).toBeLessThanOrEqual(3);
    expect(['verified', 'partially_verified', 'metadata_only']).toContain(pers.verification_status);
  }
});

test('every abstract evidence quote appears verbatim in the real abstract', () => {
  let checked = 0;
  for (const p of realPapers) {
    const pers = p.profile.personality!;
    const claims = [pers.about_me, pers.biggest_flex, ...pers.looking_for, ...pers.green_flags, ...pers.red_flags];
    for (const claim of claims) {
      for (const e of claim?.evidence ?? []) {
        if (e.source !== 'abstract') continue;
        expect(norm(p.abstract ?? '')).toContain(norm(e.quote.replace(/…$/, '')));
        checked++;
      }
    }
  }
  expect(checked).toBeGreaterThan(50);
});
