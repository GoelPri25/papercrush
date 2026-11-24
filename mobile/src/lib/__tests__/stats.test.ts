import { compactCount, extractStats, headlineStat, paperNumbers, pickHeadline, resultChips, statContext, stickerLine, tidyClaim } from '../stats';

test('metric after the number', () => {
  const s = headlineStat('achieving 2.18 FID on ImageNet 256x256 benchmarks, outperforming DiT');
  expect(s).toEqual({ value: '2.18', metric: 'FID', better: 'lower', change: null });
});

test('percentage with a metric nearby', () => {
  const s = headlineStat('P-GNNs consistently outperform state of the art GNNs, with up to 66% improvement in terms of the ROC AUC score.');
  expect(s).toMatchObject({ value: '66%', metric: 'ROC AUC', better: 'higher', change: 'improvement' });
});

test('"percent" and LaTeX-escaped % are normalised; metric before the number', () => {
  expect(headlineStat('achieving a Q3 accuracy of 80.7 percent and')).toMatchObject({ value: '80.7%', metric: 'Q3 accuracy' });
  expect(headlineStat('with up to 24.7\\% relative improvement in AUC')).toMatchObject({ value: '24.7%', metric: 'AUC' });
});

test('several stats in reading order, values copied from the text', () => {
  const text = 'achieving FID scores of 1.48 at 64x64, 3.52 at 128x128 and 4.88 at 256x256';
  const stats = extractStats(text);
  expect(stats[0]).toMatchObject({ value: '1.48', metric: 'FID' });
  for (const s of stats) expect(text).toContain(s.value.replace('%', ''));
});

test('speed-ups and reductions', () => {
  expect(headlineStat('inference is 3.5x faster than')).toMatchObject({ value: '3.5×', change: 'faster' });
  expect(headlineStat('we obtain a 15% reduction in overall RTF')).toMatchObject({ value: '15%', metric: 'RTF', better: 'lower', change: 'reduction' });
});

test('no numbers, no sticker; years are not stats', () => {
  expect(headlineStat('Extensive experiments show that our method outperforms prior arts.')).toBeNull();
  expect(headlineStat('the 2019 accuracy benchmark')).toBeNull();
  expect(headlineStat(null)).toBeNull();
});

test('compact counts', () => {
  expect(compactCount(121234)).toBe('121k');
  expect(compactCount(1530)).toBe('1.5k');
  expect(compactCount(938)).toBe('938');
});

test('tidyClaim only removes list markers and LaTeX quoting', () => {
  expect(tidyClaim('(2) A series of models, achieving 2.18 FID.')).toBe('A series of models, achieving 2.18 FID.');
  expect(tidyClaim("apply original ``next-token prediction'' paradigm")).toBe('apply original “next-token prediction” paradigm');
  expect(tidyClaim('We show 24.7\\% gains')).toBe('We show 24.7% gains');
});

test('result chips come from numbers in the text', () => {
  expect(resultChips(['achieve 326% - 414% speedup on serving', 'no numbers here'])).toEqual(['326% faster', '414% faster']);
  expect(resultChips(['Extensive experiments show it works.'])).toEqual([]);
});

test('scale and counts are found too', () => {
  const st = extractStats('models ranging from 111M to 3.1B parameters, tested on 198 proteins and 12 datasets');
  expect(st.map((x) => `${x.value} ${x.metric}`)).toEqual(['3.1B parameters', '198 proteins', '12 datasets']);
});

test('paper numbers keep their source sentence; the headline prefers a quality metric', () => {
  const abstract =
    'We train models from 111M to 3.1B parameters. Our best model reaches 2.18 FID on ImageNet. Serving is 326% faster.';
  const nums = paperNumbers([null, abstract]);
  expect(nums.map((n) => n.value)).toEqual(['3.1B', '2.18', '326%']);
  const head = pickHeadline(nums)!;
  expect(head).toMatchObject({ value: '2.18', metric: 'FID', sentence: 'Our best model reaches 2.18 FID on ImageNet.' });
  for (const n of nums) expect(abstract).toContain(n.sentence);
});

test('"metric from A to B" reports the new value; quality metrics beat speed for the headline', () => {
  const abstract =
    'VAR improves FID from 18.65 to 1.73, inception score from 80.4 to 350.2, with around 20x faster inference speed.';
  const nums = paperNumbers([abstract]);
  expect(nums.map((n) => `${n.value} ${n.metric}`)).toEqual(['1.73 FID', '350.2 Inception score', '20× ']);
  expect(pickHeadline(nums)).toMatchObject({ value: '1.73', metric: 'FID', better: 'lower', change: 'from 18.65' });
});

test('the real VAR abstract: FID in brackets after its full name', () => {
  const text =
    'VAR significantly improve AR baseline by improving Frechet inception distance (FID) from 18.65 to 1.73, inception score (IS) from 80.4 to 350.2, with around 20x faster inference speed.';
  const head = pickHeadline(paperNumbers([text]))!;
  expect(head).toMatchObject({ value: '1.73', metric: 'FID', change: 'from 18.65' });
});

test('the sticker line says what and where, never repeating the number', () => {
  const sentence = 'On ImageNet 256x256 benchmark, VAR improves FID from 18.65 to 1.73.';
  const head = pickHeadline(paperNumbers([sentence]))!;
  expect(statContext(sentence)).toBe('ImageNet 256x256');
  expect(stickerLine(head)).toBe('FID on ImageNet 256x256');
  expect(stickerLine(head)).not.toContain('1.73');
  const speed = pickHeadline(paperNumbers(['Inference is 3x faster than before.']))!;
  expect(stickerLine(speed, 'COCO')).toBe('faster on COCO');
});

test('any "X from A to B" becomes a sticker, named by the words before "from"', () => {
  const text =
    'In the image-to-CAD task, for instance, it reduces the mean Chamfer Distance from 73.47 to 29.61 (in-distribution) and from 272.06 to 80.23 (out-of-distribution).';
  const head = pickHeadline(paperNumbers([text]))!;
  expect(head).toMatchObject({ value: '29.61', metric: 'Mean Chamfer Distance', better: 'lower', change: 'from 73.47' });
  expect(stickerLine(head)).toBe('Mean Chamfer Distance on image-to-CAD');
  expect(paperNumbers(['Coverage went from 10 to 20 points.'])[0]).toMatchObject({ value: '20', metric: 'Coverage', better: null });
});
