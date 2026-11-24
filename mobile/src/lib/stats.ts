/**
 * Pulls headline numbers ("2.18 FID", "66% ROC AUC") out of a profile claim so the card
 * can show them as a big sticker. Grounded by construction: claims are verbatim abstract
 * sentences, and every value shown is a number copied from that sentence (only "percent"
 * is rewritten as "%"). Nothing is computed or guessed; no number found = no sticker.
 */

export interface Stat {
  /** The number as written, e.g. "2.18", "66%", "3×". */
  value: string;
  /** What it measures, e.g. "FID", "ROC AUC"; empty when the sentence doesn't say. */
  metric: string;
  /** "lower" when a smaller number is better (FID, error...), "higher" for scores. */
  better: 'lower' | 'higher' | null;
  /** "improvement" / "reduction" / "faster" when the sentence says so. */
  change: string | null;
}

const LOWER = ['fid', 'perplexity', 'wer', 'word error rate', 'error', 'rmse', 'mae', 'mse', 'mape', 'latency', 'rtf', 'loss'];
const METRICS = [
  'roc auc', 'auc', 'fid', 'bleu', 'rouge', 'map', 'iou', 'psnr', 'ssim', 'f1', 'tm-score',
  'top-1', 'top-5', 'q3 accuracy', 'accuracy', 'precision', 'recall', 'perplexity',
  'word error rate', 'wer', 'error', 'rmse', 'mae', 'latency', 'rtf', 'speedup', 'win rate',
  'inception score', 'success rate', 'pass@1', 'exact match', 'r2', 'mse', 'mape', 'sharpe ratio',
];
// Longest first so "roc auc" wins over "auc" and "q3 accuracy" over "accuracy".
const METRIC_RE = METRICS.slice()
  .sort((a, b) => b.length - a.length)
  .map((m) => m.replace(/[-]/g, '\\-'))
  .join('|');

const NUM = String.raw`(?<![\w.])(\d+(?:\.\d+)?)`; // not the "3" in "Q3"
const PCT = String.raw`\s*(?:\\?%|percent\b)`;
const CHANGE = /\b(improv\w*|gain\w*|reduc\w*|faster|speed-?up|fewer|less|better|lower|higher)\b/i;

const COUNT_NOUNS = [
  'datasets', 'benchmarks', 'languages', 'tasks', 'proteins', 'targets', 'species', 'patients',
  'images', 'videos', 'hours', 'robots', 'environments', 'games', 'domains', 'models', 'participants',
].join('|');

function label(metric: string): string {
  const upper = ['roc auc', 'auc', 'fid', 'bleu', 'rouge', 'map', 'iou', 'psnr', 'ssim', 'f1', 'wer', 'rmse', 'mae', 'mse', 'mape', 'rtf', 'r2'];
  if (upper.includes(metric)) return metric === 'map' ? 'mAP' : metric.toUpperCase();
  if (metric === 'q3 accuracy') return 'Q3 accuracy';
  if (metric === 'tm-score') return 'TM-score';
  return metric.charAt(0).toUpperCase() + metric.slice(1);
}

function betterFor(metric: string): Stat['better'] {
  if (!metric) return null;
  return LOWER.includes(metric) ? 'lower' : 'higher';
}

function changeWord(s: string): string | null {
  const m = CHANGE.exec(s)?.[1]?.toLowerCase();
  if (!m) return null;
  if (m.startsWith('improv') || m.startsWith('gain') || m === 'better' || m === 'higher') return 'improvement';
  if (m.startsWith('reduc') || m === 'fewer' || m === 'less' || m === 'lower') return 'reduction';
  return 'faster';
}

// Leading words that are not part of a metric's name ("it reduces the mean X from...").
const FROM_STOP = new Set(
  'it its our the a an and by of in on to we which this that reduces reduced reducing improves improved improving increases increased lowers lowered boosts boosted raises raised decreases decreased cuts cut drops dropped goes went rises rose'.split(' '),
);

function isYear(n: string): boolean {
  return /^(19|20)\d\d$/.test(n);
}

