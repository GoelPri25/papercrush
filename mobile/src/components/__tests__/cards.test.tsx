import { fireEvent, render, screen } from '@testing-library/react-native';

import { paperWithFlags, realPapers } from '@/test/fixtures';

import { CardBody } from '../CardBody';
import { ProfileSections } from '../ProfileSections';

test('swipe card shows title, interests, about me, flex and match', async () => {
  const paper = realPapers.find((p) => p.profile.personality?.biggest_flex && p.match)!;
  await render(<CardBody paper={paper} />);
  expect(screen.getByText(paper.title)).toBeTruthy();
  expect(screen.getAllByText(/My biggest flex/).length).toBeGreaterThan(0);
  expect(screen.getByText(/We’re a match if/)).toBeTruthy();
  expect(screen.getByText('TAP FOR FULL PROFILE')).toBeTruthy();
  expect(screen.queryByText(/ABSTRACT ONLY/)).toBeNull();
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
  expect(screen.getByText('Like a match · ')).toBeTruthy();
});

test('card shows the flex number as a sticker, copied from the claim', async () => {
  const base = realPapers.find((p) => p.profile.personality?.biggest_flex)!;
  const pers = base.profile.personality!;
  const flexText = 'We show that P-GNNs outperform GNNs, with up to 66% improvement in terms of the ROC AUC score.';
  const paper = {
    ...base,
    profile: { ...base.profile, personality: { ...pers, biggest_flex: { ...pers.biggest_flex!, text: flexText } } },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByText('66%')).toBeTruthy();
  expect(screen.getByText('ROC AUC')).toBeTruthy(); // said once, not in the circle and the line
  expect(screen.getByText('improvement')).toBeTruthy();
  expect(screen.getByText(/higher is better/)).toBeTruthy();
});

test('profile reveals the exact abstract quote only when asked', async () => {
  const paper = paperWithFlags();
  await render(<ProfileSections paper={paper} />);
  expect(screen.getByText('born')).toBeTruthy();
  expect(screen.getByText('citations')).toBeTruthy();
  expect(screen.getByText('A HUNCH · NOT TESTED IN MY ABSTRACT')).toBeTruthy();
  const quote = paper.profile.personality!.about_me.evidence[0].quote;
  const before = screen.queryAllByText(`“${quote}”`).length;
  const toggles = screen.getAllByRole('button', { name: /Source: abstract/ });
  await fireEvent.press(toggles[toggles.length - 1]);
  expect(screen.getAllByText(`“${quote}”`).length).toBeGreaterThan(before);
});

test('the flex line never repeats its own number', async () => {
  const base = realPapers.find((p) => p.profile.personality?.biggest_flex)!;
  const pers = base.profile.personality!;
  const flexText = 'On ImageNet 256x256 benchmark, VAR improves FID from 18.65 to 1.73.';
  const paper = {
    ...base,
    abstract: flexText,
    profile: { ...base.profile, personality: { ...pers, biggest_flex: { ...pers.biggest_flex!, text: flexText } } },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByText('1.73')).toBeTruthy();
  expect(screen.getByText('FID on ImageNet 256x256')).toBeTruthy();
  expect(screen.queryAllByText(/1\.73/)).toHaveLength(1);
});

test('a ready fact sheet replaces sentences with short labelled facts', async () => {
  const base = realPapers.find((p) => p.profile.personality?.biggest_flex)!;
  const pers = base.profile.personality!;
  const q = (value: string) => ({ value, quote: value });
  const paper = {
    ...base,
    profile: {
      ...base.profile,
      personality: {
        ...pers,
        facts_status: 'ready' as const,
        facts: {
          version: 'facts-v1',
          tldr: q('Generates images coarse-to-fine like GPT'),
          task: q('Image generation'),
          method: q('Next-scale prediction'),
          data: [q('ImageNet 256x256')],
          beats: [q('Diffusion Transformer (DiT)')],
          also: null,
          code: q('Released'),
          strengths: [q('Scalable'), q('Zero-shot')],
        },
      },
    },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByText(/Generates images coarse-to-fine like GPT/)).toBeTruthy();
  expect(screen.getByLabelText('Method: Next-scale prediction')).toBeTruthy();
  expect(screen.getByLabelText('Beats: Diffusion Transformer (DiT)')).toBeTruthy();
  expect(screen.getByLabelText('Code: Released')).toBeTruthy();
  expect(screen.getByText(/Zero-shot/)).toBeTruthy();
  expect(screen.queryByText(pers.about_me.text)).toBeNull(); // no long sentences once facts exist
});

