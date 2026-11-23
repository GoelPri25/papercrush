import { render, screen } from '@testing-library/react-native';

import { paperWithFlags, realPapers } from '@/test/fixtures';

import { CardBody } from '../CardBody';
import { ProfileSections } from '../ProfileSections';

test('swipe card shows title, interests, about me, flex and match', async () => {
  const paper = realPapers.find((p) => p.profile.personality?.biggest_flex && p.match)!;
  await render(<CardBody paper={paper} />);
  expect(screen.getByText(paper.title)).toBeTruthy();
  expect(screen.getByText(/About me/)).toBeTruthy();
  expect(screen.getByText(/My biggest flex/)).toBeTruthy();
  expect(screen.getByText(/We're a match if/)).toBeTruthy();
  expect(screen.getByText(paper.profile.personality!.about_me.text)).toBeTruthy();
  expect(screen.getByText('BASED ON ABSTRACT ONLY')).toBeTruthy();
});

test('expanded profile labels provenance of flags and hypotheses', async () => {
  const paper = paperWithFlags();
  await render(<ProfileSections paper={paper} />);
  expect(screen.getByText('HYPOTHESIS')).toBeTruthy();
  expect(screen.getByText('AI-INFERRED')).toBeTruthy();
  expect(screen.getByText('DESIGN')).toBeTruthy();
  expect(screen.getByText(/My family tree/)).toBeTruthy();
  expect(screen.getByText('VERIFIED CITATIONS FROM OPENALEX')).toBeTruthy();
  expect(screen.getByText('OpenAlex record')).toBeTruthy();
});

test('metadata-only paper says so and invents nothing', async () => {
  const base = realPapers[0];
  const paper = {
    ...base,
    abstract: null,
    profile: { ...base.profile, personality: null, status: 'pending' as const },
  };
  await render(<ProfileSections paper={paper} />);
  expect(screen.getByText(/still being written/)).toBeTruthy();
  expect(screen.queryByText(/My biggest flex/)).toBeNull();
});

test('card shows why the recommender served it, with an accessible label', async () => {
  const paper = {
    ...realPapers[0],
    why: {
      kind: 'similar_to_match' as const,
      text: 'Similar to “Graph Attention Networks”, which you matched.',
      related_openalex_id: 'W1',
      score: 0.7,
      features: {},
    },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByLabelText(/Why you're seeing this: Similar to/)).toBeTruthy();
  expect(screen.getByText(/💞 Similar to/)).toBeTruthy();
});