/** All distinct stats in ``text``, in reading order. */
export function extractStats(text: string, max = 3): Stat[] {
  const found: { at: number; stat: Stat }[] = [];
  const taken: [number, number][] = [];
  const add = (at: number, len: number, stat: Stat) => {
    if (taken.some(([a, b]) => at < b && at + len > a)) return;
    taken.push([at, at + len]);
    found.push({ at, stat });
  };
  const near = (from: number) => text.slice(Math.max(0, from - 40), from + 60);

  // "66% improvement in ROC AUC", "80.7 percent" (metric searched nearby).
  for (const m of text.matchAll(new RegExp(NUM + PCT, 'gi'))) {
    const around = near(m.index);
    const metric = new RegExp(`\\b(${METRIC_RE})\\b`, 'i').exec(around)?.[1]?.toLowerCase() ?? '';
    add(m.index, m[0].length, {
      value: `${m[1]}%`,
      metric: metric ? label(metric) : '',
      better: betterFor(metric),
      change: changeWord(text.slice(m.index, m.index + 40)) ?? changeWord(around),
    });
  }
  // "3.2x faster", "10× fewer".
  for (const m of text.matchAll(new RegExp(NUM + String.raw`\s*[x×]\s+(faster|speed-?up|fewer|less|smaller|more)`, 'gi'))) {
    add(m.index, m[0].length, { value: `${m[1]}×`, metric: '', better: null, change: m[2].toLowerCase() });
  }
  // "FID from 18.65 to 1.73": the new value is the headline, the old one the context.
  for (const m of text.matchAll(new RegExp(`\\b(${METRIC_RE})\\b\\)?(?:\\s+[\\w()]+){0,2}?\\s+from\\s+${NUM}\\s+to\\s+${NUM}`, 'gi'))) {
    const metric = m[1].toLowerCase();
    add(m.index, m[0].length, { value: m[3], metric: label(metric), better: betterFor(metric), change: `from ${m[2]}` });
  }
  // Any metric: "reduces the mean Chamfer Distance from 73.47 to 29.61". The metric name is
  // the words before "from" (verbatim); direction only when the verb says so.
  for (const m of text.matchAll(new RegExp(`((?:[A-Za-z][\\w-]*\\)?\\s+){1,5})from\\s+${NUM}\\s+to\\s+${NUM}`, 'g'))) {
    const words = m[1].replace(/\)/g, '').trim().split(/\s+/);
    while (words.length && FROM_STOP.has(words[0].toLowerCase())) words.shift();
    while (words.length && FROM_STOP.has(words[words.length - 1].toLowerCase())) words.pop();
    const metric = words.slice(-3).join(' ');
    if (!metric || FROM_STOP.has(metric.toLowerCase())) continue;
    const before = text.slice(Math.max(0, m.index - 30), m.index + m[1].length).toLowerCase();
    const [a, b] = [parseFloat(m[2]), parseFloat(m[3])];
    const better = /reduc|lower|decreas|cut/.test(before) && b < a ? 'lower' : /improv|increas|boost|rais/.test(before) && b > a ? 'higher' : null;
    if (!words.length) continue;
    const start = m.index + m[0].indexOf(words[0]);
    add(start, m.index + m[0].length - start, { value: m[3], metric: metric.charAt(0).toUpperCase() + metric.slice(1), better, change: `from ${m[2]}` });
  }
  // "2.18 FID".
  for (const m of text.matchAll(new RegExp(NUM + `\\s+(${METRIC_RE})\\b`, 'gi'))) {
    if (isYear(m[1])) continue;
    const metric = m[2].toLowerCase();
    add(m.index, m[0].length, { value: m[1], metric: label(metric), better: betterFor(metric), change: null });
  }
  // "FID scores of 1.48", "BLEU of 28.4".
  for (const m of text.matchAll(new RegExp(`\\b(${METRIC_RE})\\b(?:\\s+(?:score|scores|of|is|was|=|:|reaches|achieves)){0,3}\\s*${NUM}`, 'gi'))) {
    const n = m[2];
    if (isYear(n)) continue;
    const at = m.index + m[0].lastIndexOf(n);
    const metric = m[1].toLowerCase();
    add(at, n.length, { value: n, metric: label(metric), better: betterFor(metric), change: null });
  }
  // Scale: "3.1B parameters", "1.2M images".
  for (const m of text.matchAll(new RegExp(NUM + String.raw`\s*([KMBT])\b\s+(parameters|params|tokens|images|examples|samples|pairs|videos)`, 'g'))) {
    add(m.index, m[0].length, { value: `${m[1]}${m[2]}`, metric: m[3].toLowerCase(), better: null, change: null });
  }
  // Counts: "198 proteins", "12 datasets", "over 1,200 targets".
  for (const m of text.matchAll(new RegExp(String.raw`(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)\s+(${COUNT_NOUNS})\b`, 'gi'))) {
    const n = m[1];
    if (isYear(n) || n === '1' || n === '2') continue;
    add(m.index, m[0].length, { value: n, metric: m[2].toLowerCase(), better: null, change: null });
  }
  return found
    .sort((a, b) => a.at - b.at)
    .map((f) => f.stat)
    .filter((s, i, all) => all.findIndex((o) => o.value === s.value && o.metric === s.metric) === i)
    .slice(0, max);
}