test('a card without a fact sheet still shows, with no empty or placeholder rows', async () => {
  const base = realPapers.find((p) => p.profile.personality)!;
  const pers = base.profile.personality!;
  const paper = {
    ...base,
    abstract: 'We study a problem without reporting any results here at all in this text.',
    profile: { ...base.profile, personality: { ...pers, biggest_flex: null, green_flags: [], facts: null, facts_status: 'unavailable' as const } },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByText(paper.title)).toBeTruthy();
  expect(screen.queryByLabelText(/^(Task|Method|Data|Beats|Code):/)).toBeNull();
  expect(screen.queryByText(/Writing…|Not in abstract|No headline result/)).toBeNull();
});

test('the fact sheet headline result wins over a keyword-picked sentence', async () => {
  const base = realPapers.find((p) => p.profile.personality?.biggest_flex)!;
  const pers = base.profile.personality!;
  const q = (value: string) => ({ value, quote: value });
  const paper = {
    ...base,
    abstract: 'To achieve that, the image is split into regions of uniform sizes and tracked.',
    profile: {
      ...base.profile,
      personality: {
        ...pers,
        biggest_flex: { ...pers.biggest_flex!, text: 'To achieve that, the image is split into regions of uniform sizes.' },
        green_flags: [],
        facts_status: 'ready' as const,
        facts: {
          version: 'facts-v2',
          tldr: q('Bone segmentation from motion'),
          task: q('bone segmentation'),
          method: q('optical flow'),
          data: [],
          beats: [],
          also: null,
          code: null,
          strengths: [],
          headline: {
            number: '0.06285',
            metric: 'Bhattacharyya distance',
            context: 'vs manual segmentation',
            better: 'lower' as const,
            quote: 'Bhattacharyya distance: 0.06285 ± 0.002051',
          },
        },
      },
    },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByText('0.06285')).toBeTruthy();
  expect(screen.getByText('Bhattacharyya distance vs manual segmentation')).toBeTruthy();
  expect(screen.getByText(/lower is better/)).toBeTruthy();
  expect(screen.queryByText(/To achieve that/)).toBeNull();
});

test('opened profile: AI flags with quotes, no red-flag section when none, then the full abstract', async () => {
  const base = paperWithFlags();
  const pers = base.profile.personality!;
  const q = (value: string, quote = value) => ({ value, quote });
  const facts = { version: 'facts-v3', data: [q('CAMUS')], beats: [], strengths: [], green_flags: [q('Code released', 'We release code.')], red_flags: [] };
  const paper = { ...base, abstract: 'We study X. We release code.', profile: { ...base.profile, personality: { ...pers, red_flags: [], facts_status: 'ready' as const, facts } } };
  await render(<ProfileSections paper={paper} />);
  expect(screen.getByText('Code released')).toBeTruthy();
  expect(screen.queryByText(/My red flags/i)).toBeNull();
  expect(screen.queryByText(/WATCH-OUTS|doesn’t mention limitations/)).toBeNull();
  expect(screen.getByText('We study X. We release code.')).toBeTruthy(); // abstract shown in full
  expect(screen.queryByText(/checked against the abstract/)).toBeNull();
});

test('a paper whose profile is still being written still shows its abstract', async () => {
  const base = realPapers[0];
  const paper = { ...base, abstract: 'Dogs can be trained to find a magnet.', profile: { ...base.profile, personality: null, status: 'pending' as const } };
  await render(<ProfileSections paper={paper} />);
  expect(screen.getByText(/still being written/)).toBeTruthy();
  expect(screen.getByText('Dogs can be trained to find a magnet.')).toBeTruthy();
});

test('an abstract recovered from the PDF is shown and labelled with its source', async () => {
  const base = realPapers[0];
  const recovered = 'We study sparse attention. Our model reaches 2.18 FID on ImageNet, beating prior work.';
  const paper = {
    ...base,
    abstract: null,
    profile: {
      ...base.profile,
      personality: {
        ...base.profile.personality!,
        biggest_flex: null,
        green_flags: [],
        facts: null,
        facts_status: 'disabled' as const,
        abstract_source: 'pdf' as const,
        recovered_abstract: recovered,
        abstract_url: 'https://arxiv.org/pdf/1',
      },
    },
  };
  await render(<CardBody paper={paper} />);
  expect(screen.getByText('2.18')).toBeTruthy(); // the number comes from the recovered text
  screen.unmount();
  await render(<ProfileSections paper={paper} />);
  expect(screen.getByText(recovered)).toBeTruthy();
  expect(screen.getByText(/read from the open-access PDF/)).toBeTruthy();
});