/** The best single number for a sticker: prefer one with a named metric. */
export function headlineStat(text: string | null | undefined): Stat | null {
  if (!text) return null;
  const stats = extractStats(text, 5);
  return stats.find((s) => s.metric) ?? stats[0] ?? null;
}

/** 121234 -> "121k", 1530 -> "1.5k". */
export function compactCount(n: number): string {
  if (n >= 10_000) return `${Math.round(n / 1000)}k`;
  if (n >= 1000) return `${(n / 1000).toFixed(1).replace(/\.0$/, '')}k`;
  return String(n);
}

/**
 * Display-only tidy-up of a verbatim abstract sentence: drops list markers like "(2)" at
 * the start and turns LaTeX quotes (``x'') into curly quotes. Words are never changed.
 */
export function tidyClaim(text: string): string {
  return text
    .replace(/\\[nrt](?![a-z])|\\n(?=[A-Z])/g, ' ') // literal "\n" left in some abstracts
    .replace(/\s+/g, ' ')
    .replace(/^\s*(?:\(\s*[0-9ivx]+\s*\)|[0-9]+[.)]|[-•–])\s+/i, '')
    .replace(/``/g, '“')
    .replace(/''/g, '”')
    .replace(/\\%/g, '%')
    .trim();
}

/** Short "✓ 326% faster" labels from the numbers in a paper's reported results. */
export function resultChips(texts: string[], max = 2): string[] {
  const out: string[] = [];
  for (const t of texts) {
    for (const s of extractStats(t, 2)) {
      const label = [s.value, s.change ?? s.metric].filter(Boolean).join(' ');
      if (label.includes(' ') && !out.includes(label)) out.push(label);
      if (out.length >= max) return out;
    }
  }
  return out;
}

export interface PaperNumber extends Stat {
  /** The verbatim sentence the number was copied from. */
  sentence: string;
}

function sentences(text: string): string[] {
  return text.split(/(?<=[.!?])\s+(?=[A-Z(“"])/).map((x) => x.trim()).filter(Boolean);
}

/**
 * Every distinct number worth showing, from the profile's claims first and then the
 * abstract, each with the exact sentence it came from (for the card and "Source").
 */
export function paperNumbers(texts: (string | null | undefined)[], max = 4): PaperNumber[] {
  const out: PaperNumber[] = [];
  for (const t of texts) {
    if (!t) continue;
    for (const sentence of sentences(t)) {
      for (const st of extractStats(sentence, 4)) {
        if (out.some((o) => o.value === st.value && o.metric === st.metric)) continue;
        out.push({ ...st, sentence });
        if (out.length >= max) return out;
      }
    }
  }
  return out;
}

/** The best number for the big sticker: a named quality metric beats a bare count. */
export function pickHeadline(nums: PaperNumber[]): PaperNumber | null {
  return nums.find((n) => n.better) ?? nums.find((n) => n.metric) ?? nums[0] ?? null;
}

/** Short tile caption for a number: "FID", "faster", "parameters". */
export function numberCaption(n: Stat): string {
  const change = n.change?.startsWith('from ') ? null : n.change; // "from 18.65" is too long for a tile
  return [n.metric, change].filter(Boolean).join(' · ') || 'reported';
}

const CONTEXT_RE = /\b[Oo]n (?:the )?([A-Z][\w.\-]*(?:[ ][\w×.\-]+){0,3})/;
const CONTEXT_TAIL = /\s+(benchmarks?|datasets?|tasks?|tests?|test set|validation set)$/i;

/** "ImageNet 256x256" from "On ImageNet 256x256 benchmark, VAR improves FID ..." (verbatim). */
const IN_TASK_RE = /\b[Ii]n the ([\w-]+(?: [\w-]+){0,2}) (?:task|benchmark|setting)\b/;

export function statContext(sentence: string): string | null {
  const task = IN_TASK_RE.exec(sentence);
  if (task) return task[1]; // "In the image-to-CAD task, ..." -> "image-to-CAD"
  const m = CONTEXT_RE.exec(sentence);
  if (!m) return null;
  return m[1].replace(/[,;:.]+$/, '').replace(CONTEXT_TAIL, '').trim() || null;
}

/** The one-liner beside the sticker: what the number measures and where, never the number again. */
export function stickerLine(n: PaperNumber, fallbackContext?: string | null): string {
  const what = n.metric || n.change || 'Reported result';
  const where = statContext(n.sentence) ?? fallbackContext ?? null;
  return where ? `${what} on ${where}` : what;
}
